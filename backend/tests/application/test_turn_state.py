"""The turn state tells the model, at every call, the check's loan, term, ceiling, finances,
saved offers, awaiting offers and recommendation, the finances an earlier check of the person
holds, the scenarios already shown with the option each found cheapest, and what a steady
payment's certainty costs against an option of its term whose payment moves."""

from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import cast

import pytest

from fakes import (
    NOW,
    PRIME_SIMULATION,
    PRIME_TRACK,
    Clock,
    FakeLoanEngine,
    Ids,
    InMemoryAwaitingOfferRepository,
    InMemoryCheckRepository,
    InMemoryFinancesRepository,
    InMemoryMortgagePlanRepository,
    InMemoryOptionRepository,
    InMemoryRecommendationRepository,
    InMemoryRollingRecommendationRepository,
    InMemoryTakenLoanRepository,
    RecordingSink,
    SnapshotTransaction,
    awaiting_offer,
    engine_fixture,
    new_check,
    track_seed,
)
from loan_agent.adapters.engine_mcp import offer_readings_of
from loan_agent.application.check_tools import ToolDeps, price_text
from loan_agent.application.rolling_tools import RollingTools
from loan_agent.application.turn_state import turn_state
from loan_agent.domain.models import (
    HELD_TERMS,
    AwaitingOffer,
    Finances,
    LoanRequest,
    Option,
    OptionFigures,
    OptionPrice,
    Part,
    Recommendation,
    RollingPlan,
    TakenLoan,
)
from loan_agent.ports.engine import Simulation
from loan_agent.ports.events import OPTION_SAVED, SCENARIO_SHOWN

PERSON = "1001"
SCENARIO_DEFAULTS = {
    "cpi_per_year": "2.0",
    "prime_per_year": "0",
    "cpi_like_last_years": None,
    "prime_like_last_years": None,
}
CHECK = "check-1"
EARLIER_CHECK = "check-0"


@pytest.fixture
async def deps() -> ToolDeps:
    checks = InMemoryCheckRepository()
    await checks.add(new_check(CHECK, PERSON, NOW))
    options, awaiting = InMemoryOptionRepository(), InMemoryAwaitingOfferRepository()
    recommendations, plans = (
        InMemoryRecommendationRepository(),
        InMemoryMortgagePlanRepository(checks),
    )
    rolling_recommendations = InMemoryRollingRecommendationRepository()
    sink = RecordingSink()
    return ToolDeps(
        checks=checks,
        finances=InMemoryFinancesRepository(),
        options=options,
        awaiting=awaiting,
        recommendations=recommendations,
        rolling_recommendations=rolling_recommendations,
        taken=InMemoryTakenLoanRepository(),
        plans=plans,
        engine=FakeLoanEngine(),
        sink=sink,
        transaction=SnapshotTransaction(
            checks, options, awaiting, recommendations, rolling_recommendations, plans, sink
        ),
        clock=Clock(),
        new_id=Ids("option"),
    )


async def add_two_offers(deps: ToolDeps) -> None:
    """Two real offers, so a recommendation compares them."""
    for option_id, lender in (("option-1", "לאומי"), ("option-2", "מקס")):
        await deps.options.add(
            Option(
                option_id,
                CHECK,
                {"tracks": [PRIME_TRACK]},
                "offer",
                lender,
                None,
                None,
                PRIME_SIMULATION.figures,
                NOW,
            )
        )


async def test_turn_state_of_a_new_check_has_nothing_yet(deps: ToolDeps) -> None:
    block = await turn_state(PERSON, CHECK, deps)

    assert block.splitlines() == [
        "loan: none yet",
        "term_months: none",
        "payment_ceiling: none",
        "ceiling_source: none",
        "ceiling_basis: none",
        "net_fixed_income: not told",
        "fixed_expenses: not told",
        "missing: net_fixed_income, fixed_expenses",
        "option_counts: real offers 0, examples 0",
        "offers: none",
        "awaiting_offers: none",
        "recommendation: none",
        "scenarios_shown: none",
        "certainty_price: none",
    ]


