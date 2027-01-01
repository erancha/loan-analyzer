"""The agent's own tools save the loan, its term, its ceiling and the finances on the check, and
recommend by the rule: the person's choice while it fits, else the cheapest in total of the
options that fit the ceiling, with refusals the model can act on. read_offer saves an offer
that one of the engine's readings fits, and keeps an offer that several readings fit, or that is
quoted for less than the loan, awaiting the person's answer. The tools that show rather than
save put a question, an offer form, a term card, a comparison of terms, the check's status, a
market chart or the options on a scenario on the person's screen."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, cast

import pytest

from fakes import (
    ASSESSED_BOUNDS,
    BALLOON_SIMULATION,
    LEUMI_READINGS,
    MORTGAGE_CHANGING_SIMULATION,
    MORTGAGE_FIXED_SIMULATION,
    MORTGAGE_PRIME_SIMULATION,
    MORTGAGE_SAMPLE,
    NOW,
    PRIME_SIMULATION,
    SAMPLE_FIXED_SIMULATION,
    SAMPLE_PRIME_SIMULATION,
    SAMPLE_SIMULATIONS,
    SAMPLE_TRACKS,
    Clock,
    FakeLoanEngine,
    Ids,
    InMemoryAwaitingOfferRepository,
    InMemoryCheckEventStore,
    InMemoryCheckRepository,
    InMemoryFinancesRepository,
    InMemoryMortgagePlanRepository,
    InMemoryOptionRepository,
    InMemoryRecommendationRepository,
    InMemoryRollingRecommendationRepository,
    InMemoryTakenLoanRepository,
    RecordedEvent,
    RecordingSink,
    SnapshotTransaction,
    awaiting_offer,
    engine_fixture,
    folder_of,
    lender_of,
    loan_of,
    new_check,
    reading,
    readings_of,
)
from loan_agent.application.check_tools import (
    _REPRICED,
    _WHY_CHEAPEST_FITTING,
    _WHY_CHOSEN,
    _WHY_END_SUM,
    _WHY_NONE_FITS,
    _WHY_ONE_FITS,
    _WHY_ONLY_ABOVE,
    _WHY_ONLY_FITS,
    ASKED_RESULT,
    AWAITING_STRUCTURE_CORRECTION,
    MORTGAGE_PURPOSE,
    READING_ON_SCREEN,
    STATUS_ON_SCREEN,
    TAKEN_ON_SCREEN,
    TRACKS_ON_SCREEN,
    WHY_CHEAPEST,
    WHY_ONLY,
    CheckTools,
    DroppedOffer,
    TermChange,
    TermDirection,
    ToolDeps,
    ToolError,
    TrackCondition,
    _compared_terms,
    _comparison,
    _money_figures,
    fitting_options,
    is_mortgage,
    scenario_offer_next,
    summary,
)
from loan_agent.application.loaded_tracks import DEFAULT_LENDER, MAX_TRACKS
from loan_agent.domain.errors import (
    AwaitingOfferNotFoundError,
    NoTakenLoanError,
    TakenLoanEndedError,
)
from loan_agent.domain.models import (
    FIRST_PAYMENT_TARGET,
    HELD_TERMS,
    PURPOSE_MAX_LENGTH,
    AwaitingOffer,
    Check,
    LoanCheck,
    LoanRequest,
    MortgageFolder,
    OfferRates,
    Option,
    OptionPrice,
    PlanTerms,
    RateAgainstMarket,
    TakenLoan,
    TrackCheck,
    UntilChange,
    shekels,
)
from loan_agent.ports.engine import (
    EarlyRepayment,
    EngineError,
    OfferTerm,
    PaymentsAhead,
    PrimeMargin,
    ProposedTerm,
    ScenarioFigures,
    Simulation,
    SteppedSchedule,
)
from loan_agent.ports.events import (
    CEILING_SET,
    CHART_SHOWN,
    EXAMPLES_REMOVED,
    FINANCES_UPDATED,
    LOAN_SET,
    MESSAGE_USER,
    MORTGAGE_TERMS_CHANGED,
    MORTGAGE_TRACKS_ADDED,
    OFFER_AWAITING,
    OFFER_DROPPED,
    OFFER_IDENTIFIED,
    OFFER_SETTLED,
    OFFER_UNRECOGNIZED,
    OPTION_SAVED,
    OPTIONS_REMOVED,
    QUESTION_ASKED,
    RECOMMENDATION_PRESENTED,
    REFINANCE_RECALLED,
    REFINANCE_SHOWN,
    SCENARIO_RECALLED,
    SCENARIO_SHOWN,
    STATUS_SHOWN,
    TAKEN_CONFIRMED,
    TAKEN_PROPOSED,
    TAKEN_WITHDRAWN,
    TERM_SET,
    TRACK_LOADED,
)

PERSON = "1001"
CHECK = "check-1"
PRIME_TRACK = {
    "principal": "80000",
    "term_months": 48,
    "rate_kind": "prime",
    "prime_spread": "1.5",
    "cpi_linked": False,
    "method": "spitzer",
}
BALLOON_TRACK = {
    "principal": "80000",
    "term_months": 48,
    "rate_kind": "fixed",
    "annual_rate": "4.9",
    "cpi_linked": True,
    "method": "balloon",
    "balloon_amount": "30000",
}
# The end of the reason that recommends BALLOON_TRACK at BALLOON_SIMULATION's figures.
EXAMPLE_END_SUM = _WHY_END_SUM.format(balloon_due="32,473 ₪")


def peak_at(simulation: Simulation, payment: str) -> Simulation:
    """The simulation with that highest payment in today's calculation, which is what a ceiling
    is checked against."""
    return replace(simulation, figures=replace(simulation.figures, peak_payment=Decimal(payment)))


@dataclass
class World:
    clock: Clock
    checks: InMemoryCheckRepository
    options: InMemoryOptionRepository
    awaiting: InMemoryAwaitingOfferRepository
    recommendations: InMemoryRecommendationRepository
    engine: FakeLoanEngine
    sink: RecordingSink
    new_id: Ids
    tools: CheckTools
    plans: InMemoryMortgagePlanRepository
    finances: InMemoryFinancesRepository

    async def check(self) -> Check:
        return await self.checks.get(PERSON, CHECK)

    def events_of(self, type: str) -> list[object]:
        return [event.data for event in self.sink.events if event.type == type]


@pytest.fixture
async def world() -> World:
    return await new_world()


async def new_world() -> World:
    clock = Clock()
    checks = InMemoryCheckRepository()
    options = InMemoryOptionRepository()
    awaiting = InMemoryAwaitingOfferRepository()
    recommendations = InMemoryRecommendationRepository()
    rolling_recommendations = InMemoryRollingRecommendationRepository()
    plans = InMemoryMortgagePlanRepository(checks)
    engine = FakeLoanEngine()
    sink = RecordingSink()
    await checks.add(new_check(CHECK, PERSON, NOW))
    new_id = Ids("option")
    deps = ToolDeps(
        checks=checks,
        finances=InMemoryFinancesRepository(),
        options=options,
        awaiting=awaiting,
        recommendations=recommendations,
        rolling_recommendations=rolling_recommendations,
        taken=InMemoryTakenLoanRepository(),
        plans=plans,
        engine=engine,
        sink=sink,
        transaction=SnapshotTransaction(
            checks, options, awaiting, recommendations, rolling_recommendations, plans, sink
        ),
        clock=clock,
        new_id=new_id,
    )
    return World(
        clock,
        checks,
        options,
        awaiting,
        recommendations,
        engine,
        sink,
        new_id,
        CheckTools(PERSON, CHECK, deps),
        plans,
        deps.finances,
    )


async def add_example(world: World, track: Mapping[str, object]) -> None:
    """Puts an example of the track among the check's options, with the figures of the engine's
    next simulation, as save_examples leaves each of its own; for a test that needs examples of
    tracks it chooses."""
    simulation = world.engine.simulations.pop(0)
    await world.options.add(
        Option(
            id=world.new_id(),
            check_id=CHECK,
            loan={"tracks": [track]},
            source="example",
            lender=None,
            offer_date=None,
            max_term_months=None,
            summary=simulation.figures,
            created_at=world.clock.value,
        )
    )


async def ready_for_recommendation(world: World) -> None:
    """A loan of 80,000 at 48 months and two examples of it, before any real offer: the prime
    track, the cheaper in total, and the balloon track."""
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    await add_example(world, PRIME_TRACK)
    await add_example(world, BALLOON_TRACK)
    world.sink.events.clear()
    world.engine.calls.clear()
    world.clock.value = NOW + timedelta(minutes=5)


async def test_set_loan_stores_the_loan_and_emits(world: World) -> None:
    summary = await world.tools.set_loan("רכב", "60000")

    assert loan_of(await world.check()) == LoanRequest("רכב", Decimal(60000))
    assert world.events_of(LOAN_SET) == [{"purpose": "רכב", "amount": "60000", "mortgage": False}]
    assert {"purpose: רכב", "amount: 60000"} <= set(summary.splitlines())


async def test_a_mortgage_set_on_the_opening_card_stays_when_the_model_changes_the_amount(
    world: World,
) -> None:
    await world.tools.set_loan(None, "900000", mortgage=True)
    await world.tools.set_loan("שיפוץ", "950000")

    assert loan_of(await world.check()) == LoanRequest("שיפוץ", Decimal(950000), mortgage=True)
    assert world.events_of(LOAN_SET)[-1] == {
        "purpose": "שיפוץ",
        "amount": "950000",
        "mortgage": True,
    }


async def test_set_loan_saves_a_ceiling_named_with_the_loan_as_stated(world: World) -> None:
    summary = await world.tools.set_loan("רכב", "24000", "1000")

    check = await world.check()
    assert (check.payment_ceiling, check.ceiling_source) == (Decimal(1000), "stated")
    assert [event.type for event in world.sink.events] == [LOAN_SET, CEILING_SET]
    assert "payment_ceiling: 1000" in summary.splitlines()


async def test_set_loan_with_a_ceiling_of_zero_saves_nothing(world: World) -> None:
    with pytest.raises(ToolError, match="payment_ceiling must be greater than zero"):
        await world.tools.set_loan("רכב", "24000", "0")

    assert await world.check() == new_check(CHECK, PERSON, NOW)
    assert world.sink.events == []


async def test_set_loan_without_a_purpose_keeps_it_none(world: World) -> None:
    await world.tools.set_loan(None, 100000)

    assert loan_of(await world.check()) == LoanRequest(None, Decimal(100000))


async def test_set_loan_takes_a_goal_of_the_longest_length_and_refuses_a_longer_one(
    world: World,
) -> None:
    with pytest.raises(ToolError, match=f"longer than {PURPOSE_MAX_LENGTH} characters"):
        await world.tools.set_loan("א" * (PURPOSE_MAX_LENGTH + 1), "100000")
    assert loan_of(await world.check()) is None

    longest = "א" * PURPOSE_MAX_LENGTH
    await world.tools.set_loan(f" {longest} ", "100000")
    assert loan_of(await world.check()) == LoanRequest(longest, Decimal(100000))


async def test_set_loan_refuses_an_amount_below_the_minimum(world: World) -> None:
    world.engine.suggest_error = EngineError(
        "principal: Input should be greater than or equal to 10000"
    )

    with pytest.raises(ToolError, match="greater than or equal to 10000"):
        await world.tools.set_loan(None, "5000")

    assert loan_of(await world.check()) is None
    assert world.sink.events == []


@pytest.mark.parametrize("mortgage", [None, True])
async def test_set_loan_refuses_a_folder(world: World, mortgage: bool | None) -> None:
    await world.checks.set_folder(CHECK)

    with pytest.raises(ToolError, match="mortgage folder"):
        await world.tools.set_loan(MORTGAGE_PURPOSE, "900000", "5000", mortgage=mortgage)

    assert await world.check() == new_check(CHECK, PERSON, NOW).as_folder()
    assert world.sink.events == []


async def test_save_offer_refuses_a_folder(world: World) -> None:
    """A tool that needs the loan tells the model the folder holds none, rather than asking the
    person for an amount."""
    await world.checks.set_folder(CHECK)

    with pytest.raises(ToolError, match="mortgage folder") as refused:
        await world.tools.save_offer([PRIME_TRACK], lender="Bank", offer_date="2026-10-20")

    assert "ask the person for the amount" not in str(refused.value)
    assert await world.options.list(CHECK) == []
    assert world.sink.events == []


@pytest.mark.parametrize("field", ["amount", "purpose"])
async def test_ask_refuses_a_loan_field_in_a_folder(world: World, field: str) -> None:
    """A folder never holds a loan, so a question set_loan would answer leads nowhere."""
    await world.checks.set_folder(CHECK)

    with pytest.raises(ToolError, match="mortgage folder"):
        await world.tools.ask(
            {"field": field, "text": None, "choices": None, "offer_clone": False}, None
        )

    assert world.sink.events == []


@pytest.mark.parametrize("amount", ["0", "-100", "abc", 1.5])
async def test_set_loan_refuses_an_amount_that_is_not_a_positive_number(
    world: World, amount: object
) -> None:
    with pytest.raises(ToolError, match="amount"):
        await world.tools.set_loan(None, amount)

    assert loan_of(await world.check()) is None


@pytest.mark.parametrize(("found", "proposed"), [(66, 66), (None, 120)])
async def test_ask_term_without_a_ceiling_searches_the_assumed_payment_as_one(
    world: World, found: int | None, proposed: int
) -> None:
    """The card's assumed payment is searched as a ceiling is, so typing it as the ceiling
    confirms the same term."""
    await world.tools.set_loan("רכב", "60000")
    world.engine.comfortable_terms = found
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    world.engine.calls.clear()

    result = await world.tools.ask_term(None)

    assert result == ASKED_RESULT
    assert world.engine.calls[0] == (
        "comfortable_term",
        {"principal": Decimal(60000), "payment_ceiling": Decimal(1000), "any_track": False},
    )
    assert world.events_of(QUESTION_ASKED) == [
        {
            "question": {
                "kind": "term",
                "term_months": proposed,
                "first_payment": "1887.99",
                "basis": {
                    "kind": "first_payment_target",
                    "amount": "1000",
                    "fits": found is not None,
                },
                "market": {"rate": "7.9", "month": "2026-08-01", "mortgage": False},
            },
            "lead_in": None,
        }
    ]


async def test_a_ceiling_decides_a_cars_term_too(world: World) -> None:
    await world.tools.set_loan("רכב", "24000")
    await world.tools.set_ceiling("1000")
    world.engine.comfortable_terms = 24
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]

    await world.tools.ask_term(None)

    (asked,) = world.events_of(QUESTION_ASKED)
    assert isinstance(asked, dict) and asked["question"]["term_months"] == 24
    assert "comfortable_term" in [name for name, _ in world.engine.calls]


@pytest.mark.parametrize(("found", "proposed"), [(72, 72), (None, 120)])
async def test_ask_term_uses_the_worst_case_search_with_a_ceiling(
    world: World, found: int | None, proposed: int
) -> None:
    await world.tools.set_loan(None, "60000")
    await world.tools.set_ceiling("1000")
    world.engine.comfortable_terms = found
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    world.engine.calls.clear()

    await world.tools.ask_term(None)

    assert world.engine.calls[0] == (
        "comfortable_term",
        {"principal": Decimal(60000), "payment_ceiling": Decimal(1000), "any_track": False},
    )
    assert world.engine.calls[1] == (
        "suggest",
        {"principal": Decimal(60000), "term_months": proposed},
    )
    (asked,) = world.events_of(QUESTION_ASKED)
    assert isinstance(asked, dict) and asked["question"]["term_months"] == proposed
    assert asked["question"]["basis"] == {
        "kind": "ceiling",
        "amount": "1000",
        "fits": found is not None,
    }


async def test_ask_term_shows_the_term_the_person_typed(world: World) -> None:
    await world.tools.set_loan(None, "100000")
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    world.engine.calls.clear()

    await world.tools.ask_term(36)

    assert world.engine.calls[0] == (
        "suggest",
        {"principal": Decimal(100000), "term_months": 36},
    )
    (asked,) = world.events_of(QUESTION_ASKED)
    assert isinstance(asked, dict) and asked["question"]["basis"] == {
        "kind": "typed",
        "ceiling_set": False,
    }


async def test_the_term_the_last_card_showed_is_a_confirmation_not_a_new_card(
    world: World,
) -> None:
    await world.tools.set_loan(None, "60000")
    world.engine.comfortable_terms = 78
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    await world.tools.ask_term(None)

    with pytest.raises(ToolError, match="call set_term with 78"):
        await world.tools.ask_term(78)

    assert len(world.events_of(QUESTION_ASKED)) == 1


async def test_another_term_after_a_card_gets_its_own_card(world: World) -> None:
    await world.tools.set_loan(None, "60000")
    world.engine.comfortable_terms = 78
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    await world.tools.ask_term(None)
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]

    await world.tools.ask_term(48)

    first, second = world.events_of(QUESTION_ASKED)
    assert isinstance(first, dict) and first["question"]["term_months"] == 78
    assert isinstance(second, dict) and second["question"]["term_months"] == 48


async def test_ask_offer_puts_the_form_on_the_screen_with_what_was_said(world: World) -> None:
    await world.tools.set_loan("רכב", "60000")
    track = {"rate_kind": "prime", "rate": "0.5", "cpi_linked": False}

    result = await world.tools.ask_offer("קרן הפנסיה", [track], None)

    assert result == ASKED_RESULT
    assert world.events_of(QUESTION_ASKED) == [
        {
            "question": {
                "kind": "offer",
                "lender": "קרן הפנסיה",
                "tracks": [track],
                "max_term_months": None,
            },
            "lead_in": None,
        }
    ]


async def test_ask_offer_with_nothing_missing_names_save_offer(world: World) -> None:
    await world.tools.set_loan("רכב", "60000")
    track = {"rate_kind": "prime", "rate": "1", "cpi_linked": False}

    with pytest.raises(ToolError, match="save_offer and max_term_months=84"):
        await world.tools.ask_offer("קרן הפנסיה", [track], 84)

    assert world.events_of(QUESTION_ASKED) == []


async def test_ask_offer_with_nothing_said_opens_an_empty_form(world: World) -> None:
    await world.tools.set_loan(None, "60000")

    await world.tools.ask_offer(None, [], None)

    assert world.events_of(QUESTION_ASKED) == [
        {
            "question": {"kind": "offer", "lender": None, "tracks": [], "max_term_months": None},
            "lead_in": None,
        }
    ]


async def test_ask_offer_before_a_loan_names_set_loan(world: World) -> None:
    with pytest.raises(ToolError, match="set_loan"):
        await world.tools.ask_offer(None, [], None)
    assert world.events_of(QUESTION_ASKED) == []


async def test_ask_term_needs_a_loan(world: World) -> None:
    with pytest.raises(ToolError, match="set_loan"):
        await world.tools.ask_term(None)

    assert world.sink.events == []


async def test_set_term_stores_and_emits(world: World) -> None:
    await world.tools.set_loan(None, "60000")

    summary = await world.tools.set_term(60)

    assert (await world.check()).term_months == 60
    assert world.events_of(TERM_SET) == [{"term_months": 60}]
    assert "term_months: 60" in summary.splitlines()


@pytest.mark.parametrize("term", [5, 121])
async def test_set_term_refuses_a_term_outside_6_to_120(world: World, term: int) -> None:
    await world.tools.set_loan(None, "60000")

    with pytest.raises(ToolError, match="between 6 and 120"):
        await world.tools.set_term(term)
    with pytest.raises(ToolError, match="between 6 and 120"):
        await world.tools.ask_term(term)

    assert (await world.check()).term_months is None


async def test_set_ceiling_stores_a_stated_ceiling(world: World) -> None:
    summary = await world.tools.set_ceiling("1500")

    check = await world.check()
    assert (check.payment_ceiling, check.ceiling_source) == (Decimal(1500), "stated")
    assert world.events_of(CEILING_SET) == [{"payment_ceiling": "1500", "ceiling_source": "stated"}]
    assert "payment_ceiling: 1500" in summary.splitlines()


@pytest.mark.parametrize("amount", ["0", "-10"])
async def test_set_ceiling_refuses_a_ceiling_that_is_not_positive(
    world: World, amount: str
) -> None:
    with pytest.raises(ToolError, match="greater than zero"):
        await world.tools.set_ceiling(amount)

    assert (await world.check()).payment_ceiling is None


async def test_update_finances_saves_and_reports_the_ceiling(world: World) -> None:
    summary = await world.tools.update_finances(net_fixed_income="18000", fixed_expenses="9000")

    check = await world.check()
    assert (check.payment_ceiling, check.ceiling_source) == (Decimal("4700.00"), "finances")
    assert world.sink.events[-1].type == FINANCES_UPDATED
    lines = summary.splitlines()
    assert {"net_fixed_income: 18000", "missing: none", "payment_ceiling: 4700.00"} <= set(lines)


async def test_update_finances_rejects_a_negative_figure_naming_it(world: World) -> None:
    with pytest.raises(ToolError, match="fixed_expenses cannot be negative"):
        await world.tools.update_finances(fixed_expenses="-100")

    assert world.sink.events == []


async def test_update_finances_passes_an_engine_refusal_to_the_model(world: World) -> None:
    world.engine.assess_error = EngineError("profile.net_fixed_income: too large")

    with pytest.raises(ToolError, match="too large.*nothing was saved"):
        await world.tools.update_finances(net_fixed_income="18000", fixed_expenses="9000")

    assert world.finances.rows == {}


async def test_a_ceiling_before_any_option_shows_and_saves_the_term_it_decides(
    world: World,
) -> None:
    """A ceiling the person names settles the term: the card for it is shown and its term saved,
    and the model is told to go on to the offer form."""
    await world.tools.set_loan("רכב", "40000")
    before_card = await world.tools.set_ceiling("1200")
    world.engine.comfortable_terms = 72
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    await world.tools.ask_term(None)
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]

    result = await world.tools.set_ceiling("1500")

    assert "next_step" not in before_card

    assert (await world.check()).term_months == 72
    question = world.events_of(QUESTION_ASKED)[-1]["question"]
    assert (question["kind"], question["term_months"]) == ("term", 72)
    assert question["basis"]["kind"] == "ceiling"
    assert "term card for 72 months and saved it" in result
    assert "Call ask_offer" in result


async def test_a_term_named_after_the_confirmed_one_shows_its_card_and_saves_it(
    world: World,
) -> None:
    """Before any option, a new term the person names is shown with its first payment and saved,
    and the model is told to show the offer form again; the first confirmation shows no card."""
    await world.tools.set_loan("רכב", "45000")
    first = await world.tools.set_term(54)
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]

    result = await world.tools.set_term(36)

    assert "next_step" not in first
    assert (await world.check()).term_months == 36
    (question,) = [event["question"] for event in world.events_of(QUESTION_ASKED)]
    assert (question["kind"], question["term_months"]) == ("term", 36)
    assert question["basis"]["kind"] == "typed"
    assert "saved it as the check's term" in result
    assert "Call ask_offer" in result


async def test_a_ceiling_change_asks_to_recheck_the_recommendation(world: World) -> None:
    await ready_for_recommendation(world)
    before = await world.tools.set_ceiling("2500")
    # The example fits with room, so the engine also prices it at the shorter term it finds.
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.recommend()

    stated = await world.tools.set_ceiling("2000")
    partial = await world.tools.update_finances(net_fixed_income="18000")
    derived = await world.tools.update_finances(fixed_expenses="9000")

    assert "under recommend" not in before
    assert "under recommend" in stated
    assert "under recommend" not in partial
    assert "under recommend" in derived


async def test_save_offer_stores_engine_figures_and_emits_structured(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]
    world.engine.calls.clear()

    summary = await world.tools.save_offer([PRIME_TRACK], lender="Bank", offer_date="2026-10-20")

    assert world.engine.calls == [("simulate", {"tracks": [PRIME_TRACK]})]
    (option,) = await world.options.list(CHECK)
    assert option.id == "option-1"
    assert option.summary == PRIME_SIMULATION.figures
    assert option.loan == {"tracks": [PRIME_TRACK]}
    assert (option.source, option.lender, option.offer_date.isoformat()) == (
        "offer",
        "Bank",
        "2026-10-20",
    )
    # The check had no term, so the offer's own becomes it.
    event, term_set = world.sink.events[-2:]
    assert term_set.type == "term.set"
    assert term_set.data == {"term_months": PRIME_TRACK["term_months"]}
    assert event.type == "option.saved"
    assert event.data["option_id"] == "option-1"
    assert event.data["result"] == PRIME_SIMULATION.structured
    assert event.data["figures"] == PRIME_SIMULATION.figures.to_json()
    track, next_step = summary.splitlines()
    assert track.startswith("track 1: option_id option-1, ")
    # The model reads amounts to the shekel, as the person does.
    for figure in ("first_payment 1888", "worst_peak_payment 2039", "total_paid 90623"):
        assert figure in track
    assert "price interest_cost 10623 on 80000; rate_today 6.25%, below " in track
    assert "schedule" not in summary
    assert "under recommend" in next_step


async def test_save_offer_saves_every_track_as_an_option_of_its_own(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    world.engine.calls.clear()

    summary = await world.tools.save_offer([PRIME_TRACK, BALLOON_TRACK], "Fund", "2026-10-20")

    assert world.engine.calls == [
        ("simulate", {"tracks": [PRIME_TRACK]}),
        ("simulate", {"tracks": [BALLOON_TRACK]}),
    ]
    prime, balloon = await world.options.list(CHECK)
    assert (prime.loan, balloon.loan) == ({"tracks": [PRIME_TRACK]}, {"tracks": [BALLOON_TRACK]})
    assert {(option.source, option.lender) for option in (prime, balloon)} == {("offer", "Fund")}
    assert len(world.events_of("option.saved")) == 2
    lines = summary.splitlines()
    assert lines[0].startswith("track 1: option_id option-1, ")
    assert lines[1].startswith("track 2: option_id option-2, ")
    # Each track is compared with its sibling, which is saved by the same call.
    assert "against option option-2" in lines[0]
    assert "under recommend" in lines[-1]


async def test_save_offer_saves_none_of_its_tracks_when_one_is_refused(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    smaller = {**BALLOON_TRACK, "principal": "60000"}

    with pytest.raises(ToolError, match=r"tracks\[1\]: this loan borrows 60000"):
        await world.tools.save_offer([PRIME_TRACK, smaller], "Fund")

    assert await world.options.list(CHECK) == []
    assert world.events_of("option.saved") == []


async def test_save_offer_refuses_a_track_listed_twice_naming_both(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION, PRIME_SIMULATION]

    with pytest.raises(ToolError, match=r"tracks\[2\] repeats tracks\[0\]; list each track once"):
        await world.tools.save_offer([PRIME_TRACK, BALLOON_TRACK, PRIME_TRACK], "Fund")

    assert await world.options.list(CHECK) == []


THIRD_SIMULATION = peak_at(PRIME_SIMULATION, "2100")


async def examples_ready(world: World) -> None:
    """A loan of 80,000 at 48 months with no option yet, and the engine's three simulations."""
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION, THIRD_SIMULATION]
    world.sink.events.clear()


async def test_a_mortgage_takes_a_term_up_to_360_months(world: World) -> None:
    await world.tools.set_loan(None, "900000", mortgage=True)

    await world.tools.set_term(240)
    with pytest.raises(ToolError, match="between 1 and 360"):
        await world.tools.set_term(361)

    assert (await world.check()).term_months == 240


async def test_a_mortgage_with_no_term_that_fits_is_proposed_its_longest_term(
    world: World,
) -> None:
    await world.tools.set_loan(None, "900000", mortgage=True)
    world.engine.comfortable_terms = None
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    world.engine.calls.clear()

    await world.tools.ask_term(None)

    (asked,) = world.events_of(QUESTION_ASKED)
    assert cast(dict[str, Any], asked)["question"]["term_months"] == 360
    searched = {
        "principal": Decimal(900000),
        "payment_ceiling": FIRST_PAYMENT_TARGET,
        "any_track": False,
        "mortgage": True,
    }
    assert ("comfortable_term", searched) in world.engine.calls


async def test_a_mortgages_term_card_names_the_average_of_fixed_unlinked_mortgage_tracks(
    world: World,
) -> None:
    await world.tools.set_loan(None, "900000", mortgage=True)
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.ask_term(None)

    (asked,) = world.events_of(QUESTION_ASKED)
    assert cast(dict[str, Any], asked)["question"]["market"] == {
        "rate": "4.62",
        "month": "2026-08-01",
        "mortgage": True,
    }


async def test_a_mortgages_examples_are_mortgage_tracks_with_no_worst_case(world: World) -> None:
    await world.tools.set_loan(None, "900000", mortgage=True)
    await world.tools.set_term(240)
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]

    await world.tools.save_examples()

    options = await world.options.list(CHECK)
    tracks = [track for option in options for track in option.loan["tracks"]]
    assert [(track["mortgage"], track["term_months"]) for track in tracks] == [(True, 240)] * 2
    assert all(is_mortgage(option) for option in options)


