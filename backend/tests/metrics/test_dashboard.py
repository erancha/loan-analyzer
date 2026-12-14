"""Every query of the provisioned dashboard runs as the dashboard's role, on an empty range too,
and its headline numbers follow the definitions of docs/metrics.md."""

import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
import yaml

from .conftest import GUEST, METRICS_DIR, READER, Event, Seed

DASHBOARD = json.loads(
    (METRICS_DIR / "provisioning" / "dashboards" / "loan-analyzer.json").read_text(encoding="utf-8")
)
RANGE = (datetime(2026, 12, 1, tzinfo=UTC), datetime(2026, 12, 3, tzinfo=UTC))
EMPTY_RANGE = (datetime(2020, 1, 1, tzinfo=UTC), datetime(2020, 1, 2, tzinfo=UTC))
RUNNING = {"status": "running"}
IDLE = {"status": "idle"}

_TIME_FILTER = re.compile(r"\$__timeFilter\(([^)]+)\)")


def _panels(panels: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for panel in panels:
        yield panel
        yield from _panels(panel.get("panels", []))


def _panel_queries() -> list[tuple[str, str]]:
    """The SQL of every panel on Postgres; the Prometheus panels are test_request_panels.py's."""
    return [
        (panel["title"], target["rawSql"])
        for panel in _panels(DASHBOARD["panels"])
        for target in panel.get("targets", [])
        if target["datasource"]["type"] == "grafana-postgresql-datasource"
    ]


def _expanded(sql: str, start: datetime, end: datetime) -> str:
    """The query as Grafana sends it for the range; a macro not handled here fails the test, so
    a new one is added deliberately."""
    low, high = f"'{start.isoformat()}'", f"'{end.isoformat()}'"
    sql = _TIME_FILTER.sub(rf"\1 BETWEEN {low} AND {high}", sql)
    sql = sql.replace("$__timeFrom()", low).replace("$__timeTo()", high)
    assert "$__" not in sql, f"unhandled Grafana macro in: {sql}"
    return sql


def _run(dsn: str, sql: str, time_range: tuple[datetime, datetime]) -> list[tuple[Any, ...]]:
    with psycopg.connect(dsn) as conn:
        conn.execute(f"SET ROLE {READER}")
        return conn.execute(_expanded(sql, *time_range).encode()).fetchall()


def _number(dsn: str, title: str) -> object:
    [sql] = [sql for panel_title, sql in _panel_queries() if panel_title == title]
    [[value]] = _run(dsn, sql, RANGE)
    return value


def _turn(check: str, user: str, start: datetime, seconds: float, *inside: Event) -> list[Event]:
    return [
        Event(check, user, "message.user", start),
        Event(check, user, "message.counted", start),
        Event(check, user, "turn.status", start, RUNNING),
        *inside,
        Event(check, user, "turn.status", start + timedelta(seconds=seconds), IDLE),
    ]


@pytest.fixture
def two_people(seed: Seed) -> None:
    """One person known before the range and one new in it; three checks opened in the range;
    four round trips: AI ones of 4 and 10 seconds, a failed AI one, and a card answer code
    handled that failed too, which the failed AI round trips leave out."""
    before = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
    day1 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    day2 = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
    seed(
        [
            Event("d-old", "d-returning", "loan.set", before),
            Event("d-1", "d-returning", "loan.set", day1),
            *_turn("d-1", "d-returning", day1, 4),
            Event("d-2", "d-new", "loan.set", day1),
            Event("d-2", "d-new", "term.set", day1),
            *_turn(
                "d-2",
                "d-new",
                day2,
                10,
                Event("d-2", "d-new", "option.saved", day2, {"source": "example"}),
                Event("d-2", "d-new", "option.saved", day2, {"source": "example"}),
            ),
            *_turn(
                "d-2",
                "d-new",
                day2 + timedelta(minutes=5),
                90,
                Event("d-2", "d-new", "turn.failed", day2),
            ),
            Event("d-3", "d-new", "message.user", day2),
            Event("d-3", "d-new", "turn.status", day2, RUNNING),
            Event("d-3", "d-new", "turn.failed", day2),
            Event("d-3", "d-new", "turn.status", day2, IDLE),
        ]
    )


def test_the_dashboard_has_queries() -> None:
    assert len(_panel_queries()) >= 10


@pytest.mark.parametrize("time_range", [RANGE, EMPTY_RANGE], ids=["seeded", "empty"])
def test_every_panel_query_runs_as_the_reader(
    metrics_db: str, two_people: None, time_range: tuple[datetime, datetime]
) -> None:
    for title, sql in _panel_queries():
        try:
            _run(metrics_db, sql, time_range)
        except psycopg.Error as error:
            pytest.fail(f"panel {title!r}: {error}")


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("People", 2),
        ("New people", 1),
        ("Returning people", 1),
        ("Checks opened", 3),
        ("Failed AI round trips", 1),
        ("Examples requested", 1),
        ("Median response time", 7),
        ("Slowest response time", 10),
    ],
)
def test_the_headline_numbers_match_the_seed(
    metrics_db: str, two_people: None, title: str, expected: int
) -> None:
    assert _number(metrics_db, title) == expected