async def test_turn_state_of_a_folder_says_it_holds_no_loan(deps: ToolDeps) -> None:
    await deps.checks.set_folder(CHECK)

    block = await turn_state(PERSON, CHECK, deps)

    first, *_ = block.splitlines()
    assert first == "mortgage folder: no loan; tracks loaded here open as checks of their own"
    assert "loan: none yet" not in block


async def test_turn_state_of_a_folder_lists_its_open_tracks_as_saved_now(deps: ToolDeps) -> None:
    await deps.checks.set_folder(CHECK)
    fixed = {"rate_kind": "fixed", "annual_rate": "3.99", "principal": "617517", "term_months": 144}
    changing = {"principal": "56313", "term_months": 120, "rate_changes_after_months": 24}
    held = [
        await _add_track(deps, "track-9", "9", fixed),
        await _add_track(deps, "track-10", None, changing),
        await _add_track(deps, "track-11", "11", {}),
    ]
    await deps.checks.archive("track-11", NOW)

    state = (await turn_state(PERSON, CHECK, deps)).splitlines()

    assert state[1] == (
        "tracks: 9: rate fixed 3.99, not linked, balance 617517, months_left 144, "
        f"first_payment 1888, total_paid 90623, price ({price_text(held[0])}); "
        "unnamed: rate prime + 1.5, not linked, rate changes after 24 months, balance 56313, "
        f"months_left 120, first_payment 1888, total_paid 90623, price ({price_text(held[1])})"
    )
    assert state[2] == "tracks_total: balance 673830, first_payment 3776, total_paid 181247"
    assert state[3] == "mortgage_payment_ceiling: none stated"

    await deps.plans.set_ceiling(CHECK, Decimal(4000))

    assert (await turn_state(PERSON, CHECK, deps)).splitlines()[3] == (
        "mortgage_payment_ceiling: 4000, held against the tracks' first payments together"
    )


async def test_turn_state_calls_a_rate_fixed_between_change_dates_changing(deps: ToolDeps) -> None:
    await deps.checks.set_folder(CHECK)
    track = {"rate_kind": "fixed", "annual_rate": "4.27", "rate_changes_after_months": 36}
    await _add_track(deps, "track-4", "4", track)

    state = (await turn_state(PERSON, CHECK, deps)).splitlines()

    assert state[1].startswith(
        "tracks: 4: rate changing, 4.27 until it changes, not linked, rate changes after 36 months,"
    )


async def test_turn_state_of_a_folder_with_no_open_track_says_so(deps: ToolDeps) -> None:
    await deps.checks.set_folder(CHECK)
    await _add_track(deps, "track-9", "9", {})
    await deps.checks.archive("track-9", NOW)

    state = (await turn_state(PERSON, CHECK, deps)).splitlines()

    assert state[1:3] == ["tracks: none", "tracks_total: none"]


async def test_turn_state_of_a_check_that_is_no_folder_has_no_tracks_line(deps: ToolDeps) -> None:
    assert "tracks" not in await turn_state(PERSON, CHECK, deps)


async def _add_track(
    deps: ToolDeps, check_id: str, name: str | None, track: dict[str, object]
) -> Option:
    """A track loaded in the folder CHECK as a check of its own holding the existing loan, which
    is returned."""
    await deps.checks.add(track_seed(check_id, PERSON, NOW))
    price = OptionPrice(Decimal("5.1"), None, None, None)
    held = replace(_mortgage_offer(track, price), check_id=check_id, existing=True)
    await deps.options.add(held)
    await deps.plans.load(CHECK, "plan-1", HELD_TERMS, NOW, [(check_id, name)])
    return held


