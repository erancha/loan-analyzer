"""sql-helper.sh --clone copies every check of one account to another with clone-person.sql, each
check as it is: a mortgage folder stays a folder, with its lender."""

import uuid
from datetime import UTC, datetime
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
