"""A chart over time has one bar per day, week, month or quarter of the range, by the range's
length, and a bar for every one of them, with or without activity."""

from datetime import date, datetime
from itertools import pairwise
from zoneinfo import ZoneInfo

import psycopg
import pytest

from .conftest import GUEST

ISRAEL = ZoneInfo("Asia/Jerusalem")


def _bars(dsn: str, first: date, last: date) -> list[tuple[date, str, date, date]]:
    start = datetime(first.year, first.month, first.day, tzinfo=ISRAEL)
    end = datetime(last.year, last.month, last.day, 23, 59, 59, tzinfo=ISRAEL)
    with psycopg.connect(dsn) as conn:
        conn.execute(f"SET ROLE {GUEST}".encode())
        return conn.execute(
            "SELECT * FROM metrics_public.bars(%s, %s) ORDER BY starts", (start, end)
        ).fetchall()


@pytest.mark.parametrize(
    ("first", "last", "unit"),
    [
        (date(2026, 12, 7), date(2026, 12, 7), "day"),
        (date(2026, 7, 31), date(2026, 8, 31), "day"),
        (date(2026, 7, 30), date(2026, 8, 31), "week"),
        (date(2026, 2, 28), date(2026, 8, 31), "week"),
        (date(2026, 2, 27), date(2026, 8, 31), "month"),
        (date(2024, 12, 7), date(2026, 12, 7), "month"),
        (date(2024, 12, 5), date(2026, 12, 7), "quarter"),
    ],
)
def test_the_bar_covers_more_as_the_range_grows(
    metrics_db: str, first: date, last: date, unit: str
) -> None:
    with psycopg.connect(metrics_db) as conn:
        assert conn.execute("SELECT metrics_public.bar_unit(%s, %s)", (first, last)).fetchone() == (
            unit,
        )


def test_every_day_of_a_short_range_has_a_bar(metrics_db: str) -> None:
    bars = _bars(metrics_db, date(2026, 11, 29), date(2026, 12, 2))
    assert [(label, first, last) for _starts, label, first, last in bars] == [
        ("2026-11-29", date(2026, 11, 29), date(2026, 11, 29)),
        ("2026-11-30", date(2026, 11, 30), date(2026, 11, 30)),
        ("2026-12-01", date(2026, 12, 1), date(2026, 12, 1)),
        ("2026-12-02", date(2026, 12, 2), date(2026, 12, 2)),
    ]


def test_a_week_starts_on_sunday_and_the_end_bars_hold_only_the_ranges_days(
    metrics_db: str,
) -> None:
    # 2026-10-06 is a Tuesday and 2026-12-07 a Monday.
    bars = _bars(metrics_db, date(2026, 10, 6), date(2026, 12, 7))
    assert bars[0] == (date(2026, 10, 4), "2026-10-04", date(2026, 10, 6), date(2026, 10, 10))
    assert bars[1] == (date(2026, 10, 11), "2026-10-11", date(2026, 10, 11), date(2026, 10, 17))
    assert bars[-1] == (date(2026, 12, 6), "2026-12-06", date(2026, 12, 6), date(2026, 12, 7))
    assert len(bars) == 10


def test_the_bars_of_a_range_cover_each_of_its_days_once(metrics_db: str) -> None:
    for first, last in (
        (date(2026, 10, 6), date(2026, 12, 7)),
        (date(2025, 12, 7), date(2026, 12, 7)),
        (date(2021, 12, 7), date(2026, 12, 7)),
    ):
        bars = _bars(metrics_db, first, last)
        assert bars[0][2] == first and bars[-1][3] == last
        for (_s, _l, _f, ends), (_s2, _l2, begins, _e2) in pairwise(bars):
            assert (begins - ends).days == 1


def test_months_and_quarters_are_labelled_without_a_day(metrics_db: str) -> None:
    months = _bars(metrics_db, date(2025, 12, 7), date(2026, 12, 7))
    assert [label for _s, label, _f, _l in months][:2] == ["2025-12", "2026-01"]
    assert len(months) == 13
    quarters = _bars(metrics_db, date(2021, 12, 7), date(2026, 12, 7))
    assert [label for _s, label, _f, _l in quarters][:2] == ["2021 Q4", "2022 Q1"]
    assert len(quarters) == 21