async def test_turn_state_lists_the_saved_offers_and_the_awaiting_ones(deps: ToolDeps) -> None:
    track = {**PRIME_TRACK, "principal": "45000", "term_months": 60, "prime_spread": "6"}
    await deps.options.add(
        Option(
            "option-1",
            CHECK,
            {"tracks": [track]},
            "offer",
            "לאומי",
            None,
            None,
            PRIME_SIMULATION.figures,
            NOW,
        )
    )
    avis = offer_readings_of(engine_fixture("offer_readings"))
    await deps.awaiting.save(
        AwaitingOffer(
            id="option-2",
            check_id=CHECK,
            lender="אוויס",
            amount=Decimal(45000),
            term_months=60,
            max_term_months=None,
            stated_rate=None,
            monthly_payment=Decimal(969),
            payment_rate=avis.payment_rate,
            type_words=("fixed",),
            readings=avis.readings,
            likely="fixed_unlinked",
            prime=avis.prime,
            rate_as_of=avis.rate_as_of,
            created_at=NOW,
        )
    )

    lines = (await turn_state(PERSON, CHECK, deps)).splitlines()

    assert (
        "offers: option-1: source offer, lender לאומי, rate prime + 6, not linked, "
        "term_months 60, first_payment 1888, worst_past_payment 2039 (2022-04 to 2026-03), "
        "total_paid 90623, total_paid_in_past_periods 90550-96665, price (interest_cost 45623 on "
        "45000; rate_today 6.25%, below the average bank rate on consumer loans of 7.9% as of "
        "2026-08)"
    ) in lines
    assert "option_counts: real offers 1, examples 0" in lines
    assert (
        "awaiting_offers: option-2: lender אוויס, monthly_payment 969, readings "
        "fixed_unlinked/prime_margin/fixed_linked, likely fixed_unlinked"
    ) in lines


async def test_turn_state_says_an_awaiting_offer_that_does_not_cover_the_check_awaits_its_lender(
    deps: ToolDeps,
) -> None:
    await deps.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(45000)))
    offer = awaiting_offer(CHECK, "awaiting-1", "מקס", Decimal(934), Decimal(20000))
    await deps.awaiting.save(offer)

    lines = (await turn_state(PERSON, CHECK, deps)).splitlines()

    assert (
        "awaiting_offers: awaiting-1: lender מקס, monthly_payment 934, readings fixed_unlinked, "
        f"likely none, quoted for 20000 over {offer.term_months} months, which does not cover "
        "the check: awaits the lender's answer on lending the loan amount for the check's term "
        "on the same terms"
    ) in lines


@pytest.mark.parametrize(
    ("structure", "named"),
    [
        ({"grace_months": 12}, "grace period of 12 months of interest alone"),
        ({"method": "balloon", "balloon_amount": "20000"}, "balloon of the whole loan at the end"),
        ({"method": "balloon", "balloon_amount": "8000"}, "balloon of 8000 at the end"),
    ],
)
async def test_turn_state_names_an_awaiting_offers_balloon_or_grace_period(
    deps: ToolDeps, structure: Mapping[str, object], named: str
) -> None:
    await deps.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(45000)))
    offer = awaiting_offer(CHECK, "awaiting-1", "מקס", Decimal(934), Decimal(20000))
    (plain,) = offer.readings
    structured = replace(plain, track={**plain.track, **structure})
    linked = replace(structured, kind="fixed_linked")
    await deps.awaiting.save(replace(offer, readings=(structured, linked)))

    state = await turn_state(PERSON, CHECK, deps)

    assert f"likely none, {named}, quoted for 20000 over 60 months" in state, "told once"


