"""The sample mortgage text the landing page links to states, for each fixed track, the first
payment the engine prices for it, so a person who pastes the sample unchanged sees no mismatch;
a fixed track's price reads no market data, so the stated payment never drifts."""

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from loan_engine.domain.history import MarketHistory, price
from loan_engine.domain.models import DEFAULT_SCENARIO, Track

SAMPLE = Path(__file__).resolve().parents[3] / "frontend" / "public" / "mortgage-sample.txt"
_TRACK_LINE = re.compile(r"^מסלול (\d+):.*$", re.MULTILINE)
_PAYMENT = re.compile(r"ההחזר החודשי הקרוב ([\d,]+) ₪")


def stated_payments() -> dict[int, Decimal]:
    """Track number to the payment its line states, for the lines that state one."""
    payments: dict[int, Decimal] = {}
    for line in _TRACK_LINE.finditer(SAMPLE.read_text(encoding="utf-8")):
        payment = _PAYMENT.search(line[0])
        if payment is not None:
            payments[int(line[1])] = Decimal(payment[1].replace(",", ""))
    return payments


def make_history(boi: str, inflation: str) -> MarketHistory:
    return MarketHistory(
        months=(date(2026, 1, 1),),
        boi_rate=(Decimal(boi),),
        monthly_inflation=(Decimal(inflation),),
        current_boi_rate=Decimal(boi),
        rate_as_of=date(2026, 10, 20),
        cpi_as_of=date(2026, 9, 1),
        consumer_rate=Decimal("7.9"),
        consumer_rate_month=date(2026, 8, 1),
        consumer_month_prime=Decimal("5.0"),
        mortgage_fixed_rate=Decimal("4.62"),
        mortgage_linked_rate=Decimal("3.29"),
        mortgage_rate_month=date(2026, 8, 1),
    )


def fixed_track(principal: int, rate: str, months: int, cpi_linked: bool) -> Track:
    return Track(
        principal=Decimal(principal),
        term_months=months,
        rate_kind="fixed",
        annual_rate=Decimal(rate),
        cpi_linked=cpi_linked,
        method="spitzer",
        mortgage=True,
    )


SAMPLE_FIXED_TRACKS = {
    1: fixed_track(250_000, "4.20", 168, cpi_linked=False),
    3: fixed_track(120_000 + 14_500, "3.10", 120, cpi_linked=True),
}


def test_the_sample_states_a_payment_for_each_fixed_track_only() -> None:
    assert stated_payments().keys() == SAMPLE_FIXED_TRACKS.keys()


@pytest.mark.parametrize("number", sorted(SAMPLE_FIXED_TRACKS))
def test_a_stated_payment_is_the_engines_first_payment(number: int) -> None:
    track = SAMPLE_FIXED_TRACKS[number]
    payments = {
        price(track, make_history(boi, inflation), DEFAULT_SCENARIO).first_payment
        for boi, inflation in (("0.25", "0"), ("4.5", "0.01"))
    }
    assert len(payments) == 1, "a fixed track's first payment must not read market data"
    (payment,) = payments
    assert stated_payments()[number] == payment.quantize(Decimal(1), rounding=ROUND_HALF_UP)
