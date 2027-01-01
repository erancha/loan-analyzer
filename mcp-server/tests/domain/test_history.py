"""simulate() prices a track on the base path and replays it over each historical window, reporting
the worst one; price() and resolved() price a scenario the person names."""

import dataclasses
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

import pytest

from loan_engine.domain.assumptions import HISTORY_MONTHS, LONG_TERM_WINDOWS, PRIME_MARGIN
from loan_engine.domain.history import (
    MarketHistory,
    NoHistoryWindowError,
    price,
    price_on_steps,
    rate_today,
    repay_early,
    resolved,
    simulate,
)
from loan_engine.domain.models import DEFAULT_SCENARIO, PrimeStep, Scenario, Track
from loan_engine.domain.schedule import Schedule, schedule

SPREAD = Decimal("1.0")
BASE_MONTHLY_INFLATION = (1 + DEFAULT_SCENARIO.cpi_per_year / 100) ** (Decimal(1) / 12) - 1


def make_track(**overrides: object) -> Track:
    fields: dict[str, object] = {
        "principal": Decimal(25000),
        "term_months": 6,
        "rate_kind": "prime",
        "prime_spread": SPREAD,
        "cpi_linked": False,
        "method": "spitzer",
    }
    return Track(**{**fields, **overrides})  # type: ignore[arg-type]