async def test_turn_state_says_a_mortgage_track_has_no_worst_case(deps: ToolDeps) -> None:
    await deps.checks.set_loan(CHECK, LoanRequest(None, Decimal(80000), mortgage=True))
    await deps.options.add(
        Option(
            "option-1",
            CHECK,
            {"tracks": [{**PRIME_TRACK, "mortgage": True}]},
            "offer",
            "לאומי",
            None,
            None,
            PRIME_SIMULATION.figures,
            NOW,
        )
    )

    state = await turn_state(PERSON, CHECK, deps)

    assert "loan: purpose: none, amount: 80000, mortgage: true" in state.splitlines()
    assert "worst_case none: a mortgage track is not priced over past periods" in state
    assert "worst_past_payment" not in state


async def test_turn_state_names_the_persons_existing_loan(deps: ToolDeps) -> None:
    await deps.checks.set_loan(CHECK, LoanRequest(None, Decimal(80000), mortgage=True))
    held = replace(
        _mortgage_offer({}, OptionPrice(Decimal("5.1"), None, None, None)), existing=True
    )
    await deps.options.add(held)

    state = await turn_state(PERSON, CHECK, deps)

    assert "offers: option-1: the person's existing loan, source offer, lender לאומי" in state


async def test_turn_state_names_a_grace_options_payment_after_grace(deps: ToolDeps) -> None:
    figures = replace(
        PRIME_SIMULATION.figures,
        first_payment=Decimal(500),
        payment_after_grace=Decimal("2350.40"),
        peak_payment=Decimal("2350.40"),
    )
    plain = PRIME_SIMULATION.figures
    for option_id, track, summary in (
        ("option-1", {**PRIME_TRACK, "grace_months": 12}, figures),
        ("option-2", PRIME_TRACK, plain),
    ):
        await deps.options.add(
            Option(option_id, CHECK, {"tracks": [track]}, "offer", None, None, None, summary, NOW)
        )

    (offers,) = [
        line
        for line in (await turn_state(PERSON, CHECK, deps)).splitlines()
        if line.startswith("offers: ")
    ]
    grace, other = offers.split("; option-2: ")

    assert (
        "first_payment 500 (interest only for the first 12 months), "
        "payment_after_grace 2350, peak_payment 2350, "
    ) in grace
    assert "term_months 48, first_payment 1888, worst_past_payment 2039 " in other
    assert "grace" not in other


def _mortgage_offer(track: dict[str, object], price: OptionPrice) -> Option:
    figures = replace(PRIME_SIMULATION.figures, price=price)
    loan = {"tracks": [{**PRIME_TRACK, **track, "mortgage": True}]}
    return Option("option-1", CHECK, loan, "offer", "לאומי", None, None, figures, NOW)


def test_a_mortgage_tracks_rate_is_set_against_the_average_of_its_kind() -> None:
    average = {"market_rate": Decimal("3.29"), "market_rate_month": date(2026, 8, 1)}
    linked = _mortgage_offer(
        {"cpi_linked": True, "rate_kind": "fixed", "annual_rate": "3.6"},
        OptionPrice(Decimal("3.6"), against_market="above", **average),
    )
    prime = _mortgage_offer({}, OptionPrice(Decimal("5.1"), None, None, None))
    compared = _mortgage_offer(
        {},
        OptionPrice(Decimal("6.25"), "above", Decimal("5.35"), date(2026, 11, 1)),
    )

    assert price_text(linked).endswith(
        "rate_today 3.6% on top of the CPI, above the average bank rate on mortgage tracks of "
        "this kind of 3.29% as of 2026-08"
    )
    assert price_text(prime).endswith(
        "rate_today 5.1%, with no comparison made here for this mortgage track"
    )
    assert price_text(compared).endswith(
        "rate_today 6.25%, above the average on mortgage prime tracks of prime +0.60%, which is "
        "5.35% today, as of 2026-11"
    )


async def test_turn_state_reports_an_unchecked_recommendation_and_no_ceiling(
    deps: ToolDeps,
) -> None:
    await deps.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(60000)))
    await deps.checks.set_term(CHECK, 48)
    await deps.recommendations.save(
        Recommendation(CHECK, "option-1", None, "הזולה ביותר", Decimal(60000), None, NOW)
    )
    await add_two_offers(deps)

    lines = set((await turn_state(PERSON, CHECK, deps)).splitlines())

    assert {
        "loan: purpose: רכב, amount: 60000, mortgage: false",
        "term_months: 48",
        "payment_ceiling: none",
        "ceiling_source: none",
        "recommendation: unchecked",
    } <= lines


