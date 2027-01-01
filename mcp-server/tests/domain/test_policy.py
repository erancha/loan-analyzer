"""The typical tracks are priced from the published average rate; the term and loan searches keep
payments within a ceiling or under a limit; an unlinked rate is set against the average."""

import dataclasses
from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest

from loan_engine.domain.assumptions import LOAN_STEP, PENSION_FUND_RATE, SIMILAR_RATE_POINTS
from loan_engine.domain.history import MarketHistory, simulate
from loan_engine.domain.limits import MAX_MORTGAGE_TERM, MAX_TERM
from loan_engine.domain.models import PlanRates, Track
from loan_engine.domain.policy import (
    MarketAverage,
    largest_comfortable_loan,
    lender_tracks,
    market_average,
    planned_first_payment,
    planned_term,
    planned_tracks,
    proposed_offer_term,
    proposed_term,
    rate_against_market,
    shortest_comfortable_offer_term,
    shortest_comfortable_term,
    suggest_tracks,
)

CENT = Decimal("0.01")


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def test_suggest_tracks_from_published_average() -> None:
    history = MarketHistory(
        months=(),
        boi_rate=(),
        monthly_inflation=(),
        current_boi_rate=Decimal("4.5"),
        rate_as_of=date(2026, 10, 20),
        cpi_as_of=date(2026, 9, 1),
        consumer_rate=Decimal("7.9"),
        consumer_rate_month=date(2026, 8, 1),
        consumer_month_prime=Decimal("5.0"),
        mortgage_fixed_rate=Decimal("4.62"),
        mortgage_linked_rate=Decimal("3.29"),
        mortgage_rate_month=date(2026, 8, 1),
    )
    fixed, prime, pension = suggest_tracks(Decimal(31000), 48, history)
    assert (fixed.rate_kind, fixed.annual_rate, fixed.prime_spread) == (
        "fixed",
        Decimal("7.9"),
        None,
    )
    assert (prime.rate_kind, prime.annual_rate, prime.prime_spread) == (
        "prime",
        None,
        Decimal("2.9"),
    )
    assert (pension.rate_kind, pension.annual_rate, pension.cpi_linked) == (
        "fixed",
        PENSION_FUND_RATE,
        True,
    )
    assert not fixed.cpi_linked and not prime.cpi_linked
    assert lender_tracks(Decimal(31000), 48, history) == [fixed, prime]
    for track in (fixed, prime, pension):
        assert (track.principal, track.term_months) == (31000, 48)
        assert track.method == "spitzer"
        assert track.one_time_fee == 0 and track.monthly_fee == 0