async def test_an_offer_saved_on_a_mortgage_check_is_marked_a_mortgage_track(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000", mortgage=True)
    await world.tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.save_offer([PRIME_TRACK], "בנק מזרחי טפחות")

    (option,) = await world.options.list(CHECK)
    assert option.loan == {"tracks": [{**PRIME_TRACK, "mortgage": True}]}
    assert ("simulate", option.loan) in world.engine.calls


async def test_save_examples_saves_every_track_the_engine_suggests_in_one_call(
    world: World,
) -> None:
    await examples_ready(world)

    summary = await world.tools.save_examples()

    options = await world.options.list(CHECK)
    assert [option.source for option in options] == ["example"] * 3
    suggested = await world.engine.suggest(Decimal(80000), 48, mortgage=False)
    assert [option.loan for option in options] == [{"tracks": [track]} for track in suggested]
    assert len(world.events_of(OPTION_SAVED)) == 3
    first, second, third = summary.splitlines()
    assert first.startswith("example 1: track fixed 7.9, not linked, option_id option-1, ")
    assert second.startswith("example 2: track prime + 2.9, not linked, option_id option-2, ")
    assert third.startswith("example 3: track fixed 4, linked, option_id option-3, ")
    assert "assess" not in [name for name, _ in world.engine.calls]


async def test_save_examples_saves_none_when_the_engine_refuses_one(world: World) -> None:
    await examples_ready(world)
    priced = world.engine.simulate

    async def third_refused(loan: Mapping[str, object]) -> Simulation:
        if len(world.engine.simulations) == 1:
            raise EngineError("no rate is published")
        return await priced(loan)

    world.engine.simulate = third_refused  # type: ignore[method-assign]

    with pytest.raises(ToolError, match="example 3: .*no rate is published.*no example"):
        await world.tools.save_examples()

    assert await world.options.list(CHECK) == []
    assert world.events_of(OPTION_SAVED) == []


async def test_save_examples_keeps_an_example_already_saved_and_adds_the_missing(
    world: World,
) -> None:
    await examples_ready(world)
    (fixed, _, _) = await world.engine.suggest(Decimal(80000), 48, mortgage=False)
    world.engine.simulations.insert(0, PRIME_SIMULATION)
    await add_example(world, fixed)

    summary = await world.tools.save_examples()

    assert [option.id for option in await world.options.list(CHECK)] == [
        "option-1",
        "option-3",
        "option-4",
    ]
    assert len(world.events_of(OPTION_SAVED)) == 2
    assert summary.splitlines()[0].startswith("example 1: track fixed 7.9, not linked, option_id ")
    assert "option_id option-1, " in summary.splitlines()[0]


async def test_save_examples_needs_a_confirmed_term(world: World) -> None:
    await world.tools.set_loan(None, "80000")

    with pytest.raises(ToolError, match="ask_term"):
        await world.tools.save_examples()

    assert await world.options.list(CHECK) == []


async def test_save_examples_passes_on_the_engines_refusal_to_suggest(world: World) -> None:
    await examples_ready(world)
    world.engine.suggest_error = EngineError("no rate is published")

    with pytest.raises(ToolError, match="no rate is published"):
        await world.tools.save_examples()


async def test_a_real_offer_removes_the_examples_and_a_recommendation_naming_one(
    world: World,
) -> None:
    await ready_for_recommendation(world)
    await world.tools.recommend()
    world.sink.events.clear()
    world.engine.simulations = [PRIME_SIMULATION]

    summary = await world.tools.save_offer([PRIME_TRACK], "Bank")

    assert [option.id for option in await world.options.list(CHECK)] == ["option-3"]
    assert world.recommendations.rows == {}
    assert world.events_of(EXAMPLES_REMOVED) == [
        {"option_ids": ["option-1", "option-2"], "recommendation_removed": True}
    ]
    assert "against option" not in summary


async def test_an_offer_on_a_check_without_examples_removes_nothing(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.save_offer([PRIME_TRACK], "Bank")

    assert world.events_of(EXAMPLES_REMOVED) == []


async def test_an_example_is_refused_once_the_check_holds_an_offer(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], "Bank")

    await world.tools.set_term(48)

    with pytest.raises(ToolError, match="examples are no longer saved"):
        await world.tools.save_examples()

    assert len(await world.options.list(CHECK)) == 1


async def test_save_offer_refuses_a_principal_other_than_the_loan(world: World) -> None:
    await world.tools.set_loan(None, "60000")
    world.engine.simulations = [PRIME_SIMULATION]

    with pytest.raises(ToolError, match="80000.*60000"):
        await world.tools.save_offer([PRIME_TRACK])

    assert await world.options.list(CHECK) == []


async def test_save_offer_needs_a_loan(world: World) -> None:
    with pytest.raises(ToolError, match="set_loan"):
        await world.tools.save_offer([PRIME_TRACK])

    assert world.engine.calls == []


async def test_save_offer_engine_error_reaches_model(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulate_error = EngineError("tracks.0.term_months: must be at most 84")

    with pytest.raises(ToolError, match="tracks.0.term_months: must be at most 84"):
        await world.tools.save_offer([PRIME_TRACK], "Bank", "2026-10-20")

    assert await world.options.list(CHECK) == []


async def test_save_offer_rejects_an_offer_date_that_is_not_iso(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.calls.clear()

    with pytest.raises(ToolError, match="offer_date"):
        await world.tools.save_offer([PRIME_TRACK], None, "20/10/2026")

    assert world.engine.calls == []


async def test_an_offer_up_to_a_maximum_uses_the_first_payment_search_without_a_ceiling(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]
    long_offer = [{**PRIME_TRACK, "term_months": 84}]

    await world.tools.save_offer(long_offer, "Fund", None, 84)

    (asked,) = [args for name, args in world.engine.calls if name == "propose_offer_term"]
    assert asked == {"track": {**PRIME_TRACK, "term_months": 84}, "payment_limit": Decimal(1000)}
    (option,) = await world.options.list(CHECK)
    assert (only_track(option)["term_months"], option.max_term_months) == (24, 84)
    assert (await world.check()).term_months == 24
    assert world.events_of(TERM_SET) == [{"term_months": 24}]


@pytest.mark.parametrize("term_months", [None, 60])
@pytest.mark.parametrize("max_term_months", [None, 60])
async def test_a_balloon_with_no_end_sum_is_refused_to_the_model(
    world: World, term_months: int | None, max_term_months: int | None
) -> None:
    await world.tools.set_loan(None, "100000")
    if term_months is not None:
        await world.tools.set_term(term_months)
    before = list(world.sink.events)
    track = {name: said for name, said in WHOLE_CAR_BALLOON.items() if name != "balloon_amount"}

    with pytest.raises(ToolError) as refused:
        await world.tools.save_offer(
            [{**track, "term_months": 60}], "Bank", max_term_months=max_term_months
        )

    assert str(refused.value) == (
        "tracks[0]: balloon_amount must be above 0 when method is 'balloon'; correct it and call "
        "save_offer again"
    )
    assert world.sink.events == before


CHOSEN_TERM_WAY_OUT = (
    " If the person chose 36 themselves, omit max_term_months to save it at that term"
)


@pytest.mark.parametrize(
    ("term_months", "stated", "longest", "decided", "way_out"),
    [
        (None, 36, 84, 24, CHOSEN_TERM_WAY_OUT),
        (None, 72, 60, 24, ""),
        (48, 36, 84, 48, ""),
        (48, 72, 60, 48, ""),
        (72, 72, 60, 60, ""),
        (96, 36, 84, 84, ""),
    ],
)
async def test_a_term_beside_the_longest_one_is_refused_with_the_way_out_that_saves_it_right(
    world: World,
    term_months: int | None,
    stated: int,
    longest: int,
    decided: int,
    way_out: str,
) -> None:
    """Leaving the longest term out saves a fixed term, so it is named only for one the lender
    allows and no check term rules out."""
    await world.tools.set_loan(None, "80000")
    if term_months is not None:
        await world.checks.set_term(CHECK, term_months)
    before = list(world.sink.events)
    track = {**PRIME_TRACK, "term_months": stated}

    with pytest.raises(ToolError) as refused:
        await world.tools.save_offer([track], "Fund", max_term_months=longest)

    assert str(refused.value) == (
        f"tracks[0]: this offer allows up to {longest} months and the term to save is {decided}, "
        f"not {stated}; pass {longest} as term_months and the save decides the term.{way_out}"
    )
    assert await world.options.list(CHECK) == []
    assert world.sink.events == before


@pytest.mark.parametrize(
    ("term_months", "stated", "longest", "saved"),
    [(None, 72, 60, 24), (48, 36, 84, 48), (48, 72, 60, 48), (72, 72, 60, None)],
)
async def test_the_longest_term_passed_after_a_refusal_saves_within_it_or_waits_for_the_lender(
    world: World, term_months: int | None, stated: int, longest: int, saved: int | None
) -> None:
    await world.tools.set_loan(None, "80000")
    if term_months is not None:
        await world.checks.set_term(CHECK, term_months)
    world.engine.simulations = [PRIME_SIMULATION]
    world.engine.readings = MAX_READINGS
    with pytest.raises(ToolError):
        await world.tools.save_offer(
            [{**PRIME_TRACK, "term_months": stated}], "Fund", max_term_months=longest
        )

    await world.tools.save_offer(
        [{**PRIME_TRACK, "term_months": longest}], "Fund", max_term_months=longest
    )

    options = await world.options.list(CHECK)
    waiting = await world.awaiting.list(CHECK)
    if saved is None:
        assert options == []
        assert [(offer.term_months, offer.max_term_months) for offer in waiting] == [(60, 60)]
    else:
        assert [only_track(option)["term_months"] for option in options] == [saved]
        assert waiting == []


async def test_a_chosen_term_saved_without_the_longest_one_becomes_the_checks(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.save_offer([{**PRIME_TRACK, "term_months": 36}], "Fund")

    assert (await only_offer_track(world))["term_months"] == 36
    assert (await world.check()).term_months == 36


@pytest.mark.parametrize("stated", [24, 84])
async def test_an_open_offer_is_saved_at_once_by_its_longest_term_or_the_decided_one(
    world: World, stated: int
) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.save_offer(
        [{**PRIME_TRACK, "term_months": stated}], "Fund", max_term_months=84
    )

    assert (await only_offer_track(world))["term_months"] == 24


async def test_tracks_of_two_fixed_terms_are_refused_on_a_check_with_no_term(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    before = list(world.sink.events)

    with pytest.raises(ToolError) as refused:
        await world.tools.save_offer(
            [{**PRIME_TRACK, "term_months": 60}, {**PRIME_TRACK, "term_months": 36}], "Fund"
        )

    assert str(refused.value) == (
        "the tracks run for 36 and 60 months, and a check compares offers of one term, which its "
        "first offer sets; nothing was saved. Ask the person which term to compare, then save the "
        "tracks of that term alone"
    )
    assert await world.options.list(CHECK) == []
    assert (await world.check()).term_months is None
    assert world.sink.events == before


async def test_the_tracks_of_an_open_offer_share_the_longest_term_the_search_gives_any(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.tools.set_loan(None, "80000")
    dearer = replace(PRIME_SIMULATION.figures, total_paid=Decimal(99999))
    world.engine.simulations = [PRIME_SIMULATION, replace(PRIME_SIMULATION, figures=dearer)]

    async def longer_for_a_higher_margin(
        track: Mapping[str, object], payment_limit: Decimal
    ) -> ProposedTerm:
        return ProposedTerm(60 if track["prime_spread"] == "3" else 48, Decimal(990))

    monkeypatch.setattr(world.engine, "propose_offer_term", longer_for_a_higher_margin)

    open_track = {**PRIME_TRACK, "term_months": 84}
    tracks = [{**open_track, "prime_spread": "3"}, open_track]
    await world.tools.save_offer(tracks, "Fund", None, 84)

    options = await world.options.list(CHECK)
    assert [only_track(option)["term_months"] for option in options] == [60, 60]
    assert world.events_of(TERM_SET) == [{"term_months": 60}]


async def test_an_offer_up_to_a_maximum_uses_the_comfortable_search_with_a_ceiling(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_ceiling("2500")
    world.engine.offer_terms = OfferTerm(term_months=48, comfortable=True)
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.save_offer([PRIME_TRACK], "Fund", None, 84)

    (asked,) = [args for name, args in world.engine.calls if name == "offer_term"]
    assert asked == {
        "track": {**PRIME_TRACK, "term_months": 84},
        "payment_ceiling": Decimal(2500),
    }
    assert len(await world.options.list(CHECK)) == 1


async def test_the_engine_refusing_an_offer_term_reaches_the_model(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_ceiling("2500")
    world.engine.simulations = [PRIME_SIMULATION]
    world.engine.offer_term_error = EngineError("term_months too long")

    with pytest.raises(ToolError, match="term_months too long"):
        await world.tools.save_offer([PRIME_TRACK], "Fund", None, 84)


async def test_an_open_offer_is_priced_at_the_confirmed_term(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(72)
    world.engine.simulations = [PRIME_SIMULATION]
    world.engine.calls.clear()

    await world.tools.save_offer([{**PRIME_TRACK, "term_months": 84}], "Fund", None, 84)

    assert "propose_offer_term" not in [name for name, _ in world.engine.calls]
    (saved,) = await world.options.list(CHECK)
    assert (only_track(saved)["term_months"], saved.max_term_months) == (72, 84)


async def test_an_offer_shorter_than_the_term_is_priced_at_its_maximum(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(72)
    world.engine.simulations = [PRIME_SIMULATION]

    world.engine.readings = MAX_READINGS

    await world.tools.save_offer([{**PRIME_TRACK, "term_months": 60}], "Fund", None, 60)

    (waiting,) = await world.awaiting.list(CHECK)
    assert (waiting.term_months, waiting.max_term_months) == (60, 60)


async def test_a_new_term_prices_the_open_offers_again_and_holds_fixed_ones_for_their_lender(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION, PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], "Open", None, 84)
    await world.tools.save_offer([PRIME_TRACK], "Fixed")
    world.engine.calls.clear()
    world.sink.events.clear()

    result = await world.tools.set_term(60)

    assert "offers_repriced: option-1" in result
    assert "offers_awaiting: option-2" in result
    assert [name for name, _ in world.engine.calls] == ["simulate", "offer_readings"]
    assert world.engine.calls[0] == (
        "simulate",
        {"tracks": [{**PRIME_TRACK, "term_months": 60}]},
    )
    (open_offer,) = await world.options.list(CHECK)
    assert open_offer.loan == {"tracks": [{**PRIME_TRACK, "term_months": 60}]}
    (fixed_offer,) = await world.awaiting.list(CHECK)
    assert (fixed_offer.id, fixed_offer.lender) == ("option-2", "Fixed")
    assert (fixed_offer.term_months, fixed_offer.max_term_months) == (48, None)
    assert [event.type for event in world.sink.events] == [
        "term.set",
        "options.removed",
        "offer.awaiting",
        "option.saved",
    ]


async def test_an_offer_the_engine_cannot_price_at_the_new_term_saves_nothing(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], "Open", None, 84)
    world.engine.simulate_error = EngineError("rate not priced")

    with pytest.raises(ToolError, match="rate not priced"):
        await world.tools.set_term(60)

    assert (await world.check()).term_months == 48


def figures_of(first_payment: str, total_paid: str) -> Simulation:
    return Simulation(
        replace(
            PRIME_SIMULATION.figures,
            first_payment=Decimal(first_payment),
            total_paid=Decimal(total_paid),
        ),
        PRIME_SIMULATION.structured,
    )


async def test_a_saved_option_is_compared_with_the_others_of_its_term(world: World) -> None:
    await world.tools.set_loan(None, "24000")
    fixed, prime = {**PRIME_TRACK, "principal": "24000"}, {**PRIME_TRACK, "principal": "24000"}
    world.engine.simulations = [figures_of("751", "27035"), figures_of("748", "26935")]
    await world.tools.save_offer([fixed], "Fund")

    result = await world.tools.save_offer([prime], "Bank")

    assert (
        "compared against option option-1: first_payment 3 נמוך (זניח), total_paid 100 נמוך (במקצת)"
    ) in result


async def test_a_clear_gap_is_marked_clear_and_an_offer_of_another_term_is_refused(
    world: World,
) -> None:
    await world.tools.set_loan(None, "24000")
    track = {**PRIME_TRACK, "principal": "24000"}
    world.engine.simulations = [
        figures_of("751", "27035"),
        figures_of("900", "30000"),
        figures_of("500", "29000"),
    ]
    await world.tools.save_offer([track], "Fund")
    clear = await world.tools.save_offer([track], "Bank")
    longer = {**track, "term_months": track["term_months"] + 12}

    assert "first_payment 149 גבוה (ברור), total_paid 2965 גבוה (ברור)" in clear
    # The first offer gave the check its term, and options of different terms never compare.
    with pytest.raises(ToolError, match="options of different terms are never compared"):
        await world.tools.save_offer([longer], "Agency")


async def two_offer_tracks(world: World) -> None:
    """A loan of 24,000 and one lender's two tracks for it: option-1 costs 27,035 in total and
    option-2 26,935."""
    await world.tools.set_loan(None, "24000")
    world.engine.simulations = [figures_of("751", "27035"), figures_of("748", "26935")]
    track = {**PRIME_TRACK, "principal": "24000"}
    await world.tools.save_offer([track, {**track, "prime_spread": "1"}], "Fund")


async def test_recommend_prefers_the_cheapest_in_total_with_the_next_as_the_alternative(
    world: World,
) -> None:
    await two_offer_tracks(world)

    result = await world.tools.recommend()

    recommendation = world.recommendations.rows[CHECK]
    assert (recommendation.preferred_option_id, recommendation.alternative_option_id) == (
        "option-2",
        "option-1",
    )
    assert recommendation.person_choice is None
    (presented,) = world.events_of(RECOMMENDATION_PRESENTED)
    assert presented["reasoning"] == WHY_CHEAPEST
    assert "chosen_by: the rule" in result


async def test_choose_option_recommends_a_dearer_option_in_the_persons_words(
    world: World,
) -> None:
    await two_offer_tracks(world)
    await world.tools.recommend()

    result = await world.tools.choose_option("option-1", "אני שונאת הפתעות")

    recommendation = world.recommendations.rows[CHECK]
    assert (recommendation.preferred_option_id, recommendation.alternative_option_id) == (
        "option-1",
        "option-2",
    )
    assert recommendation.person_choice == "אני שונאת הפתעות"
    presented = world.events_of(RECOMMENDATION_PRESENTED)[-1]
    assert presented["reasoning"] == _WHY_CHOSEN.format(words="אני שונאת הפתעות")
    assert "chosen_by: the person" in result


async def test_the_persons_choice_stands_while_it_fits_and_yields_to_the_rule_once_it_does_not(
    world: World,
) -> None:
    await world.tools.set_loan(None, "24000")
    await world.tools.set_term(48)
    dearer = peak_at(figures_of("760", "27400"), "2850")
    world.engine.simulations = [figures_of("751", "27035"), dearer]
    track = {**PRIME_TRACK, "principal": "24000"}
    await world.tools.save_offer([track, {**track, "prime_spread": "2"}], "Fund")
    await world.tools.choose_option("option-2", "את השני")

    await world.tools.set_ceiling("3000")
    await world.tools.recommend()
    kept = world.recommendations.rows[CHECK]
    await world.tools.set_ceiling("2500")
    await world.tools.recommend()
    ruled = world.recommendations.rows[CHECK]

    assert (kept.preferred_option_id, kept.person_choice) == ("option-2", "את השני")
    assert (ruled.preferred_option_id, ruled.person_choice) == ("option-1", None)


async def test_a_recommendation_says_when_its_preferred_option_is_the_one_shown_before(
    world: World,
) -> None:
    """The result marks a preferred option the card showed before the change, here a new ceiling,
    so the model does not present it a second time and says how what is new stands against it;
    a first recommendation carries no mark."""
    await two_offer_tracks(world)
    first = await world.tools.recommend()
    await world.tools.set_ceiling("3000")
    kept = await world.tools.recommend()

    assert "preferred_unchanged" not in first
    (unchanged,) = [line for line in kept.splitlines() if line.startswith("preferred_unchanged:")]
    assert "a new offer by how it compares with the preferred option" in unchanged
    assert "Never only that the offer was saved" in unchanged


async def test_choose_option_refuses_empty_words(world: World) -> None:
    await two_offer_tracks(world)

    with pytest.raises(ToolError, match="person_words is empty"):
        await world.tools.choose_option("option-1", "  ")

    assert world.recommendations.rows == {}


async def fitting_with_room(world: World, offered: OfferTerm, **offer: object) -> str:
    """A loan of 24,000 at 48 months under a ceiling of 3,000, its one option, an offer from Fund
    with a worst-case payment of 2,039, presented; the engine's search answers offered."""
    await world.tools.set_loan(None, "24000")
    await world.tools.set_ceiling("3000")
    await world.tools.set_term(48)
    world.engine.simulations = [figures_of("751", "27035"), figures_of("1100", "26400")]
    world.engine.offer_terms = offered
    track = {**PRIME_TRACK, "principal": "24000"}
    await world.tools.save_offer([track], "Fund", **offer)
    return await world.tools.recommend()


async def test_a_fitting_recommendation_names_its_margin_under_the_ceiling(world: World) -> None:
    result = await fitting_with_room(world, OfferTerm(term_months=48, comfortable=True))

    assert "preferred_ceiling_margin: 1112 (37%)" in result.splitlines()
    assert "alternative_ceiling_margin" not in result
    assert "next_step" not in result


async def test_an_option_whose_payment_never_changes_gives_no_historical_figures(
    world: World,
) -> None:
    """A fixed unlinked track has no worst case in history; its figures say the payment never
    changes and leave the three historical figures out, so no reply has a period to describe."""
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    steady = replace(
        PRIME_SIMULATION.figures, worst_peak_payment=None, worst_start=None, worst_end=None
    )
    world.engine.simulations = [replace(PRIME_SIMULATION, figures=steady)]
    await add_example(world, PRIME_TRACK)

    result = await world.tools.recommend()

    (figures,) = [line for line in result.splitlines() if line.startswith("preferred_figures: ")]
    assert "payment_changes never" in figures
    assert "worst" not in figures


async def test_a_fitting_recommendation_names_the_margin_of_its_alternative_too(
    world: World,
) -> None:
    await world.tools.set_loan(None, "24000")
    await world.tools.set_ceiling("3000")
    await world.tools.set_term(48)
    dearer = figures_of("760", "27400")
    world.engine.simulations = [
        figures_of("751", "27035"),
        peak_at(dearer, "2850"),
    ]
    track = {**PRIME_TRACK, "principal": "24000"}
    await world.tools.save_offer([track, {**track, "prime_spread": "2"}], "Fund")

    result = await world.tools.recommend()

    lines = result.splitlines()
    assert "preferred_ceiling_margin: 1112 (37%)" in lines
    assert "alternative_ceiling_margin: 150 (5%)" in lines


async def test_room_under_the_ceiling_offers_the_shortest_term_that_still_fits(
    world: World,
) -> None:
    result = await fitting_with_room(
        world, OfferTerm(term_months=24, comfortable=True), max_term_months=84
    )

    asked = [args for name, args in world.engine.calls if name == "offer_term"][-1]
    assert asked == {
        "track": {**PRIME_TRACK, "principal": "24000"},
        "payment_ceiling": Decimal(3000),
    }
    assert world.engine.calls[-1] == (
        "simulate",
        {"tracks": [{**PRIME_TRACK, "principal": "24000", "term_months": 24}]},
    )
    (next_step,) = [line for line in result.splitlines() if line.startswith("next_step")]
    assert "at 24 months" in next_step
    assert "635 less in total than at 48 months" in next_step
    assert "a term card for 24 months" in next_step
    assert "the reply says nothing of them" in next_step


async def test_an_unchanged_recommendation_with_a_term_card_confirms_the_change_alone(
    world: World,
) -> None:
    """The term card that follows answers the change, so the reply says nothing of the
    recommendation standing."""
    await fitting_with_room(world, OfferTerm(term_months=24, comfortable=True), max_term_months=84)
    world.engine.simulations = [figures_of("1100", "26400")]

    again = await world.tools.recommend()

    (unchanged,) = [line for line in again.splitlines() if line.startswith("preferred_unchanged")]
    assert "a term card follows your reply" in unchanged
    assert "only one sentence confirming the change the person made" in unchanged


async def test_the_card_of_the_suggested_shorter_term_states_what_it_saves(world: World) -> None:
    """The card prices the recommended offer itself, so it names no market rate."""
    await fitting_with_room(world, OfferTerm(term_months=24, comfortable=True), max_term_months=84)
    world.sink.events.clear()
    world.engine.simulations = [figures_of("1100", "26400")]

    await world.tools.ask_term(24)

    (asked,) = world.events_of(QUESTION_ASKED)
    assert isinstance(asked, dict)
    question = asked["question"]
    assert question["first_payment"] == "1100"
    assert "market" not in question
    assert question["basis"] == {
        "kind": "shorter",
        "amount": "3000",
        "from_term_months": 48,
        "worst_payment": "1888",
        "above": None,
        "saving": "635",
    }


async def test_the_shorter_term_card_of_a_grace_option_states_its_later_payment(
    world: World,
) -> None:
    await fitting_with_room(world, OfferTerm(term_months=24, comfortable=True), max_term_months=84)
    world.sink.events.clear()
    shorter = figures_of("1100", "26400")
    figures = replace(
        shorter.figures, first_payment=Decimal(400), payment_after_grace=Decimal(1100)
    )
    world.engine.simulations = [replace(shorter, figures=figures)]

    await world.tools.ask_term(24)

    (asked,) = world.events_of(QUESTION_ASKED)
    assert isinstance(asked, dict)
    assert asked["question"]["first_payment"] == "1100"


async def test_a_shorter_term_a_near_miss_above_the_ceiling_is_offered_with_the_excess(
    world: World,
) -> None:
    """No shorter term fits a ceiling of 3,000, but 42 months passes it by 20, under 1% of it."""
    await world.tools.set_loan(None, "24000")
    await world.tools.set_ceiling("3000")
    await world.tools.set_term(48)
    near = peak_at(figures_of("2990", "26400"), "3019.40")
    world.engine.simulations = [figures_of("751", "27035"), near]
    world.engine.offer_terms = OfferTerm(term_months=48, comfortable=True)
    await world.tools.save_offer(
        [{**PRIME_TRACK, "principal": "24000"}], "Fund", max_term_months=84
    )

    result = await world.tools.recommend()

    (next_step,) = [line for line in result.splitlines() if line.startswith("next_step")]
    assert "at 42 months the preferred option passes the ceiling by only 20" in next_step
    world.sink.events.clear()
    world.engine.simulations = [near]
    await world.tools.ask_term(42)
    (asked,) = world.events_of(QUESTION_ASKED)
    assert isinstance(asked, dict)
    assert asked["question"]["basis"]["above"] == "20"


async def test_a_shorter_term_beyond_a_near_miss_is_not_offered(world: World) -> None:
    await world.tools.set_loan(None, "24000")
    await world.tools.set_ceiling("3000")
    await world.tools.set_term(48)
    world.engine.simulations = [
        figures_of("751", "27035"),
        peak_at(figures_of("2990", "26400"), "3031"),
    ]
    world.engine.offer_terms = OfferTerm(term_months=48, comfortable=True)
    await world.tools.save_offer(
        [{**PRIME_TRACK, "principal": "24000"}], "Fund", max_term_months=84
    )

    result = await world.tools.recommend()

    assert "next_step" not in result


async def test_another_term_typed_after_a_suggestion_is_a_typed_one(world: World) -> None:
    await fitting_with_room(world, OfferTerm(term_months=24, comfortable=True), max_term_months=84)
    world.sink.events.clear()
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION, figures_of("1100", "26400")]

    await world.tools.ask_term(36)

    (asked,) = world.events_of(QUESTION_ASKED)
    assert isinstance(asked, dict) and asked["question"]["basis"] == {
        "kind": "typed",
        "ceiling_set": True,
    }


async def test_an_offer_with_a_fixed_term_is_not_offered_a_shorter_one(world: World) -> None:
    result = await fitting_with_room(world, OfferTerm(term_months=24, comfortable=True))

    assert "offer_term" not in [name for name, _ in world.engine.calls]
    assert "next_step" not in result


def test_an_option_fits_a_ceiling_it_passes_by_less_than_shows_in_whole_shekels() -> None:
    def option(peak_payment: str) -> Option:
        figures = replace(PRIME_SIMULATION.figures, peak_payment=Decimal(peak_payment))
        return Option(
            "o1", CHECK, {"tracks": [PRIME_TRACK]}, "offer", None, None, None, figures, NOW
        )

    within, above = option("1582.30"), option("1582.50")

    assert fitting_options([within, above], Decimal(1582)) == [within]


def test_the_model_reads_figures_up_to_a_rate_change_only_for_a_rate_that_changes() -> None:
    track = {**PRIME_TRACK, "rate_kind": "fixed", "mortgage": True}
    change = UntilChange(36, Decimal("42000.40"), Decimal("90000.60"))
    figures = replace(PRIME_SIMULATION.figures, until_change=change)
    option = Option("o1", CHECK, {"tracks": [track]}, "offer", None, None, None, figures, NOW)

    assert _money_figures(option)["until_change"] == {
        "months": 36,
        "paid": Decimal(42000),
        "balance": Decimal(90001),
    }
    assert "until_change" not in _money_figures(replace(option, summary=PRIME_SIMULATION.figures))


def test_the_model_reads_a_payment_after_grace_only_for_a_grace_option() -> None:
    figures = replace(PRIME_SIMULATION.figures, payment_after_grace=Decimal("2100.40"))
    track = {**PRIME_TRACK, "grace_months": 12}
    option = Option("o1", CHECK, {"tracks": [track]}, "offer", None, None, None, figures, NOW)

    assert _money_figures(option)["payment_after_grace"] == Decimal(2100)
    plain = replace(option, summary=PRIME_SIMULATION.figures)
    assert "payment_after_grace" not in _money_figures(plain)


def test_a_fixed_grace_option_gives_both_payments_and_never_calls_its_payment_unchanging() -> None:
    figures = replace(
        PRIME_SIMULATION.figures,
        first_payment=Decimal(500),
        payment_after_grace=Decimal("2349.40"),
        worst_peak_payment=None,
        worst_start=None,
        worst_end=None,
    )
    track = {**PRIME_TRACK, "grace_months": 12}
    option = Option("o1", CHECK, {"tracks": [track]}, "offer", None, None, None, figures, NOW)

    told = _money_figures(option)

    assert told["first_payment"] == "500 (interest only for the first 12 months)"
    assert told["payment_after_grace"] == Decimal(2349)
    assert "payment_changes" not in told


async def test_a_recommendation_gives_the_named_options_current_figures(world: World) -> None:
    await ready_for_recommendation(world)

    result = await world.tools.recommend()

    lines = result.splitlines()
    assert any(
        line.startswith("alternative_figures: term_months 48, first_payment ") for line in lines
    )
    (preferred,) = [line for line in lines if line.startswith("preferred_figures: ")]
    assert preferred == (
        "preferred_figures: term_months 48, first_payment 1888, peak_payment 1888, "
        "worst_peak_payment 2039, worst_start 2022-04-01, worst_end 2026-03-01, "
        "total_paid_low 90550, total_paid_high 96665, balloon_due none, "
        f"total_paid 90623, rate_as_of {PRIME_SIMULATION.figures.rate_as_of}, "
        f"cpi_as_of {PRIME_SIMULATION.figures.cpi_as_of}"
    )
    (preferred_price,) = [line for line in lines if line.startswith("preferred_price: ")]
    assert preferred_price == (
        "preferred_price: interest_cost 10623 on 80000; rate_today 6.25%, below the average "
        "bank rate on consumer loans of 7.9% as of 2026-08"
    )
    (alternative_price,) = [line for line in lines if line.startswith("alternative_price: ")]
    assert alternative_price == (
        "alternative_price: interest_cost 16050 on 80000, the CPI's rise included; rate_today "
        "4.9% on top of the CPI, not comparable with the unlinked average"
    )
    assert not any(line.startswith("only_option: ") for line in lines)


async def test_one_real_offer_alone_is_evaluated_with_its_price_not_recommended(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], lender="לאומי")

    result = await world.tools.recommend()

    lines = result.splitlines()
    assert "preferred_price: interest_cost 10623 on 80000; rate_today 6.25%, below " in "\n".join(
        lines
    )
    (only,) = [line for line in lines if line.startswith("only_option: ")]
    for words in ("only offer", "never call it preferred or recommended"):
        assert words in only
    assert "interest_cost" not in only
    assert "another offer" in only
    (presented,) = world.events_of(RECOMMENDATION_PRESENTED)
    assert presented["reasoning"] == WHY_ONLY


async def test_an_option_saved_before_the_engine_priced_rates_gives_only_its_interest_cost(
    world: World,
) -> None:
    await ready_for_recommendation(world)
    (prime, _) = await world.options.list(CHECK)
    await world.options.replace(replace(prime, summary=replace(prime.summary, price=None)))

    result = await world.tools.recommend()

    assert "preferred_price: interest_cost 10623 on 80000\n" in result


async def test_recommendation_needs_a_loan(world: World) -> None:
    with pytest.raises(ToolError, match="set_loan"):
        await world.tools.recommend()

    assert world.recommendations.rows == {}


async def test_recommendation_without_a_ceiling_is_unchecked(world: World) -> None:
    await ready_for_recommendation(world)

    summary = await world.tools.recommend()

    recommendation = world.recommendations.rows[CHECK]
    assert (recommendation.preferred_option_id, recommendation.alternative_option_id) == (
        "option-1",
        "option-2",
    )
    assert recommendation.loan_amount == Decimal(80000)
    assert recommendation.payment_ceiling is None
    assert not recommendation.checked
    assert recommendation.created_at == world.clock.value
    assert world.engine.calls == []
    (event,) = world.sink.events
    assert event.type == RECOMMENDATION_PRESENTED
    assert {key: event.data[key] for key in ("loan_amount", "payment_ceiling", "checked")} == {
        "loan_amount": "80000",
        "payment_ceiling": None,
        "checked": False,
    }
    preferred = event.data["preferred"]
    assert isinstance(preferred, dict) and preferred["option_id"] == "option-1"
    assert event.data["reasoning"] == WHY_CHEAPEST
    assert {"checked: false", "payment_ceiling: none"} <= set(summary.splitlines())


async def test_recommendation_within_a_ceiling_is_checked(world: World) -> None:
    await ready_for_recommendation(world)
    await world.tools.set_ceiling("2500")
    # The example fits with room, so the engine also prices it at the shorter term it finds.
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.recommend()

    recommendation = world.recommendations.rows[CHECK]
    assert recommendation.payment_ceiling == Decimal(2500)
    assert recommendation.checked
    (presented,) = world.events_of(RECOMMENDATION_PRESENTED)
    assert presented["reasoning"] == _WHY_CHEAPEST_FITTING


async def test_nothing_fitting_at_the_term_presents_above_the_ceiling_and_names_a_longer_term(
    world: World,
) -> None:
    await ready_for_recommendation(world)
    await world.tools.set_ceiling("1000")
    world.engine.comfortable_terms = 84
    world.engine.simulations = [
        peak_at(BALLOON_SIMULATION, "932"),
        peak_at(PRIME_SIMULATION, "1004"),
    ]

    summary = await world.tools.recommend()

    assert "option-2" in summary and "1376.53" in summary and "1000" in summary
    assert "card marks the recommendation above the ceiling" in summary
    assert "84 months" in summary
    assert "fixed track" in summary and "932" in summary
    assert "prime track" not in summary
    assert "the recommendation stands" in summary
    searched = {"principal": Decimal(80000), "payment_ceiling": Decimal(1000), "any_track": True}
    assert ("comfortable_term", searched) in world.engine.calls
    assert ("suggest", {"principal": Decimal(80000), "term_months": 84}) in world.engine.calls
    recommendation = world.recommendations.rows[CHECK]
    assert (recommendation.preferred_option_id, recommendation.payment_ceiling) == (
        "option-2",
        Decimal(1000),
    )
    assert (await world.check()).term_months == 48
    assert len(await world.options.list(CHECK)) == 2
    (presented,) = world.events_of(RECOMMENDATION_PRESENTED)
    assert presented["reasoning"] == f"{_WHY_NONE_FITS} {EXAMPLE_END_SUM}"


async def offer_above_the_ceiling(world: World, offered: OfferTerm, **offer: object) -> str:
    """A real offer of 80,000 at 48 months whose worst case is above a ceiling of 1,000,
    recommended; offered answers the engine's search over the offer's terms."""
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    world.engine.simulations = [peak_at(PRIME_SIMULATION, "1004")]
    await world.tools.save_offer([PRIME_TRACK], "Bank", **offer)
    await world.tools.set_ceiling("1000")
    world.engine.offer_terms = offered
    return await world.tools.recommend()


async def test_an_equal_principal_offer_above_the_ceiling_names_when_it_fits_and_the_raise(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    falling = engine_fixture("simulate_loan_unlinked_prime")
    rows = falling["tracks"][0]["schedule"]
    for row in rows:
        row["payment"] = str(2100 - 10 * row["month"])
    world.engine.simulations = [replace(peak_at(PRIME_SIMULATION, "2090"), structured=falling)]
    await world.tools.save_offer([{**PRIME_TRACK, "method": "equal_principal"}], "Bank")
    await world.tools.set_ceiling("2000")
    world.engine.offer_terms = OfferTerm(term_months=48, comfortable=True)

    summary = await world.tools.recommend()

    assert "repaid by equal principal" in summary
    assert "2090 in the first month and 1620 in the last" in summary
    assert "at or below the ceiling from month 10 of 48" in summary
    assert "raise the payment ceiling to 2090" in summary


async def test_an_offer_above_the_ceiling_names_a_longer_term_its_lender_allows(
    world: World,
) -> None:
    summary = await offer_above_the_ceiling(
        world, OfferTerm(term_months=72, comfortable=True), max_term_months=84
    )

    assert "At 72 months option option-1 fits the ceiling" in summary
    assert "comfortable_term" not in [name for name, _ in world.engine.calls]


async def test_an_offer_above_the_ceiling_that_fits_on_the_terms_card_is_left_to_the_card(
    world: World,
) -> None:
    # The card prices the offer at 54 and 60 months, and the offer fits from 54.
    summary = await offer_above_the_ceiling(
        world, OfferTerm(term_months=54, comfortable=True), max_term_months=84
    )

    assert "after your reply the screen shows a card" in summary
    assert "At 54 months" not in summary
    assert await world.tools.longer_terms_due() == ("Bank", 48)


@pytest.mark.parametrize(
    ("offered", "offer"),
    [
        # Fits only at a term beyond the two the card prices, so the model offers it.
        (OfferTerm(term_months=72, comfortable=True), {"max_term_months": 84}),
        (OfferTerm(term_months=84, comfortable=False), {"max_term_months": 84}),
        (OfferTerm(term_months=48, comfortable=True), {}),
    ],
)
async def test_no_terms_card_is_due_for_an_offer_that_does_not_fit_on_it(
    world: World, offered: OfferTerm, offer: dict[str, object]
) -> None:
    await offer_above_the_ceiling(world, offered, **offer)

    assert await world.tools.longer_terms_due() is None


@pytest.mark.parametrize(
    ("offered", "offer"),
    [
        (OfferTerm(term_months=48, comfortable=True), {}),
        (OfferTerm(term_months=84, comfortable=False), {"max_term_months": 84}),
    ],
)
async def test_an_offer_above_the_ceiling_at_every_term_it_allows_sends_to_the_lenders(
    world: World, offered: OfferTerm, offer: dict[str, object]
) -> None:
    summary = await offer_above_the_ceiling(world, offered, **offer)

    assert "no saved offer fits the ceiling at any term its lender allows" in summary
    assert "comfortable_term" not in [name for name, _ in world.engine.calls]
    (presented,) = world.events_of(RECOMMENDATION_PRESENTED)
    assert presented["reasoning"] == f"{WHY_ONLY} {_WHY_ONLY_ABOVE}"


async def test_an_option_of_another_term_is_neither_recommended_nor_offered_as_fitting(
    world: World,
) -> None:
    await ready_for_recommendation(world)
    shorter = {**PRIME_TRACK, "term_months": 36}
    world.engine.simulations = [peak_at(PRIME_SIMULATION, "900")]
    await add_example(world, shorter)
    await world.tools.set_ceiling("1000")
    world.engine.comfortable_terms = 84

    with pytest.raises(ToolError, match="option-3 is not one of the check's options"):
        await world.tools.choose_option("option-3", "את הקצרה")
    world.engine.simulations = [
        peak_at(BALLOON_SIMULATION, "932"),
        peak_at(PRIME_SIMULATION, "1004"),
    ]
    summary = await world.tools.recommend()

    assert "option-3" not in summary
    assert "card marks the recommendation above the ceiling" in summary


async def test_recommend_prefers_the_option_that_fits_over_a_cheaper_one_above_the_ceiling(
    world: World,
) -> None:
    await ready_for_recommendation(world)
    await world.tools.set_ceiling("1500")
    # The balloon example fits with room, so the engine also prices it at the shorter term.
    world.engine.simulations = [BALLOON_SIMULATION]

    await world.tools.recommend()

    recommendation = world.recommendations.rows[CHECK]
    assert (recommendation.preferred_option_id, recommendation.alternative_option_id) == (
        "option-2",
        None,
    )
    (presented,) = world.events_of(RECOMMENDATION_PRESENTED)
    assert presented["reasoning"] == f"{_WHY_ONE_FITS} {EXAMPLE_END_SUM}"


async def test_choose_option_refuses_an_option_above_the_ceiling(world: World) -> None:
    await ready_for_recommendation(world)
    await world.tools.set_ceiling("1500")

    with pytest.raises(ToolError) as refused:
        await world.tools.choose_option("option-1", "אני רוצה פריים")

    message = str(refused.value)
    assert "option-1" in message and "1887.99" in message
    assert "above the payment_ceiling of 1500" in message
    assert world.recommendations.rows == {}


async def test_nothing_fits_even_at_120_months_names_the_largest_loan(world: World) -> None:
    await ready_for_recommendation(world)
    await world.tools.set_ceiling("1000")
    world.engine.comfortable_terms = None
    world.engine.largest_loans = Decimal(45000)

    message = await world.tools.recommend()

    assert "no term up to 120 months" in message
    assert "45000" in message and "48 months" in message
    assert "borrow less or put in more own capital" in message
    assert ("largest_loan", {"payment_ceiling": Decimal(1000), "term_months": 48}) in (
        world.engine.calls
    )
    assert CHECK in world.recommendations.rows


async def test_a_ceiling_too_low_for_any_loan_names_none(world: World) -> None:
    await ready_for_recommendation(world)
    await world.tools.set_ceiling("200")
    world.engine.comfortable_terms = None
    world.engine.largest_loans = None

    message = await world.tools.recommend()

    assert "no loan the analyzer prices fits" in message
    assert "largest loan" not in message
    assert CHECK in world.recommendations.rows


async def test_expenses_above_income_give_a_zero_ceiling(world: World) -> None:
    await ready_for_recommendation(world)
    world.engine.bounds = replace(
        ASSESSED_BOUNDS, payment_ceiling=Decimal(0), reasons=("no_room_for_payment",)
    )

    await world.tools.update_finances(net_fixed_income="5000", fixed_expenses="6000")

    check = await world.check()
    assert (check.payment_ceiling, check.ceiling_source) == (Decimal(0), "finances")
    summary = await world.tools.recommend()
    assert "no loan the analyzer prices fits" in summary
    # The engine's searches take a positive ceiling only.
    searched = {"comfortable_term", "largest_loan", "suggest"}
    assert searched.isdisjoint(name for name, _ in world.engine.calls)


async def test_a_zero_ceiling_keeps_an_open_offer_at_its_longest_term(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    await world.checks.set_ceiling(CHECK, Decimal(0), "finances")
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.save_offer([{**PRIME_TRACK, "term_months": 84}], "Fund", None, 84)

    assert (await only_offer_track(world))["term_months"] == 84
    assert "offer_term" not in [name for name, _ in world.engine.calls]


async def test_choose_option_refuses_an_option_of_another_amount(world: World) -> None:
    await ready_for_recommendation(world)
    await world.checks.set_loan(CHECK, LoanRequest(None, Decimal(90000)))

    with pytest.raises(ToolError, match="option-2 is not one of the check's options"):
        await world.tools.choose_option("option-2", "את הבלון")
    assert world.recommendations.rows == {}


async def test_a_new_amount_withdraws_the_recommendation_of_examples(world: World) -> None:
    await ready_for_recommendation(world)
    await world.tools.recommend()
    world.sink.events.clear()

    same = await world.tools.set_loan(None, "80000")
    changed = await world.tools.set_loan(None, "90000")

    assert "next_step" not in same
    assert "call save_examples in this turn" in changed
    assert world.recommendations.rows == {}
    assert await world.options.list(CHECK) == []
    assert world.events_of(OPTIONS_REMOVED) == [
        {"option_ids": ["option-1", "option-2"], "recommendation_removed": True}
    ]


async def save_prime_offer(world: World) -> None:
    """Harel's prime + 1.5% offer of 80,000 over 48 months, recommended."""
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], "הראל")
    await world.tools.recommend()
    world.sink.events.clear()
    world.engine.calls.clear()


async def test_a_larger_amount_puts_each_offer_to_its_lender(world: World) -> None:
    await save_prime_offer(world)
    world.engine.readings = readings_of(
        reading("prime_margin", "1.5", "1900.00", "6.25", "80000", 48),
        reading("fixed_unlinked", "1.5", "1700.00", "1.5", "80000", 48),
    )

    summary = await world.tools.set_loan(None, "90000")

    assert "never save such an offer at the new amount yourself" in summary
    assert await world.options.list(CHECK) == []
    assert world.recommendations.rows == {}
    (offer,) = await world.awaiting.list(CHECK)
    assert (offer.id, offer.lender, offer.amount) == ("option-1", "הראל", Decimal(80000))
    assert offer.term_months == 48
    (held,) = offer.readings
    assert (held.kind, held.track, held.total_rate) == (
        "prime_margin",
        PRIME_TRACK,
        Decimal("6.25"),
    )
    assert held.first_payment == PRIME_SIMULATION.figures.first_payment
    assert world.engine.calls == [
        ("suggest", {"principal": Decimal(90000), "term_months": 120}),
        (
            "offer_readings",
            {
                "principal": Decimal(80000),
                "term_months": 48,
                "stated_rate": Decimal("1.5"),
                "monthly_payment": None,
                "prime_total": False,
            },
        ),
    ]
    assert [event.type for event in world.sink.events] == [
        LOAN_SET,
        OPTIONS_REMOVED,
        OFFER_AWAITING,
    ]
    assert world.events_of(OPTIONS_REMOVED) == [
        {"option_ids": ["option-1"], "recommendation_removed": True}
    ]
    (awaiting,) = world.events_of(OFFER_AWAITING)
    assert isinstance(awaiting, dict) and awaiting["identified"] is True


async def test_an_offer_put_to_its_lender_is_saved_only_by_the_lenders_yes(world: World) -> None:
    await save_prime_offer(world)
    world.engine.readings = readings_of(
        reading("prime_margin", "1.5", "1900.00", "6.25", "80000", 48)
    )
    await world.tools.set_loan(None, "90000")
    (offer,) = await world.awaiting.list(CHECK)
    larger = {**PRIME_TRACK, "principal": "90000"}
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]

    with pytest.raises(ToolError, match="answer_offer_amount"):
        await world.tools.save_offer([larger], "הראל")
    await world.tools.answer_offer_amount(offer.id, True, None)

    (saved,) = await world.options.list(CHECK)
    assert (saved.id, saved.loan, saved.lender) == ("option-1", {"tracks": [larger]}, "הראל")
    assert await world.awaiting.list(CHECK) == []


FIXED_LINKED_TRACK = {**PRIME_TRACK, "rate_kind": "fixed", "annual_rate": "4.9", "cpi_linked": True}
del FIXED_LINKED_TRACK["prime_spread"]


async def two_tracks_put_to_their_lender(world: World) -> list[str]:
    """Harel's offer of 80,000 in two tracks, prime and fixed linked, put to Harel at 90,000;
    the ids of its two awaiting tracks."""
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK, FIXED_LINKED_TRACK], "הראל")
    world.engine.readings = readings_of(
        reading("prime_margin", "1.5", "1900.00", "6.25", "80000", 48),
        reading("fixed_linked", "4.9", "1900.00", "4.9", "80000", 48),
    )
    await world.tools.set_loan(None, "90000")
    return [offer.id for offer in await world.awaiting.list(CHECK)]


async def test_the_lenders_yes_saves_every_track_of_its_offer(world: World) -> None:
    first, second = await two_tracks_put_to_their_lender(world)
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]

    await world.tools.answer_offer_amount(first, True, None)

    saved = await world.options.list(CHECK)
    assert sorted(option.id for option in saved) == sorted([first, second])
    assert {option.principal for option in saved} == {Decimal(90000)}
    assert await world.awaiting.list(CHECK) == []
    settled = [event["awaiting_id"] for event in world.events_of(OFFER_SETTLED)]
    assert sorted(settled) == sorted([first, second])


async def test_the_lenders_no_drops_every_track_of_its_offer(world: World) -> None:
    first, second = await two_tracks_put_to_their_lender(world)

    await world.tools.answer_offer_amount(first, False, None)

    assert await world.options.list(CHECK) == []
    assert await world.awaiting.list(CHECK) == []
    dropped = [event["awaiting_id"] for event in world.events_of("offer.dropped")]
    assert sorted(dropped) == sorted([first, second])


async def test_an_open_term_offer_keeps_its_longest_term_through_the_lenders_yes(
    world: World,
) -> None:
    """An offer up to 84 months, put to its lender at a larger amount, is saved from the yes
    still open up to 84 months, so a longer term stays a remedy for the ceiling."""
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], "הראל", max_term_months=84)
    world.engine.readings = readings_of(
        reading("prime_margin", "1.5", "1900.00", "6.25", "80000", 48)
    )
    await world.tools.set_loan(None, "90000")
    (offer,) = await world.awaiting.list(CHECK)
    assert offer.max_term_months == 84
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.answer_offer_amount(offer.id, True, None)

    (saved,) = await world.options.list(CHECK)
    assert saved.max_term_months == 84