async def test_turn_state_reports_a_checked_recommendation_with_its_ceiling(
    deps: ToolDeps,
) -> None:
    await deps.checks.set_loan(CHECK, LoanRequest(None, Decimal(100000)))
    await deps.finances.set(
        PERSON, Finances(net_fixed_income=Decimal(12000), fixed_expenses=Decimal(6000))
    )
    await deps.checks.set_ceiling(CHECK, Decimal(3000), "finances")
    await deps.recommendations.save(
        Recommendation(CHECK, "option-1", None, "בתוך התקרה", Decimal(100000), Decimal(3000), NOW)
    )
    await add_two_offers(deps)

    lines = set((await turn_state(PERSON, CHECK, deps)).splitlines())

    assert {
        "loan: purpose: none, amount: 100000, mortgage: false",
        "payment_ceiling: 3000",
        "ceiling_source: finances",
        "recommendation: checked",
    } <= lines


async def test_turn_state_explains_a_ceiling_derived_from_the_finances(deps: ToolDeps) -> None:
    told = Finances(net_fixed_income=Decimal(20000), fixed_expenses=Decimal(10600))
    await deps.finances.set(PERSON, told)
    await deps.checks.set_ceiling(CHECK, Decimal("4700.00"), "finances")

    lines = (await turn_state(PERSON, CHECK, deps)).splitlines()

    assert (
        "ceiling_basis: the lower of 30% of net_fixed_income = 6000.00 and 50% of "
        "(net_fixed_income minus fixed_expenses) = 4700.00"
    ) in lines


async def test_turn_state_gives_no_basis_for_a_stated_ceiling(deps: ToolDeps) -> None:
    await deps.checks.set_ceiling(CHECK, Decimal(1500), "stated")

    lines = (await turn_state(PERSON, CHECK, deps)).splitlines()

    assert "ceiling_basis: none" in lines


async def test_turn_state_shows_the_persons_figures_in_each_of_their_checks(
    deps: ToolDeps,
) -> None:
    await deps.finances.set(PERSON, Finances(Decimal(12000), Decimal(6000)))
    await deps.finances.set("2002", Finances(Decimal(1), Decimal(1)))

    lines = (await turn_state(PERSON, CHECK, deps)).splitlines()

    assert {"net_fixed_income: 12000", "fixed_expenses: 6000", "missing: none"} <= set(lines)
    assert "payment_ceiling: none" in lines


async def test_turn_state_says_a_recommendation_of_one_option_alone_evaluates_it(
    deps: ToolDeps,
) -> None:
    await deps.checks.set_loan(CHECK, LoanRequest(None, Decimal(80000)))
    await deps.checks.set_term(CHECK, 48)
    offer = Option(
        "option-1",
        CHECK,
        {"tracks": [PRIME_TRACK]},
        "offer",
        "לאומי",
        None,
        None,
        PRIME_SIMULATION.figures,
        NOW,
    )
    await deps.options.add(offer)
    await deps.recommendations.save(
        Recommendation(CHECK, "option-1", None, "ההצעה היחידה", Decimal(80000), None, NOW)
    )

    lines = (await turn_state(PERSON, CHECK, deps)).splitlines()
    assert (
        "recommendation: unchecked, of one option alone: evaluate it, never recommend it" in lines
    )

    await deps.options.add(replace(offer, id="option-2", lender="מקס"))
    lines = (await turn_state(PERSON, CHECK, deps)).splitlines()
    assert "recommendation: unchecked" in lines


