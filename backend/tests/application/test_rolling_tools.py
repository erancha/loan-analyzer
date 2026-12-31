"""Each part of a rolling check saves, reads and holds offers as a loan's check does, against the
part's own amount and the plan's months, and leaves the other part's options alone. A changed plan
prices every offer again, or changes nothing, and a stated ceiling is the whole check's. The
recommendation prefers one offer per part and tests the two payments together."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any, cast

import pytest

from fakes import (
    NOW,
    PRIME_SIMULATION,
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
    new_check,
    reading,
    readings_of,
)
from loan_agent.application.check_tools import (
    DROPPED_ON_SCREEN,
    READING_ON_SCREEN,
    CheckTools,
    ToolDeps,
    ToolError,
)
from loan_agent.application.rolling_tools import RollingTools
from loan_agent.application.turn_state import turn_state
from loan_agent.domain.models import (
    PARTS,
    AwaitingOffer,
    Option,
    Part,
    PartChoice,
    RollingCheck,
    RollingPlan,
    RollingPlanError,
    RollingRecommendation,
    part_of,
    whole_balloon,
)
from loan_agent.ports.engine import EngineError, OfferReadings, ScenarioFigures, Simulation
from loan_agent.ports.events import (
    CEILING_SET,
    EXAMPLES_REMOVED,
    LOAN_SET,
    OFFER_AWAITING,
    OFFER_DROPPED,
    OPTION_SAVED,
    OPTIONS_REMOVED,
    RECOMMENDATION_PRESENTED,
    ROLLING_RECOMMENDED,
    ROLLING_SET,
    SCENARIO_SHOWN,
    TERM_SET,
)

PERSON = "1001"
CHECK = "check-1"
PLAN = RollingPlan(
    price=Decimal(150000), own_capital=Decimal(50000), sale_price=Decimal(90000), months=48
)
REGULAR_TRACK: Mapping[str, object] = {
    "principal": "60000",
    "term_months": 48,
    "rate_kind": "fixed",
    "annual_rate": "5.0",
    "cpi_linked": False,
    "method": "spitzer",
}
BALLOON_TRACK: Mapping[str, object] = {
    **REGULAR_TRACK,
    "principal": "40000",
    "annual_rate": "6.0",
    "method": "balloon",
    "balloon_amount": "40000",
}
FORM_TRACK: Mapping[str, object] = {"rate_kind": "fixed", "rate": "5.0", "cpi_linked": False}


def priced(loan: Mapping[str, object]) -> Simulation:
    """A price that tells the loan's principal, rate and balloon apart; its other figures are
    fixed."""
    (track,) = cast(list[Mapping[str, object]], loan["tracks"])
    due = Decimal(str(track["balloon_amount"])) if whole_balloon(track) else None
    figures = replace(
        PRIME_SIMULATION.figures,
        balloon_due=due,
        total_paid=Decimal(str(track["principal"])) + 1000 * Decimal(str(track["annual_rate"])),
    )
    return replace(PRIME_SIMULATION, figures=figures)


@dataclass
class EngineOutsideSaves(FakeLoanEngine):
    """Fails a call made inside a save: the engine is a server across the network, and a save
    holds a database transaction open."""

    save: SnapshotTransaction | None = None

    def _require_no_save(self) -> None:
        assert self.save is not None
        assert not self.save.is_open, "the engine is called while a save is open"

    async def simulate(self, loan: Mapping[str, object]) -> Simulation:
        self._require_no_save()
        return await super().simulate(loan)

    async def suggest(
        self, principal: Decimal, term_months: int, *, mortgage: bool
    ) -> list[Mapping[str, object]]:
        self._require_no_save()
        return await super().suggest(principal, term_months, mortgage=mortgage)

    async def offer_readings(
        self,
        principal: Decimal,
        term_months: int,
        stated_rate: Decimal | None,
        monthly_payment: Decimal | None,
        *,
        prime_total: bool,
        mortgage: bool,
        interest_only: bool,
    ) -> OfferReadings:
        self._require_no_save()
        return await super().offer_readings(
            principal,
            term_months,
            stated_rate,
            monthly_payment,
            prime_total=prime_total,
            mortgage=mortgage,
            interest_only=interest_only,
        )


@dataclass
class World:
    checks: InMemoryCheckRepository
    options: InMemoryOptionRepository
    awaiting: InMemoryAwaitingOfferRepository
    recommendations: InMemoryRollingRecommendationRepository
    engine: FakeLoanEngine
    sink: RecordingSink
    deps: ToolDeps
    tools: RollingTools

    def events_of(self, type: str) -> list[Mapping[str, Any]]:
        return [event.data for event in self.sink.events if event.type == type]

    async def held(self, part: Part) -> list[Option]:
        return [option for option in await self.options.list(CHECK) if part_of(option) == part]

    async def recommended(self) -> None:
        """Stores a recommendation that names no option, as one made on examples' payments does
        for a part."""
        none = PartChoice(None, None, None)
        await self.recommendations.save(
            RollingRecommendation(CHECK, none, none, None, None, Decimal(1582), PARTS, "")
        )


@pytest.fixture
async def world() -> World:
    checks = InMemoryCheckRepository()
    options = InMemoryOptionRepository()
    awaiting = InMemoryAwaitingOfferRepository()
    loan_recommendations = InMemoryRecommendationRepository()
    recommendations = InMemoryRollingRecommendationRepository()
    plans = InMemoryMortgagePlanRepository(checks)
    sink = RecordingSink()
    save = SnapshotTransaction(
        checks, options, awaiting, loan_recommendations, recommendations, plans, sink
    )
    engine = EngineOutsideSaves(pricing=priced, save=save)
    engine.readings = readings_of(
        reading("fixed_unlinked", "5.0", "1382", "5.0", "60000", 48),
        reading("fixed_linked", "5.0", "1400", "5.0", "60000", 48),
    )
    await checks.add(new_check(CHECK, PERSON, NOW))
    await checks.set_rolling(CHECK, PLAN, "רכב")
    deps = ToolDeps(
        checks=checks,
        finances=InMemoryFinancesRepository(),
        options=options,
        awaiting=awaiting,
        recommendations=loan_recommendations,
        rolling_recommendations=recommendations,
        taken=InMemoryTakenLoanRepository(),
        plans=plans,
        engine=engine,
        sink=sink,
        transaction=save,
        clock=Clock(),
        new_id=Ids("option"),
    )
    tools = RollingTools(PERSON, CHECK, deps)
    return World(checks, options, awaiting, recommendations, engine, sink, deps, tools)


async def test_an_equal_payments_offer_is_saved_for_the_regular_part(world: World) -> None:
    await world.tools.save_offer([REGULAR_TRACK], "לאומי")

    (option,) = await world.options.list(CHECK)
    assert (option.principal, option.for_term(48), part_of(option)) == (60000, True, "regular")


@pytest.mark.parametrize("balloon_amount", ["40000", None])
async def test_a_balloon_is_saved_for_the_balloon_part(
    world: World, balloon_amount: str | None
) -> None:
    await world.tools.save_offer([{**BALLOON_TRACK, "balloon_amount": balloon_amount}], "לאומי")

    (option,) = await world.options.list(CHECK)
    assert (option.principal, option.summary.balloon_due) == (40000, 40000)


@pytest.mark.parametrize(("track", "amount"), [(REGULAR_TRACK, 60000), (BALLOON_TRACK, 40000)])
async def test_an_offer_quoted_for_more_is_priced_at_the_parts_amount(
    world: World, track: Mapping[str, object], amount: int
) -> None:
    await world.tools.save_offer([quoting(track, "70000")], "לאומי")

    (option,) = await world.options.list(CHECK)
    assert option.principal == amount
    assert await world.awaiting.list(CHECK) == []


def quoting(track: Mapping[str, object], amount: str) -> dict[str, object]:
    return {
        **track,
        "principal": amount,
        **({"balloon_amount": amount} if track["method"] == "balloon" else {}),
    }


@pytest.mark.parametrize("end_sum", ["50000", "30000"])
async def test_a_balloon_stated_by_its_end_sum_alone_is_a_loan_of_that_sum(
    world: World, end_sum: str
) -> None:
    """The instructions make the one stated sum both amounts: against the plan's 40,000 a larger
    one is priced at the part's amount and a smaller one waits, neither refused as partial."""
    await world.tools.save_offer([quoting(BALLOON_TRACK, end_sum)], "מימון")

    saved = [(o.principal, o.summary.balloon_due) for o in await world.options.list(CHECK)]
    waiting = [offer.amount for offer in await world.awaiting.list(CHECK)]
    assert (saved, waiting) == (([(40000, 40000)], []) if end_sum == "50000" else ([], [30000]))