async def test_a_smaller_amount_saves_each_offer_again_at_it(world: World) -> None:
    await save_prime_offer(world)
    world.engine.simulations = [PRIME_SIMULATION]

    summary = await world.tools.set_loan(None, "70000")

    assert "saved again at the new amount" in summary
    (saved,) = await world.options.list(CHECK)
    assert (saved.id, saved.lender) == ("option-1", "הראל")
    assert saved.loan == {"tracks": [{**PRIME_TRACK, "principal": "70000"}]}
    assert world.recommendations.rows == {}
    assert await world.awaiting.list(CHECK) == []
    assert [event.type for event in world.sink.events] == [LOAN_SET, OPTIONS_REMOVED, OPTION_SAVED]


async def test_a_recommendation_is_due_until_one_covers_the_options(world: World) -> None:
    assert await world.tools.recommendation_due() is False
    await ready_for_recommendation(world)
    assert await world.tools.recommendation_due() is True

    await world.tools.recommend()
    assert await world.tools.recommendation_due() is False

    world.clock.value += timedelta(minutes=1)
    world.engine.simulations = [PRIME_SIMULATION]
    await add_example(world, {**PRIME_TRACK, "prime_spread": "2"})
    assert await world.tools.recommendation_due() is True


async def test_a_recommendation_of_another_ceiling_or_amount_is_due_again(world: World) -> None:
    await ready_for_recommendation(world)
    await world.tools.recommend()

    await world.checks.set_ceiling(CHECK, Decimal(3000), "stated")
    assert await world.tools.recommendation_due() is True
    recommendation = world.recommendations.rows[CHECK]
    checked = replace(recommendation, payment_ceiling=Decimal(3000))
    world.recommendations.rows[CHECK] = checked
    assert await world.tools.recommendation_due() is False

    # set_loan withdraws a recommendation when the amount changes, so only a row an older
    # release saved is of another amount.
    world.recommendations.rows[CHECK] = replace(checked, loan_amount=Decimal(70000))
    assert await world.tools.recommendation_due() is True


async def test_a_new_term_withdraws_the_recommendation(world: World) -> None:
    await ready_for_recommendation(world)
    await world.tools.recommend()
    world.sink.events.clear()

    await world.tools.set_term(48)
    assert world.recommendations.rows != {}
    await world.tools.set_term(60)

    assert world.recommendations.rows == {}
    assert world.events_of(OPTIONS_REMOVED) == [{"option_ids": [], "recommendation_removed": True}]


async def test_an_unknown_awaiting_id_is_refused_with_the_offers_that_await(world: World) -> None:
    await world.tools.set_loan(None, "80000")

    with pytest.raises(ToolError, match="are: none. An offer the person answered"):
        await world.tools.answer_offer_amount("option-1", True, None)


async def test_an_unknown_option_is_refused_with_the_options_it_can_recommend(
    world: World,
) -> None:
    await ready_for_recommendation(world)

    with pytest.raises(ToolError, match=r"no option 'awaiting-9'.*are: option-1 \(.*; option-2"):
        await world.tools.choose_option("awaiting-9", "את השלישית")


async def test_balloon_option_judged_on_recurring_payment(world: World) -> None:
    await ready_for_recommendation(world)
    await world.tools.set_ceiling("1550")
    balloon = replace(BALLOON_SIMULATION.figures, balloon_due=Decimal(10000))
    world.options.rows[CHECK][1] = replace(world.options.rows[CHECK][1], summary=balloon)
    # The example fits with room, so the engine also prices it at the shorter term it finds.
    world.engine.simulations = [BALLOON_SIMULATION]

    await world.tools.recommend()

    assert world.recommendations.rows[CHECK].preferred_option_id == "option-2"


async def test_ask_emits_the_question_and_ends_with_the_fixed_result(world: World) -> None:
    question = {"field": "payment_ceiling", "text": None, "choices": None, "offer_clone": False}

    result = await world.tools.ask(question, "כדי לבדוק את ההמלצה")

    assert result == ASKED_RESULT
    assert world.events_of(QUESTION_ASKED) == [
        {"question": question, "lead_in": "כדי לבדוק את ההמלצה"}
    ]


@pytest.mark.parametrize(
    ("field", "known"),
    [
        ("net_fixed_income", "12000"),
        ("payment_ceiling", "1500"),
        ("amount", "60000"),
        ("purpose", "רכב"),
    ],
)
async def test_ask_refuses_a_known_field_naming_its_value(
    world: World, field: str, known: str
) -> None:
    await world.tools.set_loan("רכב", "60000")
    await world.tools.set_ceiling("1500")
    await world.tools.update_finances(net_fixed_income="12000")
    world.sink.events.clear()

    with pytest.raises(ToolError, match=f"{field} is already known: {known}"):
        await world.tools.ask(
            {"field": field, "text": None, "choices": None, "offer_clone": False}, None
        )

    assert world.sink.events == []


async def test_ask_allows_an_unknown_field_and_a_free_question(world: World) -> None:
    await world.tools.set_loan(None, "60000")

    for field in ("purpose", "own_capital", "fixed_expenses", "payment_ceiling"):
        await world.tools.ask(
            {"field": field, "text": None, "choices": None, "offer_clone": False}, None
        )
    await world.tools.ask(
        {"field": None, "text": "חדש או משומש?", "choices": ["חדש", "משומש"], "offer_clone": False},
        None,
    )

    assert len(world.events_of(QUESTION_ASKED)) == 5


@pytest.mark.parametrize(
    ("question", "lead_in"),
    [
        ({"text": "איזו הלוואה לקחת?", "choices": None}, "ההלוואה ש-set_loan שמר"),
        ({"text": "how much?", "choices": None}, None),
        ({"text": "איזו הלוואה?", "choices": ["הלוואה של 110,000 ₪", "loan"]}, None),
    ],
)
async def test_ask_refuses_an_english_word_the_person_would_see(
    world: World, question: dict[str, object], lead_in: str | None
) -> None:
    with pytest.raises(ToolError, match="reads Hebrew only"):
        await world.tools.ask({**question, "field": None, "offer_clone": False}, lead_in)

    assert world.sink.events == []


async def test_show_status_marks_where_the_page_shows_the_checks_status(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.sink.events.clear()

    result = await world.tools.show_status()

    assert [(event.type, event.data) for event in world.sink.events] == [(STATUS_SHOWN, {})]
    assert result == STATUS_ON_SCREEN


async def test_show_status_refuses_a_check_with_no_loan(world: World) -> None:
    with pytest.raises(ToolError, match="show_status"):
        await world.tools.show_status()

    assert world.sink.events == []


async def test_show_chart_emits_the_engine_series_for_the_page(world: World) -> None:
    result = await world.tools.show_chart("cpi", 12)

    assert world.engine.calls == [("market_series", {"months": 12})]
    event = world.sink.events[-1]
    assert event.type == CHART_SHOWN
    assert event.data["series"] == "cpi"
    assert event.data["as_of"] == "2026-09-01"
    points = event.data["points"]
    assert len(points) == 12
    assert points[-1] == {"month": "2026-09-01", "value": "-0.5"}
    assert "2025-10 to 2026-09" in result
    assert "-0.5" not in result


async def test_show_chart_prime_uses_the_rate_date(world: World) -> None:
    await world.tools.show_chart("prime", 60)

    event = world.sink.events[-1]
    assert event.data["as_of"] == "2026-10-30"
    assert event.data["points"][-1] == {"month": "2026-10-01", "value": "4.75"}


async def test_show_chart_refuses_an_unknown_series(world: World) -> None:
    with pytest.raises(ToolError, match="series must be one of prime, cpi"):
        await world.tools.show_chart("dollar", 12)
    assert world.sink.events == []


async def test_show_chart_passes_the_engine_refusal_to_the_model(world: World) -> None:
    world.engine.market_error = EngineError("prime_months: less than or equal to 120")

    with pytest.raises(ToolError, match="less than or equal to 120.*call show_chart again"):
        await world.tools.show_chart("prime", 500)


def scenario_figures(
    cpi: str, prime: str, total: str, cpi_years: int | None = None
) -> ScenarioFigures:
    return ScenarioFigures(
        cpi_per_year=Decimal(cpi),
        prime_per_year=Decimal(prime),
        cpi_like_last_years=cpi_years,
        prime_like_last_years=None,
        first_payment=Decimal("1800.00"),
        max_payment=Decimal("2100.00"),
        total_paid=Decimal(total),
    )


async def test_show_scenario_shows_every_option_on_the_scenario_beside_today(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], "Fund", "2026-10-20")
    await world.tools.save_offer([{**PRIME_TRACK, "prime_spread": "1"}], "Bank", "2026-10-20")
    world.engine.scenarios = [
        scenario_figures("5", "0", "120000.00"),
        scenario_figures("2.0", "0", "113000.00"),
        scenario_figures("5", "0", "118000.00"),
        scenario_figures("2.0", "0", "114000.00"),
    ]

    result = await world.tools.show_scenario("5", None)

    loans = [option.loan for option in await world.options.list(CHECK)]
    assert world.engine.calls[-4:] == [
        ("simulate_scenario", {"loan": loans[0], "scenario": {"cpi_per_year": "5"}}),
        ("simulate_scenario", {"loan": loans[0], "scenario": {}}),
        ("simulate_scenario", {"loan": loans[1], "scenario": {"cpi_per_year": "5"}}),
        ("simulate_scenario", {"loan": loans[1], "scenario": {}}),
    ]
    event = world.sink.events[-1]
    assert event.type == SCENARIO_SHOWN
    assert event.data["scenario"] == {
        "cpi_per_year": "5",
        "prime_per_year": "0",
        "cpi_like_last_years": None,
        "prime_like_last_years": None,
    }
    assert event.data["named"] == ["cpi_per_year"]
    first, second = event.data["rows"]
    assert (first["lender"], first["loan"], first["source"]) == ("Fund", loans[0], "offer")
    assert first["scenario"] == {
        "first_payment": "1800.00",
        "max_payment": "2100.00",
        "total_paid": "120000.00",
    }
    assert first["today"] == {"max_payment": "2100.00", "total_paid": "113000.00"}
    assert second["scenario"]["total_paid"] == "118000.00"
    assert "on the person's screen" in result
    assert (
        "cheapest on the scenario: option-2 (Bank), ahead of option-1 (Fund) by a במקצת gap. "
        "Its track: prime + 1, not linked."
    ) in result
    assert (
        "On the scenario it costs more than in today's calculation: its rate follows prime, "
        "which moves 0 points a year on the scenario, as in today's calculation."
    ) in result
    assert "that offer is preferred" in result and "הדוגמא" not in result
    assert "עדיין" not in result
    assert "120000" not in result and "113000" not in result
    assert await scenario_offer_next(world.sink, CHECK) == "prime"


async def test_a_scenario_asked_for_again_leads_to_its_table_while_the_rows_hold(
    world: World,
) -> None:
    await one_offer_shown_on(world, ("5", None))
    world.engine.scenarios = [
        scenario_figures("5", "0", "1.00"),
        scenario_figures("2.0", "0", "1.00"),
    ]

    result = await world.tools.show_scenario("5", None)

    event = world.sink.events[-1]
    assert event.type == SCENARIO_RECALLED
    assert event.data == {
        "scenario": {
            "cpi_per_year": "5",
            "prime_per_year": "0",
            "cpi_like_last_years": None,
            "prime_like_last_years": None,
        },
        "named": ["cpi_per_year"],
    }
    assert len(world.events_of(SCENARIO_SHOWN)) == 1
    assert "already in the conversation" in result and "a link to it" in result


async def test_a_scenario_asked_for_again_shows_its_table_anew_once_a_figure_moved(
    world: World,
) -> None:
    await one_offer_shown_on(world, ("5", None))
    world.engine.scenarios = [
        scenario_figures("5", "0", "2.00"),
        scenario_figures("2.0", "0", "1.00"),
    ]

    await world.tools.show_scenario("5", None)

    assert world.sink.events[-1].type == SCENARIO_SHOWN
    assert len(world.events_of(SCENARIO_SHOWN)) == 2


async def test_show_scenario_names_examples_as_examples_with_the_effect_on_the_cheapest(
    world: World,
) -> None:
    await examples_ready(world)
    await world.tools.save_examples()
    linked_lower = [scenario_figures("1.8", "0", "90.00"), scenario_figures("2.0", "0", "95.00")]
    world.engine.scenarios = [scenario_figures("1.8", "0", "100.00")] * 4 + linked_lower

    result = await world.tools.show_scenario("1.8", None)

    assert "Its track: fixed 4, linked." in result
    assert (
        "On the scenario it costs less than in today's calculation: it is linked to the CPI, "
        "which rises 1.8% a year on the scenario against 2.0% in today's."
    ) in result
    assert "write הדוגמא, never ההצעה" in result
    assert "that example is preferred" in result


async def test_show_scenario_says_the_recommended_option_is_still_preferred_only_when_it_is(
    world: World,
) -> None:
    await ready_for_recommendation(world)
    await world.tools.recommend()
    assert world.recommendations.rows[CHECK].preferred_option_id == "option-1"
    dearer = [scenario_figures("5", "0", "120.00"), scenario_figures("2.0", "0", "100.00")]
    cheaper = [scenario_figures("5", "0", "110.00"), scenario_figures("2.0", "0", "100.00")]

    world.engine.scenarios = cheaper + dearer
    recommended_leads = await world.tools.show_scenario("5", None)
    world.engine.scenarios = dearer + cheaper
    other_leads = await world.tools.show_scenario("5", None)

    assert "write עדיין מועדפת" in recommended_leads
    assert "עדיין" not in other_leads