def scenario_row(option_id: str, lender: str | None, total: str) -> dict[str, object]:
    return {"option_id": option_id, "lender": lender, "scenario": {"total_paid": total}}


async def test_turn_state_names_each_scenario_shown_since_the_latest_option_with_its_cheapest(
    deps: ToolDeps,
) -> None:
    await deps.sink.emit(
        CHECK,
        SCENARIO_SHOWN,
        {
            "scenario": SCENARIO_DEFAULTS | {"cpi_per_year": "7"},
            "named": ["cpi_per_year"],
            "rows": [scenario_row("option-0", "ישן", "1")],
        },
    )
    await deps.sink.emit(CHECK, OPTION_SAVED, {})
    await deps.sink.emit(
        CHECK,
        SCENARIO_SHOWN,
        {
            "scenario": SCENARIO_DEFAULTS | {"cpi_per_year": "5"},
            "named": ["cpi_per_year"],
            "rows": [
                scenario_row("option-1", "פריסבי", "113915.90"),
                scenario_row("option-2", "הפועלים", "122348.85"),
                scenario_row("option-3", None, "121658.37"),
            ],
        },
    )
    await deps.sink.emit(
        CHECK,
        SCENARIO_SHOWN,
        {
            "scenario": SCENARIO_DEFAULTS | {"cpi_per_year": "2.38", "cpi_like_last_years": 3},
            "named": ["cpi_like_last_years"],
            "rows": [
                scenario_row("option-1", "פריסבי", "113915.90"),
                scenario_row("option-2", "הפועלים", "114519.99"),
            ],
        },
    )

    lines = (await turn_state(PERSON, CHECK, deps)).splitlines()

    assert (
        "scenarios_shown: cpi_per_year 5, prime_per_year 0 (default): cheapest option-1 "
        "(פריסבי), ahead of option-3 (example) by a ברור gap; cpi_per_year 2.38 (as over the "
        "last 3 years), prime_per_year 0 (default): cheapest option-1 (פריסבי), ahead of "
        "option-2 (הפועלים) by a במקצת gap"
    ) in lines


async def test_turn_state_says_when_every_past_period_costs_more_than_the_expected_total(
    deps: ToolDeps,
) -> None:
    figures = replace(PRIME_SIMULATION.figures, total_paid=Decimal(90000))
    await deps.options.add(
        Option(
            "option-1", CHECK, {"tracks": [PRIME_TRACK]}, "offer", "לאומי", None, None, figures, NOW
        )
    )

    (offers,) = [
        line
        for line in (await turn_state(PERSON, CHECK, deps)).splitlines()
        if line.startswith("offers:")
    ]

    assert "total_paid_in_past_periods 90550-96665, every one above total_paid" in offers


def steady(figures: OptionFigures, total: str) -> OptionFigures:
    """The figures of a payment that never moves, with the given total."""
    return replace(
        figures,
        total_paid=Decimal(total),
        worst_peak_payment=None,
        worst_start=None,
        worst_end=None,
        total_paid_low=None,
        total_paid_high=None,
    )


async def test_turn_state_prices_a_steady_payment_against_each_moving_option_of_its_term(
    deps: ToolDeps,
) -> None:
    moving = PRIME_SIMULATION.figures
    for option_id, lender, track, figures in (
        ("option-1", "הפועלים", PRIME_TRACK, moving),
        ("option-2", "לאומי", PRIME_TRACK, steady(moving, "95000.40")),
        ("option-3", "מקס", PRIME_TRACK, steady(moving, "96665.48")),
        ("option-4", "כאל", {**PRIME_TRACK, "term_months": 36}, steady(moving, "99000")),
    ):
        await deps.options.add(
            Option(option_id, CHECK, {"tracks": [track]}, "offer", lender, None, None, figures, NOW)
        )

    lines = (await turn_state(PERSON, CHECK, deps)).splitlines()

    assert (
        "certainty_price: option-2 (לאומי) total_paid is 4377 above the total_paid of option-1 "
        "(הפועלים) and 1665 below its highest total in past periods; option-3 (מקס) total_paid "
        "is 6042 above the total_paid of option-1 (הפועלים) and equal to its highest total in "
        "past periods"
    ) in lines


