"""schedule() amortizes one track month by month: each repayment method, a changing rate, CPI
linkage, fees, and a final balance of exactly zero."""

from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise

import pytest

from loan_engine.domain.models import Track
from loan_engine.domain.schedule import schedule

CENT = Decimal("0.01")
ZEROS = [Decimal(0)] * 96


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def make_track(**overrides: object) -> Track:
    fields: dict[str, object] = {
        "principal": Decimal(25000),
        "term_months": 48,
        "rate_kind": "fixed",
        "annual_rate": Decimal("7.75"),
        "prime_spread": None,
        "cpi_linked": False,
        "method": "spitzer",
    }
    return Track(**{**fields, **overrides})  # type: ignore[arg-type]


def shekels(value: Decimal) -> Decimal:
    return value.quantize(Decimal(1), rounding=ROUND_HALF_UP)


def flat(rate: str, months: int) -> list[Decimal]:
    return [Decimal(rate)] * months


def test_spitzer_flat_rate() -> None:
    result = schedule(make_track(), flat("7.75", 48), ZEROS[:48])
    assert {cents(row.payment) for row in result.rows} == {Decimal("607.39")}
    assert cents(result.total_paid) == Decimal("29154.89")
    assert result.rows[-1].balance == 0


def test_equal_principal_first_payment() -> None:
    result = schedule(make_track(method="equal_principal"), flat("7.75", 48), ZEROS[:48])
    assert cents(result.first_payment) == Decimal("682.29")
    payments = [row.payment for row in result.rows]
    assert all(a > b for a, b in pairwise(payments))
    assert result.max_payment == result.first_payment
    assert result.rows[-1].balance == 0


def test_balloon() -> None:
    track = make_track(method="balloon", balloon_amount=Decimal(10000))
    result = schedule(track, flat("7.75", 48), ZEROS[:48])
    assert {cents(row.payment) for row in result.rows[:-1]} == {Decimal("429.02")}
    assert cents(result.rows[-1].payment) == Decimal("429.02") + 10000
    assert result.rows[-1].balance == 0
    assert cents(result.max_payment) == Decimal("429.02")
    assert result.balloon_due is not None and cents(result.balloon_due) == 10000
    assert result.total_paid == sum(row.payment for row in result.rows)


def test_track_without_balloon_has_no_balloon_due() -> None:
    for method in ("spitzer", "equal_principal"):
        result = schedule(make_track(method=method), flat("7.75", 48), ZEROS[:48])
        assert result.balloon_due is None
        assert result.max_payment == max(row.payment for row in result.rows)


def test_whole_balloon_pays_interest_then_the_principal() -> None:
    track = make_track(
        principal=Decimal(100000),
        term_months=60,
        annual_rate=Decimal(6),
        method="balloon",
        balloon_amount=Decimal(100000),
    )
    result = schedule(track, flat("6", 60), [])
    assert {cents(payment) for payment in result.recurring_payments} == {Decimal(500)}
    assert result.balloon_due == 100_000
    assert result.total_paid == 130_000
    assert result.rows[-1].balance == 0


def test_whole_balloon_at_zero_rate_pays_nothing_until_the_end() -> None:
    track = make_track(annual_rate=Decimal(0), method="balloon", balloon_amount=Decimal(25000))
    result = schedule(track, flat("0", 48), [])
    assert set(result.recurring_payments) == {Decimal(0)}
    assert result.balloon_due == 25000
    assert result.total_paid == 25000