async def one_offer_shown_on(world: World, *named: tuple[str | None, str | None]) -> None:
    """Saves one offer, then shows it on each scenario in turn."""
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], "Fund", "2026-10-20")
    for cpi, prime in named:
        world.engine.scenarios = [
            scenario_figures(cpi or "2.0", prime or "0", "1.00"),
            scenario_figures("2.0", "0", "1.00"),
        ]
        await world.tools.show_scenario(cpi, prime)


async def test_the_next_movement_is_none_before_any_scenario(world: World) -> None:
    await one_offer_shown_on(world)
    assert await scenario_offer_next(world.sink, CHECK) is None


async def test_the_next_movement_is_the_one_not_yet_simulated_on_these_offers(
    world: World,
) -> None:
    await one_offer_shown_on(world, (None, "1"))
    assert await scenario_offer_next(world.sink, CHECK) == "cpi"
    world.engine.scenarios = [scenario_figures("5", "0", "1.00")] * 2
    await world.tools.show_scenario("5", None)
    assert await scenario_offer_next(world.sink, CHECK) is None


async def test_a_new_offer_lets_a_simulated_movement_be_offered_again(world: World) -> None:
    await one_offer_shown_on(world, ("5", None), (None, "1"))
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([{**PRIME_TRACK, "prime_spread": "1"}], "Bank", "2026-10-20")
    world.engine.scenarios = [scenario_figures("5", "0", "1.00")] * 4
    await world.tools.show_scenario("5", None)

    assert await scenario_offer_next(world.sink, CHECK) == "prime"


async def test_a_scenario_takes_the_cpi_as_in_the_last_years(world: World) -> None:
    await one_offer_shown_on(world)
    world.engine.scenarios = [
        scenario_figures("3.1", "0", "1.00", cpi_years=3),
        scenario_figures("2.0", "0", "1.00"),
    ]

    await world.tools.show_scenario(None, None, cpi_like_last_years=3)

    call, args = world.engine.calls[-2]
    assert (call, args["scenario"]) == ("simulate_scenario", {"cpi_like_last_years": 3})
    event = world.sink.events[-1]
    assert event.data["scenario"]["cpi_like_last_years"] == 3
    assert event.data["named"] == ["cpi_like_last_years"]
    assert await scenario_offer_next(world.sink, CHECK) == "prime"


async def test_show_scenario_leaves_out_an_example_of_a_term_the_check_has_left(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    simulations = [PRIME_SIMULATION, BALLOON_SIMULATION, THIRD_SIMULATION]
    # A saved example is told from a new one by its figures, which differ between terms.
    for term, worst in ((48, "2000"), (36, "2500")):
        await world.tools.set_term(term)
        world.engine.simulations = [peak_at(each, worst) for each in simulations]
        await world.tools.save_examples()
    world.engine.scenarios = [scenario_figures("5", "0", "1.00")] * 6

    await world.tools.show_scenario("5", None)

    rows = world.sink.events[-1].data["rows"]
    assert [row["loan"]["tracks"][0]["term_months"] for row in rows] == [36] * 3


async def test_show_scenario_refuses_a_check_with_no_option(world: World) -> None:
    with pytest.raises(ToolError, match="no saved option"):
        await world.tools.show_scenario("5", None)
    assert world.sink.events == []


async def test_show_scenario_passes_the_engine_refusal_to_the_model(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], "Fund", "2026-10-20")
    world.engine.scenario_error = EngineError("cpi_per_year: less than or equal to 20")

    with pytest.raises(ToolError, match="less than or equal to 20.*call show_scenario again"):
        await world.tools.show_scenario("30", None)


async def test_save_offer_refuses_an_offer_already_saved_with_the_same_figures(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION, PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], "Fund", "2026-10-20")

    with pytest.raises(ToolError, match="already saved as option option-1"):
        await world.tools.save_offer([PRIME_TRACK], "Fund", "2026-10-20")
    await world.tools.save_offer([PRIME_TRACK], "Bank", "2026-10-20")

    assert [option.lender for option in await world.options.list(CHECK)] == ["Fund", "Bank"]


async def test_a_corrected_offer_takes_the_place_of_the_one_it_replaces(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION, THIRD_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK, BALLOON_TRACK], "Fund")
    await world.tools.recommend()
    world.sink.events.clear()
    corrected = {**PRIME_TRACK, "prime_spread": "3"}

    summary = await world.tools.save_offer([corrected], "Fund", replaces=["option-1"])

    assert [(option.id, option.loan) for option in await world.options.list(CHECK)] == [
        ("option-2", {"tracks": [BALLOON_TRACK]}),
        ("option-3", {"tracks": [corrected]}),
    ]
    assert world.recommendations.rows == {}
    assert world.events_of(OPTIONS_REMOVED) == [
        {"option_ids": ["option-1"], "recommendation_removed": True}
    ]
    assert "option-1" not in summary


async def test_a_refused_correction_keeps_the_offer_it_replaces(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], "Fund")
    smaller = {**BALLOON_TRACK, "principal": "60000"}

    with pytest.raises(ToolError, match="this loan borrows 60000"):
        await world.tools.save_offer([smaller], "Fund", replaces=["option-1"])

    assert [option.id for option in await world.options.list(CHECK)] == ["option-1"]
    assert world.events_of(OPTIONS_REMOVED) == []


async def test_save_offer_replaces_only_a_saved_offer_of_the_check(world: World) -> None:
    await ready_for_recommendation(world)
    world.engine.simulations = [THIRD_SIMULATION]

    with pytest.raises(ToolError, match="replaces names 'option-1', an example"):
        await world.tools.save_offer([PRIME_TRACK], "Fund", replaces=["option-1"])
    with pytest.raises(ToolError, match="replaces names 'option-9'.*the saved offers are: none"):
        await world.tools.save_offer([PRIME_TRACK], "Fund", replaces=["option-9"])

    assert [option.id for option in await world.options.list(CHECK)] == ["option-1", "option-2"]


async def test_a_lender_misspelled_by_one_letter_is_the_same_offer(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION, PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], "סוכנות אוויס רכבים", "2026-10-20")

    with pytest.raises(ToolError, match="already saved as option option-1"):
        await world.tools.save_offer([PRIME_TRACK], "סוכנות אווויס רכבים", "2026-10-20")
    with pytest.raises(ToolError, match="already saved as option option-1"):
        await world.tools.save_offer([PRIME_TRACK], "סוכנות אויס רכבים", "2026-10-20")


# Max's "prime 6.45", 20,000 over 24 months at 934 a month.
MAX_READINGS = readings_of(
    reading("prime_margin", "6.45", "933.85", "11.20", "20000", 24),
    reading("prime_total", "1.7", "889.37", "6.45", "20000", 24),
    reading("fixed_unlinked", "6.45", "889.37", "6.45", "20000", 24),
    reading("fixed_linked", "6.45", "890.80", "6.45", "20000", 24),
    payment_rate="11.17",
)


async def car_loan(world: World) -> None:
    await world.tools.set_loan("רכב", "45000")
    await world.tools.set_term(60)
    world.sink.events.clear()
    world.engine.calls.clear()


async def avis_awaiting(world: World) -> str:
    """Avis quotes 969 a month with no number and no type, read by the engine's captured
    readings."""
    await car_loan(world)
    result = await world.tools.read_offer("אוויס", "45000", 60, None, "969", [], None)
    assert result == READING_ON_SCREEN
    (offer,) = await world.awaiting.list(CHECK)
    return offer.id


def offer_readings_calls(world: World) -> list[object]:
    return [args for name, args in world.engine.calls if name == "offer_readings"]


async def test_a_loans_offer_with_no_figure_opens_the_form(world: World) -> None:
    await car_loan(world)

    with pytest.raises(ToolError) as refused:
        await world.tools.read_offer("אוויס", "45000", 60, None, None, [], None)

    assert str(refused.value) == (
        "the offer states neither a number nor a monthly payment, so nothing can be read back; "
        "open the offer form with ask_offer"
    )


async def test_leumis_offer_is_identified_as_prime_plus_6(world: World) -> None:
    await car_loan(world)
    world.engine.readings = LEUMI_READINGS
    world.engine.simulations = [PRIME_SIMULATION]

    result = await world.tools.read_offer(
        "לאומי", "45000", 60, "6", "972", ["prime", "fixed"], None
    )

    (option,) = await world.options.list(CHECK)
    (track,) = option.loan["tracks"]  # type: ignore[attr-defined]
    assert (option.source, option.lender) == ("offer", "לאומי")
    assert (track["rate_kind"], track["prime_spread"]) == ("prime", "6")
    assert track["principal"] == "45000"
    (identified,) = world.events_of(OFFER_IDENTIFIED)
    assert identified["option_id"] == option.id  # type: ignore[index]
    assert identified["reading"]["total_rate"] == "10.75"  # type: ignore[index]
    assert identified["monthly_payment"] == "972"  # type: ignore[index]
    (asked,) = offer_readings_calls(world)
    assert asked["prime_total"] is True  # type: ignore[index]
    assert "under recommend" in result
    assert await world.awaiting.list(CHECK) == []


async def test_a_check_with_no_term_takes_its_first_offers_term_so_the_form_can_add_one(
    world: World,
) -> None:
    await world.tools.set_loan("רכב", "45000")
    world.engine.readings = LEUMI_READINGS
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]

    await world.tools.read_offer("לאומי", "45000", 60, "6", "972", ["prime", "fixed"], None)

    assert (await world.check()).term_months == 60
    assert world.events_of(TERM_SET) == [{"term_months": 60}]
    await world.tools.save_form_offer(
        "קרן הפנסיה",
        [{"rate_kind": "prime", "rate": "0.5", "cpi_linked": False}],
        84,
        "spitzer",
        0,
    )
    options = await world.options.list(CHECK)
    terms = [option.loan["tracks"][0]["term_months"] for option in options]  # type: ignore[index]
    assert terms == [60, 60]


FORM_FIXED_TRACK = {"rate_kind": "fixed", "rate": "6", "cpi_linked": False}
FORM_PRIME_TRACK = {"rate_kind": "prime", "rate": "0.5", "cpi_linked": False}


@pytest.mark.parametrize("term_months", [None, 48, 96])
@pytest.mark.parametrize("ceiling", [None, "0", "1500"])
@pytest.mark.parametrize(
    ("method", "grace_months", "structure"),
    [
        ("spitzer", 0, {}),
        ("equal_principal", 12, {"grace_months": 12}),
        ("balloon", 0, {"balloon_amount": "45000"}),
    ],
)
async def test_an_offer_of_the_form_is_saved_as_the_same_offer_typed_in_words(
    term_months: int | None,
    ceiling: str | None,
    method: str,
    grace_months: int,
    structure: Mapping[str, object],
) -> None:
    """96 months is above the offer's longest term, so the offer waits for its lender."""
    of_the_check = {"principal": "45000", "term_months": 84, "method": method, **structure}
    typed_tracks = [
        {**of_the_check, "rate_kind": "fixed", "annual_rate": "6", "cpi_linked": False},
        {**of_the_check, "rate_kind": "prime", "prime_spread": "0.5", "cpi_linked": False},
    ]
    dearer = replace(PRIME_SIMULATION.figures, total_paid=Decimal(99999))
    form, typed = await new_world(), await new_world()
    for each in (form, typed):
        await each.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(45000)))
        if term_months is not None:
            await each.checks.set_term(CHECK, term_months)
        if ceiling is not None:
            await each.checks.set_ceiling(CHECK, Decimal(ceiling), "stated")
        each.engine.simulations = [PRIME_SIMULATION, replace(PRIME_SIMULATION, figures=dearer)]
        each.engine.readings = LEUMI_READINGS

    arguments, form_result = await form.tools.save_form_offer(
        "לאומי", [FORM_FIXED_TRACK, FORM_PRIME_TRACK], 84, method, grace_months
    )
    typed_result = await typed.tools.save_offer(typed_tracks, "לאומי", max_term_months=84)

    assert arguments == {"tracks": typed_tracks, "lender": "לאומי", "max_term_months": 84}
    assert form_result == typed_result
    assert await form.options.list(CHECK) == await typed.options.list(CHECK)
    assert await form.awaiting.list(CHECK) == await typed.awaiting.list(CHECK)
    assert await form.check() == await typed.check()
    assert form.sink.events == typed.sink.events
    assert form.engine.calls == typed.engine.calls
    held = [*await form.options.list(CHECK), *await form.awaiting.list(CHECK)]
    assert len(held) == 2


async def test_a_form_offer_of_a_term_the_engine_refuses_leaves_a_check_with_no_term(
    world: World,
) -> None:
    await world.tools.set_loan("רכב", "45000")
    await world.tools.set_ceiling("1500")
    world.engine.offer_term_error = EngineError("term_months is 120, must be 6 to 84")
    before = list(world.sink.events)

    with pytest.raises(ToolError, match="must be 6 to 84"):
        await world.tools.save_form_offer("לאומי", [FORM_FIXED_TRACK], 120, "spitzer", 0)

    assert (await world.check()).term_months is None
    assert await world.options.list(CHECK) == []
    assert world.sink.events == before


async def test_a_confirmed_reading_gives_a_check_with_no_term_its_first(world: World) -> None:
    await world.tools.set_loan("רכב", "45000")
    await world.awaiting.save(awaiting_offer(CHECK, "a1", "לאומי", None))
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.confirm_reading("a1", "fixed_unlinked")

    assert (await world.check()).term_months == 60
    assert world.events_of(TERM_SET) == [{"term_months": 60}]


async def test_save_form_offer_with_a_balloon_sets_it_to_the_loan_amount(world: World) -> None:
    await car_loan(world)
    world.engine.simulations = [BALLOON_SIMULATION]

    arguments, _ = await world.tools.save_form_offer("בנק", [FORM_FIXED_TRACK], 84, "balloon", 0)

    (option,) = await world.options.list(CHECK)
    (track,) = option.loan["tracks"]  # type: ignore[attr-defined]
    assert (track["method"], track["balloon_amount"]) == ("balloon", "45000")
    assert "grace_months" not in track
    assert arguments["tracks"] == [{**track, "term_months": 84}]


async def test_save_form_offer_with_grace_months(world: World) -> None:
    await car_loan(world)
    figures = replace(PRIME_SIMULATION.figures, payment_after_grace=Decimal("2350.40"))
    world.engine.simulations = [replace(PRIME_SIMULATION, figures=figures)]

    await world.tools.save_form_offer("בנק", [FORM_FIXED_TRACK], 84, "equal_principal", 12)

    (option,) = await world.options.list(CHECK)
    (track,) = option.loan["tracks"]  # type: ignore[attr-defined]
    assert (track["method"], track["grace_months"]) == ("equal_principal", 12)
    assert "balloon_amount" not in track
    assert option.summary.payment_after_grace == Decimal("2350.40")


async def test_why_names_the_sum_due_at_the_end(world: World) -> None:
    await car_loan(world)
    figures = replace(BALLOON_SIMULATION.figures, balloon_due=Decimal("45000.40"))
    world.engine.simulations = [replace(BALLOON_SIMULATION, figures=figures), PRIME_SIMULATION]
    await world.tools.save_form_offer("בנק", [FORM_FIXED_TRACK], 84, "balloon", 0)

    await world.tools.recommend()

    end_sum = _WHY_END_SUM.format(balloon_due="45,000 ₪")
    presented = world.events_of(RECOMMENDATION_PRESENTED)[-1]
    assert presented["reasoning"] == f"{WHY_ONLY} {end_sum}"  # type: ignore[index]

    await world.tools.save_form_offer("קרן", [FORM_FIXED_TRACK], 84, "spitzer", 0)
    await world.tools.recommend()

    presented = world.events_of(RECOMMENDATION_PRESENTED)[-1]
    assert presented["reasoning"] == WHY_CHEAPEST  # type: ignore[index]

    await world.tools.choose_option("option-1", "החזר נמוך")

    presented = world.events_of(RECOMMENDATION_PRESENTED)[-1]
    chosen = _WHY_CHOSEN.format(words="החזר נמוך")
    assert presented["reasoning"] == f"{chosen} {end_sum}"  # type: ignore[index]


async def test_an_offer_quoted_for_more_is_identified_on_its_own_amount_and_saved_on_the_checks(
    world: World,
) -> None:
    await world.tools.set_loan("רכב", "15000")
    world.sink.events.clear()
    world.engine.readings = MAX_READINGS
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.read_offer("מקס", "20000", 24, "6.45", "934", ["prime"], None)

    (asked,) = offer_readings_calls(world)
    assert (asked["principal"], asked["term_months"]) == (Decimal(20000), 24)  # type: ignore[index]
    (option,) = await world.options.list(CHECK)
    (track,) = option.loan["tracks"]  # type: ignore[attr-defined]
    assert (track["principal"], track["term_months"]) == ("15000", 24)
    (identified,) = world.events_of(OFFER_IDENTIFIED)
    assert {
        key: identified[key]  # type: ignore[index]
        for key in ("quoted_amount", "loan_amount", "lender", "prime", "rate_as_of")
    } == {
        "quoted_amount": "20000",
        "loan_amount": "15000",
        "lender": "מקס",
        "prime": "4.75",
        "rate_as_of": "2026-11-15",
    }
    assert identified["reading"]["total_rate"] == "11.20"  # type: ignore[index]
    assert (await world.check()).payment_ceiling is None


async def max_short(world: World) -> str:
    """Max quotes 20,000 at prime 6.45 and 934 a month, on a check of 45,000: identified, and
    short of the loan."""
    await car_loan(world)
    world.engine.readings = MAX_READINGS
    result = await world.tools.read_offer("מקס", "20000", 24, "6.45", "934", ["prime"], None)
    assert result == READING_ON_SCREEN
    (offer,) = await world.awaiting.list(CHECK)
    return offer.id


async def test_an_identified_offer_quoted_for_less_awaits_the_lenders_answer_on_the_amount(
    world: World,
) -> None:
    awaiting_id = await max_short(world)

    assert await world.options.list(CHECK) == []
    assert world.events_of(OFFER_IDENTIFIED) == []
    (offer,) = await world.awaiting.list(CHECK)
    assert (offer.amount, offer.term_months) == (Decimal(20000), 24)
    assert [held.kind for held in offer.readings] == ["prime_margin"]
    (event,) = world.events_of(OFFER_AWAITING)
    assert event["awaiting_id"] == awaiting_id  # type: ignore[index]
    assert event["amount"] == "20000"  # type: ignore[index]
    assert event["identified"] is True  # type: ignore[index]


async def test_an_open_offer_quoted_for_less_awaits_with_its_readings(world: World) -> None:
    await car_loan(world)
    world.engine.readings = MAX_READINGS

    await world.tools.read_offer("מקס", "20000", 24, None, "934", [], None)

    (offer,) = await world.awaiting.list(CHECK)
    assert len(offer.readings) == 4
    (event,) = world.events_of(OFFER_AWAITING)
    assert event["identified"] is False  # type: ignore[index]


async def test_the_lender_lending_the_loan_amount_saves_the_offer_at_it(world: World) -> None:
    awaiting_id = await max_short(world)
    (offer,) = await world.awaiting.list(CHECK)
    world.engine.simulations = [PRIME_SIMULATION]
    world.sink.events.clear()

    result = await world.tools.answer_offer_amount(awaiting_id, True, None)

    (option,) = await world.options.list(CHECK)
    (track,) = option.loan["tracks"]  # type: ignore[attr-defined]
    # The check is for 60 months and Max quoted 24: its yes is for the check's term, and the
    # offer is saved as one whose lender allows both.
    assert (track["principal"], track["term_months"]) == ("45000", 60)
    assert option.max_term_months == 60
    assert (track["rate_kind"], track["prime_spread"]) == ("prime", "6.45")
    assert (option.source, option.lender) == ("offer", "מקס")
    assert await world.awaiting.list(CHECK) == []
    assert world.events_of(OFFER_SETTLED) == [
        {
            "awaiting_id": awaiting_id,
            "kind": "prime_margin",
            "reading": offer.readings[0].to_json(),
        }
    ]
    assert "under recommend" in result


async def test_the_lender_not_lending_the_loan_amount_drops_the_offer(world: World) -> None:
    awaiting_id = await max_short(world)
    world.sink.events.clear()

    result = await world.tools.answer_offer_amount(awaiting_id, False, None)

    assert await world.awaiting.list(CHECK) == []
    assert await world.options.list(CHECK) == []
    assert world.events_of(OFFER_DROPPED) == [
        {
            "awaiting_id": awaiting_id,
            "lender": "מקס",
            "quoted_amount": "20000",
            "loan_amount": "45000",
            "quoted_term_months": 24,
            "max_term_months": None,
            "term_months": 60,
        }
    ]
    assert "do not repeat" in result


async def test_an_offer_quoted_for_another_term_awaits_the_lenders_answer_on_the_term(
    world: World,
) -> None:
    await car_loan(world)
    world.engine.readings = MAX_READINGS

    # The check is for 60 months; Max quotes the whole loan amount, over 24.
    result = await world.tools.read_offer("מקס", "45000", 24, "6.45", "934", ["prime"], None)

    assert result == READING_ON_SCREEN
    assert await world.options.list(CHECK) == []
    (offer,) = await world.awaiting.list(CHECK)
    assert (offer.amount, offer.term_months) == (Decimal(45000), 24)
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.answer_offer_amount(offer.id, True, None)
    (option,) = await world.options.list(CHECK)
    (track,) = option.loan["tracks"]  # type: ignore[attr-defined]
    assert (track["term_months"], option.max_term_months) == (60, 60)


async def test_a_fixed_term_offer_of_another_term_is_sent_to_read_offer(world: World) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(60)
    world.engine.simulations = [PRIME_SIMULATION]

    with pytest.raises(ToolError, match="read_offer"):
        await world.tools.save_offer([PRIME_TRACK], "Bank")

    assert await world.options.list(CHECK) == []


WHOLE_BALLOON = {"method": "balloon", "balloon_amount": "80000"}
GRACE = {"grace_months": 12}


@pytest.mark.parametrize("structure", [WHOLE_BALLOON, GRACE])
async def test_a_fixed_term_balloon_or_grace_offer_of_another_term_asks_for_the_checks_term(
    world: World, structure: Mapping[str, object]
) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(60)
    world.engine.simulations = [PRIME_SIMULATION]

    with pytest.raises(ToolError, match="ask the person whether the lender gives it") as refusal:
        await world.tools.save_offer([{**PRIME_TRACK, **structure}], "Bank")

    assert "with term_months 60 only on a yes" in str(refusal.value)
    assert "read_offer" not in str(refusal.value)
    assert await world.options.list(CHECK) == []


