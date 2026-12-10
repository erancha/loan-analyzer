"""The public views hold totals per Israel hour that name no person and no check, and the public
dashboard's role reads them and nothing else."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row

from .conftest import GUEST, READER, Event, Seed

DAY1 = datetime(2031, 3, 1, 9, 0, tzinfo=UTC)
DAY2 = datetime(2031, 3, 2, 9, 0, tzinfo=UTC)
RUNNING = {"status": "running"}
IDLE = {"status": "idle"}


def rows(dsn: str, sql: str) -> list[dict[str, Any]]:
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        return conn.execute(sql.encode()).fetchall()


def turn(check: str, start: datetime, seconds: float, *inside: Event) -> list[Event]:
    return [
        Event(check, "p-user", "message.counted", start),
        Event(check, "p-user", "turn.status", start, RUNNING),
        *inside,
        Event(check, "p-user", "turn.status", start + timedelta(seconds=seconds), IDLE),
    ]


@pytest.fixture
def two_days(seed: Seed) -> None:
    seed(
        [
            Event("p-1", "p-user", "loan.set", DAY1),
            Event("p-1", "p-user", "term.set", DAY1),
            *turn(
                "p-1", DAY1, 6, Event("p-1", "p-user", "option.saved", DAY1, {"source": "example"})
            ),
            Event("p-1", "p-user", "turn.status", DAY1, RUNNING),
            Event("p-1", "p-user", "turn.status", DAY1, IDLE),
            Event("p-2", "p-user", "loan.set", DAY2),
            *turn("p-2", DAY2, 3),
            *turn(
                "p-2", DAY2 + timedelta(minutes=1), 50, Event("p-2", "p-user", "turn.failed", DAY2)
            ),
        ]
    )


def test_an_hour_holds_its_totals(metrics_db: str, two_days: None) -> None:
    hours = rows(
        metrics_db,
        "SELECT * FROM metrics_public.hours WHERE day BETWEEN '2031-03-01' AND '2031-03-02'"
        " ORDER BY hour",
    )
    # 09:00 UTC is 11:00 in Israel in March.
    assert hours == [
        {
            "day": date(2031, 3, 1),
            "hour": datetime(2031, 3, 1, 11),
            "checks_opened": 1,
            "with_loan": 1,
            "with_term": 1,
            "with_offer": 0,
            "with_recommendation": 0,
            "with_awaiting_offer": 0,
            "with_simulation": 0,
            "round_trips": 2,
            "ai_round_trips": 1,
            "non_ai_round_trips": 1,
            "examples_requested": 1,
        },
        {
            "day": date(2031, 3, 2),
            "hour": datetime(2031, 3, 2, 11),
            "checks_opened": 1,
            "with_loan": 1,
            "with_term": 0,
            "with_offer": 0,
            "with_recommendation": 0,
            "with_awaiting_offer": 0,
            "with_simulation": 0,
            "round_trips": 2,
            "ai_round_trips": 2,
            "non_ai_round_trips": 0,
            "examples_requested": 0,
        },
    ]


def test_an_hour_with_round_trips_and_no_new_check_is_listed(metrics_db: str, seed: Seed) -> None:
    seed(
        [
            Event("p-old", "p-user", "loan.set", DAY1 + timedelta(days=30)),
            *turn("p-old", DAY1 + timedelta(days=31), 2),
        ]
    )
    [hour] = rows(metrics_db, "SELECT * FROM metrics_public.hours WHERE day = '2031-04-01'")
    assert (
        hour["checks_opened"],
        hour["with_loan"],
        hour["round_trips"],
        hour["ai_round_trips"],
    ) == (0, 0, 1, 1)


def test_response_times_list_only_ai_round_trips_that_ended_with_an_answer(
    metrics_db: str, two_days: None
) -> None:
    times = rows(
        metrics_db,
        "SELECT * FROM metrics_public.response_times"
        " WHERE day BETWEEN '2031-03-01' AND '2031-03-02' ORDER BY day",
    )
    assert times == [
        {"day": date(2031, 3, 1), "hour": datetime(2031, 3, 1, 11), "response_seconds": 6},
        {"day": date(2031, 3, 2), "hour": datetime(2031, 3, 2, 11), "response_seconds": 3},
    ]


def test_no_public_view_names_a_person_or_a_check(metrics_db: str) -> None:
    columns = rows(
        metrics_db,
        "SELECT table_name, column_name, data_type FROM information_schema.columns"
        " WHERE table_schema = 'metrics_public'",
    )
    assert columns
    for column in columns:
        assert column["column_name"] not in {"user_id", "check_id", "data", "text"}, column
        assert column["data_type"] in {
            "date",
            "timestamp without time zone",
            "bigint",
            "integer",
            "numeric",
        }, column


@pytest.mark.parametrize("role", [GUEST, READER])
@pytest.mark.parametrize("view", ["hours", "response_times"])
def test_both_roles_read_the_public_views(metrics_db: str, role: str, view: str) -> None:
    with psycopg.connect(metrics_db) as conn:
        conn.execute(f"SET ROLE {role}".encode())
        conn.execute(f"SELECT * FROM metrics_public.{view} LIMIT 1".encode())


@pytest.mark.parametrize(
    "relation",
    [
        "metrics.events",
        "metrics.round_trips",
        "metrics.checks",
        "metrics.people",
        "metrics.model_calls",
        "check_events",
        "checks",
        "candidate_loans",
        "recommendations",
        "model_calls",
    ],
)
def test_the_guest_reads_nothing_that_names_a_person(metrics_db: str, relation: str) -> None:
    with psycopg.connect(metrics_db) as conn:
        conn.execute(f"SET ROLE {GUEST}".encode())
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(f"SELECT 1 FROM {relation} LIMIT 1".encode())