@pytest.mark.parametrize(
    ("principal", "term", "in_grace", "after", "plain"),
    [(500_000, 180, 2083, 3999, 3954), (300_000, 120, 1250, 3245, 3182)],
)
def test_grace_matches_leumi_published_figures(
    principal: int, term: int, in_grace: int, after: int, plain: int
) -> None:
    # Leumi's deferral table: fixed, unlinked, 5% a year, three months of interest alone.
    track = make_track(
        principal=Decimal(principal),
        term_months=term,
        annual_rate=Decimal(5),
        mortgage=True,
        grace_months=3,
    )
    priced = schedule(track, flat("5", term), [])
    assert [shekels(row.payment) for row in priced.rows[:3]] == [in_grace] * 3
    assert [row.principal for row in priced.rows[:3]] == [0, 0, 0]
    assert priced.payment_after_grace is not None
    assert shekels(priced.payment_after_grace) == after
    assert priced.lasting_payment == priced.payment_after_grace
    assert shekels(priced.max_payment) == after
    assert priced.rows[-1].balance == 0
    no_grace = track.model_copy(update={"grace_months": 0})
    assert shekels(schedule(no_grace, flat("5", term), []).first_payment) == plain


def test_grace_with_equal_principal() -> None:
    track = make_track(method="equal_principal", grace_months=6)
    result = schedule(track, flat("7.75", 48), [])
    for row in result.rows[:6]:
        assert row.principal == 0
        assert row.payment == row.interest
        assert row.balance == 25000
    after = result.rows[6]
    assert cents(after.principal) == cents(Decimal(25000) / 42)
    assert cents(after.payment) == cents(Decimal(25000) / 42 + after.interest)
    assert result.payment_after_grace == after.payment
    assert result.rows[-1].balance == 0


def test_linked_grace_indexes_the_balance_every_month() -> None:
    track = make_track(cpi_linked=True, grace_months=12)
    result = schedule(track, flat("7.75", 48), [Decimal("0.01")] * 48)
    for k, row in enumerate(result.rows[:12], start=1):
        indexed = 25000 * Decimal("1.01") ** k
        assert cents(row.balance) == cents(indexed)
        assert row.principal == 0
        assert cents(row.payment) == cents(indexed * Decimal("7.75") / 1200)
    assert result.rows[-1].balance == 0


@pytest.mark.parametrize("method", ["spitzer", "equal_principal"])
def test_linked_grace_repays_the_indexed_balance_over_the_remaining_months(method: str) -> None:
    track = make_track(cpi_linked=True, method=method, grace_months=12)
    result = schedule(track, flat("7.75", 48), [Decimal("0.01")] * 48)
    balance = 25000 * Decimal("1.01") ** 13
    r = Decimal("7.75") / 1200
    if method == "spitzer":
        expected = balance * r / (1 - (1 + r) ** -36)
    else:
        expected = balance / 36 + balance * r
    assert result.payment_after_grace is not None
    assert cents(result.payment_after_grace) == cents(expected)


def test_linked_whole_balloon_pays_interest_on_the_indexed_balance() -> None:
    track = make_track(cpi_linked=True, method="balloon", balloon_amount=Decimal(25000))
    result = schedule(track, flat("7.75", 48), [Decimal("0.005")] * 48)
    for k, payment in enumerate(result.recurring_payments, start=1):
        indexed = 25000 * Decimal("1.005") ** k
        assert cents(payment) == cents(indexed * Decimal("7.75") / 1200)
    assert result.balloon_due is not None
    assert cents(result.balloon_due) == cents(25000 * Decimal("1.005") ** 48)
    assert result.rows[-1].balance == 0


def test_no_grace_has_no_payment_after_grace() -> None:
    result = schedule(make_track(), flat("7.75", 48), [])
    assert result.payment_after_grace is None
    assert result.lasting_payment == result.first_payment


def test_zero_rate() -> None:
    track = make_track(principal=Decimal(12000), term_months=24, annual_rate=Decimal(0))
    result = schedule(track, flat("0", 24), ZEROS[:24])
    assert {cents(row.payment) for row in result.rows} == {Decimal("500.00")}
    assert result.rows[-1].balance == 0


def test_rate_change_recomputes_payment() -> None:
    track = make_track(rate_kind="prime", annual_rate=None, prime_spread=Decimal(0), term_months=36)
    result = schedule(track, flat("6.25", 12) + flat("9.25", 24), ZEROS[:36])
    payments = [cents(row.payment) for row in result.rows]
    assert len(set(payments[:12])) == 1
    assert payments[12] > payments[11]
    assert len(set(payments[12:])) == 1
    assert result.rows[-1].balance == 0