async def test_a_fixed_term_offer_that_is_all_grace_at_the_checks_term_gets_the_reason(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(12)
    world.engine.simulations = [PRIME_SIMULATION]

    with pytest.raises(ToolError, match="cannot be compared at this term") as refusal:
        await world.tools.save_offer([{**PRIME_TRACK, **GRACE}], "Bank")

    assert "grace period of 12 months" in str(refusal.value)
    assert "longer term" in str(refusal.value)
    assert "ask the person whether the lender" not in str(refusal.value)
    assert await world.options.list(CHECK) == []


async def awaiting_structure(world: World, structure: Mapping[str, object]) -> AwaitingOffer:
    """A bank's offer of the structure at up to 48 months, awaiting its lender on a check of
    60."""
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(60)
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([{**PRIME_TRACK, **structure}], "Bank", max_term_months=48)
    (offer,) = await world.awaiting.list(CHECK)
    world.sink.events.clear()
    world.engine.calls.clear()
    return offer


@pytest.mark.parametrize("structure", [WHOLE_BALLOON, GRACE])
async def test_read_offer_refuses_a_correction_of_an_awaiting_balloon_or_grace_offer(
    world: World, structure: Mapping[str, object]
) -> None:
    offer = await awaiting_structure(world, structure)

    with pytest.raises(ToolError) as refusal:
        await world.tools.read_offer(None, None, None, "2", None, [], offer.id)

    assert AWAITING_STRUCTURE_CORRECTION in str(refusal.value)
    assert await world.awaiting.list(CHECK) == [offer]
    assert await world.options.list(CHECK) == []
    assert world.sink.events == []
    assert world.engine.calls == []


async def test_read_offer_corrects_an_awaiting_offer_of_equal_payments(world: World) -> None:
    offer = await awaiting_structure(world, {})
    world.engine.readings = readings_of(
        reading("prime_margin", "2", "1905.10", "6.75", "80000", 48)
    )

    await world.tools.read_offer(None, None, None, "2", None, ["prime"], offer.id)

    (corrected,) = await world.awaiting.list(CHECK)
    assert (corrected.id, corrected.stated_rate) == (offer.id, Decimal(2))


@pytest.mark.parametrize("structure", [WHOLE_BALLOON, GRACE])
async def test_no_refusal_sends_an_awaiting_balloon_or_grace_offer_to_read_offer(
    world: World, structure: Mapping[str, object]
) -> None:
    offer = await awaiting_structure(world, structure)

    with pytest.raises(ToolError) as described_again:
        await world.tools.read_offer("Bank", None, 48, "1.5", None, [], None)
    await world.checks.set_term(CHECK, 48)
    with pytest.raises(ToolError) as no_question:
        await world.tools.answer_amount(offer.id, True, None)

    for refusal in (described_again, no_question):
        assert AWAITING_STRUCTURE_CORRECTION in str(refusal.value)
        assert "read_offer" not in str(refusal.value)
    assert await world.awaiting.list(CHECK) == [offer]


async def test_an_open_offer_whose_longest_term_is_below_the_checks_awaits_its_lender(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(60)
    world.engine.simulations = [PRIME_SIMULATION]

    result = await world.tools.save_offer([PRIME_TRACK], "Bank", max_term_months=48)

    assert result == READING_ON_SCREEN
    assert await world.options.list(CHECK) == []
    (offer,) = await world.awaiting.list(CHECK)
    assert (offer.lender, offer.term_months, offer.max_term_months) == ("Bank", 48, 48)


async def test_a_lenders_yes_to_two_tracks_sets_the_term_of_a_check_with_none_once(
    world: World,
) -> None:
    await world.tools.set_loan(None, "45000")
    for awaiting_id, rate in (("a1", "5.0"), ("a2", "6.0")):
        offer = awaiting_offer(CHECK, awaiting_id, "לאומי", None, amount=Decimal(30000))
        readings = (reading("fixed_unlinked", rate, "580", rate, "30000", 60),)
        await world.awaiting.save(replace(offer, readings=readings))
    dearer = replace(PRIME_SIMULATION.figures, total_paid=Decimal(99999))
    world.engine.simulations = [PRIME_SIMULATION, replace(PRIME_SIMULATION, figures=dearer)]
    before = len(world.sink.events)

    await world.tools.answer_amount("a1", True, None)

    assert [event.type for event in world.sink.events[before:]] == [
        OPTION_SAVED,
        TERM_SET,
        OFFER_SETTLED,
        OPTION_SAVED,
        OFFER_SETTLED,
    ]


async def test_lending_the_loan_amount_on_a_card_of_readings_takes_the_chosen_one(
    world: World,
) -> None:
    await car_loan(world)
    world.engine.readings = MAX_READINGS
    await world.tools.read_offer("מקס", "20000", 24, None, "934", [], None)
    (offer,) = await world.awaiting.list(CHECK)
    world.engine.simulations = [PRIME_SIMULATION]

    with pytest.raises(ToolError, match="prime_margin, prime_total"):
        await world.tools.answer_offer_amount(offer.id, True, None)
    with pytest.raises(ToolError, match="no balloon reading"):
        await world.tools.answer_amount(offer.id, True, "balloon")  # type: ignore[arg-type]
    await world.tools.answer_amount(offer.id, True, "fixed_linked")

    (option,) = await world.options.list(CHECK)
    (track,) = option.loan["tracks"]  # type: ignore[attr-defined]
    assert (track["principal"], track["cpi_linked"]) == ("45000", True)
    (settled,) = world.events_of(OFFER_SETTLED)
    assert settled["kind"] == "fixed_linked"  # type: ignore[index]


async def test_the_lender_question_is_only_for_an_offer_that_does_not_cover_the_check(
    world: World,
) -> None:
    awaiting_id = await avis_awaiting(world)

    with pytest.raises(ToolError, match="no question for its lender"):
        await world.tools.answer_amount(awaiting_id, False, None)
    with pytest.raises(AwaitingOfferNotFoundError):
        await world.tools.answer_amount("nope", False, None)
    with pytest.raises(ToolError, match="no awaiting offer 'nope'"):
        await world.tools.answer_offer_amount("nope", False, None)

    assert len(await world.awaiting.list(CHECK)) == 1


async def test_a_reading_confirmed_without_the_lender_answer_is_refused(world: World) -> None:
    awaiting_id = await max_short(world)

    with pytest.raises(ToolError, match="answer its lender's question"):
        await world.tools.confirm_reading(awaiting_id, "prime_margin")

    assert await world.options.list(CHECK) == []
    assert len(await world.awaiting.list(CHECK)) == 1


async def test_aviss_offer_awaits_with_three_readings(world: World) -> None:
    awaiting_id = await avis_awaiting(world)

    assert await world.options.list(CHECK) == []
    (event,) = world.events_of(OFFER_AWAITING)
    assert event == {
        "awaiting_id": awaiting_id,
        "lender": "אוויס",
        "amount": "45000",
        "term_months": 60,
        "max_term_months": None,
        "monthly_payment": "969",
        "payment_rate": "10.58",
        "type_words": [],
        "readings": [reading.to_json() for reading in world.engine.readings.readings],
        "likely": None,
        "identified": False,
        "prime": "4.75",
        "rate_as_of": "2026-10-20",
    }
    assert [r["kind"] for r in event["readings"]] == [  # type: ignore[index]
        "fixed_unlinked",
        "prime_margin",
        "fixed_linked",
    ]


async def test_a_later_word_moves_the_likely_reading_and_confirms_nothing(world: World) -> None:
    awaiting_id = await avis_awaiting(world)

    result = await world.tools.read_offer(None, None, None, None, None, ["fixed"], awaiting_id)

    assert result == READING_ON_SCREEN
    (offer,) = await world.awaiting.list(CHECK)
    assert (offer.id, len(offer.readings), offer.likely) == (awaiting_id, 3, "fixed_unlinked")
    assert (offer.lender, offer.monthly_payment) == ("אוויס", Decimal(969))
    events = world.events_of(OFFER_AWAITING)
    assert [event["awaiting_id"] for event in events] == [awaiting_id] * 2  # type: ignore[index]
    assert await world.options.list(CHECK) == []


async def test_an_awaiting_offer_removes_the_examples(world: World) -> None:
    await car_loan(world)
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    of_the_check = {"principal": "45000", "term_months": 60}
    await add_example(world, {**PRIME_TRACK, **of_the_check})
    await add_example(world, {**BALLOON_TRACK, **of_the_check})
    await world.tools.recommend()

    await world.tools.read_offer("אוויס", "45000", 60, None, "969", [], None)

    assert await world.options.list(CHECK) == []
    assert world.recommendations.rows == {}
    assert world.events_of(EXAMPLES_REMOVED) == [
        {"option_ids": ["option-1", "option-2"], "recommendation_removed": True}
    ]


async def test_an_example_is_refused_while_an_offer_awaits(world: World) -> None:
    await avis_awaiting(world)
    world.engine.simulations = [PRIME_SIMULATION]

    with pytest.raises(ToolError, match="examples are no longer saved") as refused:
        await world.tools.save_examples()

    assert "tell the person" in str(refused.value)
    assert await world.options.list(CHECK) == []


async def test_a_number_that_fits_nothing_saves_nothing(world: World) -> None:
    await car_loan(world)
    world.engine.readings = LEUMI_READINGS

    result = await world.tools.read_offer("לאומי", "45000", 60, "5", "1100", [], None)

    assert result == READING_ON_SCREEN
    assert world.events_of(OFFER_UNRECOGNIZED) == [{"lender": "לאומי"}]
    assert await world.options.list(CHECK) == []
    assert await world.awaiting.list(CHECK) == []


async def test_an_unrecognized_number_leaves_an_awaiting_offer_as_it_is(world: World) -> None:
    awaiting_id = await avis_awaiting(world)
    (before,) = await world.awaiting.list(CHECK)
    world.engine.readings = readings_of(
        reading("prime_margin", "5", "1167.74", "9.75", "45000", 60),
        reading("fixed_unlinked", "5", "849.21", "5", "45000", 60),
        payment_rate="10.58",
    )

    await world.tools.read_offer(None, None, None, "5", None, [], awaiting_id)
    world.engine.readings = readings_of(payment_rate="10.58")
    await world.tools.read_offer(None, None, None, "5", None, [], awaiting_id)

    assert await world.awaiting.list(CHECK) == [before]
    assert world.events_of(OFFER_UNRECOGNIZED) == [{"lender": "אוויס"}] * 2


async def test_an_awaiting_offer_is_identified_once_its_number_is_known(world: World) -> None:
    awaiting_id = await avis_awaiting(world)
    world.engine.readings = readings_of(
        reading("prime_margin", "10.58", "1215.40", "15.33", "45000", 60),
        reading("fixed_unlinked", "10.58", "969.01", "10.58", "45000", 60),
        payment_rate="10.58",
    )
    world.engine.simulations = [PRIME_SIMULATION]
    world.sink.events.clear()

    await world.tools.read_offer(None, None, None, "10.58", None, [], awaiting_id)

    (option,) = await world.options.list(CHECK)
    assert option.lender == "אוויס"
    assert await world.awaiting.list(CHECK) == []
    offer_events = [event.type for event in world.sink.events if event.type.startswith("offer.")]
    assert offer_events == [OFFER_SETTLED, OFFER_IDENTIFIED]
    fixed = reading("fixed_unlinked", "10.58", "969.01", "10.58", "45000", 60)
    assert world.events_of(OFFER_SETTLED) == [
        {"awaiting_id": awaiting_id, "kind": "fixed_unlinked", "reading": fixed.to_json()}
    ]


async def test_an_awaiting_offer_settles_by_a_reading_its_card_does_not_hold(
    world: World,
) -> None:
    awaiting_id = await avis_awaiting(world)
    (before,) = await world.awaiting.list(CHECK)
    assert "prime_total" not in {held.kind for held in before.readings}
    total = reading("prime_total", "5.83", "969.20", "10.58", "45000", 60)
    world.engine.readings = readings_of(
        total,
        reading("fixed_unlinked", "10.58", "1050.00", "10.58", "45000", 60),
        payment_rate="10.58",
    )
    world.engine.simulations = [PRIME_SIMULATION]

    await world.tools.read_offer(None, None, None, "5.83", None, ["prime"], awaiting_id)

    assert world.events_of(OFFER_SETTLED) == [
        {"awaiting_id": awaiting_id, "kind": "prime_total", "reading": total.to_json()}
    ]


async def test_the_same_offer_described_again_names_the_awaiting_one(world: World) -> None:
    awaiting_id = await avis_awaiting(world)

    with pytest.raises(ToolError, match=f"awaiting_id {awaiting_id}"):
        await world.tools.read_offer("אוויס", None, None, None, "969", ["fixed"], None)

    assert len(await world.awaiting.list(CHECK)) == 1


async def test_read_offer_refusals_name_what_to_do(world: World) -> None:
    await world.tools.set_loan("רכב", "45000")

    with pytest.raises(ToolError, match="who made the offer"):
        await world.tools.read_offer(None, None, 60, "6", "972", [], None)
    with pytest.raises(ToolError, match="ask_offer"):
        await world.tools.read_offer("לאומי", None, 60, None, None, ["prime"], None)
    with pytest.raises(ToolError, match="number of months"):
        await world.tools.read_offer("לאומי", None, None, "6", "972", [], None)
    with pytest.raises(ToolError, match="no awaiting offer 'nope'"):
        await world.tools.read_offer(None, None, 60, "6", None, [], "nope")
    world.engine.readings_error = EngineError("principal must be at least 10000")
    with pytest.raises(ToolError, match="principal must be at least 10000"):
        await world.tools.read_offer("לאומי", "5000", 60, "6", "972", [], None)

    assert await world.options.list(CHECK) == []
    assert await world.awaiting.list(CHECK) == []
    assert not [event for event in world.sink.events if event.type.startswith("offer.")]


async def test_the_word_for_a_lender_is_refused_as_its_name(world: World) -> None:
    await world.tools.set_loan("רכב", "45000")

    with pytest.raises(ToolError, match="not its name"):
        await world.tools.read_offer("גורם מממן", "20000", 24, "6.45", "934", ["prime"], None)
    with pytest.raises(ToolError, match="not its name"):
        await world.tools.save_offer([PRIME_TRACK], "הגורם המממן")
    with pytest.raises(ToolError, match="not its name"):
        await world.tools.ask_offer("גורם מממן", [], None)

    assert await world.options.list(CHECK) == []
    assert await world.awaiting.list(CHECK) == []


async def test_read_offer_needs_a_loan(world: World) -> None:
    with pytest.raises(ToolError, match="set_loan"):
        await world.tools.read_offer("לאומי", "45000", 60, "6", "972", [], None)


async def test_confirming_a_reading_saves_it_as_the_offer(world: World) -> None:
    awaiting_id = await avis_awaiting(world)
    (offer,) = await world.awaiting.list(CHECK)
    (fixed,) = [held for held in offer.readings if held.kind == "fixed_unlinked"]
    world.engine.simulations = [PRIME_SIMULATION]
    world.sink.events.clear()

    await world.tools.confirm_reading(awaiting_id, "fixed_unlinked")

    (option,) = await world.options.list(CHECK)
    (track,) = option.loan["tracks"]  # type: ignore[attr-defined]
    assert (track["annual_rate"], track["cpi_linked"]) == ("10.58", False)
    assert (option.source, option.lender) == ("offer", "אוויס")
    assert await world.awaiting.list(CHECK) == []
    assert world.events_of(OFFER_SETTLED) == [
        {"awaiting_id": awaiting_id, "kind": "fixed_unlinked", "reading": fixed.to_json()}
    ]


async def test_confirming_an_unknown_offer_or_kind_is_refused(world: World) -> None:
    awaiting_id = await avis_awaiting(world)

    with pytest.raises(AwaitingOfferNotFoundError):
        await world.tools.confirm_reading("nope", "fixed_unlinked")
    with pytest.raises(ToolError, match="prime_total"):
        await world.tools.confirm_reading(awaiting_id, "prime_total")

    assert len(await world.awaiting.list(CHECK)) == 1
    assert await world.options.list(CHECK) == []


# The terms card, and a term above the ceiling only in its worst period, on one case: 100,000
# for a car under a stated ceiling of 2,000, with one offer at prime + 1% for up to 84 months.

CAR_TRACK = {**PRIME_TRACK, "principal": "100000", "term_months": 72, "prime_spread": "1"}


def payments(today: str, worst: str, total: str) -> Simulation:
    """A prime track's figures: the payment today, its highest in history and the total."""
    return Simulation(
        replace(
            PRIME_SIMULATION.figures,
            first_payment=Decimal(today),
            peak_payment=Decimal(today),
            worst_peak_payment=Decimal(worst),
            total_paid=Decimal(total),
        ),
        PRIME_SIMULATION.structured,
    )


AT_72 = payments("1645.51", "1799.00", "118476.95")
AT_66 = payments("1770.94", "1936.13", "116881.98")
AT_60 = payments("1921.68", "2100.93", "115300.61")


async def car_offer_recommended(
    world: World,
    saved: Simulation = AT_72,
    track: Mapping[str, object] = CAR_TRACK,
    **offer: object,
) -> None:
    """The car loan at 72 months, its offer saved and recommended; the shorter-term search finds
    nothing shorter, and 66 months passes the ceiling by more than a near miss, so the
    recommendation's result asks for no term card."""
    await world.tools.set_loan("רכב", "100000")
    await world.tools.set_ceiling("2000")
    await world.tools.set_term(72)
    world.engine.simulations = [saved]
    if offer.get("max_term_months") is not None:
        world.engine.simulations.append(payments("2100", "2300", "114000"))
    world.engine.offer_terms = OfferTerm(term_months=72, comfortable=True)
    await world.tools.save_offer([track], "Bank", **offer)
    await world.tools.recommend()
    world.sink.events.clear()
    world.engine.calls.clear()


async def test_compare_terms_prices_the_offer_at_the_next_two_shorter_terms(world: World) -> None:
    await car_offer_recommended(world, max_term_months=84)
    world.engine.simulations = [AT_66, AT_60]

    result = await world.tools.compare_terms("shorter")

    assert result == ASKED_RESULT
    priced = [loan for name, loan in world.engine.calls if name == "simulate"]
    assert priced == [
        {"tracks": [{**CAR_TRACK, "term_months": 66}]},
        {"tracks": [{**CAR_TRACK, "term_months": 60}]},
    ]
    (asked,) = world.events_of(QUESTION_ASKED)
    assert asked == {
        "lead_in": None,
        "question": {
            "kind": "terms",
            "direction": "shorter",
            "lender": "Bank",
            "source": "offer",
            "payment_ceiling": "2000",
            "rows": [
                {
                    "term_months": term,
                    "first_payment": str(simulation.figures.first_payment),
                    "peak_payment": str(simulation.figures.peak_payment),
                    "worst_payment": str(simulation.figures.worst_peak_payment),
                    "total_paid": str(simulation.figures.total_paid),
                }
                for term, simulation in ((72, AT_72), (66, AT_66), (60, AT_60))
            ],
        },
    }
    assert (await world.check()).term_months == 72


def grace_payments(after: str, total: str) -> Simulation:
    """A grace track's figures: the interest-only payment of 500, the one after it and the
    total."""
    simulation = payments(after, after, total)
    figures = replace(
        simulation.figures, first_payment=Decimal(500), payment_after_grace=Decimal(after)
    )
    return replace(simulation, figures=figures)


async def test_term_rows_of_a_grace_option_differ_by_term(world: World) -> None:
    await car_offer_recommended(
        world,
        saved=grace_payments("1800.00", "124000"),
        track={**CAR_TRACK, "grace_months": 12},
        max_term_months=84,
    )
    world.engine.simulations = [
        grace_payments("1900.00", "122000"),
        grace_payments("2000.00", "120000"),
    ]

    await world.tools.compare_terms("shorter")

    (asked,) = world.events_of(QUESTION_ASKED)
    assert isinstance(asked, dict)
    assert [row["first_payment"] for row in asked["question"]["rows"]] == [
        "1800.00",
        "1900.00",
        "2000.00",
    ]


def test_comparison_reads_a_grace_options_later_payment() -> None:
    def option_of(option_id: str, simulation: Simulation) -> Option:
        return Option(
            id=option_id,
            check_id=CHECK,
            loan={"tracks": [CAR_TRACK]},
            source="offer",
            lender="Bank",
            offer_date=None,
            max_term_months=None,
            summary=simulation.figures,
            created_at=NOW,
        )

    grace = option_of("option-1", grace_payments("2100.00", "120000"))
    spitzer = option_of("option-2", payments("1800.00", "1800.00", "110000"))

    assert "first_payment 300 גבוה (ברור)" in _comparison(grace, spitzer)


async def test_a_shorter_term_whose_payment_today_passes_the_ceiling_is_left_out(
    world: World,
) -> None:
    await car_offer_recommended(world, max_term_months=84)
    world.engine.simulations = [AT_66, payments("2050", "2200", "114000")]

    await world.tools.compare_terms("shorter")

    (asked,) = world.events_of(QUESTION_ASKED)
    assert isinstance(asked, dict)
    assert [row["term_months"] for row in asked["question"]["rows"]] == [72, 66]


async def test_a_shorter_term_a_near_miss_above_the_ceiling_is_compared(world: World) -> None:
    await car_offer_recommended(world, max_term_months=84)
    world.engine.simulations = [payments("2015", "2200", "114000"), AT_60]

    await world.tools.compare_terms("shorter")

    (asked,) = world.events_of(QUESTION_ASKED)
    assert isinstance(asked, dict)
    assert [row["term_months"] for row in asked["question"]["rows"]] == [72, 66, 60]


async def test_no_shorter_term_within_the_ceiling_is_refused_with_the_reason(world: World) -> None:
    await car_offer_recommended(world, max_term_months=84)
    world.engine.simulations = [payments("2050", "2200", "114000")]

    with pytest.raises(ToolError, match="at 66 months, the nearest shorter term"):
        await world.tools.compare_terms("shorter")

    assert world.events_of(QUESTION_ASKED) == []


async def test_a_longer_term_stops_at_the_longest_its_lender_allows(world: World) -> None:
    await car_offer_recommended(world, max_term_months=78)
    world.engine.simulations = [payments("1540", "1690", "120000")]

    await world.tools.compare_terms("longer")

    (asked,) = world.events_of(QUESTION_ASKED)
    assert isinstance(asked, dict)
    assert [row["term_months"] for row in asked["question"]["rows"]] == [72, 78]


async def test_a_longer_term_than_the_lender_allows_is_refused(world: World) -> None:
    await car_offer_recommended(world, max_term_months=72)

    with pytest.raises(ToolError, match="already the longest term the option allows"):
        await world.tools.compare_terms("longer")


async def test_an_offer_whose_lender_fixed_its_term_is_not_compared(world: World) -> None:
    await car_offer_recommended(world)

    with pytest.raises(ToolError, match="lender fixed its term"):
        await world.tools.compare_terms("shorter")


async def test_compare_terms_needs_a_recommendation(world: World) -> None:
    await world.tools.set_loan("רכב", "100000")
    await world.tools.set_term(72)

    with pytest.raises(ToolError, match="no recommendation yet"):
        await world.tools.compare_terms("shorter")


@pytest.mark.parametrize(
    ("current", "direction", "longest", "expected"),
    [
        (72, "shorter", 84, [66, 60]),
        (70, "shorter", 84, [66, 60]),
        (12, "shorter", 84, [6]),
        (6, "shorter", 84, []),
        (72, "longer", 84, [78, 84]),
        (70, "longer", 84, [72, 78]),
        (72, "longer", 78, [78]),
    ],
)
def test_compared_terms_are_whole_steps_within_the_limits(
    current: int, direction: TermDirection, longest: int, expected: list[int]
) -> None:
    assert _compared_terms(current, direction, longest) == expected


# The two structures under a change of the loan or its term, on one case: 100,000 for a car at
# 6% fixed.

FIXED_CAR_TRACK = {
    "principal": "100000",
    "term_months": 60,
    "rate_kind": "fixed",
    "annual_rate": "6",
    "cpi_linked": False,
    "method": "spitzer",
}
WHOLE_CAR_BALLOON = {**FIXED_CAR_TRACK, "method": "balloon", "balloon_amount": "100000"}
PARTIAL_CAR_BALLOON = {**WHOLE_CAR_BALLOON, "balloon_amount": "30000"}
CAR_GRACE = {**FIXED_CAR_TRACK, "grace_months": 12}


def priced_by_interest_alone(loan: Mapping[str, object]) -> Simulation:
    """The loan's track as if it paid its interest alone each month and its principal at the end,
    which is the engine's price of an unlinked balloon on the whole principal."""
    (track,) = cast(list[Mapping[str, Any]], loan["tracks"])
    principal = Decimal(track["principal"])
    fee = Decimal(track.get("monthly_fee", 0))
    payment = principal * Decimal(track["annual_rate"]) / 1200 + fee
    figures = replace(
        PRIME_SIMULATION.figures,
        first_payment=payment,
        peak_payment=payment,
        worst_peak_payment=None,
        worst_start=None,
        worst_end=None,
        total_paid_low=None,
        total_paid_high=None,
        balloon_due=principal,
        total_paid=principal
        + payment * track["term_months"]
        + Decimal(track.get("one_time_fee", 0)),
    )
    return replace(PRIME_SIMULATION, figures=figures)


async def fixed_car_offer(
    world: World, track: Mapping[str, object], max_term_months: int | None = 60
) -> None:
    """A lender's offer of the track on a check of 100,000 at the track's term."""
    world.engine.pricing = priced_by_interest_alone
    await world.tools.set_loan("רכב", "100000")
    await world.tools.set_term(cast(int, track["term_months"]))
    await world.tools.save_offer([track], "Bank", max_term_months=max_term_months)
    world.engine.readings = readings_of(
        reading("fixed_unlinked", "6", "1933.28", "6", "100000", 60)
    )


async def terms_question(world: World, direction: TermDirection) -> Mapping[str, Any]:
    """The question of the terms card compare_terms shows for the check's recommendation."""
    await world.tools.recommend()
    world.sink.events.clear()
    world.engine.calls.clear()
    assert await world.tools.compare_terms(direction) == ASKED_RESULT
    (asked,) = world.events_of(QUESTION_ASKED)
    return cast(Mapping[str, Any], cast(Mapping[str, Any], asked)["question"])


async def only_offer_track(world: World) -> Mapping[str, Any]:
    (option,) = await world.options.list(CHECK)
    return only_track(option)


@pytest.mark.parametrize(
    ("track", "lowered", "raised"),
    [
        (WHOLE_CAR_BALLOON, "80000", "120000"),
        ({**WHOLE_CAR_BALLOON, "balloon_amount": "100000.00"}, "80000", "120000"),
        (PARTIAL_CAR_BALLOON, "30000", "30000"),
    ],
)
async def test_amount_change_moves_a_whole_balloon_with_the_loan(
    world: World, track: Mapping[str, object], lowered: str, raised: str
) -> None:
    """A lower amount is priced at once; a higher one once the lender says yes."""
    await fixed_car_offer(world, track)

    await world.tools.set_loan(None, "80000")

    smaller = await only_offer_track(world)
    assert (smaller["principal"], smaller["balloon_amount"]) == ("80000", lowered)
    assert ("simulate", {"tracks": [smaller]}) in world.engine.calls

    await world.tools.set_loan(None, "120000")
    (waiting,) = await world.awaiting.list(CHECK)
    await world.tools.answer_amount(waiting.id, True, None)

    larger = await only_offer_track(world)
    assert (larger["principal"], larger["balloon_amount"]) == ("120000", raised)
    assert ("simulate", {"tracks": [larger]}) in world.engine.calls


async def test_lender_yes_saves_a_waiting_whole_balloon_at_the_checks_amount(
    world: World,
) -> None:
    await fixed_car_offer(world, WHOLE_CAR_BALLOON)
    await world.tools.set_loan(None, "120000")
    (waiting,) = await world.awaiting.list(CHECK)
    assert waiting.readings[0].track["balloon_amount"] == "100000"
    (asked,) = [args for name, args in world.engine.calls if name == "offer_readings"]
    assert "interest_only" not in asked, "the total rate and prime read here depend on no method"

    await world.tools.answer_amount(waiting.id, True, None)

    (option,) = await world.options.list(CHECK)
    assert only_track(option)["balloon_amount"] == "120000"
    assert option.summary.balloon_due == Decimal(120000)
    assert await world.awaiting.list(CHECK) == []


@pytest.mark.parametrize("term_months", [12, 6])
async def test_a_term_within_an_offers_grace_period_drops_it(
    world: World, term_months: int
) -> None:
    await fixed_car_offer(world, CAR_GRACE)
    await world.tools.save_offer([FIXED_CAR_TRACK], "Fund", max_term_months=60)
    grace, plain = await world.options.list(CHECK)
    await world.tools.recommend()
    world.sink.events.clear()
    world.engine.calls.clear()

    change = await world.tools.save_term(term_months)

    dropped = DroppedOffer(grace.id, "Bank", Decimal(100000), 60, 60, 12)
    assert change == TermChange(repriced=[plain.id], awaiting=[], dropped=[dropped])
    (kept,) = await world.options.list(CHECK)
    assert (kept.id, only_track(kept)["term_months"]) == (plain.id, term_months)
    assert await world.awaiting.list(CHECK) == []
    assert [name for name, _ in world.engine.calls] == ["simulate"]
    assert world.events_of(OPTIONS_REMOVED) == [
        {"option_ids": [grace.id], "recommendation_removed": True}
    ]
    assert world.events_of(OFFER_DROPPED) == [
        {
            "awaiting_id": grace.id,
            "lender": "Bank",
            "quoted_amount": "100000",
            "loan_amount": "100000",
            "quoted_term_months": 60,
            "max_term_months": 60,
            "term_months": term_months,
            "grace_months": 12,
        }
    ]
    assert world.events_of(OFFER_AWAITING) == []


async def test_a_term_above_the_grace_period_keeps_the_offer(world: World) -> None:
    await fixed_car_offer(world, CAR_GRACE)

    change = await world.tools.save_term(13)

    (kept,) = await world.options.list(CHECK)
    assert change == TermChange(repriced=[kept.id], awaiting=[], dropped=[])
    assert world.events_of(OFFER_DROPPED) == []


async def test_a_term_within_the_grace_period_drops_an_offer_already_waiting(
    world: World,
) -> None:
    """Both offers wait on the larger loan amount; the plain one goes on waiting."""
    await fixed_car_offer(world, CAR_GRACE)
    await world.tools.save_offer([FIXED_CAR_TRACK], "Fund", max_term_months=60)
    await world.tools.set_loan(None, "120000")
    grace, plain = await world.awaiting.list(CHECK)
    world.sink.events.clear()

    change = await world.tools.save_term(12)

    dropped = DroppedOffer(grace.id, "Bank", Decimal(100000), 60, 60, 12)
    assert change == TermChange(repriced=[], awaiting=[], dropped=[dropped])
    assert await world.awaiting.list(CHECK) == [plain]
    assert world.events_of(OPTIONS_REMOVED) == []
    (event,) = cast(list[Mapping[str, object]], world.events_of(OFFER_DROPPED))
    assert (event["awaiting_id"], event["grace_months"]) == (grace.id, 12)
    assert (event["quoted_amount"], event["loan_amount"]) == ("100000", "120000")


async def test_a_dropped_grace_offer_is_entered_again_and_never_returns_by_itself(
    world: World,
) -> None:
    await fixed_car_offer(world, CAR_GRACE, max_term_months=None)
    await world.tools.save_term(12)

    shorter = {**CAR_GRACE, "term_months": 12, "grace_months": 6}
    await world.tools.save_offer([shorter], "Bank", max_term_months=60)
    (corrected,) = await world.options.list(CHECK)
    assert only_track(corrected)["grace_months"] == 6

    await world.tools.save_term(60)

    (kept,) = await world.options.list(CHECK)
    assert (kept.id, only_track(kept)["grace_months"]) == (corrected.id, 6)
    assert await world.awaiting.list(CHECK) == []


async def test_set_term_tells_the_model_which_offer_left_and_why(world: World) -> None:
    await fixed_car_offer(world, CAR_GRACE)
    (grace,) = await world.options.list(CHECK)

    result = await world.tools.set_term(12)

    assert (
        f"offers_dropped: {grace.id} (Bank, grace period of 12 months), at the check's term of "
        "12 months: "
    ) in result
    assert "left the check" in result
    assert "enter it again at a longer term" in result
    assert "offers_awaiting" not in result


async def test_a_waiting_grace_offer_reads_as_its_payment_after_the_grace(world: World) -> None:
    await fixed_car_offer(world, CAR_GRACE)
    (saved,) = await world.options.list(CHECK)
    figures = replace(saved.summary, payment_after_grace=Decimal("2348.50"))
    await world.options.replace(replace(saved, summary=figures))

    await world.tools.set_loan(None, "120000")

    (waiting,) = await world.awaiting.list(CHECK)
    assert waiting.readings[0].first_payment == Decimal("2348.50")


@pytest.mark.parametrize("ceiling", [None, "2000"])
async def test_whole_balloon_takes_its_longest_term_before_a_term_is_confirmed(
    world: World, ceiling: str | None
) -> None:
    await world.tools.set_loan("רכב", "100000", ceiling)
    world.engine.pricing = priced_by_interest_alone

    await world.tools.save_offer([WHOLE_CAR_BALLOON], "Bank", max_term_months=60)

    assert (await only_offer_track(world))["term_months"] == 60
    called = {name for name, _ in world.engine.calls}
    assert called.isdisjoint({"propose_offer_term", "offer_term"})


OPEN_EQUAL_PAYMENTS = {
    "principal": "45000",
    "term_months": 60,
    "rate_kind": "fixed",
    "annual_rate": "6",
    "cpi_linked": False,
    "method": "spitzer",
}
OPEN_BALLOON = {**OPEN_EQUAL_PAYMENTS, "method": "balloon", "balloon_amount": "45000"}


def priced_by_repayment(loan: Mapping[str, object]) -> Simulation:
    """45,000 at 6%, unlinked: the interest alone each month for a balloon, else equal payments."""
    (track,) = cast(list[Mapping[str, Any]], loan["tracks"])
    months, principal, rate = track["term_months"], Decimal(45000), Decimal("0.005")
    if track["method"] == "balloon":
        payment, due = principal * rate, principal
    else:
        payment, due = principal * rate / (1 - (1 + rate) ** -months), None
    total = payment * months + (0 if due is None else due)
    figures = replace(
        PRIME_SIMULATION.figures,
        first_payment=payment,
        peak_payment=payment,
        total_paid=total,
        balloon_due=due,
    )
    return replace(PRIME_SIMULATION, figures=figures)


async def saved_in_calls(*offers: Sequence[Mapping[str, object]]) -> tuple[object, list[object]]:
    """The term and the options, as method, term and total, of a loan with no term that got the
    offers of up to 60 months, one call each; the engine's search gives equal payments 54."""
    world = await new_world()
    await world.tools.set_loan("רכב", "45000")
    world.engine.pricing = priced_by_repayment
    world.engine.proposed = ProposedTerm(54, Decimal(953))
    for tracks in offers:
        await world.tools.save_offer(tracks, "Bank", max_term_months=60)
    check = await world.check()
    assert isinstance(check, LoanCheck)
    assert world.events_of(TERM_SET) == [{"term_months": check.term_months}]
    options = await world.options.list(CHECK)
    return check.term_months, [
        (only_track(o)["method"], only_track(o)["term_months"], o.summary.total_paid)
        for o in options
    ]


@pytest.mark.parametrize("balloon_first", [False, True])
async def test_a_whole_balloon_follows_the_term_searched_for_the_track_beside_it(
    balloon_first: bool,
) -> None:
    tracks = [OPEN_EQUAL_PAYMENTS, OPEN_BALLOON]
    term, options = await saved_in_calls(tracks[::-1] if balloon_first else tracks)

    assert term == 54
    assert [saved[1] for saved in options] == [54, 54]
    in_two_calls = await saved_in_calls([OPEN_EQUAL_PAYMENTS], [OPEN_BALLOON])
    assert in_two_calls == (term, options[::-1] if balloon_first else options)


async def test_an_offer_of_whole_balloons_alone_takes_its_longest_term() -> None:
    dearer = {**OPEN_BALLOON, "annual_rate": "7"}
    linked = {**OPEN_BALLOON, "cpi_linked": True}

    term, options = await saved_in_calls([dearer, linked])

    assert (term, [saved[1] for saved in options]) == (60, [60, 60])


async def test_no_shorter_term_is_suggested_for_a_whole_balloon(world: World) -> None:
    await fixed_car_offer(world, WHOLE_CAR_BALLOON)
    await world.tools.set_ceiling("2000")
    world.engine.calls.clear()

    result = await world.tools.recommend()

    assert "next_step" not in result
    assert await world.tools.suggested_shorter_term() is None
    assert world.engine.calls == []


async def test_no_shorter_term_within_the_grace_is_suggested(world: World) -> None:
    """No shorter term fits, and the nearest one, 12 months, is all grace period."""
    await fixed_car_offer(world, {**CAR_GRACE, "term_months": 18})
    await world.tools.set_ceiling("2000")
    world.engine.offer_terms = OfferTerm(term_months=18, comfortable=True)
    await world.tools.recommend()
    world.engine.calls.clear()

    assert await world.tools.suggested_shorter_term() is None
    assert "simulate" not in [name for name, _ in world.engine.calls]


async def test_no_longer_term_is_offered_for_a_whole_balloon_above_the_ceiling(
    world: World,
) -> None:
    """A linked balloon may fit only at a shorter term, which a card of longer terms never
    shows."""
    await fixed_car_offer(world, {**WHOLE_CAR_BALLOON, "term_months": 48})
    await world.tools.set_ceiling("400")
    world.engine.offer_terms = OfferTerm(term_months=12, comfortable=True)
    await world.tools.recommend()

    assert await world.tools.longer_terms_due() is None


async def test_no_term_is_offered_for_a_whole_balloon_above_the_ceiling(world: World) -> None:
    """A linked one may fit at a shorter term, which repays the whole loan years earlier."""
    await fixed_car_offer(world, WHOLE_CAR_BALLOON)
    await world.tools.set_ceiling("490")
    world.engine.offer_terms = OfferTerm(term_months=12, comfortable=True)
    world.engine.calls.clear()

    result = await world.tools.recommend()

    assert "At 12 months" not in result
    assert "longer term does not lower" in result
    assert "suggest borrowing less" in result
    assert "asking the lenders for a longer term" not in result
    assert "offer_term" not in [name for name, _ in world.engine.calls]


@pytest.mark.parametrize(
    ("found", "said"),
    [
        (OfferTerm(term_months=54, comfortable=True), "At 54 months option option-2 fits"),
        (
            OfferTerm(term_months=60, comfortable=False),
            "longer term (suggest no other term for a balloon on the whole loan: option-1)",
        ),
    ],
)
async def test_the_remedy_beside_a_whole_balloon_searches_the_other_offers_alone(
    world: World, found: OfferTerm, said: str
) -> None:
    await fixed_car_offer(world, WHOLE_CAR_BALLOON)
    await world.tools.save_offer([FIXED_CAR_TRACK], "Fund", max_term_months=60)
    await world.tools.set_ceiling("490")
    world.engine.offer_terms = found
    world.engine.calls.clear()

    result = await world.tools.recommend()

    assert said in result
    searched = [
        cast(Mapping[str, Any], asked["track"])["method"]
        for name, asked in world.engine.calls
        if name == "offer_term"
    ]
    assert searched == ["spitzer"]


@pytest.mark.parametrize("direction", ["shorter", "longer"])
async def test_compare_terms_of_a_whole_balloon_lists_one_row_per_year(
    world: World, direction: TermDirection
) -> None:
    await fixed_car_offer(world, WHOLE_CAR_BALLOON)

    question = await terms_question(world, direction)

    rows = question["rows"]
    assert [row["term_months"] for row in rows] == [12, 24, 36, 48, 60]
    assert [Decimal(row["interest"]) for row in rows] == [6000, 12000, 18000, 24000, 30000]
    assert {row["balloon_due"] for row in rows} == {"100000"}
    assert set(rows[0]) == {
        "term_months",
        "first_payment",
        "peak_payment",
        "worst_payment",
        "total_paid",
        "interest",
        "balloon_due",
    }
    assert {key: value for key, value in question.items() if key != "rows"} == {
        "kind": "terms",
        "direction": direction,
        "lender": "Bank",
        "source": "offer",
        "payment_ceiling": None,
        "balloon": {"current_term_months": 60, "payment_changes": False},
    }


def priced_at_six_percent(loan: Mapping[str, object]) -> Simulation:
    """priced_by_interest_alone for a track whose rate is prime's, taken as 6%."""
    (track,) = cast(list[Mapping[str, object]], loan["tracks"])
    return priced_by_interest_alone({"tracks": [{"annual_rate": "6", **track}]})


@pytest.mark.parametrize(
    ("changed", "payment_changes"),
    [
        ({"rate_kind": "prime", "prime_spread": "1"}, True),
        ({"cpi_linked": True}, True),
        ({"rate_changes_after_months": 24}, True),
        ({}, False),
    ],
)
async def test_a_whole_balloons_card_says_whether_its_payment_can_change(
    world: World, changed: Mapping[str, object], payment_changes: bool
) -> None:
    track = {**WHOLE_CAR_BALLOON, **changed}
    if track["rate_kind"] == "prime":
        del track["annual_rate"]
    await fixed_car_offer(world, {**WHOLE_CAR_BALLOON, "term_months": 60})
    (saved,) = await world.options.list(CHECK)
    await world.options.replace(replace(saved, loan={**saved.loan, "tracks": [track]}))
    world.engine.pricing = priced_at_six_percent

    question = await terms_question(world, "shorter")

    assert question["balloon"]["payment_changes"] is payment_changes


async def test_the_interest_of_a_whole_balloons_row_leaves_its_fees_out(world: World) -> None:
    fees = {"one_time_fee": "350", "monthly_fee": "10"}
    await fixed_car_offer(world, {**WHOLE_CAR_BALLOON, **fees})

    question = await terms_question(world, "shorter")

    first = question["rows"][0]
    assert (Decimal(first["total_paid"]), Decimal(first["interest"])) == (106470, 6000)
    interest = [Decimal(row["interest"]) for row in question["rows"]]
    assert interest == [6000, 12000, 18000, 24000, 30000]


async def test_each_row_of_a_linked_whole_balloon_states_its_own_end_sum(world: World) -> None:
    await fixed_car_offer(world, {**WHOLE_CAR_BALLOON, "cpi_linked": True, "term_months": 24})

    def indexed(loan: Mapping[str, object]) -> Simulation:
        simulation = priced_by_interest_alone(loan)
        (track,) = cast(list[Mapping[str, Any]], loan["tracks"])
        rise = Decimal(200 * track["term_months"])
        figures = replace(
            simulation.figures,
            balloon_due=Decimal(100000) + rise,
            total_paid=simulation.figures.total_paid + rise,
        )
        return replace(simulation, figures=figures)

    (saved,) = await world.options.list(CHECK)
    await world.options.replace(replace(saved, summary=indexed(saved.loan).figures))
    world.engine.pricing = indexed

    question = await terms_question(world, "longer")

    rows = question["rows"]
    assert [Decimal(row["balloon_due"]) for row in rows] == [102400, 104800, 107200, 109600, 112000]
    assert [Decimal(row["interest"]) for row in rows] == [8400, 16800, 25200, 33600, 42000]


async def test_compare_terms_of_a_whole_balloon_keeps_a_current_term_between_years(
    world: World,
) -> None:
    await fixed_car_offer(world, {**WHOLE_CAR_BALLOON, "term_months": 30})

    question = await terms_question(world, "shorter")

    assert [row["term_months"] for row in question["rows"]] == [12, 24, 30, 36, 48, 60]
    assert question["balloon"] == {"current_term_months": 30, "payment_changes": False}


async def test_compare_terms_of_a_whole_balloon_lists_terms_above_the_ceiling(
    world: World,
) -> None:
    await fixed_car_offer(world, WHOLE_CAR_BALLOON)
    await world.tools.set_ceiling("400")

    question = await terms_question(world, "shorter")

    assert question["payment_ceiling"] == "400"
    assert len(question["rows"]) == 5


async def test_compare_terms_of_a_whole_balloon_with_no_longest_term_reaches_the_checks(
    world: World,
) -> None:
    await fixed_car_offer(world, WHOLE_CAR_BALLOON, max_term_months=None)

    question = await terms_question(world, "longer")

    assert [row["term_months"] for row in question["rows"]] == [
        12,
        24,
        36,
        48,
        60,
        72,
        84,
        96,
        108,
        120,
    ]


async def test_compare_terms_refuses_a_whole_balloon_of_one_term(world: World) -> None:
    await fixed_car_offer(world, {**WHOLE_CAR_BALLOON, "term_months": 12}, max_term_months=12)
    await world.tools.recommend()
    world.sink.events.clear()

    with pytest.raises(ToolError, match="no other whole year up to 12 months"):
        await world.tools.compare_terms("shorter")

    assert world.events_of(QUESTION_ASKED) == []


async def test_compare_terms_of_a_grace_offer_skips_terms_within_the_grace(world: World) -> None:
    await fixed_car_offer(world, {**CAR_GRACE, "term_months": 24})

    question = await terms_question(world, "shorter")

    assert [row["term_months"] for row in question["rows"]] == [24, 18]
    assert "balloon" not in question


async def test_compare_terms_names_the_grace_that_leaves_no_shorter_term(world: World) -> None:
    await fixed_car_offer(world, {**CAR_GRACE, "term_months": 18})
    await world.tools.recommend()

    with pytest.raises(ToolError, match="grace period of 12 months"):
        await world.tools.compare_terms("shorter")


async def test_an_offer_above_the_ceiling_only_in_the_worst_period_fits_it(
    world: World,
) -> None:
    """The worst period informs the person and decides nothing: an offer whose payment today is
    within the ceiling fits it, whatever that period holds (2,100.93 over a ceiling of 2,000)."""
    await world.tools.set_loan("רכב", "100000")
    await world.tools.set_ceiling("2000")
    await world.tools.set_term(60)
    world.engine.simulations = [AT_60, payments("2100", "2300", "114000")]
    world.engine.offer_terms = OfferTerm(term_months=60, comfortable=True)
    await world.tools.save_offer([{**CAR_TRACK, "term_months": 60}], "Bank", max_term_months=84)

    summary = await world.tools.recommend()

    assert "above the payment_ceiling" not in summary
    assert "preferred_ceiling_margin: 78 (4%)" in summary.splitlines()
    assert world.recommendations.rows[CHECK].preferred_option_id == "option-1"
    (presented,) = world.events_of(RECOMMENDATION_PRESENTED)
    assert presented["reasoning"] == f"{WHY_ONLY} {_WHY_ONLY_FITS}"


async def test_schedule_table_names_the_option_and_lists_its_months_with_no_engine_call(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], lender="Bank")
    world.engine.calls.clear()

    table = await world.tools.schedule_table("option-1")

    assert (table["option_id"], table["lender"]) == ("option-1", "Bank")
    assert table["figures"] == PRIME_SIMULATION.figures.to_json()
    assert len(cast(list[object], table["rows"])) == 48
    assert world.engine.calls == []


async def test_schedule_table_reads_the_simulation_of_the_options_latest_save(
    world: World,
) -> None:
    repriced = replace(
        PRIME_SIMULATION,
        figures=replace(PRIME_SIMULATION.figures, total_paid=Decimal("90623.32")),
        structured={**PRIME_SIMULATION.structured, "total_paid": "90623.32"},
    )
    await world.tools.set_loan(None, "80000")
    await world.tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION, repriced]
    await world.tools.save_offer([PRIME_TRACK], "Open", None, 84)
    await world.tools.set_term(60)

    table = await world.tools.schedule_table("option-1")

    assert cast(dict[str, str], table["totals"])["payment"] == "90623.32"


