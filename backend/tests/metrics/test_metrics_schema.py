"""The metrics views compute each definition of docs/metrics.md from check_events, and the
dashboard's role reads them and nothing else."""

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row

from .conftest import DROP_SQL, READER, SCHEMA_SQL, Checkpoint, Event, Seed

T0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
RUNNING = {"status": "running"}
IDLE = {"status": "idle"}
EXAMPLE = {"source": "example"}
OFFER = {"source": "offer"}


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def rows(dsn: str, sql: str, *params: object) -> list[dict[str, Any]]:
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        return conn.execute(sql, params).fetchall()


def round_trips_of(dsn: str, check_id: str) -> list[dict[str, Any]]:
    return rows(
        dsn, "SELECT * FROM metrics.round_trips WHERE check_id = %s ORDER BY started", check_id
    )


def check_of(dsn: str, check_id: str) -> dict[str, Any]:
    [row] = rows(dsn, "SELECT * FROM metrics.checks WHERE check_id = %s", check_id)
    return row


def test_an_ai_round_trip_has_its_response_time(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-wait", "u1", "message.user", at(0)),
            Event("c-wait", "u1", "message.counted", at(0)),
            Event("c-wait", "u1", "turn.status", at(0), RUNNING),
            Event("c-wait", "u1", "message.assistant", at(7)),
            Event("c-wait", "u1", "turn.status", at(8), IDLE),
        ]
    )
    [trip] = round_trips_of(metrics_db, "c-wait")
    assert trip["uses_ai"] is True
    assert trip["failed"] is False
    assert trip["response_seconds"] == 8
    assert trip["user_id"] == "u1"


def test_a_non_ai_round_trip_has_no_response_time(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-code", "u1", "message.user", at(0)),
            Event("c-code", "u1", "turn.status", at(0), RUNNING),
            Event("c-code", "u1", "turn.status", at(0.01), IDLE),
        ]
    )
    [trip] = round_trips_of(metrics_db, "c-code")
    assert trip["uses_ai"] is False
    assert trip["response_seconds"] is None


def test_a_failed_ai_round_trip_has_no_response_time(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-fail", "u1", "message.user", at(0)),
            Event("c-fail", "u1", "message.counted", at(0)),
            Event("c-fail", "u1", "turn.status", at(0), RUNNING),
            Event("c-fail", "u1", "turn.failed", at(120)),
            Event("c-fail", "u1", "turn.status", at(120), IDLE),
        ]
    )
    [trip] = round_trips_of(metrics_db, "c-fail")
    assert trip["failed"] is True
    assert trip["response_seconds"] is None


def test_a_failure_belongs_to_its_own_round_trip_only(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-two", "u1", "message.counted", at(0)),
            Event("c-two", "u1", "turn.status", at(0), RUNNING),
            Event("c-two", "u1", "turn.failed", at(3)),
            Event("c-two", "u1", "turn.status", at(3), IDLE),
            Event("c-two", "u1", "message.counted", at(10)),
            Event("c-two", "u1", "turn.status", at(10), RUNNING),
            Event("c-two", "u1", "turn.status", at(15), IDLE),
        ]
    )
    first, second = round_trips_of(metrics_db, "c-two")
    assert (first["failed"], first["response_seconds"]) == (True, None)
    assert (second["failed"], second["response_seconds"]) == (False, 5)


def test_a_running_round_trip_has_no_end(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-run", "u1", "message.counted", at(0)),
            Event("c-run", "u1", "turn.status", at(0), RUNNING),
        ]
    )
    [trip] = round_trips_of(metrics_db, "c-run")
    assert trip["ended"] is None
    assert trip["failed"] is False
    assert trip["response_seconds"] is None