def test_cpi_linked_balance_indexed() -> None:
    linked = make_track(cpi_linked=True, annual_rate=Decimal("4.5"))
    unlinked = make_track(annual_rate=Decimal("4.5"))
    inflation = [Decimal("0.005")] * 48
    payments = [row.payment for row in schedule(linked, flat("4.5", 48), inflation).rows]
    assert all(a < b for a, b in pairwise(payments))
    with_zero = schedule(linked, flat("4.5", 48), ZEROS[:48])
    assert with_zero == schedule(unlinked, flat("4.5", 48), ZEROS[:48])


def test_cpi_linked_balloon_is_indexed() -> None:
    track = make_track(cpi_linked=True, method="balloon", balloon_amount=Decimal(10000))
    result = schedule(track, flat("7.75", 48), [Decimal("0.005")] * 48)
    assert result.rows[-1].payment > 10000 * Decimal("1.005") ** 48
    assert result.rows[-1].balance == 0
    assert result.balloon_due is not None
    assert cents(result.balloon_due) == cents(10000 * Decimal("1.005") ** 48)
    assert result.max_payment == result.rows[-1].payment - result.balloon_due


def test_unlinked_track_ignores_inflation() -> None:
    result = schedule(make_track(), flat("7.75", 48), [Decimal("0.5")] * 48)
    assert cents(result.first_payment) == Decimal("607.39")


def test_fees() -> None:
    track = make_track(monthly_fee=Decimal(10), one_time_fee=Decimal(300))
    result = schedule(track, flat("7.75", 48), ZEROS[:48])
    assert {cents(row.payment) for row in result.rows} == {Decimal("617.39")}
    assert cents(result.total_paid) == Decimal("29154.89") + 480 + 300


def test_rates_length_must_match_term() -> None:
    with pytest.raises(ValueError, match="annual_rates"):
        schedule(make_track(), flat("7.75", 47), ZEROS[:48])


def test_inflation_length_must_match_term_for_linked_track() -> None:
    with pytest.raises(ValueError, match="monthly_inflation"):
        schedule(make_track(cpi_linked=True), flat("7.75", 48), ZEROS[:47])


def test_a_first_period_counted_in_days_charges_month_1_interest_by_the_day() -> None:
    # A pension fund's letter: 45,000 ₪ at 6.25% over 54 months of equal principal, paid out 25
    # days before the first payment, whose interest is 192.64 ₪ of a payment of 1,025.97 ₪.
    track = make_track(
        principal=Decimal(45000),
        term_months=54,
        annual_rate=Decimal("6.25"),
        method="equal_principal",
        first_period_days=25,
    )
    first, second, *_ = schedule(track, flat("6.25", 54), ZEROS[:54]).rows
    assert cents(first.interest) == Decimal("192.64")
    assert cents(first.payment) == Decimal("1025.97")
    assert cents(first.balance) == Decimal("44166.67")
    assert cents(second.interest) == Decimal("230.03")


def test_a_first_period_in_days_repays_the_principal_a_whole_month_would() -> None:
    whole = schedule(make_track(), flat("7.75", 48), ZEROS[:48])
    short = schedule(make_track(first_period_days=10), flat("7.75", 48), ZEROS[:48])
    assert [row.balance for row in short.rows] == [row.balance for row in whole.rows]
    assert short.rows[0].interest == Decimal(25000) * Decimal("7.75") * 10 / 36500
    assert short.rows[0].payment == whole.rows[0].principal + short.rows[0].interest
    assert short.rows[1:] == whole.rows[1:]


def test_a_grace_month_counted_in_days_pays_its_interest_alone() -> None:
    track = make_track(grace_months=3, first_period_days=10)
    first = schedule(track, flat("7.75", 48), ZEROS[:48]).rows[0]
    assert first.payment == first.interest == Decimal(25000) * Decimal("7.75") * 10 / 36500
