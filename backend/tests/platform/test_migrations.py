"""The migration run alone prepares every table the app needs, the checkpointer's included; the
schema it builds matches the ORM, and its downgrade removes the agent's tables. The migrations
that touch stored rows convert them, or refuse rows they cannot convert."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from langgraph.checkpoint.postgres.base import MIGRATIONS
from psycopg import AsyncConnection
from sqlalchemy import Engine, create_engine, text

from loan_agent.adapters.postgres.orm import Base
from loan_agent.platform.checkpointer import libpq_dsn

BACKEND_DIR = Path(__file__).resolve().parents[2]
AGENT_TABLES = (
    "checks",
    "candidate_loans",
    "recommendations",
    "check_events",
    "deleted_event_times",
    "awaiting_offers",
    "reminders_sent",
    "mortgage_plans",
    "mortgage_tracks",
    "rolling_checks",
    "rolling_recommendations",
)


async def _scalar(pg_url: str, sql: str) -> object:
    async with await AsyncConnection.connect(libpq_dsn(pg_url)) as conn:
        row = await (await conn.execute(sql)).fetchone()
    assert row is not None
    return row[0]


async def test_migrations_create_tables_and_checkpoint_tables(pg_url: str) -> None:
    for table in AGENT_TABLES:
        assert await _scalar(pg_url, f"SELECT to_regclass('{table}')") == table
    version = await _scalar(pg_url, "SELECT max(v) FROM checkpoint_migrations")
    assert version == len(MIGRATIONS) - 1


def _agent_objects(name: str | None, type_: str, parent_names: object) -> bool:
    """Leaves out the checkpointer's tables and Alembic's own, which the ORM does not declare."""
    return type_ != "table" or name in Base.metadata.tables


def test_the_migrated_schema_matches_the_orm(pg_url: str) -> None:
    engine = create_engine(pg_url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(
                connection, opts={"include_name": _agent_objects, "compare_type": True}
            )
            differences = compare_metadata(context, Base.metadata)
    finally:
        engine.dispose()
    assert differences == []


async def test_downgrade_removes_the_agent_tables_and_upgrade_restores_them(
    pg_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", pg_url)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))

    command.downgrade(config, "base")
    for table in AGENT_TABLES:
        assert await _scalar(pg_url, f"SELECT to_regclass('{table}')") is None

    command.upgrade(config, "head")
    for table in AGENT_TABLES:
        assert await _scalar(pg_url, f"SELECT to_regclass('{table}')") == table


async def test_an_option_is_not_the_persons_existing_loan_unless_marked(pg_url: str) -> None:
    column = await _scalar(
        pg_url,
        "SELECT row(data_type, is_nullable, column_default)::text FROM information_schema.columns "
        "WHERE table_name = 'candidate_loans' AND column_name = 'existing'",
    )
    assert column == "(boolean,NO,false)"


async def test_migration_0016_files_each_loaded_tracks_check_under_its_folder(
    pg_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", pg_url)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.downgrade(config, "0015")
    engine = create_engine(pg_url)
    at = datetime(2026, 12, 19, tzinfo=UTC)
    try:
        with engine.begin() as connection:
            for check_id, folder in (("holder", True), ("track", False), ("loan", False)):
                connection.execute(
                    text(
                        "INSERT INTO checks (id, user_id, created_at, folder) "
                        "VALUES (:id, 'p', :at, :folder)"
                    ),
                    {"id": check_id, "at": at, "folder": folder},
                )
            connection.execute(
                text(
                    "INSERT INTO check_events (check_id, seq, type, data, user_id) "
                    "VALUES ('track', 1, 'track.loaded', CAST(:data AS jsonb), 'p')"
                ),
                {"data": json.dumps({"source_check_id": "holder", "name": None, "lender": None})},
            )
        command.upgrade(config, "head")
        with engine.begin() as connection:
            filed = connection.execute(
                text(
                    "SELECT c.id, p.folder_id FROM checks c "
                    "LEFT JOIN mortgage_tracks t ON t.check_id = c.id "
                    "LEFT JOIN mortgage_plans p ON p.id = t.plan_id ORDER BY c.id"
                )
            ).fetchall()
        assert [tuple(row) for row in filed] == [
            ("holder", None),
            ("loan", None),
            ("track", "holder"),
        ]
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM mortgage_tracks"))
            connection.execute(text("DELETE FROM mortgage_plans"))
            connection.execute(text("DELETE FROM check_events"))
            connection.execute(text("DELETE FROM checks"))
        engine.dispose()


async def test_migration_0004_refuses_a_database_with_checks(
    pg_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", pg_url)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.downgrade(config, "0003")
    engine = create_engine(pg_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO checks (id, user_id, created_at) VALUES ('c-old', 'p', :at)"),
                {"at": datetime(2026, 10, 1, tzinfo=UTC)},
            )

        with pytest.raises(RuntimeError, match="sql-helper.sh --reset-all"):
            command.upgrade(config, "head")
        assert await _scalar(pg_url, "SELECT to_regclass('profiles')") == "profiles"

        with engine.begin() as connection:
            connection.execute(text("DELETE FROM checks"))
    finally:
        engine.dispose()
    command.upgrade(config, "head")
    assert await _scalar(pg_url, "SELECT to_regclass('profiles')") is None


def _option_and_event(
    connection: object, option_id: str, worst: str | None, saved: list[object]
) -> None:
    figures = {"worst_peak_payment": worst, "total_paid": "100000"}
    connection.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO options (check_id, id, loan, source, figures, created_at) "
            "VALUES ('c1', :id, '{}'::jsonb, 'offer', CAST(:figures AS jsonb), :at)"
        ),
        {"id": option_id, "figures": json.dumps(figures), "at": datetime(2026, 10, 1, tzinfo=UTC)},
    )
    for seq, total_range in saved:
        result = {"tracks": [{"total_paid_range": total_range}]}
        connection.execute(  # type: ignore[attr-defined]
            text(
                "INSERT INTO check_events (check_id, seq, type, data, user_id) "
                "VALUES ('c1', :seq, 'option.saved', CAST(:data AS jsonb), 'p')"
            ),
            {"seq": seq, "data": json.dumps({"option_id": option_id, "result": result})},
        )


async def test_migration_0007_copies_each_options_range_from_its_latest_saved_event(
    pg_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", pg_url)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.downgrade(config, "0006")
    engine = create_engine(pg_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO checks (id, user_id, created_at) VALUES ('c1', 'p', :at)"),
                {"at": datetime(2026, 10, 1, tzinfo=UTC)},
            )
            stale = {"low": "1", "high": "2"}
            latest = {"low": "99000.00", "high": "104000.00"}
            _option_and_event(connection, "moving", "2000", [(1, stale), (2, latest)])
            _option_and_event(connection, "steady", None, [(3, None)])
        command.upgrade(config, "head")
        with engine.begin() as connection:
            rows = dict(connection.execute(text("SELECT id, figures FROM candidate_loans")).all())
        assert (rows["moving"]["total_paid_low"], rows["moving"]["total_paid_high"]) == (
            "99000.00",
            "104000.00",
        )
        assert (rows["steady"]["total_paid_low"], rows["steady"]["total_paid_high"]) == (None, None)
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM check_events"))
            connection.execute(text("DELETE FROM candidate_loans"))
            connection.execute(text("DELETE FROM checks"))
        engine.dispose()


async def test_migration_0007_refuses_a_moving_option_without_a_saved_range(
    pg_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", pg_url)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.downgrade(config, "0006")
    engine = create_engine(pg_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO checks (id, user_id, created_at) VALUES ('c1', 'p', :at)"),
                {"at": datetime(2026, 10, 1, tzinfo=UTC)},
            )
            _option_and_event(connection, "orphan", "2000", [])

        with pytest.raises(RuntimeError, match="orphan"):
            command.upgrade(config, "head")
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM check_events"))
            connection.execute(text("DELETE FROM options"))
            connection.execute(text("DELETE FROM checks"))
        engine.dispose()
    command.upgrade(config, "head")


async def test_migration_0008_records_no_person_choice_on_each_stored_recommendation(
    pg_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", pg_url)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.downgrade(config, "0007")
    engine = create_engine(pg_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO checks (id, user_id, created_at) VALUES ('c1', 'p', :at)"),
                {"at": datetime(2026, 10, 1, tzinfo=UTC)},
            )
            connection.execute(
                text(
                    "INSERT INTO recommendations (check_id, data, created_at) "
                    "VALUES ('c1', CAST(:data AS jsonb), :at)"
                ),
                {
                    "data": json.dumps({"preferred_option_id": "o1", "reasoning": "כי"}),
                    "at": datetime(2026, 10, 1, tzinfo=UTC),
                },
            )
        command.upgrade(config, "head")
        with engine.begin() as connection:
            data = connection.execute(text("SELECT data FROM recommendations")).scalar_one()
        assert data == {"preferred_option_id": "o1", "reasoning": "כי", "person_choice": None}
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM recommendations"))
            connection.execute(text("DELETE FROM checks"))
        engine.dispose()


OFFER = {"lender": "בנק א'", "fixed_rate": "4.92", "prime_margin": "-0.29", "linked_rate": "3.59"}
PLANNED = {"amount": "1000000", "term_months": 186, "payment_limit": "7500", "first_payment": "1"}


class _Folders:
    """A database at revision 0017, filled with folders, their tracks' checks and their events,
    then migrated to head; emptied again when the test ends."""

    def __init__(self, pg_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DATABASE_URL", pg_url)
        self._config = Config(str(BACKEND_DIR / "alembic.ini"))
        self._config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        command.downgrade(self._config, "0017")
        self._engine = create_engine(pg_url)
        self._minute = 0
        self._seqs: dict[str, int] = {}

    def _at(self) -> datetime:
        self._minute += 1
        return datetime(2026, 12, 20, 0, self._minute, tzinfo=UTC)

    def check(self, check_id: str, *, folder: bool = False, folder_id: str | None = None) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO checks (id, user_id, created_at, folder, folder_id) "
                    "VALUES (:id, 'p', :at, :folder, :folder_id)"
                ),
                {"id": check_id, "at": self._at(), "folder": folder, "folder_id": folder_id},
            )

    def event(self, check_id: str, type: str, data: object) -> None:
        self._seqs[check_id] = self._seqs.get(check_id, 0) + 1
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO check_events (check_id, seq, type, data, user_id, created_at) "
                    "VALUES (:id, :seq, :type, CAST(:data AS jsonb), 'p', :at)"
                ),
                {
                    "id": check_id,
                    "seq": self._seqs[check_id],
                    "type": type,
                    "data": json.dumps(data),
                    "at": self._at(),
                },
            )

    def tracks(
        self, folder_id: str, names: dict[str, str | None], lender: str | None = None
    ) -> None:
        """Loads the tracks into the folder in one message: each a check named by its
        track.loaded event, under the lender, all listed by one mortgage_tracks.added of the
        folder."""
        for check_id, name in names.items():
            self.check(check_id, folder_id=folder_id)
            self.event(check_id, "track.loaded", {"name": name, "lender": lender})
        created = [{"check_id": check_id} for check_id in names]
        self.event(folder_id, "mortgage_tracks.added", {"created": created, "skipped": []})

    def remove(self, check_id: str) -> None:
        with self._engine.begin() as connection:
            for table, column in (("check_events", "check_id"), ("checks", "id")):
                connection.execute(
                    text(f"DELETE FROM {table} WHERE {column} = :id"), {"id": check_id}
                )

    def upgrade(self) -> None:
        command.upgrade(self._config, "head")

    def rows(self, sql: str) -> list[tuple[object, ...]]:
        with self._engine.begin() as connection:
            return [tuple(row) for row in connection.execute(text(sql)).fetchall()]

    def close(self) -> None:
        with self._engine.begin() as connection:
            for table in ("mortgage_tracks", "mortgage_plans", "check_events", "checks"):
                if connection.execute(text(f"SELECT to_regclass('{table}')")).scalar():
                    connection.execute(text(f"DELETE FROM {table}"))
        self._engine.dispose()
        command.upgrade(self._config, "head")


@pytest.fixture
def folders(pg_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Folders]:
    made = _Folders(pg_url, monkeypatch)
    try:
        yield made
    finally:
        made.close()


PLANS = (
    "SELECT folder_id, state, amount, payment_ceiling, term_months, offer_fixed_rate, "
    "offer_prime_margin, offer_linked_rate FROM mortgage_plans ORDER BY folder_id"
)
TRACKS = "SELECT check_id, position, name FROM mortgage_tracks ORDER BY position"


def test_migration_0018_makes_a_form_plan_an_offered_plan_with_its_tracks_in_name_order(
    folders: _Folders,
) -> None:
    folders.check("f", folder=True)
    folders.tracks("f", {"t3": "מסלול 3", "t1": "מסלול 1", "t2": "מסלול 2"})
    folders.event("f", "mortgage.planned", {**PLANNED, "offer": OFFER})
    folders.upgrade()
    assert folders.rows(PLANS) == [
        (
            "f",
            "offered",
            Decimal(1_000_000),
            Decimal(7_500),
            186,
            Decimal("4.92"),
            Decimal("-0.29"),
            Decimal("3.59"),
        )
    ]
    assert folders.rows(TRACKS) == [
        ("t1", 1, "מסלול 1"),
        ("t2", 2, "מסלול 2"),
        ("t3", 3, "מסלול 3"),
    ]
    assert folders.rows(
        "SELECT count(*) FROM mortgage_tracks JOIN mortgage_plans ON id = plan_id"
    ) == [(3,)]


def test_migration_0018_makes_a_plan_at_the_averages_a_planned_plan(folders: _Folders) -> None:
    folders.check("f", folder=True)
    folders.tracks("f", {"t1": "מסלול 1"})
    folders.event("f", "mortgage.planned", {**PLANNED, "payment_limit": None})
    folders.upgrade()
    assert folders.rows(PLANS) == [
        ("f", "planned", Decimal(1_000_000), None, 186, None, None, None)
    ]


def test_migration_0021_names_the_ceiling_in_each_stored_plan_event(folders: _Folders) -> None:
    folders.check("f", folder=True)
    folders.tracks("f", {"t1": "מסלול 1"})
    folders.event("f", "mortgage.planned", {**PLANNED, "offer": OFFER})
    folders.check("g", folder=True)
    folders.tracks("g", {"t2": "מסלול 1"})
    folders.event("g", "mortgage.planned", {**PLANNED, "payment_limit": None})
    folders.upgrade()
    renamed = {key: value for key, value in PLANNED.items() if key != "payment_limit"}
    assert folders.rows(
        "SELECT check_id, data FROM check_events WHERE type = 'mortgage.planned' ORDER BY check_id"
    ) == [
        ("f", {**renamed, "payment_ceiling": "7500", "offer": OFFER}),
        ("g", {**renamed, "payment_ceiling": None}),
    ]


def test_migration_0018_makes_a_form_plan_from_before_plans_were_recorded_a_planned_plan(
    folders: _Folders,
) -> None:
    """The plan form names its tracks' lender "תכנון"; its first folders hold no mortgage.planned
    event, so what they were planned with is unknown."""
    folders.check("f", folder=True)
    folders.tracks("f", {"t1": "מסלול 1"}, lender="תכנון")
    folders.upgrade()
    assert folders.rows(PLANS) == [("f", "planned", None, None, None, None, None, None)]


def test_migration_0018_makes_a_pasted_mortgage_a_held_plan(folders: _Folders) -> None:
    folders.check("f", folder=True)
    folders.tracks("f", {"t1": None, "t2": "פריים 2"})
    folders.upgrade()
    assert folders.rows(PLANS) == [("f", "held", None, None, None, None, None, None)]
    assert folders.rows(TRACKS) == [("t2", 1, "פריים 2"), ("t1", 2, None)]


def test_migration_0018_makes_tracks_pasted_after_a_form_plan_was_emptied_a_held_plan(
    folders: _Folders,
) -> None:
    folders.check("f", folder=True)
    folders.tracks("f", {"gone": "מסלול 1"})
    folders.event("f", "mortgage.planned", {**PLANNED, "offer": OFFER})
    folders.remove("gone")
    folders.tracks("f", {"kept": "מסלול 1"})
    folders.upgrade()
    assert folders.rows(PLANS) == [("f", "held", None, None, None, None, None, None)]
    assert folders.rows(TRACKS) == [("kept", 1, "מסלול 1")]


def test_migration_0018_gives_a_folder_with_no_track_no_plan(folders: _Folders) -> None:
    folders.check("f", folder=True)
    folders.event("f", "mortgage.planned", PLANNED)
    folders.check("loan")
    folders.upgrade()
    assert folders.rows(PLANS) == []
    assert folders.rows(TRACKS) == []


def test_migration_0018_stops_on_a_track_with_no_loading_event(folders: _Folders) -> None:
    folders.check("f", folder=True)
    folders.check("lost", folder_id="f")
    with pytest.raises(RuntimeError, match="lost"):
        folders.upgrade()
    folders.remove("lost")


def test_migration_0018_stops_on_a_track_whose_folder_is_no_folder(folders: _Folders) -> None:
    folders.check("loan")
    folders.check("stray", folder_id="loan")
    folders.event("stray", "track.loaded", {"name": None, "lender": None})
    with pytest.raises(RuntimeError, match="stray"):
        folders.upgrade()
    folders.remove("stray")


async def test_migration_0019_gives_each_person_the_figures_of_their_latest_complete_check(
    pg_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", pg_url)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.downgrade(config, "0018")
    engine = create_engine(pg_url)
    both_old = {"net_fixed_income": "10000.00", "fixed_expenses": "4000"}
    both_new = {"net_fixed_income": "11000", "fixed_expenses": "4500"}
    one_newest = {"net_fixed_income": "9", "fixed_expenses": None}
    held = [
        ("a-old", "complete", 1, both_old),
        ("a-new", "complete", 2, both_new),
        ("a-part", "complete", 3, one_newest),
        ("b-part", "partial", 1, one_newest),
        ("b-none", "partial", 2, {}),
        ("c-none", "untold", 1, {}),
    ]
    try:
        with engine.begin() as connection:
            for check_id, person, day, finances in held:
                connection.execute(
                    text(
                        "INSERT INTO checks (id, user_id, created_at, finances) "
                        "VALUES (:id, :person, :at, CAST(:finances AS jsonb))"
                    ),
                    {
                        "id": check_id,
                        "person": person,
                        "at": datetime(2026, 12, day, tzinfo=UTC),
                        "finances": json.dumps(finances),
                    },
                )
        command.upgrade(config, "head")
        with engine.begin() as connection:
            people = connection.execute(
                text(
                    "SELECT user_id, net_fixed_income, fixed_expenses "
                    "FROM person_finances ORDER BY user_id"
                )
            ).fetchall()
        assert [tuple(row) for row in people] == [
            ("complete", Decimal(11000), Decimal(4500)),
            ("partial", Decimal(9), None),
        ]
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM person_finances"))
            connection.execute(text("DELETE FROM checks"))
        engine.dispose()


def _checks_before_kinds(pg_url: str, monkeypatch: pytest.MonkeyPatch) -> tuple[Config, Engine]:
    """The schema as migration 0019 leaves it, for rows 0020 sorts into the kinds' tables."""
    monkeypatch.setenv("DATABASE_URL", pg_url)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.downgrade(config, "0019")
    return config, create_engine(pg_url)