def test_examples_saved_in_a_round_trip_are_counted_once_per_round_trip(
    metrics_db: str, seed: Seed
) -> None:
    seed(
        [
            Event("c-ex", "u1", "message.counted", at(0)),
            Event("c-ex", "u1", "turn.status", at(0), RUNNING),
            Event("c-ex", "u1", "option.saved", at(1), EXAMPLE),
            Event("c-ex", "u1", "option.saved", at(1), EXAMPLE),
            Event("c-ex", "u1", "option.saved", at(1), EXAMPLE),
            Event("c-ex", "u1", "turn.status", at(2), IDLE),
            Event("c-ex", "u1", "message.counted", at(10)),
            Event("c-ex", "u1", "turn.status", at(10), RUNNING),
            Event("c-ex", "u1", "option.saved", at(11), OFFER),
            Event("c-ex", "u1", "turn.status", at(12), IDLE),
        ]
    )
    first, second = round_trips_of(metrics_db, "c-ex")
    assert first["example_options"] == 3
    assert second["example_options"] == 0
    [counted] = rows(
        metrics_db,
        "SELECT count(*) FILTER (WHERE example_options > 0) AS requests"
        " FROM metrics.round_trips WHERE check_id = 'c-ex'",
    )
    assert counted["requests"] == 1


def test_examples_are_no_offer_and_no_recommendation(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-exrec", "u1", "loan.set", at(0)),
            Event("c-exrec", "u1", "term.set", at(1)),
            Event("c-exrec", "u1", "option.saved", at(2), EXAMPLE),
            Event(
                "c-exrec",
                "u1",
                "recommendation.presented",
                at(3),
                {"preferred": EXAMPLE, "alternative": EXAMPLE},
            ),
        ]
    )
    check = check_of(metrics_db, "c-exrec")
    assert (check["has_loan"], check["has_term"]) == (True, True)
    assert check["has_offer"] is False
    assert check["has_recommendation"] is False
    assert check["stopped_at"] == "term"


@pytest.mark.parametrize(
    "recommendation",
    [
        {"preferred": OFFER, "alternative": None},
        {"preferred": EXAMPLE, "alternative": OFFER},
    ],
)
def test_a_recommendation_over_a_real_offer_finishes_the_check(
    metrics_db: str, seed: Seed, recommendation: dict[str, Any]
) -> None:
    seed(
        [
            Event("c-rec", "u1", "loan.set", at(0)),
            Event("c-rec", "u1", "term.set", at(1)),
            Event("c-rec", "u1", "option.saved", at(2), OFFER),
            Event("c-rec", "u1", "recommendation.presented", at(3), recommendation),
        ]
    )
    check = check_of(metrics_db, "c-rec")
    assert check["has_offer"] is True
    assert check["has_recommendation"] is True
    assert check["stopped_at"] is None


def test_an_awaiting_offer_counts_as_an_offer(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-await", "u1", "loan.set", at(0)),
            Event("c-await", "u1", "offer.awaiting", at(1), {"awaiting_id": "a1"}),
        ]
    )
    check = check_of(metrics_db, "c-await")
    assert check["has_offer"] is True
    assert check["has_awaiting_offer"] is True
    assert check["stopped_at"] == "offer"


@pytest.mark.parametrize("answer", ["offer.settled", "offer.dropped"])
def test_an_offer_awaits_its_lender_until_it_is_settled_or_dropped(
    metrics_db: str, seed: Seed, answer: str
) -> None:
    seed(
        [
            Event("c-answered", "u1", "loan.set", at(0)),
            Event("c-answered", "u1", "offer.awaiting", at(1), {"awaiting_id": "a1"}),
            Event("c-answered", "u1", "offer.awaiting", at(2), {"awaiting_id": "a2"}),
            Event("c-answered", "u1", answer, at(3), {"awaiting_id": "a1"}),
        ]
    )
    assert check_of(metrics_db, "c-answered")["has_awaiting_offer"] is True
    seed([Event("c-answered", "u1", answer, at(4), {"awaiting_id": "a2"})])
    assert check_of(metrics_db, "c-answered")["has_awaiting_offer"] is False


def test_a_shown_scenario_is_a_simulation(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-plain", "u1", "loan.set", at(0)),
            Event("c-simulated", "u1", "loan.set", at(0)),
            Event("c-simulated", "u1", "scenario.shown", at(1)),
        ]
    )
    assert check_of(metrics_db, "c-plain")["has_simulation"] is False
    assert check_of(metrics_db, "c-simulated")["has_simulation"] is True


