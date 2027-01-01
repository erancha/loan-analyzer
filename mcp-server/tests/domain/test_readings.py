"""offer_readings() gives each loan an offer may mean, from its stated number or from its payment,
and leaves out a reading outside the priced ranges."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import pytest

from loan_engine.domain.history import MarketHistory
from loan_engine.domain.readings import OfferReadings, offer_readings

CENT = Decimal("0.01")

# 120 flat months of a Bank of Israel rate of 3.25, so prime is 4.75.
HISTORY = MarketHistory(
    months=tuple(date(2010 + i // 12, i % 12 + 1, 1) for i in range(120)),
    boi_rate=(Decimal("3.25"),) * 120,
    monthly_inflation=(Decimal(0),) * 120,
    current_boi_rate=Decimal("3.25"),
    rate_as_of=date(2026, 10, 20),
    cpi_as_of=date(2026, 9, 1),
    consumer_rate=Decimal("7.9"),
    consumer_rate_month=date(2026, 8, 1),
    consumer_month_prime=Decimal("5.0"),
    mortgage_fixed_rate=Decimal("4.62"),
    mortgage_linked_rate=Decimal("3.29"),
    mortgage_rate_month=date(2026, 8, 1),
)


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def kinds(result: OfferReadings) -> list[str]:
    return [reading.kind for reading in result.readings]


def test_a_stated_number_gives_each_reading_with_its_first_payment() -> None:
    result = offer_readings(Decimal(45000), 60, Decimal(6), Decimal(972), True, HISTORY)
    assert kinds(result) == ["prime_margin", "prime_total", "fixed_unlinked", "fixed_linked"]
    assert [cents(r.first_payment) for r in result.readings] == [
        Decimal("972.81"),
        Decimal("869.98"),
        Decimal("869.98"),
        Decimal("871.41"),
    ]
    assert [r.total_rate for r in result.readings] == [Decimal("10.75"), 6, 6, 6]
    assert result.readings[1].track.prime_spread == Decimal("1.25")
    assert result.payment_rate is not None
    assert result.prime == Decimal("4.75")
    assert not any(r.approximate for r in result.readings)


def test_the_total_rate_reading_is_left_out_unless_asked() -> None:
    result = offer_readings(Decimal(45000), 60, Decimal(6), Decimal(972), False, HISTORY)
    assert kinds(result) == ["prime_margin", "fixed_unlinked", "fixed_linked"]


def test_maxs_offer_prices_prime_plus_6_45_at_934_01() -> None:
    result = offer_readings(Decimal(20000), 24, Decimal("6.45"), Decimal(934), True, HISTORY)
    by_kind = {r.kind: r for r in result.readings}
    assert cents(by_kind["prime_margin"].first_payment) == Decimal("934.01")
    assert by_kind["prime_margin"].total_rate == Decimal("11.20")
    assert cents(by_kind["fixed_unlinked"].first_payment) == Decimal("890.47")


def test_a_payment_alone_fixes_the_rate_of_each_type() -> None:
    result = offer_readings(Decimal(45000), 60, None, Decimal(969), False, HISTORY)
    assert result.payment_rate == Decimal("10.58")
    assert kinds(result) == ["fixed_unlinked", "prime_margin", "fixed_linked"]
    fixed, prime, linked = result.readings
    assert fixed.track.annual_rate == Decimal("10.58")
    assert prime.track.prime_spread == Decimal("5.83")
    assert linked.track.annual_rate == Decimal("10.58")
    assert linked.track.cpi_linked
    assert [r.approximate for r in result.readings] == [False, False, True]


def test_a_reading_outside_the_priced_ranges_is_left_out() -> None:
    high = offer_readings(Decimal(45000), 60, Decimal(25), None, True, HISTORY)
    assert kinds(high) == ["fixed_unlinked", "fixed_linked"]
    low = offer_readings(Decimal(45000), 60, Decimal("-0.5"), None, True, HISTORY)
    assert kinds(low) == ["prime_margin"]


@pytest.mark.parametrize(("principal", "payment"), [(100000, 969), (45000, 5000)])
def test_a_payment_no_rate_gives_has_no_reading(principal: int, payment: int) -> None:
    result = offer_readings(Decimal(principal), 60, None, Decimal(payment), False, HISTORY)
    assert result.payment_rate is None
    assert result.readings == ()


def test_neither_a_number_nor_a_payment_is_refused() -> None:
    with pytest.raises(ValueError, match="stated_rate.*monthly_payment"):
        offer_readings(Decimal(45000), 60, None, None, False, HISTORY)


def test_an_interest_only_offer_pays_the_interest_of_its_whole_principal() -> None:
    result = offer_readings(Decimal(40000), 48, Decimal(6), None, True, HISTORY, interest_only=True)
    assert kinds(result) == ["prime_margin", "prime_total", "fixed_unlinked", "fixed_linked"]
    assert [cents(r.first_payment) for r in result.readings] == [
        Decimal("358.33"),
        Decimal("200.00"),
        Decimal("200.00"),
        # The principal is indexed by a month of the base path's 2% a year first.
        Decimal("200.33"),
    ]
    assert {(r.track.method, r.track.balloon_amount) for r in result.readings} == {
        ("balloon", Decimal(40000))
    }


def test_an_interest_only_payment_alone_fixes_the_rate_of_each_type() -> None:
    result = offer_readings(
        Decimal(40000), 48, None, Decimal(200), False, HISTORY, interest_only=True
    )
    assert result.payment_rate == Decimal(6)
    fixed, prime, linked = result.readings
    assert fixed.track.annual_rate == Decimal(6)
    assert prime.track.prime_spread == Decimal("1.25")
    assert (linked.track.annual_rate, linked.approximate) == (Decimal(6), True)


def shown(payment: Decimal) -> Decimal:
    """The payment as the page states it: the tools give agorot, which it rounds to shekels."""
    return cents(payment).quantize(Decimal(1), ROUND_HALF_UP)


@pytest.mark.parametrize(
    ("principal", "payment", "rate"),
    [
        (200000, "1002", "6.01"),
        # 5.00% pays 1,041.67, which is the figure of a lender who states agorot, and reads as
        # 1,042 to one who does not.
        (250000, "1041.67", "5.00"),
        (250000, "1041", "4.997"),
        (900000, "4503", "6.004"),
        (10000000, "50011", "6.0013"),
        # The finest step pays 50,001.67, which shows a shekel more though it misses by 0.18.
        (10000000, "50001.49", "6.0002"),
    ],
)
def test_an_interest_only_payment_gives_the_coarsest_rate_that_shows_it(
    principal: int, payment: str, rate: str
) -> None:
    result = offer_readings(
        Decimal(principal), 60, None, Decimal(payment), False, HISTORY, interest_only=True
    )
    assert result.payment_rate == Decimal(rate)


@pytest.mark.parametrize("principal", [10000, 40000, 123456, 250000, 1999999, 10000000])
def test_an_interest_only_reading_shows_the_whole_shekels_the_lender_quoted(
    principal: int,
) -> None:
    highest = principal * 30 // 1200
    for payment in range(1, highest + 1, max(1, highest // 40)):
        result = offer_readings(
            Decimal(principal), 60, None, Decimal(payment), False, HISTORY, interest_only=True
        )
        assert shown(result.readings[0].first_payment) == payment


def test_a_payment_on_a_million_takes_the_finer_rate_that_shows_it() -> None:
    result = offer_readings(Decimal(1000000), 60, None, Decimal(18500), False, HISTORY)
    assert result.payment_rate == Decimal("4.185")
    assert shown(result.readings[0].first_payment) == 18500


@pytest.mark.parametrize(
    ("term_months", "mortgage"), [(6, False), (60, False), (84, False), (360, True)]
)
@pytest.mark.parametrize("principal", [10000, 40000, 123456, 250000, 1999999, 10000000])
def test_an_equal_payments_reading_shows_the_whole_shekels_the_lender_quoted(
    principal: int, term_months: int, mortgage: bool
) -> None:
    def payment_at(rate: int) -> Decimal:
        result = offer_readings(
            Decimal(principal), term_months, Decimal(rate), None, False, HISTORY, mortgage=mortgage
        )
        return next(r.first_payment for r in result.readings if r.kind == "fixed_unlinked")

    # The whole shekels between the payments at the lowest and the highest priced rate.
    lowest = int(payment_at(0)) + 1
    highest = int(payment_at(30))
    for payment in range(lowest, highest + 1, max(1, (highest - lowest) // 40)):
        result = offer_readings(
            Decimal(principal),
            term_months,
            None,
            Decimal(payment),
            False,
            HISTORY,
            mortgage=mortgage,
        )
        assert shown(result.readings[0].first_payment) == payment


def test_an_interest_only_payment_no_rate_gives_has_no_reading() -> None:
    # The interest of 40,000 at the highest priced rate, 30%, is 1,000 a month.
    result = offer_readings(
        Decimal(40000), 48, None, Decimal(1001), False, HISTORY, interest_only=True
    )
    assert (result.payment_rate, result.readings) == (None, ())