_OLD_CHECK = text(
    "INSERT INTO checks (id, user_id, created_at, loan, term_months, payment_ceiling, "
    "ceiling_source, folder, folder_lender) VALUES (:id, 'p', :at, CAST(:loan AS jsonb), "
    ":term, :ceiling, :source, :folder, :lender)"
)


def _old_check(check_id: str, **held: object) -> dict[str, object]:
    blank = {"loan": None, "term": None, "ceiling": None, "source": None, "lender": None}
    at = datetime(2026, 12, 25, tzinfo=UTC)
    return {"id": check_id, "at": at, "folder": False, **blank, **held}


async def test_migration_0020_sorts_what_each_check_holds_into_its_kinds_table(
    pg_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, engine = _checks_before_kinds(pg_url, monkeypatch)
    loan = json.dumps({"purpose": None, "amount": "50000", "mortgage": False})
    try:
        with engine.begin() as connection:
            for row in (
                _old_check(
                    "folder", folder=True, loan="null", lender="לאומי", ceiling=900, source="stated"
                ),
                _old_check("loan", loan=loan, term=48, ceiling=1500, source="finances"),
                _old_check("new", loan="null"),
                _old_check("new-ceiling", loan="null", ceiling=2000, source="stated"),
            ):
                connection.execute(_OLD_CHECK, row)
        command.upgrade(config, "head")
        with engine.begin() as connection:
            held = connection.execute(
                text(
                    "SELECT check_id, loan ->> 'amount', term_months, payment_ceiling, "
                    "ceiling_source FROM loan_checks ORDER BY check_id"
                )
            ).fetchall()
            folders = connection.execute(
                text("SELECT check_id, lender FROM mortgage_folders")
            ).fetchall()
        assert [tuple(row) for row in held] == [
            ("loan", "50000", 48, Decimal(1500), "finances"),
            ("new-ceiling", None, None, Decimal(2000), "stated"),
        ]
        with engine.begin() as connection:
            no_loan = connection.execute(
                text("SELECT loan IS NULL FROM loan_checks WHERE check_id = 'new-ceiling'")
            ).scalar_one()
        assert no_loan is True
        assert [tuple(row) for row in folders] == [("folder", "לאומי")]
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM checks"))
        engine.dispose()


async def test_migration_0020_keeps_a_folders_ceiling_as_its_plans_where_the_plan_has_none(
    pg_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, engine = _checks_before_kinds(pg_url, monkeypatch)
    plan = text(
        "INSERT INTO mortgage_plans (id, folder_id, state, payment_limit, created_at) "
        "VALUES (:folder, :folder, 'held', :limit, now())"
    )
    try:
        with engine.begin() as connection:
            for folder, limit in (("stated", None), ("planned", 5000)):
                connection.execute(
                    _OLD_CHECK,
                    _old_check(folder, folder=True, loan="null", ceiling=900, source="stated"),
                )
                connection.execute(plan, {"folder": folder, "limit": limit})
        command.upgrade(config, "head")
        with engine.begin() as connection:
            limits = connection.execute(
                text("SELECT folder_id, payment_ceiling FROM mortgage_plans ORDER BY folder_id")
            ).fetchall()
        assert [tuple(row) for row in limits] == [
            ("planned", Decimal(5000)),
            ("stated", Decimal(900)),
        ]
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM mortgage_plans"))
            connection.execute(text("DELETE FROM checks"))
        engine.dispose()


@pytest.mark.parametrize(
    ("held", "refusal"),
    [
        ({"folder": True, "loan": '{"amount": "1"}'}, "a folder that holds a loan: odd"),
        ({"term": 48}, "a term with no loan: odd"),
        ({"term": 48, "loan": "null"}, "a term with no loan: odd"),
    ],
)
async def test_migration_0020_stops_on_a_check_of_no_kind(
    pg_url: str, monkeypatch: pytest.MonkeyPatch, held: dict[str, object], refusal: str
) -> None:
    config, engine = _checks_before_kinds(pg_url, monkeypatch)
    try:
        with engine.begin() as connection:
            connection.execute(_OLD_CHECK, _old_check("odd", **held))
        with pytest.raises(RuntimeError, match=refusal):
            command.upgrade(config, "head")
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM checks"))
        engine.dispose()
        command.upgrade(config, "head")