def make_history(
    boi: Sequence[str],
    inflation: Sequence[str] | None = None,
    current: str = "3.25",
    start: date = date(2000, 1, 1),
) -> MarketHistory:
    months = tuple(
        date(start.year + (start.month - 1 + i) // 12, (start.month - 1 + i) % 12 + 1, 1)
        for i in range(len(boi))
    )
    return MarketHistory(
        months=months,
        boi_rate=tuple(Decimal(v) for v in boi),
        monthly_inflation=tuple(Decimal(v) for v in inflation or ["0"] * len(boi)),
        current_boi_rate=Decimal(current),
        rate_as_of=date(2026, 10, 20),
        cpi_as_of=date(2026, 9, 1),
        consumer_rate=Decimal("7.9"),
        consumer_rate_month=date(2026, 8, 1),
        consumer_month_prime=Decimal("5.0"),
        mortgage_fixed_rate=Decimal("4.62"),
        mortgage_linked_rate=Decimal("3.29"),
        mortgage_rate_month=date(2026, 8, 1),
    )


def prime_rates(boi_path: Sequence[Decimal]) -> list[Decimal]:
    return [boi + PRIME_MARGIN + SPREAD for boi in boi_path]


def replay_rates(history: MarketHistory, s: int, n: int) -> list[Decimal]:
    boi = history.boi_rate
    return prime_rates([history.current_boi_rate + boi[s + k] - boi[s] for k in range(n)])


def test_a_mortgage_track_is_not_replayed() -> None:
    track = make_track(mortgage=True)
    history = make_history(["1", "2", "3", "4", "5", "6", "7"])
    outcome = simulate(track, history)
    assert simulate(make_track(), history).worst is not None
    assert outcome.worst is None
    assert outcome.max_payment_range is None
    assert outcome.total_paid_range is None
    assert outcome.windows == 0
    assert outcome.base == simulate(make_track(), history).base


def test_fixed_unlinked_has_no_risk() -> None:
    track = make_track(rate_kind="fixed", annual_rate=Decimal("7.75"), prime_spread=None)
    outcome = simulate(track, make_history(["1", "2", "3", "4", "5", "6", "7"]))
    assert outcome.worst is None
    assert outcome.max_payment_range is None
    assert outcome.total_paid_range is None
    assert outcome.windows == 0
    assert outcome.base == schedule(track, [Decimal("7.75")] * 6, [BASE_MONTHLY_INFLATION] * 6)


def test_prime_base_path_holds_todays_prime() -> None:
    track = make_track()
    outcome = simulate(track, make_history(["1"] * 6))
    expected = schedule(track, prime_rates([Decimal("3.25")] * 6), [Decimal(0)] * 6)
    assert outcome.base.rows == expected.rows


def test_prime_replays_changes_not_levels() -> None:
    rise = [Decimal("0.1") + Decimal("4.65") * i / 14 for i in range(15)]
    history = make_history([str(v) for v in rise] + ["4.75"] * 5)
    track = make_track(term_months=15)
    outcome = simulate(track, history)
    assert outcome.worst is not None
    assert outcome.worst.start == date(2000, 1, 1)
    assert outcome.worst.end == date(2001, 3, 1)
    by_changes = schedule(track, replay_rates(history, 0, 15), [Decimal(0)] * 15)
    assert by_changes.rows[-1].annual_rate == (
        Decimal("3.25") + Decimal("4.65") + PRIME_MARGIN + SPREAD
    )
    assert outcome.worst.max_payment == by_changes.max_payment
    assert outcome.worst.total_paid == by_changes.total_paid
    by_levels = schedule(track, prime_rates(rise), [Decimal(0)] * 15)
    assert outcome.worst.max_payment != by_levels.max_payment


def test_rate_floor() -> None:
    history = make_history(["5", "4", "3", "2", "1", "0"], current="1")
    track = make_track()
    outcome = simulate(track, history)
    floored = prime_rates([Decimal(v) for v in ["1", "0", "0", "0", "0", "0"]])
    expected = schedule(track, floored, [Decimal(0)] * 6)
    assert outcome.worst is not None
    assert outcome.worst.total_paid == expected.total_paid


def test_rate_today_is_the_first_month_rate_of_the_base_path() -> None:
    history = make_history(["1"] * 6)
    assert rate_today(make_track(), history) == Decimal("3.25") + PRIME_MARGIN + SPREAD
    fixed = make_track(rate_kind="fixed", annual_rate=Decimal(4), prime_spread=None)
    assert rate_today(fixed, history) == Decimal(4)
    for track in (make_track(), fixed):
        assert rate_today(track, history) == simulate(track, history).base.rows[0].annual_rate


def test_worst_is_highest_peak_payment() -> None:
    # Window 0 has the highest total (an early, lasting rise); window 2 has the highest payment
    # (a late spike).
    history = make_history(["1", "2", "2", "2", "2", "2", "2", "12"], current="3")
    outcome = simulate(make_track(), history)
    assert outcome.windows == 3
    assert outcome.worst is not None
    assert outcome.max_payment_range is not None and outcome.total_paid_range is not None
    assert outcome.worst.start == date(2000, 3, 1)
    assert outcome.worst.max_payment == outcome.max_payment_range[1]
    assert outcome.worst.total_paid < outcome.total_paid_range[1]


def test_peak_payment_excludes_balloon_clearance() -> None:
    # Window 0 has the higher recurring payment (a rate rise); window 1 has the higher last-month
    # payment (5% inflation indexes the balloon just before it is cleared).
    inflation = ["0", "0", "0", "0", "0", "0", "0.05"]
    history = make_history(["1", "5", "5", "5", "5", "5", "5"], inflation, current="3")
    track = make_track(cpi_linked=True, method="balloon", balloon_amount=Decimal(20000))
    first, second = (
        schedule(track, replay_rates(history, s, 6), [Decimal(v) for v in inflation[s : s + 6]])
        for s in range(2)
    )
    assert first.rows[-1].payment < second.rows[-1].payment
    outcome = simulate(track, history)
    assert outcome.worst is not None
    assert outcome.worst.start == date(2000, 1, 1)
    assert outcome.worst.max_payment == first.max_payment
    assert outcome.worst.balloon_due == first.balloon_due
    assert outcome.max_payment_range == (second.max_payment, first.max_payment)
    assert second.balloon_due is not None and second.balloon_due > 20000


def test_worst_is_earliest_on_tie() -> None:
    outcome = simulate(make_track(), make_history(["2"] * 8))
    assert outcome.windows == 3
    assert outcome.worst is not None
    assert outcome.worst.start == date(2000, 1, 1)


def test_linked_uses_window_inflation() -> None:
    inflation = ["0.001", "0.002", "0", "0.001", "0", "0.003", "0.05"]
    track = make_track(
        rate_kind="fixed", annual_rate=Decimal(5), prime_spread=None, cpi_linked=True
    )
    flat_boi = simulate(track, make_history(["1"] * 7, inflation))
    moving_boi = simulate(track, make_history(["1", "2", "3", "4", "5", "6", "9"], inflation))
    assert flat_boi == moving_boi
    expected = schedule(track, [Decimal(5)] * 6, [Decimal(v) for v in inflation[1:]])
    assert flat_boi.worst is not None
    assert flat_boi.worst.start == date(2000, 2, 1)
    assert flat_boi.worst.max_payment == expected.max_payment
    assert flat_boi.worst.total_paid == expected.total_paid
    assert flat_boi.base == schedule(track, [Decimal(5)] * 6, [BASE_MONTHLY_INFLATION] * 6)


def test_prime_and_linked_move_together() -> None:
    boi = ["1", "1.5", "2", "2.5", "3", "3.5"]
    inflation = ["0.01", "0.002", "0.004", "0", "0.003", "0.006"]
    history = make_history(boi, inflation)
    track = make_track(cpi_linked=True)
    outcome = simulate(track, history)
    expected = schedule(track, replay_rates(history, 0, 6), [Decimal(v) for v in inflation])
    assert outcome.windows == 1
    assert outcome.worst is not None
    assert outcome.worst.max_payment == expected.max_payment
    assert outcome.worst.total_paid == expected.total_paid


def test_ranges_span_all_windows() -> None:
    history = make_history(["2", "2.5", "1.5", "3", "2", "4", "1", "2.25", "3.5"])
    track = make_track()
    outcome = simulate(track, history)
    replays: list[Schedule] = [
        schedule(track, replay_rates(history, s, 6), [Decimal(0)] * 6) for s in range(4)
    ]
    assert outcome.windows == 4
    peaks = [r.max_payment for r in replays]
    totals = [r.total_paid for r in replays]
    assert outcome.max_payment_range == (min(peaks), max(peaks))
    assert outcome.total_paid_range == (min(totals), max(totals))


def test_windows_start_within_the_last_history_months() -> None:
    history = make_history(["9", "9"] + ["2"] * HISTORY_MONTHS)
    outcome = simulate(make_track(), history)
    assert outcome.windows == HISTORY_MONTHS - 6 + 1
    assert outcome.worst is not None
    assert outcome.worst.start == history.months[2]


def test_a_term_within_the_ten_years_keeps_its_count_whatever_the_history_holds() -> None:
    history = make_history(["2"] * 240)
    assert simulate(make_track(term_months=48), history).windows == HISTORY_MONTHS - 48 + 1
    assert simulate(make_track(term_months=84), history).windows == LONG_TERM_WINDOWS


@pytest.mark.parametrize("term", [85, 96, 120])
def test_a_longer_term_looks_back_far_enough_for_as_many_windows_as_84_months_has(
    term: int,
) -> None:
    history = make_history(["9"] * 100 + ["2"] * 140)
    outcome = simulate(make_track(term_months=term), history)
    assert outcome.windows == LONG_TERM_WINDOWS
    assert outcome.worst is not None
    assert outcome.worst.start >= history.months[240 - (term + LONG_TERM_WINDOWS - 1)]


def test_a_long_term_with_too_little_history_names_its_own_lookback() -> None:
    with pytest.raises(NoHistoryWindowError, match=r"120 months.*100 months.*last 156 months"):
        simulate(make_track(term_months=120), make_history(["2"] * 100))


def test_term_longer_than_history_raises() -> None:
    with pytest.raises(NoHistoryWindowError, match=r"6 months.*5 months.*last 120 months"):
        simulate(make_track(), make_history(["2"] * 5))


def test_history_months_must_be_consecutive() -> None:
    history = make_history(["1", "2", "3"])
    months = (history.months[0], history.months[1], date(2000, 4, 1))
    with pytest.raises(ValueError, match="2000-02 is followed by 2000-04"):
        dataclasses.replace(history, months=months)


def monthly(cpi_per_year: str) -> Decimal:
    return (1 + Decimal(cpi_per_year) / 100) ** (Decimal(1) / 12) - 1


def test_the_base_path_is_the_default_scenario() -> None:
    history = make_history(["1"] * 6)
    for track in (make_track(), make_track(cpi_linked=True)):
        assert simulate(track, history).base == price(track, history, DEFAULT_SCENARIO)


def test_a_scenario_indexes_a_linked_track_by_its_yearly_cpi_rise() -> None:
    track = make_track(
        rate_kind="fixed", annual_rate=Decimal(3), prime_spread=None, cpi_linked=True
    )
    priced = price(track, make_history(["1"] * 6), Scenario(cpi_per_year=Decimal(5)))
    assert priced == schedule(track, [Decimal(3)] * 6, [monthly("5")] * 6)


def test_a_scenario_raises_prime_by_a_twelfth_of_its_yearly_rise_each_month() -> None:
    track = make_track()
    priced = price(track, make_history(["1"] * 6), Scenario(prime_per_year=Decimal("1.2")))
    steps = [Decimal("3.25") + Decimal("0.1") * k for k in range(6)]
    assert priced == schedule(track, prime_rates(steps), [monthly("2.0")] * 6)


def test_a_falling_prime_scenario_stops_at_the_rate_floor() -> None:
    track = make_track()
    priced = price(track, make_history(["1"] * 6, current="0.5"), Scenario(prime_per_year=-5))
    assert priced.rows[-1].annual_rate == PRIME_MARGIN + SPREAD


def step(from_month: int, points: str) -> PrimeStep:
    return PrimeStep(from_month=from_month, points=Decimal(points))


def test_prime_steps_hold_each_change_from_its_month_to_the_loans_end() -> None:
    track = make_track()
    priced = price_on_steps(track, make_history(["1"] * 6), [step(5, "-0.25"), step(3, "-0.25")])
    path = [Decimal("3.25")] * 2 + [Decimal(3)] * 2 + [Decimal("2.75")] * 2
    assert priced == schedule(track, prime_rates(path), [BASE_MONTHLY_INFLATION] * 6)


def test_the_payment_from_a_step_repays_the_balance_left_at_the_new_rate() -> None:
    track = make_track(principal=Decimal(12000), term_months=12)
    history = make_history(["1"] * 12)

    priced = price_on_steps(track, history, [step(7, "-0.5")])

    assert priced.rows[:6] == price(track, history, DEFAULT_SCENARIO).rows[:6]
    # Six payments are left from month 7, at 2.75 + PRIME_MARGIN + SPREAD percent a year.
    monthly_rate = (Decimal("2.75") + PRIME_MARGIN + SPREAD) / 1200
    growth = (1 + monthly_rate) ** 6
    payment = priced.rows[5].balance * monthly_rate / (1 - 1 / growth)
    assert [row.payment for row in priced.rows[6:11]] == pytest.approx([payment] * 5)
    assert priced.rows[6].payment == payment
    assert priced.rows[-1].balance == 0


def test_prime_steps_stop_at_the_rate_floor_and_leave_a_fixed_track_as_it_is() -> None:
    history = make_history(["1"] * 6, current="0.5")
    falling = price_on_steps(make_track(), history, [step(2, "-5")])
    assert falling.rows[1].annual_rate == PRIME_MARGIN + SPREAD
    fixed = make_track(rate_kind="fixed", annual_rate=Decimal(6), prime_spread=None)
    assert price_on_steps(fixed, history, [step(2, "-5")]) == price(
        fixed, history, DEFAULT_SCENARIO
    )


def test_a_prime_step_past_the_tracks_last_month_is_refused() -> None:
    with pytest.raises(ValueError, match="from_month 7"):
        price_on_steps(make_track(), make_history(["1"] * 6), [step(7, "1")])


def test_the_payments_ahead_with_no_repayment_are_the_tracks_own() -> None:
    track = make_track(principal=Decimal(12000), term_months=12)
    history = make_history(["1"] * 12)
    whole = price(track, history, DEFAULT_SCENARIO)

    repaid = repay_early(track, history, 4, Decimal(3000))

    assert repaid.balance == whole.rows[3].balance
    assert [row.payment for row in repaid.unchanged.rows] == pytest.approx(
        [row.payment for row in whole.rows[4:]]
    )


def test_an_early_repayment_lowers_the_payment_or_shortens_the_loan() -> None:
    track = make_track(principal=Decimal(60000), term_months=36)
    history = make_history(["1"] * 36)

    repaid = repay_early(track, history, 6, Decimal(10000))

    kept = repaid.unchanged.first_payment
    assert len(repaid.lower_payment.rows) == 30
    assert repaid.lower_payment.first_payment == pytest.approx(
        kept * (repaid.balance - 10000) / repaid.balance
    )
    months = len(repaid.shorter_term.rows)
    assert months < 30
    assert repaid.shorter_term.first_payment <= kept
    # One month fewer would take a payment above the one paid today.
    shorter = make_track(principal=repaid.balance - 10000, term_months=months - 1)
    assert price(shorter, history, DEFAULT_SCENARIO).first_payment > kept
    assert repaid.shorter_term.total_paid < repaid.lower_payment.total_paid


def test_a_repayment_before_the_first_payment_keeps_its_period_in_days() -> None:
    track = make_track(term_months=12, first_period_days=45, one_time_fee=Decimal(200))
    history = make_history(["1"] * 12)

    repaid = repay_early(track, history, 0, Decimal(5000))

    assert repaid.balance == track.principal
    whole = price(track, history, DEFAULT_SCENARIO)
    assert repaid.unchanged.rows == whole.rows
    assert repaid.unchanged.one_time_fee == 0
    lower = track.model_copy(update={"principal": Decimal(20000), "one_time_fee": Decimal(0)})
    assert repaid.lower_payment == price(lower, history, DEFAULT_SCENARIO)


def test_an_early_repayment_a_track_cannot_take_is_refused() -> None:
    history = make_history(["1"] * 6)
    with pytest.raises(ValueError, match="the track owes"):
        repay_early(make_track(), history, 0, Decimal(25000))
    with pytest.raises(ValueError, match="payments_made is 6"):
        repay_early(make_track(), history, 6, Decimal(100))
    balloon = make_track(method="balloon", balloon_amount=Decimal(10000))
    with pytest.raises(ValueError, match="no balloon"):
        repay_early(balloon, history, 0, Decimal(100))


def test_a_cpi_like_the_last_years_is_its_compounded_yearly_rise_over_them() -> None:
    inflation = ["0.01"] * 12 + ["0.02"] * 12
    history = make_history(["1"] * 24, inflation)
    scenario = resolved(Scenario(cpi_like_last_years=2), history)
    yearly = ((Decimal("1.01") ** 12 * Decimal("1.02") ** 12) ** (Decimal(1) / 2) - 1) * 100
    assert scenario.cpi_per_year == yearly.quantize(Decimal("0.01"))
    assert scenario.cpi_like_last_years == 2


def test_a_prime_like_the_last_years_is_its_average_yearly_change_over_them() -> None:
    history = make_history(["1"] + ["2"] * 11 + ["4"] * 13, current="4")
    scenario = resolved(Scenario(prime_like_last_years=2), history)
    assert scenario.prime_per_year == Decimal("1.50")


def test_more_years_than_the_history_holds_are_refused() -> None:
    with pytest.raises(NoHistoryWindowError, match="2 years"):
        resolved(Scenario(cpi_like_last_years=2), make_history(["1"] * 12))
