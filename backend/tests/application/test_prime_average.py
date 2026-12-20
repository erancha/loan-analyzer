"""The average margin on mortgage prime tracks reads with its sign and its month."""

from datetime import date
from decimal import Decimal

from loan_agent.application.prime_average import margin_text
from loan_agent.ports.engine import PrimeMargin

AUGUST = PrimeMargin(Decimal("-0.61"), date(2026, 8, 1))


def test_a_margin_reads_with_its_sign_and_month() -> None:
    assert margin_text(AUGUST) == "פריים -0.61% לחודש 08/2026"
    assert margin_text(PrimeMargin(Decimal("0.2"), date(2026, 8, 1))) == "פריים +0.2% לחודש 08/2026"
