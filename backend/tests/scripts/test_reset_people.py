"""sql-helper.sh --reset deletes every record of one account with reset-people.sql, a mortgage
folder's plan and tracks and a rolling check's rows among them, and leaves every other account's."""

import uuid
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from database_container import database_name, database_user, in_database_container
from loan_agent.platform.checkpointer import libpq_dsn

RESET_SQL = Path(__file__).resolve().parents[3] / "scripts" / "tools" / "sql" / "reset-people.sql"
AT = datetime(2026, 12, 19, tzinfo=UTC)


def _a_folder_with_a_track(conn: psycopg.Connection[tuple[object, ...]], person: str) -> str:
    """Gives the person a mortgage folder whose plan holds one track; returns the plan's id."""
    folder, track, plan = (str(uuid.uuid4()) for _ in range(3))
    conn.execute(
        "INSERT INTO checks (id, user_id, created_at) VALUES (%s, %s, %s)",
        (folder, person, AT),
    )
    conn.execute("INSERT INTO mortgage_folders (check_id) VALUES (%s)", (folder,))
    conn.execute(
        "INSERT INTO checks (id, user_id, created_at) VALUES (%s, %s, %s)",
        (track, person, AT),
    )
    conn.execute(
        "INSERT INTO mortgage_plans (id, folder_id, state, created_at) VALUES (%s, %s, 'held', %s)",
        (plan, folder, AT),
    )
    conn.execute(
        "INSERT INTO mortgage_tracks (check_id, plan_id, position, name) VALUES (%s, %s, 1, NULL)",
        (track, plan),
    )
    return plan


def test_a_reset_person_leaves_no_plan_and_no_track(pg_url: str) -> None:
    dsn = libpq_dsn(pg_url)
    with psycopg.connect(dsn, autocommit=True) as conn:
        gone = _a_folder_with_a_track(conn, "reset-me")
        kept = _a_folder_with_a_track(conn, "reset-not-me")

    in_database_container(
        dsn,
        *("psql", "-U", database_user(dsn), "-d", database_name(dsn), "-v", "ON_ERROR_STOP=1"),
        *("-v", "person=reset-me"),
        stdin=RESET_SQL.read_bytes(),
    )

    with psycopg.connect(dsn) as conn:
        plans = conn.execute(
            "SELECT id FROM mortgage_plans WHERE id = ANY(%s)", ([gone, kept],)
        ).fetchall()
        tracks = conn.execute(
            "SELECT plan_id FROM mortgage_tracks WHERE plan_id = ANY(%s)", ([gone, kept],)
        ).fetchall()
        checks = conn.execute("SELECT count(*) FROM checks WHERE user_id = 'reset-me'").fetchone()
    assert plans == [(kept,)]
    assert tracks == [(kept,)]
    assert checks == (0,)


def test_a_reset_person_leaves_no_rolling_check_or_taken_loan(pg_url: str) -> None:
    dsn = libpq_dsn(pg_url)
    gone, kept = (str(uuid.uuid4()) for _ in range(2))
    with psycopg.connect(dsn, autocommit=True) as conn:
        for check_id, person in ((gone, "rolling-reset"), (kept, "rolling-kept")):
            conn.execute(
                "INSERT INTO checks (id, user_id, created_at) VALUES (%s, %s, %s)",
                (check_id, person, AT),
            )
            conn.execute(
                "INSERT INTO rolling_checks (check_id, price, own_capital, sale_price, months) "
                "VALUES (%s, 150000, 50000, 90000, 48)",
                (check_id,),
            )
            conn.execute(
                "INSERT INTO rolling_recommendations (check_id, data) VALUES (%s, '{}')",
                (check_id,),
            )
            conn.execute(
                "INSERT INTO taken_loans (check_id, offer_id, data, created_at) "
                "VALUES (%s, 'offer', '{}', %s)",
                (check_id, AT),
            )

    in_database_container(
        dsn,
        *("psql", "-U", database_user(dsn), "-d", database_name(dsn), "-v", "ON_ERROR_STOP=1"),
        *("-v", "person=rolling-reset"),
        stdin=RESET_SQL.read_bytes(),
    )

    with psycopg.connect(dsn) as conn:
        for table in ("rolling_checks", "rolling_recommendations", "taken_loans"):
            left = conn.execute(f"SELECT check_id FROM {table}").fetchall()
            assert left == [(kept,)]
        checks = conn.execute(
            "SELECT count(*) FROM checks WHERE user_id = 'rolling-reset'"
        ).fetchone()
    assert checks == (0,)
