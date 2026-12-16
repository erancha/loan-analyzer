"""The two functions the alert rules read, and the rules' own files: a spend alert fires once per
multiple of its step, and a response time alert needs enough answers to average."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
import yaml

from .conftest import METRICS_DIR, READER, Event, Seed

ALERTING_DIR = METRICS_DIR / "provisioning" / "alerting"
# 12:30 in Israel, so the clock hour before it starts at 11:00 there.
NOW = datetime(2026, 12, 10, 10, 30, tzinfo=UTC)
RUNNING = {"status": "running"}
IDLE = {"status": "idle"}


@pytest.fixture
def spend(metrics_db: str) -> Iterator[None]:
    """Deletes the model calls a test stored."""
    yield
    with psycopg.connect(metrics_db, autocommit=True) as conn:
        conn.execute("DELETE FROM model_calls")


def store_calls(dsn: str, calls: list[tuple[datetime, str]]) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        for at, cost in calls:
            conn.execute(
                "INSERT INTO model_calls (created_at, check_id, user_id, kind, model, input_tokens,"
                " output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens, seconds,"
                " cost) VALUES (%s, 'c', 'p', 'turn', 'openai:gpt-5-mini', 1, 1, 0, 0, 0, 1, %s)",
                (at, Decimal(cost)),
            )


def as_reader(dsn: str, sql: str, *params: object) -> list[tuple[object, ...]]:
    with psycopg.connect(dsn) as conn:
        conn.execute(f"SET ROLE {READER}".encode())
        return conn.execute(sql.encode(), params).fetchall()


COST_STEP = "SELECT * FROM metrics.cost_step_passed(%s, %s)"


@pytest.mark.usefixtures("spend")
def test_spend_that_passed_a_dollar_in_the_last_hour_names_it_with_its_totals(
    metrics_db: str,
) -> None:
    store_calls(
        metrics_db,
        [
            (datetime(2026, 11, 20, 9, 0, tzinfo=UTC), "1.60"),
            (NOW - timedelta(days=2), "0.30"),
            (NOW - timedelta(minutes=20), "0.25"),
        ],
    )

    assert as_reader(metrics_db, COST_STEP, Decimal(1), NOW) == [("2", 2.15, 0.55, 0.25)]


@pytest.mark.usefixtures("spend")
def test_spend_within_one_dollar_passes_nothing(metrics_db: str) -> None:
    store_calls(metrics_db, [(NOW - timedelta(days=2), "1.60"), (NOW, "0.25")])

    assert as_reader(metrics_db, COST_STEP, Decimal(1), NOW) == []


@pytest.mark.usefixtures("spend")
def test_a_dollar_passed_before_the_previous_clock_hour_is_no_longer_named(
    metrics_db: str,
) -> None:
    store_calls(metrics_db, [(NOW - timedelta(hours=2), "2.10"), (NOW, "0.25")])

    assert as_reader(metrics_db, COST_STEP, Decimal(1), NOW) == []


@pytest.mark.usefixtures("spend")
def test_the_step_sets_which_multiples_count(metrics_db: str) -> None:
    store_calls(metrics_db, [(NOW - timedelta(days=2), "1.30"), (NOW, "0.25")])

    [(passed, *_)] = as_reader(metrics_db, COST_STEP, Decimal("0.5"), NOW)

    assert passed == "1.5"


def test_no_spend_passes_nothing(metrics_db: str) -> None:
    assert as_reader(metrics_db, COST_STEP, Decimal(1), NOW) == []


def answers(check_id: str, seconds: list[int], last_end: datetime) -> list[Event]:
    """AI round trips on one check, a minute apart, each taking its seconds, the last ending at
    last_end."""
    events = []
    for index, took in enumerate(reversed(seconds)):
        end = last_end - timedelta(minutes=index)
        start = end - timedelta(seconds=took)
        events[:0] = [
            Event(check_id, "u1", "message.user", start),
            Event(check_id, "u1", "message.counted", start),
            Event(check_id, "u1", "turn.status", start, RUNNING),
            Event(check_id, "u1", "message.assistant", end),
            Event(check_id, "u1", "turn.status", end, IDLE),
        ]
    return events


RESPONSE_AVERAGE = "SELECT * FROM metrics.recent_response_average(15, 3, %s)"


def test_enough_recent_answers_give_their_average_and_count(metrics_db: str, seed: Seed) -> None:
    seed(answers("c-slow", [30, 20, 10], NOW))

    assert as_reader(metrics_db, RESPONSE_AVERAGE, NOW) == [(20.0, 3)]


def test_fewer_answers_than_the_minimum_give_no_average(metrics_db: str, seed: Seed) -> None:
    seed(answers("c-few", [50, 40], NOW))

    assert as_reader(metrics_db, RESPONSE_AVERAGE, NOW) == []


def test_answers_that_ended_before_the_window_are_not_averaged(metrics_db: str, seed: Seed) -> None:
    seed(answers("c-old", [50, 40, 30], NOW - timedelta(minutes=20)))

    assert as_reader(metrics_db, RESPONSE_AVERAGE, NOW) == []


def rules(name: str) -> list[dict[str, object]]:
    groups = yaml.safe_load((ALERTING_DIR / name).read_text(encoding="utf-8"))["groups"]
    return [rule for group in groups for rule in group["rules"]]


@pytest.mark.parametrize("name", ["cost-alerts.yaml", "latency-alerts.yaml"])
def test_every_setting_a_rule_file_names_is_written_in_by_the_image_build(name: str) -> None:
    """Grafana fills no environment value in a rule's query, so a ${NAME} the Dockerfile does not
    replace would reach the database as text."""
    dockerfile = (METRICS_DIR / "Dockerfile").read_text(encoding="utf-8")
    text = (ALERTING_DIR / name).read_text(encoding="utf-8")
    named = {part.split("}")[0] for part in text.split("${")[1:]}

    assert named
    for setting in named:
        assert f"ARG {setting}\n" in dockerfile
        assert f"s/\\${{{setting}}}/${{{setting}:?}}/g" in dockerfile


@pytest.mark.parametrize("name", ["cost-alerts.yaml", "latency-alerts.yaml"])
def test_a_quiet_or_unreachable_database_alerts_nobody(name: str) -> None:
    for rule in rules(name):
        assert (rule["noDataState"], rule["execErrState"]) == ("OK", "OK")


def test_alerts_go_to_the_address_of_the_settings_with_no_resolved_email() -> None:
    points = yaml.safe_load((ALERTING_DIR / "contact-points.yaml").read_text(encoding="utf-8"))
    [point] = points["contactPoints"]
    [receiver] = point["receivers"]
    policies = yaml.safe_load(
        (ALERTING_DIR / "notification-policies.yaml").read_text(encoding="utf-8")
    )
    [policy] = policies["policies"]

    assert (receiver["type"], receiver["settings"]["addresses"]) == ("email", "$EMAIL_TO")
    assert receiver["disableResolveMessage"] is True
    assert policy["receiver"] == point["name"]
