"""Fixtures for the metrics schema's tests: the schema applied to a migrated database, and events
seeded into it for one test."""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from loan_agent.platform.checkpointer import libpq_dsn

METRICS_DIR = Path(__file__).resolve().parents[3] / "metrics"
SCHEMA_SQL = METRICS_DIR / "schema.sql"
DROP_SQL = METRICS_DIR / "drop.sql"
READER = "metrics_reader"
GUEST = "metrics_guest"


@dataclass(frozen=True)
class Event:
    check_id: str
    user_id: str
    type: str
    at: datetime
    data: dict[str, Any] = field(default_factory=dict)
    copied: bool = False


Seed = Callable[[Sequence[Event]], None]


@dataclass(frozen=True)
class Checkpoint:
    """A step of a check's AI conversation as LangGraph records it: input and loop are steps of
    the AI's loop, update a step the app's code wrote."""

    check_id: str
    source: str
    at: datetime


@pytest.fixture
def seed_checkpoints(metrics_db: str) -> Iterator[Callable[[Sequence[Checkpoint]], None]]:
    """Stores checkpoints for one test and deletes them when it ends."""
    stored: list[str] = []

    def store(checkpoints: Sequence[Checkpoint]) -> None:
        with psycopg.connect(metrics_db, autocommit=True) as conn:
            for number, checkpoint in enumerate(checkpoints):
                checkpoint_id = f"{checkpoint.check_id}-{len(stored)}-{number}"
                stored.append(checkpoint_id)
                conn.execute(
                    "INSERT INTO checkpoints (thread_id, checkpoint_ns, checkpoint_id, checkpoint,"
                    " metadata) VALUES (%s, '', %s, %s, %s)",
                    (
                        checkpoint.check_id,
                        checkpoint_id,
                        Jsonb({"ts": checkpoint.at.isoformat()}),
                        Jsonb({"source": checkpoint.source}),
                    ),
                )

    yield store
    with psycopg.connect(metrics_db, autocommit=True) as conn:
        conn.execute("DELETE FROM checkpoints WHERE checkpoint_id = ANY(%s)", (stored,))


@pytest.fixture(scope="module")
def metrics_db(pg_url: str) -> str:
    """The libpq address of a migrated database that holds the metrics schema."""
    dsn = libpq_dsn(pg_url)
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
    return dsn


@pytest.fixture
def seed(metrics_db: str) -> Iterator[Seed]:
    """Stores events in the order given, numbering each check's from 1, with the checks they
    belong to; the test's rows are deleted when it ends, so each test counts only its own."""
    check_ids: set[str] = set()

    def store(events: Sequence[Event]) -> None:
        with psycopg.connect(metrics_db, autocommit=True) as conn:
            for event in events:
                if event.check_id not in check_ids:
                    check_ids.add(event.check_id)
                    conn.execute(
                        "INSERT INTO checks (id, user_id, created_at) VALUES (%s, %s, %s)",
                        (event.check_id, event.user_id, event.at),
                    )
                conn.execute(
                    "INSERT INTO check_events (check_id, seq, type, data, user_id, created_at,"
                    " copied) SELECT %s, coalesce(max(seq), 0) + 1, %s, %s, %s, %s, %s"
                    " FROM check_events WHERE check_id = %s",
                    (
                        event.check_id,
                        event.type,
                        Jsonb(event.data),
                        event.user_id,
                        event.at,
                        event.copied,
                        event.check_id,
                    ),
                )

    yield store
    with psycopg.connect(metrics_db, autocommit=True) as conn:
        ids = list(check_ids)
        conn.execute("DELETE FROM check_events WHERE check_id = ANY(%s)", (ids,))
        conn.execute("DELETE FROM checks WHERE id = ANY(%s)", (ids,))