def ten_years(boi: list[Decimal]) -> MarketHistory:
    """120 months of the given Bank of Israel rates, today's rate 3.5, so the suggested prime
    track starts at 7.9%, like the fixed one."""
    return MarketHistory(
        months=tuple(date(2010 + i // 12, i % 12 + 1, 1) for i in range(120)),
        boi_rate=tuple(boi),
        monthly_inflation=(Decimal(0),) * 120,
        current_boi_rate=Decimal("3.5"),
        rate_as_of=date(2026, 10, 20),
        cpi_as_of=date(2026, 9, 1),
        consumer_rate=Decimal("7.9"),
        consumer_rate_month=date(2026, 8, 1),
        consumer_month_prime=Decimal("5.0"),
        mortgage_fixed_rate=Decimal("4.62"),
        mortgage_linked_rate=Decimal("3.29"),
        mortgage_rate_month=date(2026, 8, 1),
    )


FLAT = ten_years([Decimal("3.5")] * 120)


def _peak(principal: Decimal, term: int, history: MarketHistory) -> Decimal:
    """The higher of the lender tracks' highest payments in today's calculation."""
    return max(
        simulate(t, history).base.max_payment for t in lender_tracks(principal, term, history)
    )


def test_the_shortest_term_keeps_todays_highest_payment_within_the_ceiling() -> None:
    rising = ten_years([Decimal(i) / 4 for i in range(120)])
    ceiling = Decimal(1600)
    term = shortest_comfortable_term(Decimal(31000), ceiling, rising)

    assert term is not None
    assert _peak(Decimal(31000), term, rising) <= ceiling
    assert _peak(Decimal(31000), term - 6, rising) > ceiling


def test_a_term_fits_a_ceiling_its_payment_passes_by_less_than_shows_in_whole_shekels() -> None:
    principal = Decimal(31000)
    term, peak = next(
        (term, peak)
        for term in range(12, MAX_TERM + 1, 6)
        if 0 < (peak := _peak(principal, term, FLAT)) % 1 < Decimal("0.5")
    )

    assert shortest_comfortable_term(principal, peak // 1, FLAT) == term


def test_a_loan_fits_a_ceiling_its_payment_passes_by_less_than_shows_in_whole_shekels() -> None:
    def lowest_peak(loan: Decimal) -> Decimal:
        return min(simulate(t, FLAT).base.max_payment for t in lender_tracks(loan, 60, FLAT))

    loan, peak = next(
        (loan, peak)
        for thousands in range(20, 200)
        if 0 < (peak := lowest_peak(loan := Decimal(thousands * LOAN_STEP))) % 1 < Decimal("0.5")
    )

    assert largest_comfortable_loan(peak // 1, 60, FLAT) == loan


def test_any_track_takes_the_first_term_where_one_track_fits() -> None:
    # Prime has risen since the month of the published average, so the prime track costs more
    # today than the fixed one.
    dearer_prime = replace(FLAT, current_boi_rate=Decimal("6.5"))
    principal, ceiling = Decimal(50000), Decimal(1000)

    every = shortest_comfortable_term(principal, ceiling, dearer_prime)
    one = shortest_comfortable_term(principal, ceiling, dearer_prime, any_track=True)

    assert every is not None and one is not None
    assert one < every


def test_no_term_fits_a_ceiling_too_low_for_the_loan() -> None:
    assert shortest_comfortable_term(Decimal(31000), Decimal(300), FLAT) is None


def test_the_largest_loan_fits_at_the_given_term() -> None:
    rising = ten_years([Decimal(i) / 4 for i in range(120)])
    ceiling = Decimal(2000)
    largest = largest_comfortable_loan(ceiling, 60, rising)

    assert largest is not None and largest % LOAN_STEP == 0
    assert _fits_on_one_track(largest, ceiling, 60, rising)
    assert not _fits_on_one_track(largest + LOAN_STEP, ceiling, 60, rising)


def _fits_on_one_track(
    principal: Decimal, ceiling: Decimal, term: int, history: MarketHistory
) -> bool:
    return any(
        simulate(t, history).base.max_payment <= ceiling
        for t in lender_tracks(principal, term, history)
    )


def test_the_searches_leave_out_the_pension_fund_example() -> None:
    # At a 12% bank average the pension fund's 4% fits 800 a month, in its worst historical
    # window, from 42 months; the lenders' tracks from 54.
    dear = dataclasses.replace(FLAT, consumer_rate=Decimal(12))
    principal, ceiling = Decimal(31000), Decimal(800)
    worst = simulate(suggest_tracks(principal, 42, dear)[-1], dear).worst
    assert worst is not None and worst.max_payment <= ceiling
    assert _peak(principal, 54, dear) <= ceiling < _peak(principal, 48, dear)

    assert shortest_comfortable_term(principal, ceiling, dear, any_track=True) == 54
    assert largest_comfortable_loan(ceiling, 48, dear) == 30000


def test_a_ceiling_below_the_smallest_loan_carries_none() -> None:
    assert largest_comfortable_loan(Decimal(100), 60, FLAT) is None


def test_max_term_is_120() -> None:
    assert MAX_TERM == 120


def _offer(term_months: int) -> Track:
    return Track(
        principal=Decimal(32000),
        term_months=term_months,
        rate_kind="fixed",
        annual_rate=Decimal("5.25"),
        cpi_linked=False,
        method="spitzer",
    )


def test_an_offer_up_to_a_long_term_takes_the_shortest_comfortable_term() -> None:
    # 32,000 at 5.25% over 24 months is 1,407 a month, within 1,500; 18 months is 1,853.
    assert shortest_comfortable_offer_term(_offer(84), Decimal(1500), FLAT) == 24


def test_an_offer_also_tries_its_own_maximum_between_the_steps() -> None:
    # 22 months is 1,529 a month, within 1,600; the steps below it reach only 18.
    assert shortest_comfortable_offer_term(_offer(22), Decimal(1600), FLAT) == 22


def test_no_term_of_an_offer_fits_a_ceiling_too_low_for_it() -> None:
    assert shortest_comfortable_offer_term(_offer(84), Decimal(300), FLAT) is None


def test_a_rate_rise_in_history_leaves_the_term_as_it_is() -> None:
    """The worst historical window informs the person and decides nothing."""
    rising = ten_years([Decimal(i) / 4 for i in range(120)])
    flat_term = shortest_comfortable_term(Decimal(31000), Decimal(1000), FLAT)
    rising_term = shortest_comfortable_term(Decimal(31000), Decimal(1000), rising)
    assert flat_term is not None
    assert rising_term == flat_term


def _first_payment(principal: Decimal, term: int, history: MarketHistory) -> Decimal:
    return max(
        simulate(t, history).base.first_payment for t in lender_tracks(principal, term, history)
    )


def test_the_proposed_term_is_the_first_under_the_limit() -> None:
    principal, limit = Decimal(31000), Decimal(1000)
    term = proposed_term(principal, limit, FLAT)

    assert _first_payment(principal, term, FLAT) < limit
    assert _first_payment(principal, term - 6, FLAT) >= limit


def test_no_term_under_the_limit_proposes_the_longest() -> None:
    assert proposed_term(Decimal(200000), Decimal(500), FLAT) == MAX_TERM


def test_a_mortgage_is_proposed_a_term_past_a_consumer_loans_longest() -> None:
    principal, limit = Decimal(200000), Decimal(2000)
    term = proposed_term(principal, limit, FLAT, mortgage=True)

    assert proposed_term(principal, limit, FLAT) == MAX_TERM
    assert MAX_TERM < term < MAX_MORTGAGE_TERM
    assert all(track.mortgage for track in lender_tracks(principal, term, FLAT, mortgage=True))
    assert proposed_term(principal, Decimal(100), FLAT, mortgage=True) == MAX_MORTGAGE_TERM


def test_a_mortgage_is_suggested_fixed_tracks_at_the_mortgage_averages() -> None:
    fixed, linked = suggest_tracks(Decimal(200000), 240, FLAT, mortgage=True)

    assert [fixed] == lender_tracks(Decimal(200000), 240, FLAT, mortgage=True)
    assert (fixed.rate_kind, fixed.annual_rate, fixed.cpi_linked) == (
        "fixed",
        Decimal("4.62"),
        False,
    )
    assert (linked.rate_kind, linked.annual_rate, linked.cpi_linked) == (
        "fixed",
        Decimal("3.29"),
        True,
    )
    assert fixed.mortgage and linked.mortgage
    assert [rate_against_market(track, FLAT) for track in (fixed, linked)] == ["similar"] * 2


def test_a_mortgage_track_is_set_against_the_average_of_its_kind() -> None:
    mortgage = {"mortgage": True, "term_months": 240, "rate_kind": "fixed"}
    assert _priced_against(FLAT, **mortgage, annual_rate=Decimal("4.88")) == "above"
    assert _priced_against(FLAT, **mortgage, annual_rate=Decimal("4.3")) == "below"
    # A linked track is set against the linked average of 3.29, which the unlinked one is not.
    linked = {**mortgage, "cpi_linked": True}
    assert _priced_against(FLAT, **linked, annual_rate=Decimal("3.6")) == "above"
    assert _priced_against(FLAT, **linked, annual_rate=Decimal("3.3")) == "similar"


_MORTGAGE_PRIME = {"mortgage": True, "term_months": 240, "rate_kind": "prime"}


def test_a_mortgage_prime_track_has_no_average_until_a_margin_is_entered() -> None:
    assert _priced_against(FLAT, **_MORTGAGE_PRIME, prime_spread=Decimal(-1)) is None
    track = Track(**_track_fields(**_MORTGAGE_PRIME, prime_spread=Decimal(-1)))
    assert market_average(track, FLAT) is None


def test_a_mortgage_prime_track_is_set_against_prime_plus_the_entered_margin() -> None:
    entered = dataclasses.replace(
        FLAT,
        mortgage_prime_margin=Decimal("-0.59"),
        mortgage_prime_margin_month=date(2026, 9, 1),
    )
    # Prime today is 5.0, so the average prime track charges 4.41.
    track = Track(**_track_fields(**_MORTGAGE_PRIME, prime_spread=Decimal("0.5")))
    assert market_average(track, entered) == MarketAverage(Decimal("4.41"), date(2026, 9, 1))
    assert _priced_against(entered, **_MORTGAGE_PRIME, prime_spread=Decimal("0.5")) == "above"
    assert _priced_against(entered, **_MORTGAGE_PRIME, prime_spread=Decimal("-0.5")) == "similar"
    assert _priced_against(entered, **_MORTGAGE_PRIME, prime_spread=Decimal(-1)) == "below"
    # The entered margin is of unlinked prime tracks, so a linked one is set against nothing.
    linked = {**_MORTGAGE_PRIME, "cpi_linked": True, "prime_spread": Decimal("0.5")}
    assert _priced_against(entered, **linked) is None


def test_an_offer_proposes_its_own_maximum_when_nothing_is_under_the_limit() -> None:
    assert proposed_offer_term(_offer(22), Decimal(300), FLAT) == 22


def test_an_offer_proposes_the_first_term_under_the_limit() -> None:
    assert proposed_offer_term(_offer(84), Decimal(1500), FLAT) == 24


def _grace_offer() -> Track:
    return _offer(60).model_copy(update={"grace_months": 12})


def test_offer_term_search_skips_terms_within_the_grace_period() -> None:
    # A ceiling and a limit every term passes: the first term past the 12 months of grace.
    assert shortest_comfortable_offer_term(_grace_offer(), Decimal(100_000), FLAT) == 18
    assert proposed_offer_term(_grace_offer(), Decimal(100_000), FLAT) == 18


def test_offer_term_search_judges_a_ceiling_by_the_payment_after_grace() -> None:
    # The grace payment is 140 at every term; after it, 24 months of repayment (term 36) are
    # 1,407 a month and 18 are 1,853, so a ceiling of 1,500 takes the 36-month term.
    assert shortest_comfortable_offer_term(_grace_offer(), Decimal(1500), FLAT) == 36


def test_proposed_offer_term_reads_the_payment_after_grace() -> None:
    # The grace payment is 140 at every term; after it, 24 months of repayment are 1,407 a month
    # and 18 are 1,853, so a limit of 1,500 takes the 36-month term.
    assert proposed_offer_term(_grace_offer(), Decimal(1500), FLAT) == 36


def _track_fields(**track: object) -> dict[str, Any]:
    return {
        "principal": Decimal(45000),
        "term_months": 60,
        "cpi_linked": False,
        "method": "spitzer",
        **track,
    }


def _priced_against(history: MarketHistory, **track: object) -> str | None:
    return rate_against_market(Track(**_track_fields(**track)), history)


def test_an_unlinked_rate_is_set_against_the_average_consumer_rate() -> None:
    history = dataclasses.replace(FLAT, current_boi_rate=Decimal("3.25"))
    assert SIMILAR_RATE_POINTS == Decimal("0.25")
    # Prime today is 4.75, so prime + 6 charges 10.75, above the average of 7.9.
    assert _priced_against(history, rate_kind="prime", prime_spread=Decimal(6)) == "above"
    assert _priced_against(history, rate_kind="fixed", annual_rate=Decimal("6.9")) == "below"
    for rate in ("7.65", "7.9", "8.15"):
        assert _priced_against(history, rate_kind="fixed", annual_rate=Decimal(rate)) == "similar"
    assert _priced_against(history, rate_kind="fixed", annual_rate=Decimal("8.16")) == "above"
    assert _priced_against(history, rate_kind="fixed", annual_rate=Decimal("7.64")) == "below"


def test_a_linked_rate_is_not_set_against_the_unlinked_average() -> None:
    history = FLAT
    linked = {"rate_kind": "fixed", "annual_rate": Decimal(4), "cpi_linked": True}
    assert _priced_against(history, **linked) is None


def _changing(**fields: object) -> Track:
    return Track(
        **_track_fields(
            mortgage=True,
            principal=Decimal(900000),
            term_months=240,
            rate_kind="fixed",
            annual_rate=Decimal("4.27"),
            rate_changes_after_months=60,
            **fields,
        )
    )


def test_a_linked_track_whose_rate_changes_is_set_against_the_average_of_its_kind() -> None:
    history = dataclasses.replace(FLAT, mortgage_linked_changing_rate=Decimal("3.19"))
    changing = _changing(cpi_linked=True)

    assert market_average(changing, history) == MarketAverage(
        Decimal("3.19"), history.mortgage_rate_month
    )
    assert rate_against_market(changing, history) == "above"


def test_a_track_whose_rate_changes_has_no_average_unlinked_or_before_one_is_fetched() -> None:
    history = dataclasses.replace(FLAT, mortgage_linked_changing_rate=Decimal("3.19"))

    assert market_average(_changing(), history) is None
    assert rate_against_market(_changing(), history) is None
    assert market_average(_changing(cpi_linked=True), FLAT) is None


def test_a_planned_mortgage_splits_the_amount_into_three_tracks_that_sum_to_it() -> None:
    fixed, prime, linked = planned_tracks(Decimal(901001), Decimal("33.33"), 240, FLAT)

    assert [track.principal for track in (fixed, prime, linked)] == [
        Decimal(300349),
        Decimal(300303),
        Decimal(300349),
    ]
    assert (fixed.rate_kind, fixed.annual_rate, fixed.cpi_linked) == (
        "fixed",
        Decimal("4.62"),
        False,
    )
    assert (prime.rate_kind, prime.cpi_linked) == ("prime", False)
    assert (linked.rate_kind, linked.annual_rate, linked.cpi_linked) == (
        "fixed",
        Decimal("3.29"),
        True,
    )
    assert all(
        t.mortgage and t.term_months == 240 and t.method == "spitzer"
        for t in (fixed, prime, linked)
    )


def test_a_planned_mortgage_with_no_prime_share_has_two_fixed_tracks() -> None:
    fixed, linked = planned_tracks(Decimal(900000), Decimal(0), 240, FLAT)

    assert (fixed.principal, linked.principal) == (Decimal(450000), Decimal(450000))
    assert (fixed.cpi_linked, linked.cpi_linked) == (False, True)


def test_the_planned_prime_track_takes_the_entered_margin_and_plain_prime_without_one() -> None:
    entered = dataclasses.replace(
        FLAT,
        mortgage_prime_margin=Decimal("-0.59"),
        mortgage_prime_margin_month=date(2026, 9, 1),
    )

    assert planned_tracks(Decimal(900000), Decimal(30), 240, entered)[1].prime_spread == Decimal(
        "-0.59"
    )
    assert planned_tracks(Decimal(900000), Decimal(30), 240, FLAT)[1].prime_spread == Decimal(0)


def test_a_planned_track_under_the_smallest_mortgage_track_is_refused() -> None:
    with pytest.raises(ValueError, match="prime track of 500 ₪"):
        planned_tracks(Decimal(100000), Decimal("0.5"), 240, FLAT)


def test_a_planned_term_is_the_shortest_whose_first_payments_together_fit_the_ceiling() -> None:
    principal, share, ceiling = Decimal(900000), Decimal("33.33"), Decimal(6000)
    term = planned_term(principal, share, ceiling, FLAT)

    def first(months: int) -> Decimal:
        return planned_first_payment(planned_tracks(principal, share, months, FLAT), FLAT)

    assert term % 6 == 0 and term < MAX_MORTGAGE_TERM
    assert first(term) <= ceiling < first(term - 6)


def test_a_planned_term_holds_the_first_payment_not_the_linked_tracks_later_ones() -> None:
    principal, share, ceiling = Decimal(900000), Decimal("33.33"), Decimal(6000)
    tracks = planned_tracks(principal, share, planned_term(principal, share, ceiling, FLAT), FLAT)

    assert sum((simulate(t, FLAT).base.max_payment for t in tracks), Decimal(0)) > ceiling


def test_a_planned_term_takes_a_first_payment_equal_to_the_ceiling() -> None:
    principal, share = Decimal(900000), Decimal("33.33")
    exact = planned_first_payment(planned_tracks(principal, share, 240, FLAT), FLAT)

    assert planned_term(principal, share, exact, FLAT) == 240


def test_a_planned_term_no_ceiling_fits_is_the_longest() -> None:
    assert planned_term(Decimal(900000), Decimal(30), Decimal(1000), FLAT) == MAX_MORTGAGE_TERM


OFFER = PlanRates(
    fixed_rate=Decimal("4.92"), prime_margin=Decimal("-0.29"), linked_rate=Decimal("3.59")
)


def test_planned_tracks_take_offered_rates() -> None:
    fixed, prime, linked = planned_tracks(Decimal(901001), Decimal("33.33"), 360, FLAT, OFFER)

    assert [track.principal for track in (fixed, prime, linked)] == [
        Decimal(300349),
        Decimal(300303),
        Decimal(300349),
    ]
    assert fixed.annual_rate == Decimal("4.92")
    assert prime.prime_spread == Decimal("-0.29")
    assert (linked.annual_rate, linked.cpi_linked) == (Decimal("3.59"), True)


def test_planned_term_searches_at_offered_rates() -> None:
    principal, share = Decimal(1000000), Decimal("33.33")
    at_average = planned_term(principal, share, Decimal(6500), FLAT)
    dearer = PlanRates(
        fixed_rate=Decimal("6.62"), prime_margin=Decimal("1.41"), linked_rate=Decimal("5.29")
    )

    assert planned_term(principal, share, Decimal(6500), FLAT, dearer) > at_average


def test_planned_term_with_offered_rates_over_the_ceiling_runs_the_longest() -> None:
    assert (
        planned_term(Decimal(900000), Decimal(30), Decimal(1000), FLAT, OFFER) == MAX_MORTGAGE_TERM
    )