async def test_schedule_table_refuses_an_option_the_check_does_not_hold(world: World) -> None:
    with pytest.raises(ToolError, match="no option option-9"):
        await world.tools.schedule_table("option-9")


# Three tracks of an existing mortgage as the model extracts them from the person's text, on
# 2026-12-18 (the clock of track_world): fixed linked, 141,780.15 over 144 months; prime minus 0.5
# at today's prime of 4.75, 200,000 over 222 months; fixed linked whose rate changes in 2030-01,
# 90,000 over 180 months.
LOADED_ON = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
# The person's message the tracks were read of: a line every track shares, then one per track.
STATEMENT_HEADER = "המשכנתא שלי בבנק לדוגמא:"
FIXED_LINE = "מסלול 9: קבועה צמודה, 4.27%, יתרה 118,511.28 ₪, הפרשי הצמדה 23,268.87 ₪, עד 12/2038"
PRIME_LINE = "פריים: 4.25%, יתרה 200,000, עד 06/2045"
CHANGING_LINE = "משתנה כל 5 שנים, צמודה: 3.9%, יתרה 90,000, עד 12/2041, שינוי הבא 01/2030"
PASTED = f"{STATEMENT_HEADER}\n{FIXED_LINE}\n{PRIME_LINE}\n{CHANGING_LINE}"
DESCRIBED_FIXED: Mapping[str, object] = {
    "name": "מסלול 9",
    "rate_kind": "fixed",
    "rate_today": "4.270000%",
    "cpi_linked": True,
    "amount_left": "118,511.28 ₪",
    "linkage_on_principal": "23,268.87 ₪",
    "end_month": "2038-12",
    "excerpt": FIXED_LINE,
}
DESCRIBED_PRIME: Mapping[str, object] = {
    "name": "פריים",
    "rate_kind": "prime",
    "rate_today": "4.25%",
    "cpi_linked": False,
    "amount_left": "200,000",
    "end_month": "2045-06",
    "excerpt": PRIME_LINE,
}
DESCRIBED_CHANGING: Mapping[str, object] = {
    "rate_kind": "changing",
    "rate_today": "3.9%",
    "cpi_linked": True,
    "amount_left": "90,000",
    "end_month": "2041-12",
    "next_change_month": "2030-01",
    "excerpt": CHANGING_LINE,
}
THREE_TRACKS = [DESCRIBED_FIXED, DESCRIBED_PRIME, DESCRIBED_CHANGING]
THREE_SIMULATIONS = [
    MORTGAGE_FIXED_SIMULATION,
    MORTGAGE_PRIME_SIMULATION,
    MORTGAGE_CHANGING_SIMULATION,
]


@pytest.fixture
async def track_world(world: World) -> World:
    """A mortgage folder, the only check tracks load in, on the day the tracks are loaded."""
    world.clock.value = LOADED_ON
    await world.checks.set_folder(CHECK)
    return world


def created_checks(world: World) -> list[Check]:
    return [check for check in world.checks.rows.values() if check.id != CHECK]


def events_on(world: World, check_id: str) -> list[RecordedEvent]:
    return [event for event in world.sink.events if event.check_id == check_id]


def added(world: World) -> Mapping[str, Any]:
    (event,) = events_on(world, CHECK)
    assert event.type == MORTGAGE_TRACKS_ADDED
    return cast(Mapping[str, Any], event.data)


def simulated_tracks(world: World) -> list[Mapping[str, Any]]:
    return [
        cast(Mapping[str, Any], loan)["tracks"][0]
        for name, loan in world.engine.calls
        if name == "simulate"
    ]


async def test_add_mortgage_tracks_creates_a_mortgage_check_per_track(
    track_world: World,
) -> None:
    world = track_world
    before = await world.check()
    world.engine.simulations = list(THREE_SIMULATIONS)

    result = await world.tools.add_mortgage_tracks(THREE_TRACKS, PASTED)

    assert result == TRACKS_ON_SCREEN
    checks = created_checks(world)
    assert [check.user_id for check in checks] == [PERSON] * 3
    assert [(check.loan, check.term_months) for check in checks] == [
        (LoanRequest(MORTGAGE_PURPOSE, Decimal("141780.15"), True), 144),
        (LoanRequest(MORTGAGE_PURPOSE, Decimal(200000), True), 222),
        (LoanRequest(MORTGAGE_PURPOSE, Decimal(90000), True), 180),
    ]
    for check in checks:
        (option,) = await world.options.list(check.id)
        assert option.source == "offer"
        assert option.existing is True
        assert option.max_term_months is None
        assert option.lender == DEFAULT_LENDER
        recommendation = await world.recommendations.latest(check.id)
        assert recommendation is not None
        assert recommendation.preferred_option_id == option.id
        assert [event.type for event in events_on(world, check.id)] == [
            MESSAGE_USER,
            TRACK_LOADED,
            LOAN_SET,
            TERM_SET,
            OPTION_SAVED,
            RECOMMENDATION_PRESENTED,
        ]
    assert added(world) == {
        "created": [
            {
                "check_id": check.id,
                "position": position,
                "name": name,
                "amount": amount,
                "term_months": term,
            }
            for check, position, name, amount, term in zip(
                checks,
                (1, 2, 3),
                ("מסלול 9", "פריים", None),
                ("141780.15", "200000", "90000"),
                (144, 222, 180),
                strict=True,
            )
        ],
        "skipped": [],
    }
    assert await world.check() == before
    assert await world.options.list(CHECK) == []
    assert await world.recommendations.latest(CHECK) is None


async def test_a_loaded_track_check_opens_with_its_own_lines(track_world: World) -> None:
    world = track_world
    world.engine.simulations = list(THREE_SIMULATIONS)

    await world.tools.add_mortgage_tracks(THREE_TRACKS, PASTED)

    assert [events_on(world, check.id)[0].data for check in created_checks(world)] == [
        {"text": line} for line in (FIXED_LINE, PRIME_LINE, CHANGING_LINE)
    ]


async def test_a_bad_excerpt_refuses_the_call_before_any_check(track_world: World) -> None:
    world = track_world
    world.engine.simulations = list(THREE_SIMULATIONS)
    asked = list(world.engine.calls)
    rewritten = {**DESCRIBED_PRIME, "excerpt": "פריים: 4.35%, יתרה 200,000, עד 06/2045"}

    with pytest.raises(ToolError, match="track 2.*4.35%.*word for word"):
        await world.tools.add_mortgage_tracks([DESCRIBED_FIXED, rewritten], PASTED)

    assert created_checks(world) == []
    assert world.sink.events == []
    assert world.engine.calls == asked


async def test_a_loaded_track_tells_its_check_what_was_loaded(track_world: World) -> None:
    world = track_world
    world.engine.simulations = list(THREE_SIMULATIONS)

    await world.tools.add_mortgage_tracks(THREE_TRACKS, PASTED)

    loaded = [events_on(world, check.id)[1].data for check in created_checks(world)]
    assert loaded == [
        {
            "name": "מסלול 9",
            "amount": "141780.15",
            "term_months": 144,
            "rate_kind": "fixed",
            "rate_today": "4.27",
            "cpi_linked": True,
            "next_change_month": None,
            "lender": DEFAULT_LENDER,
            "payment": None,
            "source_check_id": CHECK,
        },
        {
            "name": "פריים",
            "amount": "200000",
            "term_months": 222,
            "rate_kind": "prime",
            "rate_today": "4.25",
            "cpi_linked": False,
            "next_change_month": None,
            "lender": DEFAULT_LENDER,
            "payment": None,
            "source_check_id": CHECK,
        },
        {
            "name": None,
            "amount": "90000",
            "term_months": 180,
            "rate_kind": "changing",
            "rate_today": "3.9",
            "cpi_linked": True,
            "next_change_month": "2030-01-01",
            "lender": DEFAULT_LENDER,
            "payment": None,
            "source_check_id": CHECK,
        },
    ]


async def test_a_changing_track_keeps_its_change_and_the_figures_up_to_it(
    track_world: World,
) -> None:
    world = track_world
    world.engine.simulations = [MORTGAGE_CHANGING_SIMULATION]

    await world.tools.add_mortgage_tracks([DESCRIBED_CHANGING], PASTED)

    (check,) = created_checks(world)
    (option,) = await world.options.list(check.id)
    (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
    assert track["rate_changes_after_months"] == 36
    assert option.summary.until_change == UntilChange(
        months=36, paid=Decimal("24545.37"), balance=Decimal("80590.93")
    )


async def test_a_small_track_and_one_near_its_end_are_loaded(track_world: World) -> None:
    world = track_world
    small = {**DESCRIBED_FIXED, "amount_left": "8,210.51 ₪", "linkage_on_principal": "0"}
    ending = {**DESCRIBED_FIXED, "months_left": 3}
    world.engine.simulations = [MORTGAGE_FIXED_SIMULATION, MORTGAGE_FIXED_SIMULATION]

    await world.tools.add_mortgage_tracks([small, ending], PASTED)

    assert [(check.loan, check.term_months) for check in created_checks(world)] == [
        (LoanRequest(MORTGAGE_PURPOSE, Decimal("8210.51"), True), 144),
        (LoanRequest(MORTGAGE_PURPOSE, Decimal("141780.15"), True), 3),
    ]
    assert len(added(world)["created"]) == 2


async def test_the_banks_payment_is_shown_only_when_it_differs_from_codes(
    track_world: World,
) -> None:
    world = track_world
    close = {**DESCRIBED_FIXED, "next_payment": "1,255.00 ₪"}
    apart = {**DESCRIBED_FIXED, "next_payment": "1,400 ₪"}
    world.engine.simulations = [MORTGAGE_FIXED_SIMULATION, MORTGAGE_FIXED_SIMULATION]

    await world.tools.add_mortgage_tracks([close, apart], PASTED)

    payments = [events_on(world, check.id)[1].data["payment"] for check in created_checks(world)]
    assert payments == [None, {"bank": "1400", "computed": "1262.08"}]


async def test_the_sample_files_tracks_create_three_checks(track_world: World) -> None:
    world = track_world
    world.engine.simulations = list(SAMPLE_SIMULATIONS)

    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)

    checks = created_checks(world)
    assert [(check.loan, check.term_months) for check in checks] == [
        (LoanRequest(MORTGAGE_PURPOSE, Decimal(250000), True), 168),
        (LoanRequest(MORTGAGE_PURPOSE, Decimal(180000), True), 240),
        (LoanRequest(MORTGAGE_PURPOSE, Decimal(134500), True), 120),
    ]
    assert [events_on(world, check.id)[1].data["payment"] for check in checks] == [None] * 3
    assert added(world)["skipped"] == []


async def test_a_load_cut_short_leaves_no_track_and_no_event(
    track_world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = track_world
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    events_before = list(world.sink.events)

    async def fail(*args: object) -> None:
        raise RuntimeError("the plan was not saved")

    monkeypatch.setattr(world.plans, "load", fail)

    with pytest.raises(RuntimeError, match="the plan was not saved"):
        await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)

    assert created_checks(world) == []
    assert world.sink.events == events_before
    assert lender_of(world.checks.rows[CHECK]) is None
    assert await world.options.list(CHECK) == []


async def test_the_first_loaded_tracks_name_the_folders_lender(track_world: World) -> None:
    world = track_world
    world.engine.simulations = list(SAMPLE_SIMULATIONS)

    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)

    assert lender_of(world.checks.rows[CHECK]) == "בנק לדוגמא"


async def test_each_loaded_tracks_check_names_the_folder_it_was_loaded_in(
    track_world: World,
) -> None:
    world = track_world
    world.engine.simulations = list(SAMPLE_SIMULATIONS)

    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)

    created = created_checks(world)
    assert created
    assert {folder_of(check) for check in created} == {CHECK}
    assert folder_of(world.checks.rows[CHECK]) is None


async def test_tracks_of_two_banks_create_no_check(track_world: World) -> None:
    world = track_world
    tracks = [{**DESCRIBED_FIXED, "lender": "לאומי"}, {**DESCRIBED_PRIME, "lender": "הפועלים"}]

    with pytest.raises(ToolError, match="more than one bank"):
        await world.tools.add_mortgage_tracks(tracks, PASTED)

    assert created_checks(world) == []
    assert lender_of(world.checks.rows[CHECK]) is None


async def test_tracks_of_another_bank_load_in_no_named_folder(track_world: World) -> None:
    world = track_world
    await world.checks.set_folder_lender(CHECK, "לאומי")

    with pytest.raises(ToolError, match="new mortgage folder"):
        await world.tools.add_mortgage_tracks([{**DESCRIBED_FIXED, "lender": "הפועלים"}], PASTED)

    assert created_checks(world) == []


async def test_an_incomplete_track_is_named_and_the_others_are_loaded(
    track_world: World,
) -> None:
    world = track_world
    incomplete = {key: value for key, value in DESCRIBED_PRIME.items() if key != "end_month"}
    world.engine.simulations = [MORTGAGE_FIXED_SIMULATION]

    await world.tools.add_mortgage_tracks([DESCRIBED_FIXED, incomplete], PASTED)

    assert len(created_checks(world)) == 1
    assert added(world)["skipped"] == [
        {"position": 2, "name": "פריים", "reason": "missing", "missing": ["end"]}
    ]


async def test_a_prime_track_is_priced_at_its_margin_over_todays_prime(
    track_world: World,
) -> None:
    world = track_world
    by_margin = {**DESCRIBED_PRIME, "prime_margin": "-0.6"}
    world.engine.simulations = [MORTGAGE_PRIME_SIMULATION, MORTGAGE_PRIME_SIMULATION]

    await world.tools.add_mortgage_tracks([DESCRIBED_PRIME, by_margin], PASTED)

    spreads = [Decimal(track["prime_spread"]) for track in simulated_tracks(world)[:2]]
    assert spreads == [Decimal("-0.5"), Decimal("-0.6")]


async def test_the_banks_printed_numbers_reach_the_engine_as_numbers(track_world: World) -> None:
    world = track_world
    world.engine.simulations = [MORTGAGE_FIXED_SIMULATION]

    await world.tools.add_mortgage_tracks([DESCRIBED_FIXED], PASTED)

    (priced,) = simulated_tracks(world)
    assert priced == {
        "principal": "141780.15",
        "term_months": 144,
        "rate_kind": "fixed",
        "annual_rate": "4.270000",
        "cpi_linked": True,
        "method": "spitzer",
        "mortgage": True,
    }


async def test_when_every_track_is_skipped_no_check_is_created(track_world: World) -> None:
    world = track_world
    ended = {**DESCRIBED_FIXED, "end_month": "2026-12"}

    result = await world.tools.add_mortgage_tracks([ended], PASTED)

    assert result == TRACKS_ON_SCREEN
    assert created_checks(world) == []
    assert added(world) == {
        "created": [],
        "skipped": [{"position": 1, "name": "מסלול 9", "reason": "ended", "missing": []}],
    }


async def test_a_track_the_engine_refuses_is_skipped_and_the_others_are_loaded(
    track_world: World,
) -> None:
    world = track_world
    six = [{**DESCRIBED_FIXED, "name": f"מסלול {n}"} for n in range(1, 7)]
    refused = EngineError("loan.tracks.0.annual_rate: Input should be less than or equal to 30")
    first = [MORTGAGE_FIXED_SIMULATION] * 2
    rest = [MORTGAGE_FIXED_SIMULATION] * 3
    world.engine.simulations = [*first, refused, *rest]

    await world.tools.add_mortgage_tracks(six, PASTED)

    assert len(created_checks(world)) == 5
    assert [created["position"] for created in added(world)["created"]] == [1, 2, 4, 5, 6]
    assert added(world)["skipped"] == [
        {"position": 3, "name": "מסלול 3", "reason": "rate", "missing": []}
    ]


@pytest.mark.parametrize(
    ("message", "reason"),
    [
        ("loan.tracks.0.principal: Input should be less than or equal to 10000000", "amount"),
        ("loan.tracks.0.term_months: Input should be less than or equal to 360", "term"),
        ("rate_changes_after_months is 144, must be below term_months (144)", "change"),
        ("the engine could not price this track", "rate"),
    ],
)
async def test_a_refusal_is_reported_by_the_field_it_names(
    track_world: World, message: str, reason: str
) -> None:
    world = track_world
    world.engine.simulations = [EngineError(message)]

    await world.tools.add_mortgage_tracks([DESCRIBED_FIXED], PASTED)

    assert added(world)["skipped"][0]["reason"] == reason


async def test_add_mortgage_tracks_refuses_a_check_that_is_not_a_folder(world: World) -> None:
    """Tracks pasted into a loan's check stay out of it: the model points the person to a folder."""
    world.clock.value = LOADED_ON
    await world.tools.set_loan(None, "80000")

    with pytest.raises(ToolError, match="not a mortgage folder"):
        await world.tools.add_mortgage_tracks(THREE_TRACKS, PASTED)

    assert created_checks(world) == []


async def test_sum_tracks_totals_the_named_tracks_and_the_others(track_world: World) -> None:
    """The model answers about part of a mortgage from figures code added, never its own sums."""
    world = track_world
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)
    fixed, prime, linked = (simulation.figures for simulation in SAMPLE_SIMULATIONS)

    result = await world.tools.sum_tracks(["מסלול 3", "מסלול 1"])

    assert result == summary(
        {
            "chosen": "מסלול 1, מסלול 3",
            "chosen_total": "balance 384500, first_payment "
            f"{shekels(fixed.first_payment) + shekels(linked.first_payment)}, total_paid "
            f"{shekels(fixed.total_paid) + shekels(linked.total_paid)}",
            "others": "מסלול 2",
            "others_total": f"balance 180000, first_payment {shekels(prime.first_payment)}, "
            f"total_paid {shekels(prime.total_paid)}",
        }
    )


async def sample_folder(world: World) -> list[Check]:
    """The sample mortgage loaded in the folder CHECK; returns its three tracks' checks."""
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)
    world.sink.events.clear()
    return created_checks(world)


def sample_first_payments() -> Decimal:
    return sum((each.figures.first_payment for each in SAMPLE_SIMULATIONS), Decimal(0))


async def test_set_mortgage_ceiling_states_the_folder_s_ceiling_on_its_plan(
    track_world: World,
) -> None:
    world = track_world
    await sample_folder(world)

    result = await world.tools.set_mortgage_ceiling("9000")

    plan = await world.plans.of_folder(CHECK)
    assert plan is not None and plan.terms.payment_ceiling == Decimal(9000)
    (event,) = events_on(world, CHECK)
    assert (event.type, event.data) == (
        CEILING_SET,
        {"payment_ceiling": "9000", "ceiling_source": "stated"},
    )
    assert result == summary(
        {
            "payment_ceiling": Decimal(9000),
            "first_payment_total": shekels(sample_first_payments()),
            "within_ceiling": True,
        }
    )
    assert [check.payment_ceiling for check in created_checks(world)] == [None] * 3  # type: ignore[attr-defined]


async def test_set_mortgage_ceiling_is_refused_before_tracks_and_outside_a_folder(
    world: World,
) -> None:
    with pytest.raises(ToolError, match="not a mortgage folder"):
        await world.tools.set_mortgage_ceiling("9000")
    await world.checks.set_folder(CHECK)

    with pytest.raises(ToolError, match="holds no track yet"):
        await world.tools.set_mortgage_ceiling("9000")

    assert world.sink.events == []


async def test_set_track_terms_saves_terms_that_keep_the_mortgage_within_its_ceiling(
    track_world: World,
) -> None:
    world = track_world
    fixed, prime, linked = await sample_folder(world)
    await world.tools.set_mortgage_ceiling("9000")
    world.sink.events.clear()
    world.engine.simulations = [MORTGAGE_PRIME_SIMULATION]
    repriced = MORTGAGE_PRIME_SIMULATION.figures.first_payment
    total = sample_first_payments() - SAMPLE_PRIME_SIMULATION.figures.first_payment + repriced

    result = await world.tools.set_track_terms([("מסלול 2", 180)])

    held = await world.checks.get(PERSON, prime.id)
    assert isinstance(held, TrackCheck) and held.term_months == 180
    (option,) = await world.options.list(prime.id)
    assert option.loan["tracks"][0]["term_months"] == 180  # type: ignore[index]
    assert option.summary.first_payment == repriced
    assert await world.recommendations.latest(prime.id) is not None
    assert [check.term_months for check in (fixed, linked)] == [168, 120]  # type: ignore[attr-defined]
    (event,) = events_on(world, CHECK)
    assert (event.type, event.data) == (
        MORTGAGE_TERMS_CHANGED,
        {
            "changed": [
                {
                    "check_id": prime.id,
                    "name": "מסלול 2",
                    "term_months": 180,
                    "first_payment": str(repriced),
                }
            ],
            "first_payment": str(total),
            "payment_ceiling": "9000",
        },
    )
    assert result == summary(
        {
            "changed": f"מסלול 2: 180 months, first_payment {shekels(repriced)}",
            "first_payment_total": shekels(total),
            "first_payment_total_before": shekels(sample_first_payments()),
            "payment_ceiling": Decimal(9000),
            "within_ceiling": True,
        }
    )


async def test_set_track_terms_saves_nothing_when_the_mortgage_would_pass_its_ceiling(
    track_world: World,
) -> None:
    world = track_world
    _, prime, _ = await sample_folder(world)
    before = sample_first_payments()
    await world.tools.set_mortgage_ceiling(str(shekels(before) + 1))
    world.sink.events.clear()
    world.engine.simulations = [SAMPLE_FIXED_SIMULATION]
    assert SAMPLE_FIXED_SIMULATION.figures.first_payment > (
        SAMPLE_PRIME_SIMULATION.figures.first_payment + 1
    )

    with pytest.raises(ToolError, match="above the mortgage's payment ceiling.*nothing was saved"):
        await world.tools.set_track_terms([("מסלול 2", 120)])

    held = await world.checks.get(PERSON, prime.id)
    assert isinstance(held, TrackCheck) and held.term_months == 240
    (option,) = await world.options.list(prime.id)
    assert option.summary.first_payment == SAMPLE_PRIME_SIMULATION.figures.first_payment
    assert world.sink.events == []