async def hold_smaller_offer(world: World, part: Part, amount: str) -> AwaitingOffer:
    track = BALLOON_TRACK if part == "balloon" else REGULAR_TRACK
    assert await world.tools.save_offer([quoting(track, amount)], "מזרחי") == READING_ON_SCREEN
    return (await world.awaiting.list(CHECK))[-1]


@pytest.mark.parametrize(
    ("part", "quoted", "asked"), [("regular", "55000", 60000), ("balloon", "30000", 40000)]
)
async def test_an_offer_quoted_for_less_waits_on_its_lender_at_the_parts_amount(
    world: World, part: Part, quoted: str, asked: int
) -> None:
    offer = await hold_smaller_offer(world, part, quoted)

    assert await world.options.list(CHECK) == []
    assert (offer.amount, offer.term_months) == (Decimal(quoted), 48)
    assert not offer.covers(Decimal(asked), 48)
    assert len(world.events_of(OFFER_AWAITING)) == 1

    await world.tools.part(part).answer_amount(offer.id, True, None)

    (option,) = await world.options.list(CHECK)
    assert (option.id, option.principal, part_of(option)) == (offer.id, asked, part)
    assert await world.awaiting.list(CHECK) == []


@pytest.mark.parametrize("by_form", [False, True])
async def test_a_smaller_offer_that_cannot_be_held_leaves_nothing_saved(
    world: World, by_form: bool
) -> None:
    async def save() -> str:
        if by_form:
            return (await world.tools.save_form_offer("מזרחי", [FORM_TRACK], 36, "balloon", 0))[1]
        return await world.tools.save_offer([quoting(BALLOON_TRACK, "30000")], "מזרחי")

    await world.tools.save_examples()
    await world.recommended()
    options, events = await world.options.list(CHECK), list(world.sink.events)
    world.engine.readings_error = EngineError("the engine is down")

    with pytest.raises(ToolError, match="the engine is down"):
        await save()

    assert await world.options.list(CHECK) == options
    assert await world.awaiting.list(CHECK) == []
    assert world.sink.events == events
    assert await world.recommendations.latest(CHECK) is not None

    world.engine.readings_error = None
    assert await save() == READING_ON_SCREEN
    assert len(await world.awaiting.list(CHECK)) == 1


async def test_a_lenders_yes_saves_every_track_of_its_offer_or_none(world: World) -> None:
    smaller = quoting(BALLOON_TRACK, "30000")
    await world.tools.save_offer([smaller, {**smaller, "annual_rate": "5.0"}], "מזרחי")
    held = await world.awaiting.list(CHECK)
    part = world.tools.part("balloon")
    world.engine.pricing = None
    world.engine.simulations = [PRIME_SIMULATION, EngineError("the engine is down")]

    with pytest.raises(ToolError, match="the engine is down"):
        await part.answer_amount(held[0].id, True, None)

    assert await world.options.list(CHECK) == []
    assert await world.awaiting.list(CHECK) == held

    world.engine.pricing = priced
    await part.answer_amount(held[0].id, True, None)
    assert len(await world.held("balloon")) == 2


@pytest.mark.parametrize("smaller_first", [False, True])
async def test_an_offer_that_covers_in_part_reports_what_was_saved_and_what_waits(
    world: World, smaller_first: bool
) -> None:
    tracks = [REGULAR_TRACK, quoting({**REGULAR_TRACK, "annual_rate": "4.0"}, "55000")]
    if smaller_first:
        tracks.reverse()

    result = await world.tools.save_offer(tracks, "לאומי")

    (option,) = await world.options.list(CHECK)
    (offer,) = await world.awaiting.list(CHECK)
    first, second, next_step = result.splitlines()
    saved, waiting = (second, first) if smaller_first else (first, second)
    assert f"option_id {option.id}" in saved
    assert "compared" not in saved, "the offer that waits is no option to compare with"
    assert offer.id in waiting
    assert "Write nothing about it" in waiting
    assert next_step.startswith("next_step: ")


async def test_a_lenders_no_drops_the_offer_against_the_parts_amount(world: World) -> None:
    offer = await hold_smaller_offer(world, "balloon", "30000")

    result = await world.tools.part("balloon").answer_amount(offer.id, False, None)

    assert result == DROPPED_ON_SCREEN
    (dropped,) = world.events_of(OFFER_DROPPED)
    assert (dropped["quoted_amount"], dropped["loan_amount"]) == ("30000", "40000")


async def test_a_lenders_answer_on_one_part_leaves_its_offer_for_the_other_waiting(
    world: World,
) -> None:
    regular = await hold_smaller_offer(world, "regular", "30000")
    balloon = await hold_smaller_offer(world, "balloon", "30000")

    await world.tools.part("balloon").answer_amount(balloon.id, True, None)

    assert [offer.id for offer in await world.awaiting.list(CHECK)] == [regular.id]
    with pytest.raises(AssertionError):
        await world.tools.part("balloon").answer_amount(regular.id, True, None)


@pytest.mark.parametrize(("method", "amount"), [("spitzer", 60000), ("balloon", 40000)])
async def test_a_form_offer_of_a_shorter_longest_term_waits(
    world: World, method: str, amount: int
) -> None:
    _, result = await world.tools.save_form_offer("לאומי", [FORM_TRACK], 36, method, 0)

    assert result == READING_ON_SCREEN
    assert await world.options.list(CHECK) == []
    (offer,) = await world.awaiting.list(CHECK)
    assert (offer.amount, offer.max_term_months) == (amount, 36)
    assert not offer.covers(Decimal(amount), 48)


@pytest.mark.parametrize(
    ("method", "part", "amount"), [("spitzer", "regular", 60000), ("balloon", "balloon", 40000)]
)
async def test_the_forms_method_tells_the_part(
    world: World, method: str, part: Part, amount: int
) -> None:
    arguments, _ = await world.tools.save_form_offer("לאומי", [FORM_TRACK], 60, method, 0)

    (option,) = await world.held(part)
    assert option.principal == amount
    assert arguments["tracks"] == [{**track_of(option), "term_months": 60}]


async def test_a_partial_balloon_is_refused(world: World) -> None:
    with pytest.raises(ToolError, match="repaid whole at the end"):
        await world.tools.save_offer([{**BALLOON_TRACK, "balloon_amount": "30000"}], "לאומי")

    assert world.sink.events == []


async def test_tracks_of_both_parts_in_one_offer_are_refused(world: World) -> None:
    with pytest.raises(ToolError, match="one offer is for one part"):
        await world.tools.save_offer([REGULAR_TRACK, BALLOON_TRACK], "לאומי")

    assert world.sink.events == []


async def test_an_offer_with_no_tracks_is_refused(world: World) -> None:
    with pytest.raises(ToolError, match="tracks is empty"):
        await world.tools.save_offer([], "לאומי")


async def test_a_correction_may_move_an_offer_to_the_other_part(world: World) -> None:
    await world.tools.save_offer([REGULAR_TRACK], "לאומי")
    (wrong,) = await world.options.list(CHECK)

    await world.tools.save_offer([BALLOON_TRACK], "לאומי", replaces=[wrong.id])

    assert await world.held("regular") == []
    assert len(await world.held("balloon")) == 1