def test_a_check_with_no_step_stopped_when_opened(metrics_db: str, seed: Seed) -> None:
    seed([Event("c-open", "u1", "message.user", at(0))])
    check = check_of(metrics_db, "c-open")
    assert check["stopped_at"] == "opened"
    assert check["opened"] == at(0)


def test_a_rolling_check_is_labelled_and_holds_its_loan_and_term_from_its_plan(
    metrics_db: str, seed: Seed
) -> None:
    seed(
        [
            Event("c-loan", "u1", "loan.set", at(0)),
            Event("c-roll", "u1", "rolling.set", at(0)),
            Event("c-roll", "u1", "option.saved", at(0), EXAMPLE),
            Event("c-roll", "u1", "message.user", at(1)),
        ]
    )
    assert check_of(metrics_db, "c-loan")["rolling"] is False
    check = check_of(metrics_db, "c-roll")
    assert check["rolling"] is True
    assert (check["has_loan"], check["has_term"], check["has_offer"]) == (True, True, False)
    assert check["stopped_at"] == "term"

    seed([Event("c-roll", "u1", "option.saved", at(2), OFFER)])
    assert check_of(metrics_db, "c-roll")["stopped_at"] == "offer"
    seed([Event("c-roll", "u1", "rolling.recommended", at(3))])
    check = check_of(metrics_db, "c-roll")
    assert check["has_recommendation"] is True
    assert check["stopped_at"] is None


def test_a_mortgage_folder_is_not_a_check(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-folder", "u1", "mortgage.folder", at(0)),
            Event("c-folder", "u1", "message.user", at(1)),
            Event("c-folder", "u1", "turn.status", at(1), RUNNING),
            Event("c-folder", "u1", "turn.status", at(2), IDLE),
            Event("c-folder", "u1", "check.cloned", at(3), {"clone_id": "c-folder-copy"}),
            Event("c-folder-copy", "u1", "mortgage.folder", at(0), copied=True),
        ]
    )
    listed = "SELECT 1 FROM metrics.checks WHERE check_id IN ('c-folder', 'c-folder-copy')"
    assert rows(metrics_db, listed) == []
    assert len(round_trips_of(metrics_db, "c-folder")) == 1


def test_copied_events_are_left_out(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-copy", "u-copy", "loan.set", at(0), copied=True),
            Event("c-copy", "u-copy", "turn.status", at(1), RUNNING, copied=True),
            Event("c-copy", "u-copy", "turn.status", at(2), IDLE, copied=True),
        ]
    )
    assert round_trips_of(metrics_db, "c-copy") == []
    assert rows(metrics_db, "SELECT 1 FROM metrics.checks WHERE check_id = 'c-copy'") == []
    assert rows(metrics_db, "SELECT 1 FROM metrics.people WHERE user_id = 'u-copy'") == []


def test_a_cloned_check_opens_when_cloned_with_the_steps_of_its_source(
    metrics_db: str, seed: Seed
) -> None:
    seed(
        [
            Event("c-src", "u1", "loan.set", at(0)),
            Event("c-src", "u1", "term.set", at(1)),
            Event("c-src", "u1", "turn.status", at(2), RUNNING),
            Event("c-src", "u1", "turn.status", at(3), IDLE),
            Event("c-clone", "u1", "loan.set", at(0), copied=True),
            Event("c-clone", "u1", "term.set", at(1), copied=True),
            Event("c-clone", "u1", "turn.status", at(2), RUNNING, copied=True),
            Event("c-clone", "u1", "turn.status", at(3), IDLE, copied=True),
            Event("c-src", "u1", "check.cloned", at(60), {"clone_id": "c-clone"}),
        ]
    )
    clone = check_of(metrics_db, "c-clone")
    assert clone["opened"] == at(60)
    assert clone["user_id"] == "u1"
    assert (clone["has_loan"], clone["has_term"], clone["has_offer"]) == (True, True, False)
    assert clone["stopped_at"] == "term"
    assert check_of(metrics_db, "c-src")["opened"] == at(0)
    assert round_trips_of(metrics_db, "c-clone") == []
    assert len(round_trips_of(metrics_db, "c-src")) == 1