def test_the_daily_bars_of_round_trips_add_up_to_the_range_numbers(
    metrics_db: str, two_people: None
) -> None:
    [sql] = [sql for title, sql in _panel_queries() if title == "Round trips per $bar"]
    bars = _run(metrics_db, sql, RANGE)
    [numbers] = [sql for title, sql in _panel_queries() if title == "Round trips"]
    [(every, ai, non_ai)] = _run(metrics_db, numbers, RANGE)
    assert (every, ai, non_ai) == (4, 3, 1)
    assert sum(bar_ai for _bar, bar_ai, _non_ai in bars) == ai
    assert sum(bar_non_ai for _bar, _ai, bar_non_ai in bars) == non_ai


def test_a_one_day_range_has_a_bar_per_hour_holding_that_hours_round_trips(
    metrics_db: str, two_people: None
) -> None:
    israel = ZoneInfo("Asia/Jerusalem")
    one_day = (datetime(2026, 12, 2, tzinfo=israel), datetime(2026, 12, 2, 23, 59, tzinfo=israel))
    [sql] = [sql for title, sql in _panel_queries() if title == "Round trips per $bar"]
    bars = _run(metrics_db, sql, one_day)
    assert len(bars) == 24
    # The day's round trips start at 09:00 UTC, 11:00 in Israel.
    assert [bar for bar in bars if bar[1] or bar[2]] == [("11:00", 2, 1)]


def test_every_public_panel_query_runs_as_the_guest(metrics_db: str, two_people: None) -> None:
    public = {
        "Checks opened",
        "Round trips",
        "Examples requested",
        "Median response time",
        "Slowest response time",
        "Checks with",
        "AI response times per $bar",
        "Round trips per $bar",
    }
    queries = [(title, sql) for title, sql in _panel_queries() if title in public]
    assert len(queries) == len(public)
    for title, sql in queries:
        with psycopg.connect(metrics_db) as conn:
            conn.execute(f"SET ROLE {GUEST}".encode())
            try:
                conn.execute(_expanded(sql, *RANGE).encode())
            except psycopg.Error as error:
                pytest.fail(f"panel {title!r}: {error}")


def test_every_panel_counts_whole_days_in_israel() -> None:
    """Panels side by side must cover the same span, so every one filters on the Israel day of
    the range's ends, as the public views' totals per day require."""
    for title, sql in _panel_queries():
        assert "$__timeFilter" not in sql, title
        assert (
            "metrics_public.day_of($__timeFrom())" in sql
            or "metrics_public.bars($__timeFrom(), $__timeTo())" in sql
        ), title


def test_the_default_range_is_the_last_14_whole_days() -> None:
    assert DASHBOARD["time"] == {"from": "now-13d/d", "to": "now/d"}


def test_the_range_menu_offers_whole_days_only() -> None:
    ranges = DASHBOARD["timepicker"]["quick_ranges"]
    assert [choice["display"] for choice in ranges] == [
        "Today",
        "Last 3 days",
        "Last 7 days",
        "Last 14 days",
        "Last month",
        "Last 2 months",
        "Last 6 months",
        "Last year",
        "Last 2 years",
        "Last 5 years",
    ]
    for choice in ranges:
        assert choice["from"].endswith("/d") and choice["to"] == "now/d", choice["display"]
    assert DASHBOARD["time"] in [{"from": choice["from"], "to": choice["to"]} for choice in ranges]


def test_the_chart_titles_name_what_a_bar_covers(metrics_db: str) -> None:
    """The titles of the charts over time end with the variable that holds the bar's unit, which
    the guest can compute too."""
    [variable] = DASHBOARD["templating"]["list"]
    assert variable["name"] == "bar"
    charts = [panel for panel in _panels(DASHBOARD["panels"]) if panel["type"] == "barchart"]
    assert [panel["title"] for panel in charts] == [
        "Checks per $bar",
        "Round trips per $bar",
        "AI response times per $bar",
        "Model cost per $bar",
        "Model call cost per $bar",
        "Model calls per $bar",
    ]
    with psycopg.connect(metrics_db) as conn:
        conn.execute(f"SET ROLE {GUEST}".encode())
        assert conn.execute(_expanded(variable["query"], *RANGE).encode()).fetchall() == [("day",)]


