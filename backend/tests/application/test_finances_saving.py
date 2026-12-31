"""Saving a check's finances merges the figures told so far, and once both are known derives the
payment ceiling from the engine and stores it with source "finances"."""

from dataclasses import replace
from decimal import Decimal

import pytest

from fakes import (
    ASSESSED_BOUNDS,
    NOW,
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
    track_seed,
)
from loan_agent.application.check_tools import ToolDeps
from loan_agent.application.finances_saving import save_finances
from loan_agent.domain.errors import FinancesError
from loan_agent.domain.models import HELD_TERMS, Finances, NewCheck
from loan_agent.ports.engine import EngineError
from loan_agent.ports.events import FINANCES_UPDATED

PERSON = "1001"
CHECK = "check-1"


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


def engine(deps: ToolDeps) -> FakeLoanEngine:
    assert isinstance(deps.engine, FakeLoanEngine)
    return deps.engine


def sink(deps: ToolDeps) -> RecordingSink:
    assert isinstance(deps.sink, RecordingSink)
    return deps.sink


async def test_save_finances_derives_the_ceiling_once_both_are_known(deps: ToolDeps) -> None:
    partial, told = await save_finances(CHECK, PERSON, {"net_fixed_income": "18000"}, deps)

    assert told == Finances(net_fixed_income=Decimal(18000))
    assert told == await deps.finances.get(PERSON)
    assert partial.payment_ceiling is None
    assert engine(deps).calls == []
    assert sink(deps).events[-1].data == {
        "finances": {"net_fixed_income": "18000", "fixed_expenses": None},
        "missing": ["fixed_expenses"],
        "payment_ceiling": None,
        "ceiling_source": None,
        "ceiling_basis": None,
    }

    complete, _ = await save_finances(CHECK, PERSON, {"fixed_expenses": 9000}, deps)

    assert engine(deps).calls == [
        ("assess", {"net_fixed_income": "18000", "fixed_expenses": "9000"})
    ]
    assert (complete.payment_ceiling, complete.ceiling_source) == (Decimal("4700.00"), "finances")
    assert complete == await deps.checks.get(PERSON, CHECK)
    event = sink(deps).events[-1]
    assert (event.check_id, event.type) == (CHECK, FINANCES_UPDATED)
    assert event.data == {
        "finances": {"net_fixed_income": "18000", "fixed_expenses": "9000"},
        "missing": [],
        "payment_ceiling": "4700.00",
        "ceiling_source": "finances",
        "ceiling_basis": {
            "income_percent": "30.00",
            "ceiling_by_income_share": "6000.00",
            "disposable_percent": "50.00",
            "ceiling_by_disposable_income": "4700.00",
        },
    }


async def test_finances_replace_a_stated_ceiling(deps: ToolDeps) -> None:
    await deps.checks.set_ceiling(CHECK, Decimal(2000), "stated")
    engine(deps).bounds = replace(ASSESSED_BOUNDS, payment_ceiling=Decimal("3000.00"))

    saved, _ = await save_finances(
        CHECK, PERSON, {"net_fixed_income": "12000", "fixed_expenses": "6000"}, deps
    )

    assert (saved.payment_ceiling, saved.ceiling_source) == (Decimal("3000.00"), "finances")


async def test_a_bad_figure_is_refused_before_anything_is_saved(deps: ToolDeps) -> None:
    with pytest.raises(FinancesError, match="fixed_expenses cannot be negative"):
        await save_finances(CHECK, PERSON, {"fixed_expenses": "-100"}, deps)

    assert await deps.finances.get(PERSON) == Finances()
    assert sink(deps).events == []


async def test_a_partial_save_reports_the_stated_ceiling_the_check_keeps(deps: ToolDeps) -> None:
    await deps.checks.set_ceiling(CHECK, Decimal(2000), "stated")

    saved, _ = await save_finances(CHECK, PERSON, {"net_fixed_income": "12000"}, deps)

    assert (saved.payment_ceiling, saved.ceiling_source) == (Decimal(2000), "stated")
    data = sink(deps).events[-1].data
    assert (data["payment_ceiling"], data["ceiling_source"]) == ("2000", "stated")


async def test_an_engine_refusal_leaves_the_figures_and_the_ceiling_unchanged(
    deps: ToolDeps,
) -> None:
    await save_finances(
        CHECK, PERSON, {"net_fixed_income": "18000", "fixed_expenses": "9000"}, deps
    )
    before = await deps.checks.get(PERSON, CHECK)
    sink(deps).events.clear()
    engine(deps).assess_error = EngineError("profile.net_fixed_income: too large")

    with pytest.raises(EngineError, match="too large"):
        await save_finances(CHECK, PERSON, {"net_fixed_income": "99000"}, deps)

    assert await deps.checks.get(PERSON, CHECK) == before
    assert sink(deps).events == []


async def test_another_check_derives_its_ceiling_from_the_figures_already_told(
    deps: ToolDeps,
) -> None:
    await save_finances(
        CHECK, PERSON, {"net_fixed_income": "18000", "fixed_expenses": "9000"}, deps
    )
    await deps.checks.add(new_check("c-second", PERSON, NOW))

    second, told = await save_finances("c-second", PERSON, {}, deps)

    assert told == Finances(Decimal(18000), Decimal(9000))
    assert (second.payment_ceiling, second.ceiling_source) == (Decimal("4700.00"), "finances")


async def test_new_figures_leave_the_ceiling_of_the_persons_other_checks(deps: ToolDeps) -> None:
    await save_finances(
        CHECK, PERSON, {"net_fixed_income": "18000", "fixed_expenses": "9000"}, deps
    )
    await deps.checks.add(new_check("c-second", PERSON, NOW))
    engine(deps).bounds = replace(ASSESSED_BOUNDS, payment_ceiling=Decimal("3000.00"))

    second, _ = await save_finances("c-second", PERSON, {"fixed_expenses": "12000"}, deps)

    first = await deps.checks.get(PERSON, CHECK)
    assert isinstance(first, NewCheck)
    assert (first.payment_ceiling, second.payment_ceiling) == (
        Decimal("4700.00"),
        Decimal("3000.00"),
    )


async def test_save_finances_derives_no_ceiling_for_a_track_of_a_mortgage(deps: ToolDeps) -> None:
    await deps.checks.set_folder(CHECK)
    await deps.checks.add(track_seed("track-1", PERSON, NOW))
    await deps.plans.load(CHECK, "plan-1", HELD_TERMS, NOW, [("track-1", None)])

    saved, told = await save_finances(
        "track-1", PERSON, {"net_fixed_income": "18000", "fixed_expenses": 9000}, deps
    )

    assert saved.payment_ceiling is None
    assert told == Finances(Decimal(18000), Decimal(9000))
    event = sink(deps).events[-1]
    assert engine(deps).calls == []
    assert event.data["payment_ceiling"] is None
    assert event.data["ceiling_basis"] is None
