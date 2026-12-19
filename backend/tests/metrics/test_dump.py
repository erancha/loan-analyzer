"""A dump made the way scripts/tools/sql-helper.sh makes it holds none of the metrics schemas, so it
restores into a database that lacks them and their roles: a replaced instance, or a target whose
metrics stack was never deployed."""

import re
import subprocess
from pathlib import Path

import psycopg

from database_container import database_name, database_user, in_database_container

from .conftest import DROP_SQL, SCHEMA_SQL

ROOT = Path(__file__).resolve().parents[3]
COMMON = ROOT / "scripts" / "common.sh"


def _metrics_schemas() -> list[str]:
    printed = subprocess.run(
        ["bash", "-c", f'source "{COMMON}"; printf "%s\\n" "${{METRICS_SCHEMAS[@]}}"'],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return printed.split()


def test_every_schema_the_metrics_stack_creates_is_named_once() -> None:
    created = re.findall(r"CREATE SCHEMA (\w+);", SCHEMA_SQL.read_text(encoding="utf-8"))
    assert sorted(created) == sorted(_metrics_schemas())


def test_a_dump_restores_where_the_metrics_roles_are_gone(metrics_db: str) -> None:
    excludes = [f"--exclude-schema={schema}" for schema in _metrics_schemas()]
    user = database_user(metrics_db)
    dump = in_database_container(
        metrics_db,
        *("pg_dump", "-U", user, "-d", database_name(metrics_db), "--format=custom", *excludes),
    )
    with psycopg.connect(metrics_db, autocommit=True) as conn:
        conn.execute(DROP_SQL.read_text(encoding="utf-8").encode())
        conn.execute(b"DROP DATABASE IF EXISTS restored")
        conn.execute(b"CREATE DATABASE restored")
    try:
        in_database_container(
            metrics_db,
            "pg_restore",
            "-U",
            user,
            "-d",
            "restored",
            "--no-owner",
            "--single-transaction",
            stdin=dump,
        )
        restored = metrics_db.rsplit("/", 1)[0] + "/restored"
        with psycopg.connect(restored) as conn:
            assert conn.execute(b"SELECT to_regclass('check_events')::text").fetchone() == (
                "check_events",
            )
            assert conn.execute(
                b"SELECT count(*) FROM pg_namespace WHERE nspname LIKE 'metrics%'"
            ).fetchone() == (0,)
    finally:
        with psycopg.connect(metrics_db, autocommit=True) as conn:
            conn.execute(b"DROP DATABASE IF EXISTS restored")
            conn.execute(SCHEMA_SQL.read_text(encoding="utf-8").encode())
