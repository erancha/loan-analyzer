from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from loan_agent.application.statement import statement_figures, statement_from, totals_missed
from loan_agent.application.statement_sample import is_sample_statement, sample_reading

SAMPLE_FILE = Path(__file__).parents[3] / "frontend" / "public" / "sample-payoff-statement.pdf"
PRIME = Decimal("4.75")


def test_the_file_the_page_offers_is_recognised_as_the_sample() -> None:
    data = SAMPLE_FILE.read_bytes()

    assert is_sample_statement(data)
    assert not is_sample_statement(data + b"\n")


@pytest.mark.parametrize("today", [date(2026, 12, 24), date(2031, 3, 2)])
def test_the_sample_reads_as_the_same_mortgage_on_any_day(today: date) -> None:
    statement = statement_from(sample_reading(today))

    assert statement is not None
    assert statement.bank == "בנק דוגמא-ישראל בע״מ"
    assert statement.total_payoff == Decimal("1024832.71")
    assert totals_missed(statement) == ()
    figures = statement_figures(statement, today, PRIME)
    assert [track.name for track in figures] == [f"מסלול {n}" for n in (4, 5, 8, 9, 10, 11)]
    assert [track.months for track in figures] == [156, 144, 216, 144, 120, 120]
    assert [track.rate for track in figures] == [
        Decimal("4.27"),
        Decimal("3.99"),
        Decimal("-0.65"),
        Decimal("3.99"),
        Decimal("-0.65"),
        Decimal("-0.65"),
    ]
    changing = figures[0]
    assert changing.rate_kind == "changing" and changing.cpi_linked
    assert changing.next_change is not None
    months_to_change = (
        (changing.next_change.year - today.year) * 12 + changing.next_change.month - today.month
    )
    assert months_to_change == 37