ROLLING_PLAN = RollingPlan(
    price=Decimal(150000), own_capital=Decimal(50000), sale_price=Decimal(90000), months=48
)


def part_track(part: Part, rate: str, principal: str | None = None) -> dict[str, object]:
    amount = str(ROLLING_PLAN.amount_of(part)) if principal is None else principal
    track = {
        "principal": amount,
        "term_months": 48,
        "rate_kind": "fixed",
        "annual_rate": rate,
        "cpi_linked": False,
        "method": "spitzer",
    }
    return track if part == "regular" else {**track, "method": "balloon", "balloon_amount": amount}


def priced_by_part(loan: Mapping[str, object]) -> Simulation:
    """1,382 a month for the regular part and 200 for the balloon, whatever the rate; the rate
    moves the total."""
    (track,) = cast(list[Mapping[str, object]], loan["tracks"])
    balloon = track["method"] == "balloon"
    figures = replace(
        PRIME_SIMULATION.figures,
        peak_payment=Decimal(200 if balloon else 1382),
        balloon_due=Decimal(str(track["balloon_amount"])) if balloon else None,
        total_paid=Decimal(60000) + 1000 * Decimal(str(track["annual_rate"])),
    )
    return replace(PRIME_SIMULATION, figures=figures)


async def rolling_state(deps: ToolDeps) -> dict[str, str]:
    block = await turn_state(PERSON, CHECK, deps)
    return dict(line.split(": ", 1) for line in block.splitlines())


@pytest.fixture
async def rolling(deps: ToolDeps) -> RollingTools:
    await deps.checks.set_rolling(CHECK, ROLLING_PLAN, "רכב")
    cast(FakeLoanEngine, deps.engine).pricing = priced_by_part
    return RollingTools(PERSON, CHECK, deps)


async def test_a_rolling_check_with_examples_alone_tells_its_plan_and_its_parts(
    deps: ToolDeps, rolling: RollingTools
) -> None:
    await rolling.save_examples()

    state = await rolling_state(deps)

    assert "loan" not in state
    assert state["goal"] == "רכב"
    assert state["plan"] == "price 150000, own_capital 50000, sale_price 90000, years 4"
    assert state["after_the_sale"] == (
        "the sale_price less the balloon loan leaves 50000, the own_capital"
    )
    assert state["regular_loan"] == "60000 for 48 months"
    assert state["balloon_loan"] == "40000 for 48 months"
    assert state["regular_example"].startswith("option-1: source example")
    assert state["balloon_example"].startswith("option-2: source example")
    assert (state["regular_offers"], state["balloon_awaiting_offers"]) == ("none", "none")
    assert state["option_counts"] == "real offers 0, examples 2"
    assert state["recommendation"] == "none"


async def test_a_rolling_check_tells_its_two_preferred_payments_against_the_ceiling(
    deps: ToolDeps, rolling: RollingTools
) -> None:
    await rolling.save_offer([part_track("regular", "5.0")], "קרן")
    await rolling.save_offer([part_track("regular", "6.0")], "בנק")
    await rolling.save_offer([part_track("balloon", "6.0")], "מימון")
    await rolling.recommend()
    preferred = (
        "regular part: preferred option-1 (lender קרן, highest monthly payment 1382), "
        "alternative option-2; balloon part: preferred option-3 (lender מימון, highest monthly "
        "payment 200), alternative none; payment_together 1582"
    )

    state = await rolling_state(deps)
    assert state["recommendation"] == f"{preferred}, not checked against a ceiling"
    assert "option-3" not in state["regular_offers"]
    assert state["balloon_offers"].startswith("option-3: source offer, lender מימון")

    await rolling.set_ceiling("1500")
    await rolling.recommend()
    state = await rolling_state(deps)
    assert (state["payment_ceiling"], state["ceiling_source"]) == ("1500", "stated")
    assert state["recommendation"] == f"{preferred}, above the payment_ceiling of 1500 by 82"

    await rolling.set_ceiling("1600")
    await rolling.choose_option("option-2", "את הבנק")
    recommendation = (await rolling_state(deps))["recommendation"]
    assert "preferred option-2 (lender בנק, highest monthly payment 1382), picked by the" in (
        recommendation
    )
    assert recommendation.endswith("payment_together 1582, within the payment_ceiling of 1600")


