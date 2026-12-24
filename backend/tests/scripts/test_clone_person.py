"""sql-helper.sh --clone copies every check of one account to another with clone-person.sql, each
check as it is: a mortgage folder stays a folder, with its lender and its plan."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import psycopg

from database_container import database_name, database_user, in_database_container
from loan_agent.platform.checkpointer import libpq_dsn

CLONE_SQL = Path(__file__).resolve().parents[3] / "scripts" / "tools" / "sql" / "clone-person.sql"
AT = datetime(2026, 12, 19, tzinfo=UTC)


def test_a_cloned_folder_is_a_folder_and_a_cloned_check_is_not(pg_url: str) -> None:
    dsn = libpq_dsn(pg_url)
    with psycopg.connect(dsn, autocommit=True) as conn:
        for check_id, folder, lender in (
            (str(uuid.uuid4()), True, "לאומי"),
            (str(uuid.uuid4()), False, None),
        ):
            conn.execute(
                "INSERT INTO checks (id, user_id, created_at, folder, folder_lender) "
                "VALUES (%s, 'from', %s, %s, %s)",
                (check_id, AT, folder, lender),
            )

    in_database_container(
        dsn,
        *("psql", "-U", database_user(dsn), "-d", database_name(dsn), "-v", "ON_ERROR_STOP=1"),
        *("-v", "from=from", "-v", "to=to"),
        stdin=CLONE_SQL.read_bytes(),
    )

    with psycopg.connect(dsn) as conn:
        copied = conn.execute(
            "SELECT folder, folder_lender FROM checks WHERE user_id = 'to'"
        ).fetchall()
    assert sorted(copied, key=lambda row: row[0]) == [(False, None), (True, "לאומי")]


def test_a_cloned_tracks_check_sits_in_the_copy_of_its_folder(pg_url: str) -> None:
    dsn = libpq_dsn(pg_url)
    folder, track = str(uuid.uuid4()), str(uuid.uuid4())
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO checks (id, user_id, created_at, folder) VALUES (%s, 'filed', %s, true)",
            (folder, AT),
        )
        conn.execute(
            "INSERT INTO checks (id, user_id, created_at, folder_id) VALUES (%s, 'filed', %s, %s)",
            (track, AT, folder),
        )

    in_database_container(
        dsn,
        *("psql", "-U", database_user(dsn), "-d", database_name(dsn), "-v", "ON_ERROR_STOP=1"),
        *("-v", "from=filed", "-v", "to=filed-copy"),
        stdin=CLONE_SQL.read_bytes(),
    )

    with psycopg.connect(dsn) as conn:
        copied = dict(
            conn.execute(
                "SELECT folder, folder_id FROM checks WHERE user_id = 'filed-copy'"
            ).fetchall()
        )
    new_folder = copied[False]
    assert new_folder not in (None, folder)
    assert copied[True] is None
    with psycopg.connect(dsn) as conn:
        assert conn.execute(
            "SELECT folder FROM checks WHERE id = %s AND user_id = 'filed-copy'", (new_folder,)
        ).fetchone() == (True,)


def test_a_cloned_folder_holds_a_copy_of_its_plan_with_its_tracks_in_place(pg_url: str) -> None:
    dsn = libpq_dsn(pg_url)
    folder, first, third, plan = (str(uuid.uuid4()) for _ in range(4))
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO checks (id, user_id, created_at, folder) VALUES (%s, 'planned', %s, true)",
            (folder, AT),
        )
        conn.execute(
            "INSERT INTO mortgage_plans (id, folder_id, state, amount, payment_limit, "
            "term_months, offer_fixed_rate, offer_prime_margin, offer_linked_rate, created_at) "
            "VALUES (%s, %s, 'offered', 1000000, 7500, 186, 4.92, -0.29, 3.59, %s)",
            (plan, folder, AT),
        )
        for track, position, name in ((first, 1, "מסלול 1"), (third, 3, None)):
            conn.execute(
                "INSERT INTO checks (id, user_id, created_at, folder_id) "
                "VALUES (%s, 'planned', %s, %s)",
                (track, AT, folder),
            )
            conn.execute(
                "INSERT INTO mortgage_tracks (check_id, plan_id, position, name) "
                "VALUES (%s, %s, %s, %s)",
                (track, plan, position, name),
            )

    in_database_container(
        dsn,
        *("psql", "-U", database_user(dsn), "-d", database_name(dsn), "-v", "ON_ERROR_STOP=1"),
        *("-v", "from=planned", "-v", "to=planned-copy"),
        stdin=CLONE_SQL.read_bytes(),
    )

    with psycopg.connect(dsn) as conn:
        [copied] = conn.execute(
            "SELECT p.id, p.folder_id, p.state, p.amount, p.payment_limit, p.term_months, "
            "p.offer_fixed_rate, p.offer_prime_margin, p.offer_linked_rate, p.created_at "
            "FROM mortgage_plans p JOIN checks c ON c.id = p.folder_id "
            "WHERE c.user_id = 'planned-copy' AND c.folder"
        ).fetchall()
        tracks = conn.execute(
            "SELECT t.position, t.name, c.user_id, c.folder_id FROM mortgage_tracks t "
            "JOIN checks c ON c.id = t.check_id WHERE t.plan_id = %s ORDER BY t.position",
            (copied[0],),
        ).fetchall()
        kept = conn.execute(
            "SELECT count(*) FROM mortgage_tracks WHERE plan_id = %s", (plan,)
        ).fetchone()
    new_plan, new_folder = copied[:2]
    assert new_plan != plan and new_folder != folder
    assert copied[2:] == (
        "offered",
        Decimal(1000000),
        Decimal(7500),
        186,
        Decimal("4.92"),
        Decimal("-0.29"),
        Decimal("3.59"),
        AT,
    )
    assert tracks == [
        (1, "מסלול 1", "planned-copy", new_folder),
        (3, None, "planned-copy", new_folder),
    ]
    assert kept == (2,)