def test_the_data_source_opens_fewer_connections_than_its_role_may() -> None:
    source = yaml.safe_load(
        (METRICS_DIR / "provisioning" / "datasources" / "postgres.yaml").read_text(encoding="utf-8")
    )
    [datasource] = source["datasources"]
    assert datasource["jsonData"]["maxOpenConns"] == 4


REFRESH_CHOICES = ["30s", "1m", "5m", "10m"]


def test_the_dashboard_refreshes_every_thirty_seconds_by_default() -> None:
    assert DASHBOARD["refresh"] == "30s"


def test_the_refresh_menu_offers_only_the_chosen_intervals() -> None:
    assert DASHBOARD["timepicker"]["refresh_intervals"] == REFRESH_CHOICES


def test_grafana_refuses_a_refresh_faster_than_the_shortest_choice() -> None:
    """The dashboard's menu is only a menu: a viewer may type any refresh in the address, so the
    server's minimum is what holds the database's load down."""
    compose = yaml.safe_load((METRICS_DIR.parent / "docker-compose.metrics.yml").read_text())
    environment = compose["services"]["grafana"]["environment"]
    assert environment["GF_DASHBOARDS_MIN_REFRESH_INTERVAL"] == REFRESH_CHOICES[0]
    assert DASHBOARD["refresh"] == REFRESH_CHOICES[0]


def test_the_dashboard_names_its_time_zone() -> None:
    assert DASHBOARD["timezone"] == "Asia/Jerusalem"


def test_the_step_bars_start_at_zero() -> None:
    """Without a minimum Grafana starts the bars at the smallest value, which then shows empty."""
    gauges = [panel for panel in _panels(DASHBOARD["panels"]) if panel["type"] == "bargauge"]
    assert {panel["title"] for panel in gauges} == {"Checks with", "Unfinished checks stopped at"}
    for panel in gauges:
        assert panel["fieldConfig"]["defaults"]["min"] == 0, panel["title"]


def test_no_chart_over_time_gives_its_bar_labels_a_text_for_no_value() -> None:
    """Grafana writes a field's text for no value under every bar whose label it leaves out for
    lack of room, so a chart sets that text on its numbers alone, never on every field."""
    charts = [panel for panel in _panels(DASHBOARD["panels"]) if panel["type"] == "barchart"]
    for panel in charts:
        assert "noValue" not in panel["fieldConfig"]["defaults"], panel["title"]


def test_the_daily_bars_of_checks_add_up_to_the_checks_opened(
    metrics_db: str, two_people: None
) -> None:
    [sql] = [sql for title, sql in _panel_queries() if title == "Checks per $bar"]
    bars = _run(metrics_db, sql, RANGE)
    assert sum(opened for _, opened in bars) == _number(metrics_db, "Checks opened")


def test_the_bars_of_model_cost_add_up_to_the_ranges_cost_average_and_count_its_calls(
    metrics_db: str,
) -> None:
    """Calls on both days of the range and one before it, which no bar and no total counts."""
    calls = [
        (datetime(2026, 11, 30, 21, 0, tzinfo=UTC), "0.5"),
        (datetime(2026, 12, 1, 9, 0, tzinfo=UTC), "0.0012"),
        (datetime(2026, 12, 2, 9, 0, tzinfo=UTC), "0.0030"),
        (datetime(2026, 12, 2, 10, 0, tzinfo=UTC), "0.0008"),
    ]
    with psycopg.connect(metrics_db, autocommit=True) as conn:
        for at, cost in calls:
            conn.execute(
                "INSERT INTO model_calls (created_at, check_id, user_id, kind, model, input_tokens,"
                " output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens, seconds,"
                " cost) VALUES (%s, 'c', 'p', 'turn', 'openai:gpt-5-mini', 1, 1, 0, 0, 0, 1, %s)",
                (at, Decimal(cost)),
            )
    try:
        [sql] = [sql for title, sql in _panel_queries() if title == "Model cost per $bar"]
        bars = _run(metrics_db, sql, RANGE)
        [stat] = [sql for title, sql in _panel_queries() if title == "Model cost"]
        [(total, count)] = _run(metrics_db, stat, RANGE)
        [per_call] = [sql for title, sql in _panel_queries() if title == "Model call cost per $bar"]
        averages = _run(metrics_db, per_call, RANGE)
        [per_bar] = [sql for title, sql in _panel_queries() if title == "Model calls per $bar"]
        counts = _run(metrics_db, per_bar, RANGE)
        assert [cost for _, cost in bars] == [Decimal("0.0012"), Decimal("0.0038"), 0]
        assert (total, count) == (Decimal("0.0050"), 3)
        assert [cost for _, cost in averages] == [Decimal("0.0012"), Decimal("0.0019"), None]
        assert [calls for _, calls in counts] == [1, 2, 0]
    finally:
        with psycopg.connect(metrics_db, autocommit=True) as conn:
            conn.execute("DELETE FROM model_calls")