async def test_each_part_gets_one_fixed_unlinked_example(world: World) -> None:
    await world.tools.save_examples()
    await world.tools.save_examples()

    options = await world.options.list(CHECK)
    assert [(option.source, part_of(option), option.principal) for option in options] == [
        ("example", "regular", 60000),
        ("example", "balloon", 40000),
    ]
    for option in options:
        (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
        assert (track["rate_kind"], track["annual_rate"], track["cpi_linked"]) == (
            "fixed",
            "7.9",
            False,
        )
        assert track["term_months"] == 48


@pytest.mark.parametrize(
    ("track", "part", "other"),
    [(REGULAR_TRACK, "regular", "balloon"), (BALLOON_TRACK, "balloon", "regular")],
)
async def test_a_real_offer_removes_its_own_parts_example_alone(
    world: World, track: Mapping[str, object], part: Part, other: Part
) -> None:
    await world.tools.save_examples()
    (example,) = await world.held(part)

    await world.tools.save_offer([track], "לאומי")
    await world.tools.save_examples()

    assert [option.source for option in await world.held(part)] == ["offer"]
    assert [option.source for option in await world.held(other)] == ["example"]
    assert [event["option_ids"] for event in world.events_of(EXAMPLES_REMOVED)] == [[example.id]]


async def test_an_awaiting_offer_removes_its_own_parts_example_alone(world: World) -> None:
    await world.tools.save_examples()

    await hold_smaller_offer(world, "balloon", "30000")
    await world.tools.save_examples()

    assert await world.held("balloon") == []
    assert [option.source for option in await world.held("regular")] == ["example"]


async def test_read_offer_reads_for_the_regular_part(world: World) -> None:
    await world.tools.save_examples()

    result = await world.tools.read_offer(
        "לאומי", None, None, "5.0", "1382", (), None, part="regular"
    )

    (option,) = await world.held("regular")
    assert "next_step" in result
    assert (option.source, option.principal) == ("offer", 60000)
    assert [option.source for option in await world.held("balloon")] == ["example"]


async def test_an_open_reading_is_held_then_confirmed_for_the_regular_part(world: World) -> None:
    await world.tools.save_examples()

    result = await world.tools.read_offer(
        "לאומי", None, None, "5.0", None, (), None, part="regular"
    )

    assert result == READING_ON_SCREEN
    assert await world.held("regular") == []
    assert len(await world.held("balloon")) == 1
    (offer,) = await world.awaiting.list(CHECK)

    await world.tools.part("regular").confirm_reading(offer.id, "fixed_unlinked")

    (option,) = await world.held("regular")
    assert (option.id, option.principal) == (offer.id, 60000)
    assert len(await world.held("balloon")) == 1


async def test_an_offer_with_no_figure_is_asked_about_since_a_rolling_turn_has_no_form(
    world: World,
) -> None:
    with pytest.raises(ToolError, match="nothing can be read back") as refused:
        await world.tools.read_offer("לאומי", None, None, None, None, (), None, part="regular")

    assert "ask_offer" not in str(refused.value)
    assert "ask the person for the offer's rate or its monthly payment" in str(refused.value)


def balloon_readings(amount: str, months: int = 48) -> OfferReadings:
    """The readings of 200 a month, the interest of 6% on 40,000."""
    return readings_of(
        reading("fixed_unlinked", "6", "200.00", "6", amount, months, interest_only=True),
        reading("prime_margin", "1.25", "200.00", "6", amount, months, interest_only=True),
        reading("fixed_linked", "6", "200.33", "6", amount, months, interest_only=True),
        payment_rate="6",
    )


async def hold_read_balloon(
    world: World, amount: str | None = None, months: int | None = None
) -> AwaitingOffer:
    """A balloon typed with its payment alone, as it waits on its card."""
    world.engine.readings = balloon_readings(amount or "40000", months or 48)
    result = await world.tools.read_offer(
        "חברת מימון", amount, months, None, "200", (), None, part="balloon"
    )
    assert result == READING_ON_SCREEN
    return (await world.awaiting.list(CHECK))[-1]


async def test_a_typed_balloon_waits_on_its_card_and_is_saved_once_confirmed(world: World) -> None:
    await world.tools.save_examples()

    offer = await hold_read_balloon(world)

    (asked,) = [args for name, args in world.engine.calls if name == "offer_readings"]
    assert asked == {
        "principal": Decimal(40000),
        "term_months": 48,
        "stated_rate": None,
        "monthly_payment": Decimal(200),
        "prime_total": False,
        "interest_only": True,
    }
    assert await world.held("balloon") == []
    assert [option.source for option in await world.held("regular")] == ["example"]

    tools = await world.tools.part_of_awaiting(offer.id)
    await tools.confirm_reading(offer.id, "fixed_unlinked")

    (option,) = await world.held("balloon")
    assert (option.id, option.source, option.principal) == (offer.id, "offer", 40000)
    assert whole_balloon(track_of(option))
    assert await world.awaiting.list(CHECK) == []


@pytest.mark.parametrize("part", PARTS)
async def test_a_typed_offer_that_cannot_be_held_leaves_nothing_saved(
    world: World, part: Part, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.tools.save_examples()
    await world.recommended()
    options, events = await world.options.list(CHECK), list(world.sink.events)
    emit = world.sink.emit

    async def fails_on_the_offer(check_id: str, type: str, data: Mapping[str, object]) -> None:
        if type == OFFER_AWAITING:
            raise RuntimeError("the database is down")
        await emit(check_id, type, data)

    monkeypatch.setattr(world.sink, "emit", fails_on_the_offer)
    if part == "balloon":
        world.engine.readings = balloon_readings("40000")

    with pytest.raises(RuntimeError):
        await world.tools.read_offer("מימון", None, None, "6", None, (), None, part=part)

    assert await world.awaiting.list(CHECK) == []
    assert await world.options.list(CHECK) == options
    assert world.sink.events == events
    assert await world.recommendations.latest(CHECK) is not None


async def test_a_typed_balloon_its_payment_identifies_is_saved_as_a_loans_offer_is(
    world: World,
) -> None:
    world.engine.readings = balloon_readings("40000")

    await world.tools.read_offer("חברת מימון", None, None, "6", "200", (), None, part="balloon")
    assert await world.held("balloon") == [], "three readings fit, so a card asks"

    only = replace(world.engine.readings, readings=world.engine.readings.readings[:1])
    world.engine.readings = only
    await world.tools.read_offer("מקס", None, None, "6", "200", (), None, part="balloon")

    (option,) = await world.held("balloon")
    assert (option.lender, option.principal) == ("מקס", 40000)


@pytest.mark.parametrize(
    ("amount", "months", "covers"),
    [("50000", None, True), ("30000", None, False), (None, 36, False), (None, 60, False)],
)
async def test_a_typed_balloon_that_does_not_cover_its_part_is_saved_by_its_lenders_yes_alone(
    world: World, amount: str | None, months: int | None, covers: bool
) -> None:
    offer = await hold_read_balloon(world, amount, months)
    assert (offer.amount, offer.term_months) == (Decimal(amount or 40000), months or 48)
    tools = await world.tools.part_of_awaiting(offer.id)

    if covers:
        await tools.confirm_reading(offer.id, "fixed_unlinked")
    else:
        with pytest.raises(ToolError, match="answer its lender's question"):
            await tools.confirm_reading(offer.id, "fixed_unlinked")
        await tools.answer_amount(offer.id, True, "fixed_unlinked")

    (option,) = await world.held("balloon")
    track = track_of(option)
    assert (track["principal"], track["balloon_amount"]) == ("40000", "40000")
    assert track["term_months"] == 48


async def test_a_later_detail_of_a_waiting_balloon_is_read_as_a_balloon(world: World) -> None:
    offer = await hold_read_balloon(world)

    await world.tools.read_offer(None, None, None, None, None, ("fixed",), offer.id, part=None)

    (held,) = await world.awaiting.list(CHECK)
    assert (held.id, held.likely) == (offer.id, "fixed_unlinked")
    assert world.engine.calls[-1][1]["interest_only"] is True  # type: ignore[index]


async def test_a_saved_balloon_held_for_its_lender_is_read_again(world: World) -> None:
    offer = await hold_smaller_offer(world, "balloon", "30000")
    world.engine.readings = balloon_readings("30000")

    await world.tools.read_offer(None, None, None, "4.0", None, (), offer.id, part="balloon")

    (held,) = await world.awaiting.list(CHECK)
    assert (held.id, held.amount, held.stated_rate) == (offer.id, 30000, Decimal("4.0"))


async def test_a_waiting_offer_is_not_read_for_the_other_part(world: World) -> None:
    offer = await hold_read_balloon(world)

    with pytest.raises(ToolError, match="is for the balloon part") as refused:
        await world.tools.read_offer(None, None, None, None, "300", (), offer.id, part="regular")

    assert "save_offer with replaces" in str(refused.value)
    assert await world.awaiting.list(CHECK) == [offer]


async def test_a_new_offer_that_names_no_part_is_refused(world: World) -> None:
    with pytest.raises(ToolError, match="ask the person whether the offer is for"):
        await world.tools.read_offer("מקס", None, None, "5.0", None, (), None, part=None)
    assert world.engine.calls == []


async def test_a_waiting_offer_with_a_grace_period_is_not_read_again(world: World) -> None:
    graced = {**quoting(REGULAR_TRACK, "55000"), "grace_months": 6}
    await world.tools.save_offer([graced], "מזרחי")
    (offer,) = await world.awaiting.list(CHECK)

    with pytest.raises(ToolError, match="is not read again"):
        await world.tools.read_offer(None, None, None, "4.0", None, (), offer.id, part="regular")


async def test_a_balloon_saved_at_another_fixed_term_is_sent_to_read_offer(world: World) -> None:
    with pytest.raises(ToolError, match="goes to read_offer with that term"):
        await world.tools.save_offer([{**BALLOON_TRACK, "term_months": 36}], "מקס")


async def test_a_saved_offer_withdraws_the_stored_recommendation(world: World) -> None:
    await world.recommended()

    await world.tools.save_offer([REGULAR_TRACK], "לאומי")

    assert await world.recommendations.latest(CHECK) is None
    assert world.events_of(OPTIONS_REMOVED) == [{"option_ids": [], "recommendation_removed": True}]

    await world.tools.save_offer([BALLOON_TRACK], "לאומי")
    assert len(world.events_of(OPTIONS_REMOVED)) == 1, "no recommendation was left to withdraw"


@pytest.mark.parametrize("change", ["offer", "correction", "smaller offer", "reading", "plan"])
async def test_every_change_that_withdraws_a_recommendation_tells_the_page_once(
    world: World, change: str
) -> None:
    await world.tools.save_examples()
    held = await offer(world, "regular", "5.0")
    await world.tools.recommend()
    before = len(world.sink.events)
    dearer = [{**REGULAR_TRACK, "annual_rate": "6.5"}]

    match change:
        case "offer":
            await world.tools.save_offer(dearer, "לאומי")
        case "correction":
            await world.tools.save_offer(dearer, "לאומי", replaces=[held])
        case "smaller offer":
            await hold_smaller_offer(world, "balloon", "30000")
        case "reading":
            await world.recommended()
            world.engine.readings = readings_of(
                reading("fixed_unlinked", "5.0", "1382", "5.0", "60000", 48)
            )
            await world.tools.read_offer("מקס", None, None, "5.0", "1382", (), None, part="regular")
        case "plan":
            world.engine.pricing = priced
            await world.tools.change_plan(sale_price="80000")

    assert await world.recommendations.latest(CHECK) is None
    told = [
        event.data["recommendation_removed"]
        for event in world.sink.events[before:]
        if event.type in (OPTIONS_REMOVED, EXAMPLES_REMOVED)
    ]
    assert told.count(True) == 1


async def test_a_lost_example_withdraws_the_stored_recommendation(world: World) -> None:
    """The example's payment stands in the sum the recommendation states."""
    await world.tools.save_examples()
    await world.recommended()

    await world.tools.read_offer("לאומי", None, None, "5.0", None, (), None, part="regular")

    assert await world.recommendations.latest(CHECK) is None
    (removed,) = world.events_of(EXAMPLES_REMOVED)
    assert removed["recommendation_removed"] is True


async def test_a_refused_offer_keeps_the_stored_recommendation(world: World) -> None:
    await world.recommended()
    world.engine.simulate_error = EngineError("annual_rate: too high")

    with pytest.raises(ToolError, match="too high"):
        await world.tools.save_offer([REGULAR_TRACK], "לאומי")

    assert await world.recommendations.latest(CHECK) is not None


async def test_no_offer_writes_the_check_or_shows_a_loans_recommendation(world: World) -> None:
    before = await world.checks.get(PERSON, CHECK)

    await world.tools.save_examples()
    await world.tools.save_offer([REGULAR_TRACK], "לאומי")
    await world.tools.save_offer([BALLOON_TRACK], "לאומי")
    await world.tools.save_form_offer("דיסקונט", [FORM_TRACK], 36, "balloon", 0)
    held = await hold_smaller_offer(world, "regular", "55000")
    await world.tools.part("regular").answer_amount(held.id, True, None)
    await world.tools.read_offer("הפועלים", None, None, "5.0", None, (), None, part="regular")

    assert await world.checks.get(PERSON, CHECK) == before
    assert world.events_of(OPTIONS_REMOVED) != []
    for type in (TERM_SET, LOAN_SET, CEILING_SET, RECOMMENDATION_PRESENTED):
        assert world.events_of(type) == []


def test_a_part_has_none_of_a_loan_checks_own_tools(world: World) -> None:
    part = world.tools.part("regular")
    of_the_check = {name for name in vars(CheckTools) if not name.startswith("_")}
    assert {"set_loan", "save_term", "set_ceiling", "recommend"} <= of_the_check
    assert [name for name in of_the_check if hasattr(part, name)] == []


NEW = "check-new"


async def test_a_new_check_takes_a_plan_from_four_amounts(world: World) -> None:
    await world.checks.add(new_check(NEW, PERSON, NOW))
    tools = RollingTools(PERSON, NEW, world.deps)

    await tools.set_plan(Decimal(150000), Decimal(50000), 4, Decimal(90000), " רכב ")

    check = await world.checks.get(PERSON, NEW)
    assert isinstance(check, RollingCheck)
    assert (check.plan, check.purpose) == (PLAN, "רכב")
    assert [(o.source, part_of(o), o.principal) for o in await world.options.list(NEW)] == [
        ("example", "regular", 60000),
        ("example", "balloon", 40000),
    ]
    assert [event.type for event in world.sink.events] == [ROLLING_SET, OPTION_SAVED, OPTION_SAVED]
    assert world.events_of(ROLLING_SET) == [
        {
            "price": "150000",
            "own_capital": "50000",
            "sale_price": "90000",
            "months": 48,
            "purpose": "רכב",
            "regular": "60000",
            "balloon": "40000",
        }
    ]


@pytest.mark.parametrize(
    ("sale_price", "years", "field"),
    [(59999, 4, "sale_price"), (90000, 0, "years"), (90000, 8, "years")],
)
async def test_amounts_that_make_no_plan_are_refused_by_field(
    world: World, sale_price: int, years: int, field: str
) -> None:
    await world.checks.add(new_check(NEW, PERSON, NOW))
    tools = RollingTools(PERSON, NEW, world.deps)

    with pytest.raises(RollingPlanError, match=field) as refused:
        await tools.set_plan(Decimal(150000), Decimal(50000), years, Decimal(sale_price), None)

    assert refused.value.field == field
    assert await world.checks.get(PERSON, NEW) == new_check(NEW, PERSON, NOW)
    assert world.sink.events == []


@pytest.mark.parametrize("failing", ["suggest", "first price", "second price"])
async def test_a_plan_whose_examples_the_engine_refuses_leaves_the_check_new(
    world: World, failing: str
) -> None:
    await world.checks.add(new_check(NEW, PERSON, NOW))
    tools = RollingTools(PERSON, NEW, world.deps)
    figures = (Decimal(150000), Decimal(50000), 4, Decimal(90000), None)
    error = EngineError("the engine is down")
    world.engine.pricing = None
    if failing == "suggest":
        world.engine.suggest_error = error
    elif failing == "first price":
        world.engine.simulations = [error]
    else:
        world.engine.simulations = [PRIME_SIMULATION, error]

    with pytest.raises(ToolError, match="the engine is down; nothing was saved"):
        await tools.set_plan(*figures)

    assert await world.checks.get(PERSON, NEW) == new_check(NEW, PERSON, NOW)
    assert await world.options.list(NEW) == []
    assert world.sink.events == []

    world.engine.suggest_error, world.engine.pricing = None, priced
    await tools.set_plan(*figures)
    assert len(await world.options.list(NEW)) == 2


async def test_examples_are_saved_for_both_parts_or_for_none(world: World) -> None:
    world.engine.pricing = None
    world.engine.simulations = [PRIME_SIMULATION, EngineError("the engine is down")]

    with pytest.raises(ToolError, match="nothing was saved"):
        await world.tools.save_examples()

    assert await world.options.list(CHECK) == []
    assert world.sink.events == []


async def plan_of(world: World) -> RollingPlan:
    check = await world.checks.get(PERSON, CHECK)
    assert isinstance(check, RollingCheck)
    return check.plan


def track_of(option: Option) -> Mapping[str, object]:
    (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
    return track


async def test_a_changed_sale_price_prices_every_offer_again_at_its_parts_new_amount(
    world: World,
) -> None:
    await world.tools.save_offer([REGULAR_TRACK], "לאומי")
    await world.tools.save_offer([BALLOON_TRACK], "מזרחי")
    before = await world.options.list(CHECK)
    await world.recommended()

    result = await world.tools.change_plan(sale_price="80000")

    options = await world.options.list(CHECK)
    assert [(o.id, o.lender, o.source) for o in options] == [
        (o.id, o.lender, o.source) for o in before
    ]
    assert [(o.principal, track_of(o)["annual_rate"], part_of(o)) for o in options] == [
        (70000, "5.0", "regular"),
        (30000, "6.0", "balloon"),
    ]
    assert [o.summary.total_paid for o in options] == [75000, 36000]
    assert options[1].summary.balloon_due == 30000
    assert await plan_of(world) == replace(PLAN, sale_price=Decimal(80000))
    assert await world.recommendations.latest(CHECK) is None
    assert [e["recommendation_removed"] for e in world.events_of(OPTIONS_REMOVED)] == [True]
    assert world.events_of(ROLLING_SET)[-1]["balloon"] == "30000"
    assert all(option.id in result for option in options)
    assert "should confirm" in result


async def test_changed_years_price_offers_and_examples_again_for_the_new_months(
    world: World,
) -> None:
    await world.tools.save_examples()
    await world.tools.save_form_offer("לאומי", [FORM_TRACK], 60, "spitzer", 0)
    await world.tools.save_form_offer("מזרחי", [FORM_TRACK], 72, "spitzer", 0)
    await world.tools.save_offer([{**REGULAR_TRACK, "annual_rate": "4.0"}], "דיסקונט")
    (example,) = await world.held("balloon")

    await world.tools.change_plan(years=5)

    offers = await world.held("regular")
    assert [track_of(o)["term_months"] for o in offers] == [60, 60, 60]
    assert [o.max_term_months for o in offers] == [60, 72, None]
    assert await world.awaiting.list(CHECK) == []
    (remade,) = await world.held("balloon")
    assert (remade.source, remade.principal, remade.for_term(60)) == ("example", 40000, True)
    assert remade.id != example.id


async def lengthen_past_a_stated_limit(world: World, part: Part) -> tuple[AwaitingOffer, str]:
    """An offer of up to 50 months for the part, beside one with no stated limit for the other
    part, once the plan of 48 months changes to 60; with the change's result."""
    method, other = ("spitzer", BALLOON_TRACK) if part == "regular" else ("balloon", REGULAR_TRACK)
    await world.tools.save_form_offer("לאומי", [FORM_TRACK], 50, method, 0)
    await world.tools.save_offer([other], "מזרחי")
    await world.recommended()
    result = await world.tools.change_plan(years=5)
    (offer,) = await world.awaiting.list(CHECK)
    return offer, result


@pytest.mark.parametrize(
    ("part", "other", "amount"), [("regular", "balloon", 60000), ("balloon", "regular", 40000)]
)
async def test_a_plan_longer_than_a_lenders_stated_limit_holds_its_offer_for_the_lender(
    world: World, part: Part, other: Part, amount: int
) -> None:
    offer, result = await lengthen_past_a_stated_limit(world, part)

    assert (offer.lender, offer.amount) == ("לאומי", amount)
    assert (offer.term_months, offer.max_term_months) == (48, 50)
    assert not offer.covers(Decimal(amount), 60)
    assert offer.covers(Decimal(amount), 50), "only the term keeps it out"
    (example,) = await world.held(part)
    assert (example.source, example.for_term(60)) == ("example", True)
    (repriced,) = await world.held(other)
    assert (repriced.lender, track_of(repriced)["term_months"]) == ("מזרחי", 60)
    assert await world.recommendations.latest(CHECK) is None
    (waiting,) = world.events_of(OFFER_AWAITING)
    assert (waiting["awaiting_id"], waiting["max_term_months"]) == (offer.id, 50)
    told = next(line for line in result.splitlines() if line.startswith("offers_awaiting"))
    assert f"{offer.id} (לאומי, up to 50 months)" in told
    assert "waits on" in told
    assert "מזרחי" not in told


async def test_a_change_of_amount_and_years_together_reprices_or_holds_each_offer(
    world: World,
) -> None:
    await world.tools.save_offer([REGULAR_TRACK], "לאומי")
    await world.tools.save_form_offer("מזרחי", [FORM_TRACK], 50, "spitzer", 0)
    await world.tools.save_form_offer("דיסקונט", [FORM_TRACK], 84, "balloon", 0)

    result = await world.tools.change_plan(sale_price="80000", years=5)

    assert await plan_of(world) == replace(PLAN, sale_price=Decimal(80000), months=60)
    offers = await world.options.list(CHECK)
    assert [(o.lender, o.principal, track_of(o)["term_months"]) for o in offers] == [
        ("לאומי", 70000, 60),
        ("דיסקונט", 30000, 60),
    ]
    (waiting,) = await world.awaiting.list(CHECK)
    assert (waiting.lender, waiting.amount) == ("מזרחי", 60000)
    assert (waiting.term_months, waiting.max_term_months) == (48, 50)
    told = dict(line.split(": ", 1) for line in result.splitlines())
    assert all(offer.id in told["offers_repriced"] for offer in offers)
    assert waiting.id not in told["offers_repriced"]
    assert waiting.id in told["offers_awaiting"]


def priced_by_amount(loan: Mapping[str, object]) -> Simulation:
    """A price whose payment is a hundredth of what the loan borrows."""
    (track,) = cast(list[Mapping[str, object]], loan["tracks"])
    payment = Decimal(str(track["principal"])) / 100
    simulation = priced(loan)
    figures = replace(simulation.figures, first_payment=payment, peak_payment=payment)
    return replace(simulation, figures=figures)


@pytest.mark.parametrize(
    ("part", "quoted", "asked"),
    [("regular", "60000", 70000), ("regular", "65000", 70000), ("regular", "80000", 70000)]
    + [("balloon", "40000", 50000)],
)
async def test_an_offer_priced_again_then_held_waits_with_the_amount_its_lender_quoted(
    world: World, part: Part, quoted: str, asked: int
) -> None:
    world.engine.pricing = priced_by_amount
    track = BALLOON_TRACK if part == "balloon" else REGULAR_TRACK
    await world.tools.save_offer([quoting(track, quoted)], "לאומי", max_term_months=50)
    grown = {"price": "160000"} if part == "regular" else {"own_capital": "40000"}
    await world.tools.change_plan(**grown)
    assert [option.principal for option in await world.held(part)] == [asked]

    await world.tools.change_plan(years=5)

    (offer,) = await world.awaiting.list(CHECK)
    (held,) = offer.readings
    assert (offer.amount, offer.max_term_months) == (Decimal(quoted), 50)
    assert held.track["principal"] == quoted
    assert held.first_payment == Decimal(quoted) / 100
    assert world.events_of(OFFER_AWAITING)[-1]["amount"] == quoted
    assert offer.covers(Decimal(asked), 48) == (Decimal(quoted) >= asked)

    await world.tools.part(part).answer_amount(offer.id, True, None)
    await world.tools.change_plan(years=6)

    # The lender's yes covers the amount it was asked for, beside any larger one it quoted.
    (again,) = await world.awaiting.list(CHECK)
    assert (again.amount, again.max_term_months) == (max(Decimal(quoted), asked), 60)


async def test_an_offer_quoted_for_more_and_too_short_waits_with_the_amount_quoted(
    world: World,
) -> None:
    track = {**quoting(REGULAR_TRACK, "80000"), "term_months": 36}
    await world.tools.save_offer([track], "לאומי", max_term_months=36)

    (offer,) = await world.awaiting.list(CHECK)
    assert (offer.amount, offer.readings[0].track["principal"]) == (80000, "80000")
    assert offer.covers(Decimal(60000), 36), "only the term keeps it out"


async def test_a_saved_offer_tells_the_page_the_amount_quoted_only_where_it_differs(
    world: World,
) -> None:
    await world.tools.save_offer([REGULAR_TRACK], "לאומי")
    await world.tools.change_plan(price="160000")
    await world.tools.change_plan(price="150000")

    offers = [event for event in world.events_of(OPTION_SAVED) if event["source"] == "offer"]
    assert [event.get("quoted_amount") for event in offers] == [None, "60000", None]


async def test_a_lenders_yes_to_the_longer_plan_returns_its_offer_at_the_new_months(
    world: World,
) -> None:
    offer, _ = await lengthen_past_a_stated_limit(world, "regular")

    await world.tools.part("regular").answer_amount(offer.id, True, None)

    (option,) = await world.held("regular")
    assert (option.id, option.source, option.for_term(60)) == (offer.id, "offer", True)
    assert await world.awaiting.list(CHECK) == []


async def test_a_lenders_no_to_the_longer_plan_leaves_the_parts_example(world: World) -> None:
    offer, _ = await lengthen_past_a_stated_limit(world, "regular")

    await world.tools.part("regular").answer_amount(offer.id, False, None)

    assert [option.source for option in await world.held("regular")] == ["example"]
    assert await world.awaiting.list(CHECK) == []


async def test_a_plan_shortened_back_under_the_limit_leaves_the_offer_to_the_persons_confirmation(
    world: World,
) -> None:
    offer, _ = await lengthen_past_a_stated_limit(world, "regular")

    await world.tools.change_plan(years=4)

    assert await world.awaiting.list(CHECK) == [offer]
    assert offer.covers(Decimal(60000), 48)
    with pytest.raises(ToolError, match="no question for its lender"):
        await world.tools.part("regular").answer_amount(offer.id, True, None)
    await world.tools.part("regular").confirm_reading(offer.id, offer.readings[0].kind)
    (option,) = await world.held("regular")
    assert (option.id, option.max_term_months, option.for_term(48)) == (offer.id, 50, True)


async def test_a_held_offer_the_engine_cannot_read_leaves_the_plan_as_it_was(world: World) -> None:
    await world.tools.save_form_offer("לאומי", [FORM_TRACK], 50, "spitzer", 0)
    options, events = await world.options.list(CHECK), list(world.sink.events)
    world.engine.readings_error = EngineError("the engine is down")

    with pytest.raises(ToolError, match="the engine is down"):
        await world.tools.change_plan(years=5)

    assert await plan_of(world) == PLAN
    assert await world.options.list(CHECK) == options
    assert world.sink.events == events


async def test_a_part_the_change_leaves_as_it_was_keeps_its_offers(world: World) -> None:
    await world.tools.save_offer([REGULAR_TRACK], "לאומי")
    await world.tools.save_offer([BALLOON_TRACK], "מזרחי")
    balloon = await world.held("balloon")

    result = await world.tools.change_plan(price="160000")

    assert await world.held("balloon") == balloon
    assert [o.principal for o in await world.held("regular")] == [70000]
    assert balloon[0].id not in result


async def test_the_same_figures_change_nothing(world: World) -> None:
    await world.tools.save_examples()
    await world.recommended()
    events = list(world.sink.events)

    await world.tools.change_plan(sale_price="90000.00", years=4)

    assert world.sink.events == events
    assert await world.recommendations.latest(CHECK) is not None


@pytest.mark.parametrize("failing", ["offer", "example"])
async def test_a_change_the_engine_refuses_leaves_everything_as_it_was(
    world: World, failing: str
) -> None:
    await world.tools.save_examples()
    await world.tools.save_offer([REGULAR_TRACK], "לאומי")
    await world.recommended()
    options, events = await world.options.list(CHECK), list(world.sink.events)
    error = EngineError("the engine is down")
    if failing == "offer":
        world.engine.simulate_error = error
    else:
        world.engine.suggest_error = error

    with pytest.raises(ToolError, match="the engine is down"):
        await world.tools.change_plan(sale_price="80000")

    assert await plan_of(world) == PLAN
    assert await world.options.list(CHECK) == options
    assert world.sink.events == events
    assert await world.recommendations.latest(CHECK) is not None


async def test_a_change_that_fails_while_written_keeps_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.tools.save_offer([REGULAR_TRACK], "לאומי")
    await world.tools.save_offer([BALLOON_TRACK], "מזרחי")
    options, events = await world.options.list(CHECK), list(world.sink.events)
    replace_option = world.options.replace

    async def fails_on_the_second(option: Option) -> None:
        if part_of(option) == "balloon":
            raise RuntimeError("the database is down")
        await replace_option(option)

    monkeypatch.setattr(world.options, "replace", fails_on_the_second)

    with pytest.raises(RuntimeError):
        await world.tools.change_plan(sale_price="80000")

    assert await plan_of(world) == PLAN
    assert await world.options.list(CHECK) == options
    assert world.sink.events == events


@pytest.mark.parametrize(
    "change", [{"sale_price": "59999"}, {"years": 8}, {"price": "x"}, {"own_capital": "0"}]
)
async def test_a_change_that_makes_no_plan_is_refused(
    world: World, change: Mapping[str, Any]
) -> None:
    with pytest.raises(ToolError, match=next(iter(change))):
        await world.tools.change_plan(**change)

    assert await plan_of(world) == PLAN
    assert world.sink.events == []


async def test_an_offer_whose_grace_period_reaches_the_new_months_leaves_for_the_example(
    world: World,
) -> None:
    graced = {**REGULAR_TRACK, "grace_months": 24}
    await world.tools.save_offer([graced], "לאומי")
    waiting = await hold_smaller_offer(world, "balloon", "30000")

    result = await world.tools.change_plan(years=2)

    (example,) = await world.held("regular")
    assert (example.source, example.for_term(24)) == ("example", True)
    (dropped,) = world.events_of(OFFER_DROPPED)
    assert (dropped["lender"], dropped["grace_months"], dropped["term_months"]) == ("לאומי", 24, 24)
    assert "enter it again once the plan runs for more years" in result
    assert "at a longer term" not in result
    assert await world.awaiting.list(CHECK) == [waiting]
    assert [o.source for o in await world.held("balloon")] == ["example"]


async def test_a_waiting_offer_the_new_plan_covers_is_saved_on_the_persons_confirmation(
    world: World,
) -> None:
    offer = await hold_smaller_offer(world, "balloon", "30000")

    await world.tools.change_plan(sale_price="80000")

    (waiting,) = await world.awaiting.list(CHECK)
    assert waiting.covers(Decimal(30000), 48)
    await world.tools.part("balloon").confirm_reading(offer.id, waiting.readings[0].kind)
    (option,) = await world.held("balloon")
    assert (option.id, option.principal) == (offer.id, 30000)


async def test_a_stated_ceiling_is_the_whole_checks_and_sets_no_term(world: World) -> None:
    await world.tools.set_ceiling("1500")

    check = await world.checks.get(PERSON, CHECK)
    assert isinstance(check, RollingCheck)
    assert (check.payment_ceiling, check.ceiling_source) == (1500, "stated")
    assert [event.type for event in world.sink.events] == [CEILING_SET]
    with pytest.raises(ToolError, match="greater than zero"):
        await world.tools.set_ceiling("0")


async def test_finances_told_on_a_rolling_check_derive_the_ceiling_on_its_two_payments(
    world: World,
) -> None:
    first = await world.tools.update_finances(net_fixed_income="12000")
    assert "missing: fixed_expenses" in first
    assert "payment_ceiling: none" in first

    result = await world.tools.update_finances(fixed_expenses="8000")

    ceiling = world.engine.bounds.payment_ceiling
    assert f"payment_ceiling: {ceiling}" in result
    assert "next_step" not in result
    assert (await world.checks.get(PERSON, CHECK)).payment_ceiling == ceiling
    assert world.events_of(TERM_SET) == []


async def test_a_scenario_is_one_table_whose_cheapest_is_told_part_by_part(world: World) -> None:
    cheap, dear = await offer(world, "regular", "5.0"), await offer(world, "regular", "6.5")
    await world.tools.recommend()
    (example,) = await world.held("balloon")
    today = ScenarioFigures(
        first_payment=Decimal(1382),
        max_payment=Decimal(1382),
        total_paid=Decimal(60000),
        cpi_per_year=Decimal(5),
        prime_per_year=Decimal(0),
        cpi_like_last_years=None,
        prime_like_last_years=None,
    )
    # Each option's total on the scenario, then today's, in the order the check holds them.
    totals = {cheap: 70000, dear: 69000, example.id: 50000}
    world.engine.scenarios = [
        replace(today, total_paid=Decimal(total))
        for option in await world.options.list(CHECK)
        for total in (totals[option.id], 60000)
    ]

    result = await world.tools.show_scenario("5", None)

    (table,) = world.events_of(SCENARIO_SHOWN)
    assert {row["option_id"] for row in table["rows"]} == set(totals)
    regular, balloon = result.split("Of the regular part: ")[1].split("Of the balloon part: ")
    assert regular.startswith(f"The cheapest on the scenario: {dear} (גורם 6.5), ahead of {cheap}")
    assert "עדיין מועדפת" not in regular
    assert balloon.startswith(f"The cheapest on the scenario: {example.id} (example). ")
    assert "write הדוגמא, never ההצעה" in balloon

    state = await turn_state(PERSON, CHECK, world.deps)
    assert f"cheapest of the regular part {dear} (גורם 6.5)" in state
    assert f"cheapest of the balloon part {example.id} (example)" in state


# Key: the part's principal and the rate that names an offer in these tests. Value: its payment
# and its total. The regular offer at 5.6 costs less in total and more each month; 7.9 is the
# example's rate, 30,000 is a quote below either part, and a plan of a sale at 80,000 has parts of
# 70,000 and 30,000.
OFFERED: Mapping[tuple[str, str], tuple[int, int]] = {
    ("60000", "5.0"): (1382, 66336),
    ("60000", "6.5"): (1423, 68304),
    ("60000", "5.6"): (1500, 65000),
    ("60000", "7.9"): (1460, 70080),
    ("70000", "5.0"): (1612, 77376),
    ("70000", "6.5"): (1660, 79680),
    ("30000", "5.0"): (691, 33168),
    ("30000", "6.0"): (150, 37200),
    ("40000", "6.0"): (200, 49600),
    ("40000", "6.9"): (230, 51040),
    ("40000", "7.9"): (263, 52624),
}


def offered(loan: Mapping[str, object]) -> Simulation:
    (track,) = cast(list[Mapping[str, object]], loan["tracks"])
    payment, total = OFFERED[str(track["principal"]), str(track["annual_rate"])]
    simulation = priced(loan)
    return replace(
        simulation,
        figures=replace(
            simulation.figures, peak_payment=Decimal(payment), total_paid=Decimal(total)
        ),
    )


async def offer(world: World, part: Part, rate: str) -> str:
    """The id of a saved offer of the part at the rate."""
    world.engine.pricing = offered
    track = BALLOON_TRACK if part == "balloon" else REGULAR_TRACK
    await world.tools.save_offer([{**track, "annual_rate": rate}], f"גורם {rate}")
    return (await world.options.list(CHECK))[-1].id


async def latest(world: World) -> RollingRecommendation:
    stored = await world.recommendations.latest(CHECK)
    assert stored is not None
    return stored


async def test_with_no_ceiling_each_part_prefers_its_cheapest_offer(world: World) -> None:
    dear, cheap = await offer(world, "regular", "6.5"), await offer(world, "regular", "5.0")
    balloon, dear_balloon = (
        await offer(world, "balloon", "6.0"),
        await offer(world, "balloon", "6.9"),
    )
    assert await world.tools.recommendation_due()

    result = await world.tools.recommend()

    made = await latest(world)
    assert made.regular == PartChoice(cheap, dear, None)
    assert made.balloon == PartChoice(balloon, dear_balloon, None)
    assert (made.payment_together, made.payment_ceiling, made.example_parts) == (1582, None, ())
    assert made.reasoning == "בכל חלק, המסלול הזול ביותר בסך הכול מבין המסלולים שנבדקו."
    assert world.events_of(ROLLING_RECOMMENDED) == [made.to_json()]
    assert "payment_together: 1582" in result
    assert not await world.tools.recommendation_due()


async def test_no_recommendation_is_due_before_a_real_offer(world: World) -> None:
    assert not await world.tools.recommendation_due()
    assert await world.tools.recommend_when_due() is None
    assert [option.source for option in await world.options.list(CHECK)] == ["example"] * 2


async def test_no_pair_that_fits_leaves_the_lowest_payments_above_the_ceiling(
    world: World,
) -> None:
    await offer(world, "regular", "5.6")
    lowest = await offer(world, "regular", "5.0")
    balloon = await offer(world, "balloon", "6.0")
    await world.tools.recommend()
    await world.tools.set_ceiling("1500")
    assert await world.tools.recommendation_due(), "the ceiling changed"

    result = await world.tools.recommend()

    made = await latest(world)
    assert (made.regular.preferred, made.balloon.preferred) == (lowest, balloon)
    assert (made.payment_together, made.payment_ceiling) == (1582, 1500)
    assert made.ceiling_source == "stated"
    assert made.reasoning.endswith("שני התשלומים ביחד עולים על ההחזר המרבי שקבעת.")
    assert "pass the payment_ceiling by 82" in result


@pytest.mark.parametrize(
    ("ceiling", "above"), [("1581.75", False), ("1581.5", False), ("1581.49", True)]
)
async def test_the_two_payments_pass_the_ceiling_only_by_what_shows_in_whole_shekels(
    world: World, ceiling: str, above: bool
) -> None:
    """The cheapest pair pays 1,581.76 together, which every text states as 1,582."""

    def to_the_agora(loan: Mapping[str, object]) -> Simulation:
        simulation = offered(loan)
        payment = simulation.figures.peak_payment - (Decimal("0.24") if is_regular(loan) else 0)
        return replace(simulation, figures=replace(simulation.figures, peak_payment=payment))

    def is_regular(loan: Mapping[str, object]) -> bool:
        (track,) = cast(list[Mapping[str, object]], loan["tracks"])
        return not whole_balloon(track)

    await world.tools.set_ceiling(ceiling)
    world.engine.pricing = to_the_agora
    await world.tools.save_offer([REGULAR_TRACK], "לאומי")
    await world.tools.save_offer([BALLOON_TRACK], "מזרחי")

    result = await world.tools.recommend()

    made = await latest(world)
    assert (made.payment_together, made.above_ceiling) == (Decimal("1581.76"), above)
    assert ("עולים על ההחזר המרבי" in made.reasoning) is above
    state = await turn_state(PERSON, CHECK, world.deps)
    if above:
        assert "pass the payment_ceiling by 1," in result
        assert "payment_together 1582, above the payment_ceiling of 1581 by 1" in state
    else:
        assert "ceiling_margin: 0 (0%)" in result
        assert "payment_together 1582, within the payment_ceiling of 1582" in state
        picked = made.regular.preferred
        assert picked is not None
        await world.tools.choose_option(picked, "את הראשונה")
        assert (await latest(world)).regular.person_choice == picked


async def test_a_ceiling_between_two_pairs_prefers_the_pair_that_fits(world: World) -> None:
    cheapest = await offer(world, "regular", "5.6")
    fits = await offer(world, "regular", "5.0")
    balloon = await offer(world, "balloon", "6.0")
    await world.tools.recommend()
    assert (await latest(world)).regular.preferred == cheapest

    await world.tools.set_ceiling("1600")
    result = await world.tools.recommend()

    made = await latest(world)
    assert made.regular == PartChoice(fits, cheapest, None)
    assert made.balloon == PartChoice(balloon, None, None)
    assert made.payment_together == 1582
    assert "ceiling_margin: 18 (1%)" in result
    assert "next_step" not in result


async def test_a_part_with_no_offer_lends_its_examples_payment(world: World) -> None:
    regular = await offer(world, "regular", "5.0")

    result = await world.tools.recommend_when_due()

    made = await latest(world)
    assert made.regular == PartChoice(regular, None, None)
    assert made.balloon == PartChoice(None, None, None)
    assert (made.example_parts, made.payment_together) == (("balloon",), 1382 + 263)
    assert made.reasoning == "עבור החלק הרגיל, זו ההצעה היחידה שנבדקה עד עכשיו."
    assert result is not None and "never call it preferred" in result


async def test_an_awaiting_balloon_is_in_no_pair_and_its_parts_example_is_in_the_sum(
    world: World,
) -> None:
    await offer(world, "regular", "5.0")
    waiting = await hold_smaller_offer(world, "balloon", "30000")

    await world.tools.recommend_when_due()

    made = await latest(world)
    assert (made.balloon.preferred, made.balloon.alternative) == (None, None)
    assert (made.example_parts, made.payment_together) == (("balloon",), 1382 + 263)
    assert await world.awaiting.list(CHECK) == [waiting]


@pytest.mark.parametrize("emptied_by", ["a lender's no", "a correction"])
async def test_an_emptied_part_has_its_example_again(world: World, emptied_by: str) -> None:
    await world.tools.save_examples()
    if emptied_by == "a correction":
        wrong = await offer(world, "regular", "5.0")
        await world.tools.save_offer([BALLOON_TRACK], "לאומי", replaces=[wrong])
    else:
        await offer(world, "balloon", "6.0")
        waiting = await hold_smaller_offer(world, "regular", "30000")
        await (await world.tools.part_of_awaiting(waiting.id)).answer_amount(
            waiting.id, False, None
        )
    assert await world.held("regular") == []

    await world.tools.recommend_when_due()

    assert [option.source for option in await world.held("regular")] == ["example"]
    assert (await latest(world)).example_parts == ("regular",)


async def test_a_picked_offer_stays_preferred_for_its_part_through_later_offers(
    world: World,
) -> None:
    cheap, picked = await offer(world, "regular", "5.0"), await offer(world, "regular", "6.5")
    balloon = await offer(world, "balloon", "6.9")
    await world.tools.recommend()

    await world.tools.choose_option(picked, "אני מעדיף את הבנק שלי")

    made = await latest(world)
    assert made.regular == PartChoice(picked, cheap, picked)
    assert made.balloon == PartChoice(balloon, None, None)
    assert made.payment_together == 1423 + 230
    assert not await world.tools.recommendation_due()

    cheaper_balloon = await offer(world, "balloon", "6.0")
    await world.tools.recommend_when_due()

    made = await latest(world)
    assert made.regular == PartChoice(picked, cheap, picked)
    assert made.balloon == PartChoice(cheaper_balloon, balloon, None)
    assert made.reasoning == (
        "עבור החלק הרגיל, ההצעה שבחרת. עבור הבלון, המסלול הזול ביותר בסך הכול מבין המסלולים שנבדקו."
    )

    await world.tools.choose_option(balloon, "גם את הבלון")
    made = await latest(world)
    assert (made.regular.person_choice, made.balloon.person_choice) == (picked, balloon)


async def test_a_choice_that_puts_the_sum_above_the_ceiling_is_refused(world: World) -> None:
    await offer(world, "regular", "5.0")
    dear = await offer(world, "regular", "6.5")
    await offer(world, "balloon", "6.0")
    await world.tools.set_ceiling("1600")
    await world.tools.recommend()
    before = await latest(world)

    refusal = (
        f"option {dear}, even beside the lowest payment of the other part, brings the two monthly "
        "payments together to a sum of 1623, above the payment_ceiling of 1600, so it is not "
        "recommended"
    )
    with pytest.raises(ToolError, match=refusal):
        await world.tools.choose_option(dear, "את זאת")

    assert await latest(world) == before


async def test_a_choice_names_a_real_offer_and_quotes_the_person(world: World) -> None:
    regular = await offer(world, "regular", "5.0")
    await world.tools.recommend()
    (example,) = await world.held("balloon")

    for option_id in (example.id, "option-99"):
        with pytest.raises(ToolError, match=f"can choose are: {regular} "):
            await world.tools.choose_option(option_id, "את זאת")
    with pytest.raises(ToolError, match="person_words is empty"):
        await world.tools.choose_option(regular, " ")


async def test_the_same_pair_after_a_dearer_offer_is_reported_unchanged(world: World) -> None:
    await offer(world, "regular", "5.0")
    first = await world.tools.recommend()
    await offer(world, "regular", "6.5")

    again = await world.tools.recommend()

    assert "preferred_unchanged" not in first
    assert "preferred_unchanged" in again


async def test_the_reason_names_the_cheapest_in_total_not_the_lowest_rate(world: World) -> None:
    await offer(world, "regular", "5.0")
    cheapest = await offer(world, "regular", "5.6")

    await world.tools.recommend()

    made = await latest(world)
    assert made.regular.preferred == cheapest
    assert made.reasoning == ("עבור החלק הרגיל, המסלול הזול ביותר בסך הכול מבין המסלולים שנבדקו.")


async def test_a_ceiling_no_picked_pair_fits_drops_the_picks(world: World) -> None:
    cheap, picked = await offer(world, "regular", "5.0"), await offer(world, "regular", "6.5")
    balloon = await offer(world, "balloon", "6.0")
    picked_balloon = await offer(world, "balloon", "6.9")
    await world.tools.choose_option(picked, "את זאת")
    await world.tools.choose_option(picked_balloon, "וגם את זאת")
    assert (await latest(world)).payment_together == 1423 + 230

    await world.tools.set_ceiling("1585")
    await world.tools.recommend_when_due()

    made = await latest(world)
    assert made.regular == PartChoice(cheap, picked, None)
    assert made.balloon == PartChoice(balloon, picked_balloon, None)
    assert made.payment_together == 1582
    assert not await world.tools.recommendation_due()


@pytest.mark.parametrize(("ceiling", "kept"), [("1623", True), ("1622", False)])
async def test_a_pick_holds_while_its_sum_is_at_most_the_ceiling(
    world: World, ceiling: str, kept: bool
) -> None:
    cheap, picked = await offer(world, "regular", "5.0"), await offer(world, "regular", "6.5")
    await offer(world, "balloon", "6.0")
    await world.tools.choose_option(picked, "את זאת")

    await world.tools.set_ceiling(ceiling)
    await world.tools.recommend_when_due()

    expected = PartChoice(picked, cheap, picked) if kept else PartChoice(cheap, picked, None)
    assert (await latest(world)).regular == expected


async def test_a_changed_plan_drops_the_picks(world: World) -> None:
    cheap, picked = await offer(world, "regular", "5.0"), await offer(world, "regular", "6.5")
    await offer(world, "balloon", "6.0")
    await world.tools.choose_option(picked, "את זאת")

    await world.tools.change_plan(sale_price="80000")
    result = await world.tools.recommend_when_due()

    made = await latest(world)
    assert made.regular == PartChoice(cheap, picked, None)
    assert made.payment_together == 1612 + 150
    assert result is not None and "preferred_unchanged" not in result


async def test_a_replaced_pick_is_gone_and_the_other_parts_pick_stays(world: World) -> None:
    cheap, picked = await offer(world, "regular", "5.0"), await offer(world, "regular", "6.5")
    await offer(world, "balloon", "6.0")
    picked_balloon = await offer(world, "balloon", "6.9")
    await world.tools.choose_option(picked, "את זאת")
    await world.tools.choose_option(picked_balloon, "וגם את זאת")

    await world.tools.save_offer(
        [{**REGULAR_TRACK, "annual_rate": "7.9"}], "גורם 6.5", replaces=[picked]
    )
    await world.tools.recommend_when_due()

    made = await latest(world)
    assert (made.regular.preferred, made.regular.person_choice) == (cheap, None)
    assert made.balloon.person_choice == picked_balloon


async def test_a_choice_moves_the_other_part_to_the_cheapest_offer_that_fits_with_it(
    world: World,
) -> None:
    """The 5.6 offer is picked with the dearer balloon; the ceiling then leaves room for either
    of the two beside another offer."""
    regular = await offer(world, "regular", "5.0")
    dear = await offer(world, "regular", "5.6")
    balloon = await offer(world, "balloon", "6.0")
    dear_balloon = await offer(world, "balloon", "6.9")
    await world.tools.set_ceiling("1700")
    await world.tools.choose_option(dear, "את זאת")
    made = await latest(world)
    assert (made.regular.preferred, made.balloon.preferred) == (dear, balloon)

    await world.tools.choose_option(dear_balloon, "את הבלון הזה")

    made = await latest(world)
    assert made.regular == PartChoice(regular, dear, None), "1500 + 230 passes 1700"
    assert made.balloon == PartChoice(dear_balloon, balloon, dear_balloon)

    await world.tools.choose_option(regular, "גם את זאת")

    made = await latest(world)
    assert (made.regular.person_choice, made.balloon.person_choice) == (regular, dear_balloon)