async def test_set_track_terms_with_no_ceiling_saves_and_says_none_is_set(
    track_world: World,
) -> None:
    world = track_world
    _, prime, _ = await sample_folder(world)
    world.engine.simulations = [SAMPLE_FIXED_SIMULATION]

    result = await world.tools.set_track_terms([("מסלול 2", 120)])

    held = await world.checks.get(PERSON, prime.id)
    assert isinstance(held, TrackCheck) and held.term_months == 120
    assert result.splitlines()[-2:] == ["payment_ceiling: none", "within_ceiling: none"]


async def test_set_track_terms_saves_a_change_that_lowers_a_mortgage_already_above_its_ceiling(
    track_world: World,
) -> None:
    world = track_world
    fixed, _, _ = await sample_folder(world)
    await world.tools.set_mortgage_ceiling("1000")
    world.engine.simulations = [SAMPLE_PRIME_SIMULATION]
    assert SAMPLE_PRIME_SIMULATION.figures.first_payment < (
        SAMPLE_FIXED_SIMULATION.figures.first_payment
    )

    result = await world.tools.set_track_terms([("מסלול 1", 300)])

    held = await world.checks.get(PERSON, fixed.id)
    assert isinstance(held, TrackCheck) and held.term_months == 300
    assert result.splitlines()[-1] == "within_ceiling: false"


async def test_set_track_terms_refuses_an_unknown_track_a_repeated_one_and_a_term_out_of_range(
    track_world: World,
) -> None:
    world = track_world
    await sample_folder(world)

    with pytest.raises(ToolError, match="מסלול 9.*open tracks are"):
        await world.tools.set_track_terms([("מסלול 9", 120)])
    with pytest.raises(ToolError, match="named once"):
        await world.tools.set_track_terms([("מסלול 1", 120), ("מסלול 1", 180)])
    with pytest.raises(ToolError, match="term_months must be between"):
        await world.tools.set_track_terms([("מסלול 1", 361)])

    assert world.sink.events == []
    assert world.engine.simulations == []


async def test_sum_tracks_leaves_out_an_archived_track(track_world: World) -> None:
    world = track_world
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)
    await world.checks.archive(created_checks(world)[1].id, NOW)

    with pytest.raises(ToolError, match="מסלול 2.*open tracks are מסלול 1, מסלול 3"):
        await world.tools.sum_tracks(["מסלול 2"])
    result = await world.tools.sum_tracks(["מסלול 1", "מסלול 3"])

    assert result.splitlines()[2:] == ["others: none", "others_total: none"]


async def test_sum_tracks_keeps_the_named_tracks_that_pass_its_conditions(
    track_world: World,
) -> None:
    """Code compares each track's figure with the amount in the question, never the model."""
    world = track_world
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)
    names = ["מסלול 1", "מסלול 2", "מסלול 3"]

    above = await world.tools.sum_tracks(names, [TrackCondition("balance", ">", "150000")])
    none = await world.tools.sum_tracks(
        names,
        [TrackCondition("balance", ">=", "180000"), TrackCondition("months_left", "<", "1")],
    )

    assert above.splitlines()[0] == "chosen: מסלול 1, מסלול 2"
    assert above.splitlines()[1].startswith("chosen_total: balance 430000, ")
    assert above.splitlines()[2] == "others: מסלול 3"
    assert none.splitlines()[:3] == [
        "chosen: none",
        "chosen_total: none",
        "others: מסלול 1, מסלול 2, מסלול 3",
    ]


async def test_sum_tracks_refuses_a_condition_amount_that_is_no_number(
    track_world: World,
) -> None:
    world = track_world
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)

    with pytest.raises(ToolError, match="where.value"):
        await world.tools.sum_tracks(["מסלול 1"], [TrackCondition("balance", ">", "אלף")])


async def test_track_statement_returns_the_pasted_lines_of_the_open_tracks_named(
    track_world: World,
) -> None:
    world = track_world
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)
    first, second, _ = [
        events_on(world, check.id)[0].data["text"] for check in created_checks(world)
    ]

    assert await world.tools.track_statement(["מסלול 2", "מסלול 1"]) == f"{first}\n\n{second}"
    assert first in MORTGAGE_SAMPLE and first != second
    await world.checks.archive(created_checks(world)[1].id, NOW)
    with pytest.raises(ToolError, match="מסלול 2.*open tracks are מסלול 1, מסלול 3"):
        await world.tools.track_statement(["מסלול 2"])


async def test_track_statement_refuses_a_check_that_is_not_a_folder(world: World) -> None:
    await world.tools.set_loan(None, "80000")

    with pytest.raises(ToolError, match="not a mortgage folder"):
        await world.tools.track_statement(["מסלול 1"])


def _against_market(
    simulation: Simulation, rate: str, against: RateAgainstMarket | None, average: str | None
) -> Simulation:
    """simulation with its rate set beside the market's average the way the engine prices it."""
    price = OptionPrice(
        rate_today=Decimal(rate),
        against_market=against,
        market_rate=None if average is None else Decimal(average),
        market_rate_month=None if average is None else LOADED_ON.date().replace(day=1),
    )
    return replace(simulation, figures=replace(simulation.figures, price=price))


async def test_refinance_at_average_prices_each_track_above_the_average_at_that_average(
    track_world: World,
) -> None:
    """The difference in the total is code's, each total to the shekel, and only for a track
    whose rate the engine called above the average."""
    world = track_world
    fixed, prime, linked = SAMPLE_SIMULATIONS
    cheaper = replace(
        fixed,
        figures=replace(
            fixed.figures, total_paid=Decimal("325000.40"), first_payment=Decimal("1934.60")
        ),
    )
    world.engine.simulations = [
        _against_market(fixed, "4.2", "above", "3.9"),
        _against_market(prime, "4.5", None, None),
        _against_market(linked, "3.1", "similar", "3.2"),
        cheaper,
    ]
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)
    world.engine.calls.clear()

    result = await world.tools.refinance_at_average(["מסלול 1", "מסלול 2", "מסלול 3"], table=False)

    month = LOADED_ON.date().replace(day=1)
    assert result.splitlines()[:5] == [
        (
            f"above_average: מסלול 1: rate_today 4.2%, average 3.9% as of {month:%Y-%m}, "
            "first_payment 1971, first_payment_at_average 1935, "
            "total_paid 331087, total_paid_at_average 325000, difference 6087"
        ),
        "difference_total: 6087",
        "mortgage_first_payment: 4392 today, 4356 with those tracks at the average",
        "not_above_average: מסלול 3",
        "not_compared: מסלול 2",
    ]
    assert result.splitlines()[5].startswith("basis: ")
    # The folder's prime track has no comparison, so the entered margin is looked for first.
    asked, call = world.engine.calls
    assert asked[0] == "market_series"
    (track,) = cast(dict[str, Any], call[1])["tracks"]
    assert (call[0], track["annual_rate"], track["term_months"]) == ("simulate", "3.9", 168)


async def test_refinance_at_average_prices_nothing_when_no_named_track_is_above_the_average(
    track_world: World,
) -> None:
    world = track_world
    fixed, prime, linked = SAMPLE_SIMULATIONS
    world.engine.simulations = [
        _against_market(fixed, "4.2", "above", "3.9"),
        _against_market(prime, "4.5", None, None),
        _against_market(linked, "3.1", "below", "3.6"),
    ]
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)

    result = await world.tools.refinance_at_average(["מסלול 3", "מסלול 2"], table=False)

    assert result.splitlines()[:5] == [
        "above_average: none",
        "difference_total: none",
        "mortgage_first_payment: 4392 today, and the same at the average",
        "not_above_average: מסלול 3",
        "not_compared: מסלול 2",
    ]


OFFERED_TERMS = PlanTerms(
    "offered",
    Decimal(900000),
    None,
    168,
    OfferRates(Decimal("4.2"), Decimal("-0.29"), Decimal("3.1")),
)


async def _load_the_offer_of_a_bank(world: World) -> None:
    """Loads the sample's tracks as the plan form loads those of a bank's offer."""
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE, OFFERED_TERMS)
    await world.checks.set_folder_lender(CHECK, "בנק א'")


async def test_refinance_at_average_in_an_offer_folder_weighs_the_offer_and_ends_with_a_request(
    track_world: World,
) -> None:
    world = track_world
    fixed, prime, linked = SAMPLE_SIMULATIONS
    world.engine.simulations = [
        _against_market(fixed, "4.2", "above", "3.9"),
        _against_market(prime, "4.5", None, None),
        _against_market(linked, "3.1", "similar", "3.2"),
        fixed,
    ]
    await _load_the_offer_of_a_bank(world)

    result = await world.tools.refinance_at_average(["מסלול 1", "מסלול 2"], table=False)

    (basis,) = [line for line in result.splitlines() if line.startswith("basis: ")]
    assert "offered rate" in basis and "early repayment" not in basis
    (request,) = [line for line in result.splitlines() if line.startswith("request: ")]
    assert "בנק א'" in request
    assert "not_compared: מסלול 2" in result.splitlines()


async def test_refinance_at_average_in_an_offer_folder_marks_its_table_as_an_offer(
    track_world: World,
) -> None:
    world = track_world
    fixed, prime, linked = SAMPLE_SIMULATIONS
    world.engine.simulations = [
        _against_market(fixed, "4.2", "above", "3.9"),
        _against_market(prime, "4.5", None, None),
        _against_market(linked, "3.1", "similar", "3.2"),
        fixed,
    ]
    await _load_the_offer_of_a_bank(world)

    result = await world.tools.refinance_at_average(["מסלול 1"], table=True)

    (table,) = world.events_of("refinance.shown")
    assert cast(dict[str, object], table)["offer"] is True
    assert "early repayment" not in result


async def test_refinance_at_average_in_a_pasted_folder_keeps_the_refinancing_basis(
    track_world: World,
) -> None:
    world = track_world
    fixed, prime, linked = SAMPLE_SIMULATIONS
    world.engine.simulations = [
        _against_market(fixed, "4.2", "above", "3.9"),
        _against_market(prime, "4.5", None, None),
        _against_market(linked, "3.1", "similar", "3.2"),
        fixed,
    ]
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)

    result = await world.tools.refinance_at_average(["מסלול 1"], table=True)

    (table,) = world.events_of("refinance.shown")
    assert "offer" not in cast(dict[str, object], table)
    assert "early repayment" in result


async def test_refinance_at_average_refuses_a_check_that_is_not_a_folder(world: World) -> None:
    await world.tools.set_loan(None, "80000")

    with pytest.raises(ToolError, match="not a mortgage folder"):
        await world.tools.refinance_at_average(["מסלול 1"], table=False)


async def test_refinance_at_average_asks_to_show_the_table_and_draws_none(
    track_world: World,
) -> None:
    world = track_world
    fixed, prime, linked = SAMPLE_SIMULATIONS
    world.engine.simulations = [
        _against_market(fixed, "4.2", "similar", "4.1"),
        _against_market(prime, "4.5", None, None),
        _against_market(linked, "3.1", "similar", "3.2"),
    ]
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)
    before = len(events_on(world, CHECK))

    result = await world.tools.refinance_at_average(["מסלול 1"], table=False)

    assert len(events_on(world, CHECK)) == before
    assert "whether to show this comparison as a table" in result


async def test_refinance_at_average_draws_a_table_of_the_named_tracks_with_their_totals(
    track_world: World,
) -> None:
    """A row per named track in the folder's order, each figure code's, and a track with no
    comparison names why; the figures stay off the model's result, since the table shows them."""
    world = track_world
    fixed, prime, linked = SAMPLE_SIMULATIONS
    cheaper = replace(
        fixed,
        figures=replace(
            fixed.figures, total_paid=Decimal("325000.40"), first_payment=Decimal("1934.60")
        ),
    )
    world.engine.simulations = [
        _against_market(fixed, "4.2", "above", "3.9"),
        _against_market(prime, "4.5", None, None),
        _against_market(linked, "3.1", "similar", "3.2"),
        cheaper,
    ]
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)

    result = await world.tools.refinance_at_average(["מסלול 3", "מסלול 1", "מסלול 2"], table=True)

    event = events_on(world, CHECK)[-1]
    assert event.type == REFINANCE_SHOWN
    month = LOADED_ON.date().replace(day=1).isoformat()
    first, second, third = cast(list[dict[str, Any]], event.data["rows"])
    assert first == {
        "name": "מסלול 1",
        "rate_kind": "fixed",
        "rate_today": "4.2",
        "average": "3.9",
        "average_month": month,
        "against": "above",
        "first_payment": "1971",
        "first_payment_at_average": "1935",
        "difference": "6087",
        "not_compared": None,
    }
    assert (second["name"], second["rate_kind"], second["not_compared"]) == (
        "מסלול 2",
        "prime",
        "no_average",
    )
    assert (second["average"], second["difference"]) == (None, None)
    assert (third["name"], third["against"], third["average"]) == ("מסלול 3", "similar", "3.2")
    assert (third["first_payment_at_average"], third["difference"]) == (None, None)
    assert event.data["totals"] == {
        "first_payment": "4392",
        "first_payment_at_average": "4356",
        "difference": "6087",
    }
    assert "6087" not in result and "on the person's screen" in result


async def test_refinance_at_average_compares_a_changing_rate_track_up_to_its_rate_change(
    track_world: World,
) -> None:
    """The track is priced again, since its stored price may predate the average of its kind.
    Its difference is what is paid up to the change plus what is left to pay then, at its rate
    and at the average, each sum to the shekel."""
    world = track_world
    changing = MORTGAGE_CHANGING_SIMULATION
    at_average = replace(
        changing,
        figures=replace(
            changing.figures,
            first_payment=Decimal("640.10"),
            until_change=UntilChange(36, Decimal("23700.20"), Decimal("80010.40")),
        ),
    )
    world.engine.simulations = [changing, _against_market(changing, "3.9", "above", "3.19")]
    world.engine.simulations.append(at_average)
    await world.tools.add_mortgage_tracks([DESCRIBED_CHANGING], PASTED)

    result = await world.tools.refinance_at_average(["unnamed"], table=True)

    event = events_on(world, CHECK)[-1]
    (row,) = cast(list[dict[str, Any]], event.data["rows"])
    assert row == {
        "name": "unnamed",
        "rate_kind": "fixed",
        "rate_today": "3.9",
        "average": "3.19",
        "average_month": LOADED_ON.date().replace(day=1).isoformat(),
        "against": "above",
        "first_payment": "662",
        "first_payment_at_average": "640",
        # 24,545.37 + 80,590.93 = 105,136 against 23,700.20 + 80,010.40 = 103,711.
        "difference": "1425",
        "not_compared": None,
        "rate_changes_month": "2029-12-01",
    }
    assert event.data["totals"] == {
        "first_payment": "662",
        "first_payment_at_average": "640",
        "difference": "1425",
    }
    (priced,) = cast(list[dict[str, Any]], world.engine.calls[-1][1]["tracks"])
    assert (priced["annual_rate"], priced["rate_changes_after_months"]) == ("3.19", 36)
    assert "1425" not in result


async def test_refinance_at_average_tells_the_model_a_changing_track_is_compared_to_its_change(
    track_world: World,
) -> None:
    world = track_world
    changing = MORTGAGE_CHANGING_SIMULATION
    world.engine.simulations = [changing, _against_market(changing, "3.9", "above", "3.19")]
    world.engine.simulations.append(changing)
    await world.tools.add_mortgage_tracks([DESCRIBED_CHANGING], PASTED)

    result = await world.tools.refinance_at_average(["unnamed"], table=False)

    assert "difference 0 up to its rate change in 2029-12, the rate after it unknown" in result


async def test_refinance_at_average_names_an_unlinked_changing_rate_track_as_not_compared(
    track_world: World,
) -> None:
    world = track_world
    world.engine.simulations = [MORTGAGE_CHANGING_SIMULATION, MORTGAGE_CHANGING_SIMULATION]
    await world.tools.add_mortgage_tracks([DESCRIBED_CHANGING], PASTED)

    await world.tools.refinance_at_average(["unnamed"], table=True)

    (row,) = cast(list[dict[str, Any]], events_on(world, CHECK)[-1].data["rows"])
    assert row["not_compared"] == "rate_changes"
    assert "rate_changes_month" not in row


async def test_refinance_at_average_leads_to_the_same_table_rather_than_draw_it_again(
    track_world: World,
) -> None:
    world = track_world
    fixed, prime, linked = SAMPLE_SIMULATIONS
    world.engine.simulations = [
        _against_market(fixed, "4.2", "similar", "4.1"),
        _against_market(prime, "4.5", None, None),
        _against_market(linked, "3.1", "similar", "3.2"),
    ]
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)

    await world.tools.refinance_at_average(["מסלול 1"], table=True)
    again = await world.tools.refinance_at_average(["מסלול 1"], table=True)
    await world.tools.refinance_at_average(["מסלול 1", "מסלול 3"], table=True)

    types = [event.type for event in events_on(world, CHECK)][-3:]
    assert types == [REFINANCE_SHOWN, REFINANCE_RECALLED, REFINANCE_SHOWN]
    assert "already in the conversation" in again


async def test_sum_tracks_refuses_a_check_that_is_not_a_folder(world: World) -> None:
    await world.tools.set_loan(None, "80000")

    with pytest.raises(ToolError, match="not a mortgage folder"):
        await world.tools.sum_tracks(["מסלול 1"])


@pytest.mark.parametrize("count", [0, MAX_TRACKS + 1])
async def test_add_mortgage_tracks_refuses_no_tracks_or_too_many(
    track_world: World, count: int
) -> None:
    with pytest.raises(ToolError, match="tracks"):
        await track_world.tools.add_mortgage_tracks([DESCRIBED_FIXED] * count, PASTED)
    assert created_checks(track_world) == []


async def test_add_mortgage_tracks_refuses_a_lender_that_is_the_word_for_one(
    track_world: World,
) -> None:
    world = track_world
    generic = {**DESCRIBED_PRIME, "lender": "המלווה"}

    with pytest.raises(ToolError, match="means 'a lender'"):
        await world.tools.add_mortgage_tracks([DESCRIBED_FIXED, generic], PASTED)

    assert created_checks(world) == []
    assert world.sink.events == []