def test_a_step_changed_in_a_clone_keeps_the_steps_it_copied(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-clone2", "u1", "loan.set", at(0), copied=True),
            Event("c-src2", "u1", "check.cloned", at(60), {"clone_id": "c-clone2"}),
            Event("c-clone2", "u1", "term.set", at(90)),
        ]
    )
    clone = check_of(metrics_db, "c-clone2")
    assert clone["opened"] == at(60)
    assert (clone["has_loan"], clone["has_term"]) == (True, True)


def test_a_person_is_known_by_their_first_event(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-p1", "u-first", "loan.set", at(100)),
            Event("c-p2", "u-first", "loan.set", at(0)),
        ]
    )
    [person] = rows(metrics_db, "SELECT * FROM metrics.people WHERE user_id = 'u-first'")
    assert person["first_event"] == at(0)
    assert person["first_day"] == date(2026, 12, 1)


def test_every_event_of_a_person_is_listed_without_its_content(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("c-act", "u-act", "check.archived", at(0)),
            Event("c-act", "u-act", "message.user", at(5), {"text": "private"}, copied=True),
        ]
    )
    listed = rows(metrics_db, "SELECT * FROM metrics.events WHERE user_id = 'u-act'")
    assert listed == [
        {"check_id": "c-act", "user_id": "u-act", "at": at(0), "day": date(2026, 12, 1)}
    ]


def test_a_day_is_an_israel_day(metrics_db: str, seed: Seed) -> None:
    late = datetime(2026, 12, 1, 22, 30, tzinfo=UTC)
    seed(
        [
            Event("c-day", "u-day", "message.counted", late),
            Event("c-day", "u-day", "turn.status", late, RUNNING),
        ]
    )
    [trip] = round_trips_of(metrics_db, "c-day")
    assert trip["day"] == date(2026, 12, 2)
    assert check_of(metrics_db, "c-day")["day"] == date(2026, 12, 2)


@pytest.mark.parametrize("view", ["events", "round_trips", "checks", "people"])
def test_the_reader_reads_each_view(metrics_db: str, view: str) -> None:
    with psycopg.connect(metrics_db) as conn:
        conn.execute(f"SET ROLE {READER}")
        conn.execute(f"SELECT * FROM metrics.{view} LIMIT 1")


@pytest.mark.parametrize("table", ["check_events", "checks", "candidate_loans", "recommendations"])
def test_the_reader_reads_no_table(metrics_db: str, table: str) -> None:
    with psycopg.connect(metrics_db) as conn:
        conn.execute(f"SET ROLE {READER}")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(f"SELECT 1 FROM {table} LIMIT 1")


def test_no_view_exposes_event_data(metrics_db: str) -> None:
    exposed = rows(
        metrics_db,
        "SELECT table_name, column_name FROM information_schema.columns"
        " WHERE table_schema = 'metrics' AND column_name IN ('data', 'text')",
    )
    assert exposed == []


def test_the_schema_file_applies_twice(metrics_db: str) -> None:
    with psycopg.connect(metrics_db, autocommit=True) as conn:
        conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))


def test_drop_removes_the_schema_and_the_role(metrics_db: str) -> None:
    with psycopg.connect(metrics_db, autocommit=True) as conn:
        conn.execute(DROP_SQL.read_text(encoding="utf-8"))
        try:
            gone = conn.execute(
                "SELECT to_regnamespace('metrics') IS NULL"
                " AND NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)",
                (READER,),
            ).fetchone()
            assert gone == (True,)
            conn.execute(DROP_SQL.read_text(encoding="utf-8"))
        finally:
            conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))


@pytest.mark.parametrize("role", [READER, "metrics_guest"])
def test_a_dashboard_role_cannot_hold_the_database(metrics_db: str, role: str) -> None:
    [row] = rows(
        metrics_db, "SELECT rolconnlimit, rolconfig FROM pg_roles WHERE rolname = %s", role
    )
    assert row["rolconnlimit"] == 5
    assert row["rolconfig"] == ["statement_timeout=5s"]