async def test_a_waiting_rolling_offer_is_told_under_its_part_beside_the_example_in_the_sum(
    deps: ToolDeps, rolling: RollingTools
) -> None:
    await rolling.save_offer([part_track("regular", "5.0")], "קרן")
    await rolling.save_offer([part_track("balloon", "6.0", "30000")], "מימון")
    await rolling.recommend()

    state = await rolling_state(deps)

    assert state["regular_awaiting_offers"] == "none"
    assert (
        "quoted for 30000 over 48 months, which does not cover the check"
        in (state["balloon_awaiting_offers"])
    )
    example = state["balloon_example"].split(":")[0]
    assert (
        f"balloon part: no compared offer, the payment of {example} (lender none, highest monthly "
        "payment 200) stands in as an example; payment_together 1582"
    ) in state["recommendation"]


async def test_a_rolling_checks_certainty_is_told_within_a_part_alone(
    deps: ToolDeps, rolling: RollingTools
) -> None:
    def priced(loan: Mapping[str, object]) -> Simulation:
        """An offer at 5.0 is steady; every other one moves."""
        simulation = priced_by_part(loan)
        (track,) = cast(list[Mapping[str, object]], loan["tracks"])
        if track["annual_rate"] != "5.0":
            return simulation
        steady = replace(
            simulation.figures,
            worst_peak_payment=None,
            worst_start=None,
            worst_end=None,
            total_paid_low=None,
            total_paid_high=None,
        )
        return replace(simulation, figures=steady)

    cast(FakeLoanEngine, deps.engine).pricing = priced
    await rolling.save_offer([part_track("regular", "5.0")], "קרן")
    await rolling.save_offer([part_track("balloon", "6.0")], "מימון")
    assert (await rolling_state(deps))["certainty_price"] == "none"

    await rolling.save_offer([part_track("regular", "6.0")], "בנק")
    assert (
        "option-1 (קרן) total_paid is 1000 below the total_paid of option-3 (בנק)"
        in ((await rolling_state(deps))["certainty_price"])
    )


async def test_turn_state_names_a_confirmed_taken_loan_as_it_stands_today(deps: ToolDeps) -> None:
    await add_two_offers(deps)
    reported = TakenLoan(
        CHECK,
        "option-1",
        "לאומי",
        {"tracks": [PRIME_TRACK]},
        PRIME_SIMULATION.figures,
        tuple(
            Decimal(row["balance"]) for row in PRIME_SIMULATION.structured["tracks"][0]["schedule"]
        ),
        True,
        None,
        NOW,
    )
    await deps.taken.save(reported)
    assert "taken_loan" not in await turn_state(PERSON, CHECK, deps)

    await deps.taken.save(replace(reported, started_on=date(2026, 8, 27)))

    (line,) = [
        line
        for line in (await turn_state(PERSON, CHECK, deps)).splitlines()
        if line.startswith("taken_loan")
    ]
    # Three payments fell due by the clock's 27.10.2026, the first on the loan's own day.
    assert line == (
        "taken_loan: lender: לאומי, taken_on_offer: option-1, terms: other than the offer's, "
        "started_on: 2026-08-27, monthly_payment: 1888, months_left: 45, balance_today: 75563, "
        "note: the check's loan, term and offers no longer change"
    )