def failing_suggest_on_the_second_track(
    world: World, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """Makes the engine's suggest, which each track's check calls once as it is built, raise
    error for the second track."""
    suggest = world.engine.suggest
    asked: list[Decimal] = []

    async def failing(
        principal: Decimal, term_months: int, *, mortgage: bool
    ) -> list[Mapping[str, object]]:
        asked.append(principal)
        if len(asked) == 2:
            raise error
        return await suggest(principal, term_months, mortgage=mortgage)

    monkeypatch.setattr(world.engine, "suggest", failing)


async def test_a_track_whose_check_fails_is_reported_and_the_others_are_loaded(
    track_world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = track_world
    InMemoryCheckEventStore(world.checks, world.clock)
    world.engine.simulations = list(THREE_SIMULATIONS)
    failing_suggest_on_the_second_track(world, monkeypatch, EngineError("the engine is down"))
    emit = world.sink.emit
    listed_when_recorded: list[list[Check]] = []

    async def recording(check_id: str, type: str, data: Mapping[str, object]) -> None:
        if type == MORTGAGE_TRACKS_ADDED:
            listed_when_recorded.append(created_checks(world))
        await emit(check_id, type, data)

    monkeypatch.setattr(world.sink, "emit", recording)

    result = await world.tools.add_mortgage_tracks(THREE_TRACKS, PASTED)

    assert result == TRACKS_ON_SCREEN
    first, third = created_checks(world)
    assert [first.loan, third.loan] == [
        LoanRequest(MORTGAGE_PURPOSE, Decimal("141780.15"), True),
        LoanRequest(MORTGAGE_PURPOSE, Decimal(90000), True),
    ]
    assert listed_when_recorded == [[first, third]]
    assert [(c["check_id"], c["position"]) for c in added(world)["created"]] == [
        (first.id, 1),
        (third.id, 3),
    ]
    assert added(world)["skipped"] == [
        {"position": 2, "name": "פריים", "reason": "failed", "missing": []}
    ]


async def test_a_failure_that_is_no_refusal_stops_the_loading(
    track_world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = track_world
    InMemoryCheckEventStore(world.checks, world.clock)
    world.engine.simulations = list(THREE_SIMULATIONS)
    failing_suggest_on_the_second_track(world, monkeypatch, RuntimeError("a bug"))

    with pytest.raises(RuntimeError, match="a bug"):
        await world.tools.add_mortgage_tracks(THREE_TRACKS, PASTED)


# A fixed linked track of 120,000 over 144 months, loaded as the person's existing loan.
DESCRIBED_120K = {**DESCRIBED_FIXED, "amount_left": "120,000", "linkage_on_principal": "0"}


async def loaded_check(
    world: World, described: Mapping[str, object], simulation: Simulation
) -> tuple[str, CheckTools]:
    """The check add_mortgage_tracks created for the described track, and its tools, with the
    events and engine calls of its loading cleared."""
    world.engine.simulations = [simulation]
    await world.tools.add_mortgage_tracks([described], PASTED)
    (check,) = created_checks(world)
    world.sink.events.clear()
    world.engine.calls.clear()
    deps = ToolDeps(
        checks=world.checks,
        finances=world.finances,
        options=world.options,
        awaiting=world.awaiting,
        recommendations=world.recommendations,
        rolling_recommendations=world.tools._deps.rolling_recommendations,
        taken=world.tools._deps.taken,
        plans=world.plans,
        engine=world.engine,
        sink=world.sink,
        transaction=world.tools._deps.transaction,
        clock=world.clock,
        new_id=world.new_id,
    )
    return check.id, CheckTools(PERSON, check.id, deps)


def only_track(option: Option) -> Mapping[str, Any]:
    (track,) = cast(list[Mapping[str, Any]], option.loan["tracks"])
    return track


async def test_a_new_term_reprices_the_existing_loan_in_place(track_world: World) -> None:
    world = track_world
    check_id, tools = await loaded_check(world, DESCRIBED_120K, MORTGAGE_FIXED_SIMULATION)
    (before,) = await world.options.list(check_id)
    world.engine.simulations = [MORTGAGE_FIXED_SIMULATION]

    result = await tools.set_term(132)

    (after,) = await world.options.list(check_id)
    assert (after.id, after.existing, only_track(after)["term_months"]) == (before.id, True, 132)
    assert f"offers_repriced: {before.id}" in result
    assert await world.awaiting.list(check_id) == []
    assert OFFER_AWAITING not in [event.type for event in world.sink.events]


async def test_an_existing_loan_never_waits_on_its_grace_period(track_world: World) -> None:
    """No lender is asked about it, so the engine's refusal of the term reaches the person."""
    world = track_world
    check_id, tools = await loaded_check(world, DESCRIBED_120K, MORTGAGE_FIXED_SIMULATION)
    (loaded,) = await world.options.list(check_id)
    held = replace(loaded, loan={"tracks": [{**only_track(loaded), "grace_months": 12}]})
    world.options.rows[check_id] = [held]
    world.engine.simulations = [EngineError("grace_months must be below term_months")]

    with pytest.raises(ToolError, match="grace_months must be below term_months"):
        await tools.set_term(12)

    assert await world.options.list(check_id) == [held]
    assert await world.awaiting.list(check_id) == []
    assert TERM_SET not in [event.type for event in world.sink.events]


@pytest.mark.parametrize("amount", ["125000", "110000"])
async def test_a_new_amount_reprices_the_existing_loan_in_place(
    track_world: World, amount: str
) -> None:
    world = track_world
    check_id, tools = await loaded_check(world, DESCRIBED_120K, MORTGAGE_FIXED_SIMULATION)
    (before,) = await world.options.list(check_id)
    world.engine.simulations = [MORTGAGE_FIXED_SIMULATION]

    result = await tools.set_loan(None, amount)

    (after,) = await world.options.list(check_id)
    assert (after.id, after.existing) == (before.id, True)
    assert only_track(after)["principal"] == amount
    assert _REPRICED in result
    assert await world.awaiting.list(check_id) == []
    assert OFFER_AWAITING not in [event.type for event in world.sink.events]


async def test_a_new_amount_the_engine_refuses_to_reprice_leaves_the_check_as_it_was(
    track_world: World,
) -> None:
    world = track_world
    check_id, tools = await loaded_check(world, DESCRIBED_120K, MORTGAGE_FIXED_SIMULATION)
    before = await world.checks.get(PERSON, check_id)
    options = await world.options.list(check_id)
    recommendation = await world.recommendations.latest(check_id)
    assert recommendation is not None
    world.engine.simulations = [EngineError("the engine could not price this track")]

    with pytest.raises(ToolError, match="could not price this track"):
        await tools.set_loan(None, "125000")

    assert await world.checks.get(PERSON, check_id) == before
    assert await world.options.list(check_id) == options
    assert await world.recommendations.latest(check_id) == recommendation
    assert world.sink.events == []


async def test_a_correction_of_the_existing_loan_is_one_track(track_world: World) -> None:
    world = track_world
    check_id, tools = await loaded_check(world, DESCRIBED_120K, MORTGAGE_FIXED_SIMULATION)
    (loaded,) = await world.options.list(check_id)
    corrected = {**only_track(loaded), "annual_rate": "4.5"}
    other = {**corrected, "annual_rate": "4.6"}

    with pytest.raises(ToolError, match="existing loan is one track"):
        await tools.save_offer([corrected, other], DEFAULT_LENDER, replaces=[loaded.id])

    assert await world.options.list(check_id) == [loaded]
    assert world.engine.calls == []


async def test_a_correction_names_one_existing_loan(track_world: World) -> None:
    world = track_world
    check_id, tools = await loaded_check(world, DESCRIBED_120K, MORTGAGE_FIXED_SIMULATION)
    (loaded,) = await world.options.list(check_id)
    second = replace(loaded, id="opt-second")
    await world.options.add(second)
    corrected = {**only_track(loaded), "annual_rate": "4.5"}

    with pytest.raises(ToolError, match="one existing loan"):
        await tools.save_offer([corrected], DEFAULT_LENDER, replaces=[loaded.id, second.id])

    assert await world.options.list(check_id) == [loaded, second]
    assert world.engine.calls == []


async def test_an_ordinary_offer_beside_the_existing_loan_still_awaits_a_new_term(
    track_world: World,
) -> None:
    world = track_world
    check_id, tools = await loaded_check(world, DESCRIBED_120K, MORTGAGE_FIXED_SIMULATION)
    (existing,) = await world.options.list(check_id)
    prime = {
        "principal": "120000",
        "term_months": 144,
        "rate_kind": "prime",
        "prime_spread": "-0.5",
        "cpi_linked": False,
        "method": "spitzer",
    }
    world.engine.simulations = [MORTGAGE_PRIME_SIMULATION]
    await tools.save_offer([prime], "בנק לאומי")
    world.engine.simulations = [MORTGAGE_FIXED_SIMULATION]

    await tools.set_term(132)

    (repriced,) = await world.options.list(check_id)
    assert (repriced.id, repriced.existing) == (existing.id, True)
    (held,) = await world.awaiting.list(check_id)
    assert held.lender == "בנק לאומי"


async def test_a_correction_of_the_existing_loan_stays_the_existing_loan(
    track_world: World,
) -> None:
    world = track_world
    check_id, tools = await loaded_check(world, DESCRIBED_120K, MORTGAGE_FIXED_SIMULATION)
    (loaded,) = await world.options.list(check_id)
    corrected = {**only_track(loaded), "annual_rate": "4.5"}
    world.engine.simulations = [peak_at(MORTGAGE_FIXED_SIMULATION, "1300")]

    await tools.save_offer([corrected], DEFAULT_LENDER, replaces=[loaded.id])

    (saved,) = await world.options.list(check_id)
    assert saved.id != loaded.id
    assert saved.existing is True
    assert only_track(saved)["annual_rate"] == "4.5"


async def test_a_changing_tracks_correction_keeps_its_change(track_world: World) -> None:
    world = track_world
    check_id, tools = await loaded_check(world, DESCRIBED_CHANGING, MORTGAGE_CHANGING_SIMULATION)
    (loaded,) = await world.options.list(check_id)
    corrected = {
        key: value
        for key, value in {**only_track(loaded), "annual_rate": "4.1"}.items()
        if key != "rate_changes_after_months"
    }
    world.engine.simulations = [peak_at(MORTGAGE_CHANGING_SIMULATION, "800")]

    await tools.save_offer([corrected], DEFAULT_LENDER, replaces=[loaded.id])

    (saved,) = await world.options.list(check_id)
    assert saved.existing is True
    assert only_track(saved)["rate_changes_after_months"] == 36
    assert simulated_tracks(world)[-1]["rate_changes_after_months"] == 36


async def test_a_mortgage_check_takes_a_term_of_months_a_consumer_check_refuses(
    track_world: World,
) -> None:
    world = track_world
    check_id, tools = await loaded_check(world, DESCRIBED_120K, MORTGAGE_FIXED_SIMULATION)
    world.engine.simulations = [MORTGAGE_FIXED_SIMULATION]

    await tools.set_term(3)

    assert (await world.checks.get(PERSON, check_id)).term_months == 3
    consumer_id = "consumer-check"
    await world.checks.add(new_check(consumer_id, PERSON, world.clock()))
    consumer = CheckTools(PERSON, consumer_id, tools._deps)
    await consumer.set_loan(None, "80000")
    with pytest.raises(ToolError, match="between 6 and 120"):
        await consumer.set_term(3)


async def test_a_changing_track_refuses_a_term_not_past_its_change(track_world: World) -> None:
    world = track_world
    check_id, tools = await loaded_check(world, DESCRIBED_CHANGING, MORTGAGE_CHANGING_SIMULATION)
    (before,) = await world.options.list(check_id)
    world.engine.simulations = [
        EngineError("rate_changes_after_months is 36, must be below term_months (24)")
    ]

    with pytest.raises(ToolError, match="rate_changes_after_months is 36"):
        await tools.set_term(24)

    assert (await world.checks.get(PERSON, check_id)).term_months == 180
    assert await world.options.list(check_id) == [before]
    assert await world.awaiting.list(check_id) == []


async def test_refinance_at_average_prices_a_prime_track_at_the_average_margin(
    track_world: World,
) -> None:
    """A prime track above the entered average margin is priced at prime plus that margin: its
    own margin less the gap between its rate today and the average."""
    world = track_world
    fixed, prime, linked = SAMPLE_SIMULATIONS
    world.engine.simulations = [
        _against_market(fixed, "4.2", "similar", "4.1"),
        _against_market(prime, "4.5", "above", "4.2"),
        _against_market(linked, "3.1", "similar", "3.2"),
        prime,
    ]
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)
    world.engine.calls.clear()

    result = await world.tools.refinance_at_average(["מסלול 2"], table=False)

    assert result.splitlines()[0].startswith(
        "above_average: מסלול 2: rate_today 4.5%, average 4.2%"
    )
    assert "not_compared: none" in result.splitlines()
    (call,) = world.engine.calls
    (track,) = cast(dict[str, Any], call[1])["tracks"]
    assert (call[0], track["rate_kind"], track["prime_spread"]) == ("simulate", "prime", "-0.80")


async def test_a_prime_track_loaded_before_a_margin_was_entered_is_priced_against_it_once(
    track_world: World,
) -> None:
    """The folder reads its tracks with the comparison a margin entered since makes possible,
    and the track's check keeps it, so the engine prices the track again one time only."""
    world = track_world
    fixed, prime, linked = SAMPLE_SIMULATIONS
    world.engine.simulations = [
        _against_market(fixed, "4.2", "similar", "4.1"),
        _against_market(prime, "4.5", None, None),
        _against_market(linked, "3.1", "similar", "3.2"),
        _against_market(prime, "4.5", "below", "5.35"),
    ]
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)
    world.engine.prime_margin = PrimeMargin(Decimal("0.6"), date(2026, 11, 1))

    first = await world.tools.refinance_at_average(["מסלול 2"], table=False)
    world.engine.calls.clear()
    second = await world.tools.refinance_at_average(["מסלול 2"], table=False)

    assert "not_above_average: מסלול 2" in first.splitlines()
    assert second == first
    assert [name for name, _ in world.engine.calls] == []
    prime_check = created_checks(world)[1]
    (held,) = await world.options.list(prime_check.id)
    assert held.summary.price is not None and held.summary.price.against_market == "below"
    assert [event.type for event in events_on(world, prime_check.id)].count("option.saved") == 2


async def test_pasted_tracks_are_recorded_as_a_held_plan(track_world: World) -> None:
    world = track_world
    world.engine.simulations = list(THREE_SIMULATIONS)

    await world.tools.add_mortgage_tracks(THREE_TRACKS, PASTED)

    plan = await world.plans.of_folder(CHECK)
    assert plan is not None
    assert (plan.terms, plan.created_at) == (HELD_TERMS, world.clock())
    assert {(track.check_id, track.name) for track in plan.tracks} == {
        (each["check_id"], each["name"]) for each in added(world)["created"]
    }
    assert [track.position for track in plan.tracks] == [1, 2, 3]


async def test_a_load_that_creates_no_track_records_no_plan(track_world: World) -> None:
    world = track_world
    ended = {**DESCRIBED_FIXED, "months_left": 0}

    await world.tools.add_mortgage_tracks([ended], PASTED)

    assert added(world)["created"] == []
    assert await world.plans.of_folder(CHECK) is None


async def test_the_folders_tools_name_its_tracks_in_position_order(track_world: World) -> None:
    world = track_world
    world.engine.simulations = list(THREE_SIMULATIONS)
    second = {**DESCRIBED_FIXED, "name": "מסלול 2"}
    first = {**DESCRIBED_PRIME, "name": "מסלול 1"}
    await world.tools.add_mortgage_tracks([second, first], PASTED)

    with pytest.raises(ToolError, match="open tracks are מסלול 1, מסלול 2"):
        await world.tools.track_statement(["מסלול 7"])


async def a_folder(world: World) -> MortgageFolder:
    check = await world.check()
    assert isinstance(check, MortgageFolder)
    return check


async def test_a_folder_whose_plan_events_were_copied_but_holds_no_plan_has_no_offer(
    track_world: World,
) -> None:
    """A cloned folder holds its source's events and none of its tracks, so no plan."""
    world = track_world
    offer = {"lender": "בנק א'", "fixed_rate": "4.2", "prime_margin": "-0.29", "linked_rate": "3.1"}
    await world.sink.emit(CHECK, "mortgage.planned", {"amount": "900000", "offer": offer})

    assert await world.tools._planned_offer(await a_folder(world)) is None

    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    await world.tools.add_mortgage_tracks(SAMPLE_TRACKS, MORTGAGE_SAMPLE)
    assert await world.tools._planned_offer(await a_folder(world)) is None


async def test_a_prime_track_stated_as_its_rate_today_is_saved_at_the_margin_over_prime(
    world: World,
) -> None:
    await world.tools.set_loan(None, "24000")
    world.engine.simulations = [figures_of("751", "27035")]
    track = {**PRIME_TRACK, "principal": "24000", "prime_rate_today": "6"}
    del track["prime_spread"]

    await world.tools.save_offer([track], "Fund")

    (priced,) = [loan for name, loan in world.engine.calls if name == "simulate"]
    (saved,) = cast(Mapping[str, Any], priced)["tracks"]
    # The fixture's prime is 4.75.
    assert saved["prime_spread"] == "1.25"
    assert "prime_rate_today" not in saved


@pytest.mark.parametrize(
    "stated",
    [
        {"prime_spread": "1.5", "prime_rate_today": "6"},
        {"rate_kind": "fixed", "annual_rate": "6", "prime_rate_today": "6"},
    ],
)
async def test_a_rate_today_beside_a_margin_or_on_a_fixed_track_is_refused(
    world: World, stated: Mapping[str, str]
) -> None:
    await world.tools.set_loan(None, "24000")
    track = {**PRIME_TRACK, "principal": "24000", **stated}

    with pytest.raises(ToolError, match="prime_rate_today"):
        await world.tools.save_offer([track], "Fund")
    assert not [name for name, _ in world.engine.calls if name == "simulate"]


async def test_a_reported_loan_awaits_confirmation_at_the_offers_terms(world: World) -> None:
    await two_offer_tracks(world)
    world.engine.calls.clear()

    result = await world.tools.report_taken("option-1", {}, None)

    assert result == TAKEN_ON_SCREEN
    taken = await world.tools._deps.taken.of_check(CHECK)
    assert taken is not None and not taken.confirmed
    assert (taken.offer_id, taken.lender, taken.differs) == ("option-1", "Fund", False)
    assert taken.summary.total_paid == Decimal(27035)
    assert (len(taken.balances), taken.balances[0]) == (48, Decimal("78528.68"))
    (proposed,) = cast(list[Mapping[str, Any]], world.events_of(TAKEN_PROPOSED))
    assert proposed["offer"] == proposed["approved"]
    assert (proposed["differs"], proposed["started_on"]) == (False, None)
    assert not [name for name, _ in world.engine.calls if name == "simulate"]


async def test_a_loan_approved_on_other_terms_is_priced_on_them_and_leaves_the_offer(
    world: World,
) -> None:
    await two_offer_tracks(world)
    offer = await world.options.get(CHECK, "option-1")
    world.engine.calls.clear()
    world.engine.simulations = [figures_of("760", "27400")]

    await world.tools.report_taken("option-1", {"prime_spread": "2.5"}, "2026-10-01")

    (priced,) = [loan for name, loan in world.engine.calls if name == "simulate"]
    (track,) = cast(Mapping[str, Any], priced)["tracks"]
    assert (track["prime_spread"], track["principal"]) == ("2.5", "24000")
    taken = await world.tools._deps.taken.of_check(CHECK)
    assert taken is not None
    assert (taken.differs, taken.summary.first_payment) == (True, Decimal(760))
    assert await world.options.get(CHECK, "option-1") == offer
    (proposed,) = cast(list[Mapping[str, Any]], world.events_of(TAKEN_PROPOSED))
    assert (proposed["differs"], proposed["started_on"]) == (True, "2026-10-01")
    assert proposed["offer"]["figures"]["first_payment"] == "751"
    assert proposed["approved"]["figures"]["first_payment"] == "760"


async def test_a_report_is_refused_for_a_rate_of_the_other_kind_an_example_and_a_bad_day(
    world: World,
) -> None:
    await two_offer_tracks(world)

    with pytest.raises(ToolError, match="has no annual_rate"):
        await world.tools.report_taken("option-1", {"annual_rate": "7"}, None)
    with pytest.raises(ToolError, match="is not a date"):
        await world.tools.report_taken("option-1", {}, "last month")
    with pytest.raises(ToolError, match="no option 'option-9'"):
        await world.tools.report_taken("option-9", {}, None)
    assert await world.tools._deps.taken.of_check(CHECK) is None
    assert world.events_of(TAKEN_PROPOSED) == []


async def test_a_report_on_an_example_is_refused(world: World) -> None:
    await examples_ready(world)
    await world.tools.save_examples()
    (example, *_) = await world.options.list(CHECK)

    with pytest.raises(ToolError, match="is no lender's offer"):
        await world.tools.report_taken(example.id, {}, None)


async def confirm_taken(world: World, started_on: date) -> TakenLoan:
    """Confirms the reported loan as paid out 25 days before its first payment on started_on,
    priced again to the figures of its report."""
    reported = await world.tools._deps.taken.of_check(CHECK)
    if reported is not None and not reported.confirmed:
        world.engine.simulations.append(Simulation(reported.summary, PRIME_SIMULATION.structured))
    return await world.tools.confirm_taken(started_on, started_on - timedelta(days=25))


async def test_a_confirmed_loan_is_priced_again_from_the_day_it_was_paid_out(
    world: World,
) -> None:
    await two_offer_tracks(world)
    await world.tools.report_taken("option-1", {}, None)
    reported = await world.tools._deps.taken.of_check(CHECK)
    assert reported is not None
    world.engine.calls.clear()
    world.engine.simulations = [figures_of("712", "26996")]

    taken = await world.tools.confirm_taken(date(2026, 12, 14), date(2026, 11, 19))

    (priced,) = [loan for name, loan in world.engine.calls if name == "simulate"]
    (track,) = cast(Mapping[str, Any], priced)["tracks"]
    (reported_track,) = cast(list[Mapping[str, Any]], reported.loan["tracks"])
    assert track == {**reported_track, "first_period_days": 25}
    assert (taken.paid_out_on, taken.started_on) == (date(2026, 11, 19), date(2026, 12, 14))
    assert (taken.loan, taken.summary.first_payment) == (priced, Decimal(712))
    assert await world.tools._deps.taken.of_check(CHECK) == taken
    (confirmed,) = cast(list[Mapping[str, Any]], world.events_of(TAKEN_CONFIRMED))
    assert (confirmed["paid_out_on"], confirmed["started_on"]) == ("2026-11-19", "2026-12-14")
    assert confirmed["loan"]["figures"]["first_payment"] == "712"
    assert confirmed["result"] == PRIME_SIMULATION.structured
    # The offer keeps the figures its lender quoted.
    assert (await world.options.get(CHECK, "option-1")).summary.first_payment == Decimal(751)


async def test_a_taken_loans_schedule_is_the_one_it_was_confirmed_with(world: World) -> None:
    await two_offer_tracks(world)
    await world.tools.report_taken("option-1", {}, None)
    world.engine.simulations = [figures_of("712", PRIME_SIMULATION.structured["total_paid"])]
    await world.tools.confirm_taken(date(2026, 12, 14), date(2026, 11, 19))
    world.engine.calls.clear()

    table = await world.tools.schedule_table("option-1")

    assert world.engine.calls == []
    (track,) = cast(Mapping[str, Any], table["loan"])["tracks"]
    assert track["first_period_days"] == 25
    assert cast(Mapping[str, Any], table["figures"])["first_payment"] == "712"


async def test_a_confirmed_report_is_the_checks_taken_loan_from_its_first_day(
    world: World,
) -> None:
    await two_offer_tracks(world)
    await world.tools.report_taken("option-1", {}, None)

    taken = await confirm_taken(world, date(2026, 8, 27))

    assert taken.started_on == date(2026, 8, 27)
    assert await world.tools._deps.taken.of_check(CHECK) == taken
    (confirmed,) = cast(list[Mapping[str, Any]], world.events_of(TAKEN_CONFIRMED))
    assert (confirmed["offer_id"], confirmed["started_on"]) == ("option-1", "2026-08-27")
    assert (len(confirmed["balances"]), confirmed["balances"][0]) == (48, "78528.68")
    assert confirmed["loan"]["lender"] == "Fund"
    # Three payments fell due by the clock's 27.10.2026, the first on the loan's own day.
    standing = taken.standing(world.clock().date())
    assert (standing.months_left, standing.balance) == (45, taken.balances[2])


async def test_a_confirmation_needs_a_report_and_takes_a_day_ahead(world: World) -> None:
    await two_offer_tracks(world)

    with pytest.raises(NoTakenLoanError):
        await confirm_taken(world, date(2026, 10, 1))
    await world.tools.report_taken("option-1", {}, None)
    world.engine.calls.clear()
    # With no day it was paid out, the loan keeps the figures of its report.
    taken = await world.tools.confirm_taken(date(2027, 1, 15), None)
    assert (world.engine.calls, taken.paid_out_on) == ([], None)
    (confirmed,) = cast(list[Mapping[str, Any]], world.events_of(TAKEN_CONFIRMED))
    assert "result" not in confirmed and "paid_out_on" not in confirmed
    standing = taken.standing(world.clock().date())
    # Before its first payment the whole term and the whole principal are left.
    assert (standing.months_left, standing.balance) == (taken.term_months, Decimal(24000))
    with pytest.raises(NoTakenLoanError):
        await confirm_taken(world, date(2026, 10, 1))


async def taken_at_prime(world: World, approved: Mapping[str, object]) -> None:
    """An 80,000 ₪ prime offer taken on 27.8.2026, three payments before the clock's day."""
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], lender="Bank")
    await world.tools.report_taken("option-1", approved, None)
    await confirm_taken(world, date(2026, 8, 27))
    world.engine.calls.clear()


async def test_what_was_paid_on_a_taken_loan_is_split_from_its_saved_schedule(
    world: World,
) -> None:
    await taken_at_prime(world, {})

    paid = await world.tools.taken_paid(None)

    # The fixture's first three rows: interest 416.67, 409.00 and 401.30, balance 75,563.01
    # after them, and 10,623.31 of interest over the whole term.
    assert paid.splitlines() == [
        "as_of: 2026-10-27",
        "payments_made: 3 of 48",
        "principal_paid: 4437",
        "interest_paid: 1227",
        "interest_ahead: 9396",
        "balance: 75563",
    ]
    assert world.engine.calls == []


async def test_what_will_be_paid_by_a_day_ahead_counts_the_payments_due_by_it(
    world: World,
) -> None:
    await taken_at_prime(world, {})

    paid = await world.tools.taken_paid("2027-08-26")

    # The twelfth payment falls due on 27.7.2027; the thirteenth, a day after the day asked.
    (track,) = PRIME_SIMULATION.structured["tracks"]
    rows = track["schedule"][:12]
    interest = sum(Decimal(row["interest"]) for row in rows)
    balance = Decimal(rows[-1]["balance"])
    assert paid.splitlines() == [
        "as_of: 2027-08-26",
        "payments_made: 12 of 48",
        f"principal_paid: {shekels(Decimal(80000) - balance)}",
        f"interest_paid: {shekels(interest)}",
        f"interest_ahead: {shekels(Decimal('10623.31') - interest)}",
        f"balance: {shekels(balance)}",
    ]


async def test_a_split_as_of_a_past_day_or_no_day_at_all_is_refused(world: World) -> None:
    await taken_at_prime(world, {})

    with pytest.raises(ToolError, match="as_of"):
        await world.tools.taken_paid("2026-09-30")
    with pytest.raises(ToolError, match="as_of"):
        await world.tools.taken_paid("the end of 2027")


def confirmed_with_no_simulation(world: World) -> None:
    """Leaves the taken loan's event as one stored before a loan was priced at its confirmation,
    with no simulation of it."""
    (confirmed,) = cast(list[dict[str, Any]], world.events_of(TAKEN_CONFIRMED))
    del confirmed["result"]


async def test_a_taken_loan_is_split_from_the_simulation_of_its_confirmation(
    world: World,
) -> None:
    await taken_at_prime(world, {"prime_spread": "2.5"})

    paid = await world.tools.taken_paid(None)

    assert "interest_paid: 1227" in paid.splitlines()
    assert world.engine.calls == []


async def test_a_loan_approved_on_other_terms_is_split_from_the_engines_schedule_of_them(
    world: World,
) -> None:
    await taken_at_prime(world, {"prime_spread": "2.5"})
    confirmed_with_no_simulation(world)
    world.engine.simulations = [PRIME_SIMULATION]

    paid = await world.tools.taken_paid(None)

    assert "interest_paid: 1227" in paid.splitlines()
    (priced,) = [loan for name, loan in world.engine.calls if name == "simulate"]
    assert cast(Mapping[str, Any], priced)["tracks"][0]["prime_spread"] == "2.5"


async def test_a_split_is_refused_once_the_engine_prices_the_approved_loan_otherwise(
    world: World,
) -> None:
    await taken_at_prime(world, {"prime_spread": "2.5"})
    confirmed_with_no_simulation(world)
    (track,) = PRIME_SIMULATION.structured["tracks"]
    moved = [{**row, "balance": str(Decimal(row["balance"]) + 1)} for row in track["schedule"]]
    world.engine.simulations = [
        replace(
            PRIME_SIMULATION,
            structured={**PRIME_SIMULATION.structured, "tracks": [{**track, "schedule": moved}]},
        )
    ]

    with pytest.raises(ToolError, match="rates .* moved"):
        await world.tools.taken_paid(None)


async def test_a_check_with_no_confirmed_taken_loan_has_nothing_paid_to_split(
    world: World,
) -> None:
    await two_offer_tracks(world)

    with pytest.raises(ToolError, match="no taken loan"):
        await world.tools.taken_paid(None)
    await world.tools.report_taken("option-1", {}, None)
    with pytest.raises(ToolError, match="no taken loan"):
        await world.tools.taken_paid(None)


def stepped_from_month(first: int, less: str) -> SteppedSchedule:
    """The fixture's schedule with every payment from the month first lower by less."""
    (track,) = PRIME_SIMULATION.structured["tracks"]
    rows = track["schedule"]
    lower = Decimal(less)
    return SteppedSchedule(
        rate_today=Decimal(rows[0]["annual_rate"]),
        total_paid=Decimal(track["total_paid"]) - lower * (len(rows) - first + 1),
        payments=tuple(
            Decimal(row["payment"]) - (lower if row["month"] >= first else 0) for row in rows
        ),
        balances=tuple(Decimal(row["balance"]) + row["month"] for row in rows),
        rates=tuple(
            Decimal(row["annual_rate"]) - (Decimal("0.25") if row["month"] >= first else 0)
            for row in rows
        ),
    )


PRIME_DROP = [{"from_month": "2027-07", "points": "-0.25"}]


async def test_a_taken_loan_is_priced_on_prime_moving_from_the_months_the_person_named(
    world: World,
) -> None:
    await taken_at_prime(world, {})
    world.engine.prime_steps = [stepped_from_month(12, "10")]

    answer = await world.tools.if_prime_moves(PRIME_DROP, None, "2027-08-26")

    # The loan's first payment was in 8.2026, so the payment of 7.2027 is its twelfth; the
    # fixture pays 1,887.99 a month and 10,623.31 of interest, 37 payments are 10 ₪ lower.
    (track,) = PRIME_SIMULATION.structured["tracks"]
    balance = Decimal(track["schedule"][11]["balance"])
    assert answer.splitlines() == [
        "prime_moves: -0.25 points from 2027-07 (payment 12 of 48)",
        "payments: from 2027-07 1878 at 6% (1888 on today's terms)",
        "interest_total: 10253 (10623 on today's terms)",
        "interest_difference: -370",
        "total_paid: 90253 (90623 on today's terms)",
        "as_of: 2027-08-26",
        f"balance: {shekels(balance + 12)} ({shekels(balance)} on today's terms)",
    ]
    (call,) = [asked for name, asked in world.engine.calls if name == "simulate_prime_steps"]
    asked = cast(Mapping[str, Any], call)
    assert asked["steps"] == [(12, Decimal("-0.25"))]
    assert asked["loan"]["tracks"][0]["principal"] == "80000"


async def test_several_moves_are_priced_in_month_order_with_no_day_asked(world: World) -> None:
    await taken_at_prime(world, {})
    world.engine.prime_steps = [stepped_from_month(12, "10")]
    moves = [{"from_month": "2028-01", "points": "0.5"}, *PRIME_DROP]

    answer = await world.tools.if_prime_moves(moves, None, None)

    assert answer.splitlines()[:2] == [
        (
            "prime_moves: -0.25 points from 2027-07 (payment 12 of 48), 0.5 points from 2028-01 "
            "(payment 18 of 48)"
        ),
        (
            "payments: from 2027-07 1878 at 6% (1888 on today's terms), from 2028-01 1878 at 6% "
            "(1888 on today's terms)"
        ),
    ]
    assert len(answer.splitlines()) == 5


async def test_a_prime_move_is_refused_for_a_month_that_is_not_ahead_in_the_loan(
    world: World,
) -> None:
    await taken_at_prime(world, {})

    for month in ("2026-10", "2030-08", "next July"):
        with pytest.raises(ToolError, match="from_month"):
            await world.tools.if_prime_moves([{"from_month": month, "points": "1"}], None, None)
    with pytest.raises(ToolError, match="steps"):
        await world.tools.if_prime_moves([], None, None)
    assert world.engine.calls == []


async def test_prime_moves_are_refused_once_the_engines_rate_today_is_another(
    world: World,
) -> None:
    await taken_at_prime(world, {})
    world.engine.prime_steps = [replace(stepped_from_month(12, "10"), rate_today=Decimal(6))]

    with pytest.raises(ToolError, match="rates .* moved"):
        await world.tools.if_prime_moves(PRIME_DROP, None, None)


async def test_prime_moves_are_refused_for_a_fixed_loan_and_with_no_taken_loan(
    world: World,
) -> None:
    with pytest.raises(ToolError, match="no taken loan"):
        await world.tools.if_prime_moves(PRIME_DROP, None, None)
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]
    fixed = {**PRIME_TRACK, "rate_kind": "fixed", "annual_rate": "6.25", "prime_spread": None}
    await world.tools.save_offer([fixed], lender="Bank")
    await world.tools.report_taken("option-1", {}, None)
    await confirm_taken(world, date(2026, 8, 27))

    with pytest.raises(ToolError, match="fixed"):
        await world.tools.if_prime_moves(PRIME_DROP, None, None)


async def offered_at_prime(world: World) -> None:
    """An 80,000 ₪ prime offer on the card, with no loan taken."""
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], lender="Bank")
    world.engine.calls.clear()


async def test_an_offer_is_priced_on_prime_moving_as_if_first_paid_a_month_from_today(
    world: World,
) -> None:
    await offered_at_prime(world)
    world.engine.prime_steps = [stepped_from_month(9, "10")]

    answer = await world.tools.if_prime_moves(PRIME_DROP, "option-1", "2027-08-26")

    # The clock's day is 27.10.2026, so the first payment is taken as 27.11.2026 and the payment
    # of 7.2027 is the ninth; 40 payments are 10 ₪ lower.
    (track,) = PRIME_SIMULATION.structured["tracks"]
    balance = Decimal(track["schedule"][8]["balance"])
    assert answer.splitlines() == [
        "first_payment: assumed on 2026-11-27, a month from today; say so",
        "prime_moves: -0.25 points from 2027-07 (payment 9 of 48)",
        "payments: from 2027-07 1878 at 6% (1888 on today's terms)",
        "interest_total: 10223 (10623 on today's terms)",
        "interest_difference: -400",
        "total_paid: 90223 (90623 on today's terms)",
        "as_of: 2027-08-26",
        f"balance: {shekels(balance + 9)} ({shekels(balance)} on today's terms)",
    ]
    (call,) = [asked for name, asked in world.engine.calls if name == "simulate_prime_steps"]
    assert cast(Mapping[str, Any], call)["steps"] == [(9, Decimal("-0.25"))]


async def test_the_offer_a_loan_was_taken_on_is_priced_as_the_taken_loan(world: World) -> None:
    await taken_at_prime(world, {})
    world.engine.prime_steps = [stepped_from_month(12, "10")]

    answer = await world.tools.if_prime_moves(PRIME_DROP, "option-1", None)

    assert answer.splitlines()[0] == "prime_moves: -0.25 points from 2027-07 (payment 12 of 48)"


async def test_prime_moves_on_an_offer_are_refused_for_a_fixed_rate_and_an_unknown_option(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]
    fixed = {**PRIME_TRACK, "rate_kind": "fixed", "annual_rate": "6.25", "prime_spread": None}
    await world.tools.save_offer([fixed], lender="Bank")

    with pytest.raises(ToolError, match="fixed"):
        await world.tools.if_prime_moves(PRIME_DROP, "option-1", None)
    with pytest.raises(ToolError, match="no option 'option-9'"):
        await world.tools.if_prime_moves(PRIME_DROP, "option-9", None)


def repaid_early(balance: str) -> EarlyRepayment:
    """A repayment of 10,000 ₪ on the fixture's prime loan, owing balance before it."""
    (track,) = PRIME_SIMULATION.structured["tracks"]

    def ahead(months: int, payment: str, interest: str) -> PaymentsAhead:
        return PaymentsAhead(months, Decimal(payment), Decimal(interest), Decimal(payment) * months)

    return EarlyRepayment(
        rate_today=Decimal(track["schedule"][0]["annual_rate"]),
        balance=Decimal(balance),
        unchanged=ahead(45, "1887.99", "9959.55"),
        lower_payment=ahead(45, "1638.20", "8719.00"),
        shorter_term=ahead(39, "1861.40", "7594.60"),
    )


async def test_a_sum_repaid_early_on_a_taken_loan_is_priced_after_the_payments_made(
    world: World,
) -> None:
    await taken_at_prime(world, {})
    world.engine.early_repayments = [repaid_early("75000")]

    answer = await world.tools.if_repaid_early("10000", None)

    assert answer.splitlines() == [
        "payments_made: 3 of 48",
        "balance: 75000 before the repayment, 65000 after it",
        "with_no_repayment: 45 payments from 1888 a month, interest still ahead 9960",
        (
            "lower_payment: 45 payments from 1638 a month, interest still ahead 8719 "
            "(250 less a month, 1241 of interest saved)"
        ),
        (
            "shorter_term: 39 payments from 1861 a month, interest still ahead 7595 "
            "(6 payments fewer, 2365 of interest saved)"
        ),
        "fee: the figures are before any early repayment fee the lender charges; say so",
    ]
    (call,) = [asked for name, asked in world.engine.calls if name == "simulate_early_repayment"]
    asked = cast(Mapping[str, Any], call)
    assert (asked["payments_made"], asked["amount"]) == (3, Decimal(10000))
    assert asked["track"]["first_period_days"] == 25


async def test_with_no_loan_taken_the_checks_one_offer_is_priced_before_its_first_payment(
    world: World,
) -> None:
    await offered_at_prime(world)
    world.engine.early_repayments = [repaid_early("80000")]

    answer = await world.tools.if_repaid_early("10000", None)

    lines = answer.splitlines()
    assert lines[0].startswith("loan: option option-1, not taken")
    assert lines[1] == "balance: 80000 before the repayment, 70000 after it"
    assert lines[-1].startswith("then: end by saying these are an offer's figures")
    (call,) = [asked for name, asked in world.engine.calls if name == "simulate_early_repayment"]
    asked = cast(Mapping[str, Any], call)
    assert (asked["payments_made"], asked["track"]) == (0, PRIME_TRACK)


async def test_with_several_offers_and_no_loan_taken_the_model_is_told_to_ask_which(
    world: World,
) -> None:
    await two_offer_tracks(world)
    world.engine.calls.clear()

    with pytest.raises(ToolError, match="ask the person which offer .* option-1 .* option-2"):
        await world.tools.if_repaid_early("10000", None)
    assert world.engine.calls == []

    world.engine.early_repayments = [replace(repaid_early("24000"), rate_today=Decimal("6.25"))]
    answer = await world.tools.if_repaid_early("10000", "option-2")
    assert answer.splitlines()[0].startswith("loan: option option-2, not taken")


async def test_an_early_repayment_is_refused_with_no_offer_and_for_a_sum_the_engine_refuses(
    world: World,
) -> None:
    await world.tools.set_loan(None, "80000")
    with pytest.raises(ToolError, match="no taken loan and no offer"):
        await world.tools.if_repaid_early("10000", None)

    world.engine.simulations = [PRIME_SIMULATION]
    await world.tools.save_offer([PRIME_TRACK], lender="Bank")
    world.engine.early_repayments = [
        EngineError("amount is 90000, and the track owes 80000; pass less"),
        replace(repaid_early("80000"), rate_today=Decimal(6)),
    ]
    with pytest.raises(ToolError, match="the track owes 80000"):
        await world.tools.if_repaid_early("90000", None)
    with pytest.raises(ToolError, match="rates .* moved"):
        await world.tools.if_repaid_early("10000", None)


async def test_a_check_with_a_taken_loan_refuses_changes_and_recommends_no_more(
    world: World,
) -> None:
    await two_offer_tracks(world)
    await world.tools.recommend()
    await world.tools.report_taken("option-1", {}, None)
    await confirm_taken(world, date(2026, 10, 1))
    track = {**PRIME_TRACK, "principal": "24000", "prime_spread": "3"}

    for change in (
        world.tools.save_offer([track], "Bank"),
        world.tools.set_term(36),
        world.tools.set_loan(None, "30000"),
        world.tools.choose_option("option-2", "את השני"),
        world.tools.read_offer("Bank", "24000", 48, None, "600", (), None),
        world.tools.report_taken("option-2", {}, None),
    ):
        with pytest.raises(ToolError, match="the loan they took on this check, from Fund"):
            await change
    await world.tools.set_ceiling("500")
    assert not await world.tools.recommendation_due()
    assert len(await world.options.list(CHECK)) == 2


async def test_a_loan_whose_payments_all_fell_due_stays_reported(world: World) -> None:
    await two_offer_tracks(world)
    await world.tools.report_taken("option-1", {}, None)
    taken = await confirm_taken(world, NOW.date() - timedelta(days=366 * 30))
    assert taken.standing(NOW.date()).months_left == 0

    with pytest.raises(TakenLoanEndedError):
        await world.tools.withdraw_taken()

    assert await world.tools._deps.taken.of_check(CHECK) is not None
    assert world.events_of(TAKEN_WITHDRAWN) == []


async def test_a_report_taken_back_lets_the_check_compare_again(world: World) -> None:
    await two_offer_tracks(world)

    with pytest.raises(NoTakenLoanError):
        await world.tools.withdraw_taken()
    await world.tools.report_taken("option-1", {}, None)
    await confirm_taken(world, date(2026, 10, 1))
    await world.tools.withdraw_taken()

    assert await world.tools._deps.taken.of_check(CHECK) is None
    assert world.events_of(TAKEN_WITHDRAWN) == [{}]
    world.engine.simulations = [figures_of("700", "26000")]
    track = {**PRIME_TRACK, "principal": "24000", "prime_spread": "3"}
    await world.tools.save_offer([track], "Bank")
    assert len(await world.options.list(CHECK)) == 3