@pytest.mark.parametrize(
    "view", ["metrics.round_trips", "metrics_public.hours", "metrics_public.response_times"]
)
def test_a_view_reads_the_events_once(metrics_db: str, view: str) -> None:
    """A subquery run once per send would read every event again for each send, so the cost would
    grow with sends times events; every panel reads these views on production's database."""
    with psycopg.connect(metrics_db) as conn:
        plan = "\n".join(
            row[0] for row in conn.execute(f"EXPLAIN SELECT * FROM {view}".encode()).fetchall()
        )
    assert "SubPlan" not in plan, plan


# Before the agent stored message.counted, an AI round trip is told by its check's checkpoints.
BEFORE_MARKER = datetime(2020, 5, 1, 10, 0, tzinfo=UTC)
SeedCheckpoints = Callable[[Sequence[Checkpoint]], None]


def _unmarked_trip(check: str, start: datetime, seconds: float) -> list[Event]:
    return [
        Event(check, "u-old", "message.user", start),
        Event(check, "u-old", "turn.status", start, RUNNING),
        Event(check, "u-old", "turn.status", start + timedelta(seconds=seconds), IDLE),
    ]


@pytest.mark.parametrize("source", ["input", "loop"])
def test_before_the_marker_a_step_of_the_ai_loop_makes_an_ai_round_trip(
    metrics_db: str, seed: Seed, seed_checkpoints: SeedCheckpoints, source: str
) -> None:
    seed(_unmarked_trip("c-old-ai", BEFORE_MARKER, 9))
    seed_checkpoints([Checkpoint("c-old-ai", source, BEFORE_MARKER + timedelta(seconds=1))])
    [trip] = round_trips_of(metrics_db, "c-old-ai")
    assert trip["uses_ai"] is True
    assert trip["response_seconds"] == 9


def test_before_the_marker_a_step_the_code_wrote_is_no_ai(
    metrics_db: str, seed: Seed, seed_checkpoints: SeedCheckpoints
) -> None:
    seed(_unmarked_trip("c-old-code", BEFORE_MARKER, 0.2))
    seed_checkpoints([Checkpoint("c-old-code", "update", BEFORE_MARKER + timedelta(seconds=0.1))])
    [trip] = round_trips_of(metrics_db, "c-old-code")
    assert trip["uses_ai"] is False


def test_before_the_marker_a_step_belongs_to_the_round_trip_it_falls_in(
    metrics_db: str, seed: Seed, seed_checkpoints: SeedCheckpoints
) -> None:
    later = BEFORE_MARKER + timedelta(minutes=5)
    seed([*_unmarked_trip("c-old-two", BEFORE_MARKER, 0.2), *_unmarked_trip("c-old-two", later, 8)])
    seed_checkpoints(
        [
            Checkpoint("c-old-two", "input", later + timedelta(seconds=1)),
            Checkpoint("c-old-two", "loop", later + timedelta(seconds=7)),
        ]
    )
    first, second = round_trips_of(metrics_db, "c-old-two")
    assert (first["uses_ai"], second["uses_ai"]) == (False, True)


def test_another_checks_steps_say_nothing_of_this_one(
    metrics_db: str, seed: Seed, seed_checkpoints: SeedCheckpoints
) -> None:
    seed(_unmarked_trip("c-old-alone", BEFORE_MARKER, 0.2))
    seed_checkpoints([Checkpoint("c-other", "loop", BEFORE_MARKER + timedelta(seconds=0.1))])
    [trip] = round_trips_of(metrics_db, "c-old-alone")
    assert trip["uses_ai"] is False


def test_once_marked_the_marker_decides(
    metrics_db: str, seed: Seed, seed_checkpoints: SeedCheckpoints
) -> None:
    """A step of the AI's loop with no marker is a code path that resumed a conversation; the
    marker, where it exists, is the app's own statement."""
    seed(
        [
            Event("c-marked", "u1", "message.counted", T0),
            *_unmarked_trip("c-marked", T0 + timedelta(minutes=1), 0.2),
        ]
    )
    seed_checkpoints([Checkpoint("c-marked", "loop", T0 + timedelta(minutes=1, seconds=0.1))])
    [trip] = round_trips_of(metrics_db, "c-marked")
    assert trip["uses_ai"] is False
