"""In-memory test doubles for the application's ports.

Core building blocks:
- InMemoryCheckRepository, InMemoryOptionRepository, InMemoryAwaitingOfferRepository,
  InMemoryRecommendationRepository, InMemoryRollingRecommendationRepository: dict-backed storage
- Clock, Ids: a clock a test sets, and ids numbered in order
- awaiting_offer: an awaiting offer of a given lender and payment
- ASSESSED_BOUNDS, PRIME_SIMULATION, BALLOON_SIMULATION: the captured engine results as the
  adapter parses them
- MORTGAGE_FIXED_SIMULATION, MORTGAGE_PRIME_SIMULATION, MORTGAGE_CHANGING_SIMULATION: the
  engine's prices of three mortgage tracks, the last with a rate change, parsed by the adapter
- reading, readings_of, LEUMI_READINGS: the engine's readings of an offer, built by hand
- FakeLoanEngine: answers with values captured from the real engine (adapters/fixtures/engine),
  overridable per test, and records its calls
- InMemoryCheckEventStore: the per-check event log, stamped by the given clock
- RecordingSink: records stored and live events
- ScriptedChatModel: a chat model that answers with predefined messages in order, streaming each
  one's text in fragments followed by its tool calls, and records what it was given
"""

import copy
import json
from collections.abc import AsyncIterator, Callable, Collection, Mapping, Sequence
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.messages.tool import tool_call_chunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.tools import BaseTool
from pydantic import Field

from loan_agent.adapters.engine_mcp import (
    _figures,
    market_series_of,
    mortgage_plan_of,
    offer_readings_of,
)
from loan_agent.application.mortgage_text import TrackFigures, described_tracks, mortgage_text
from loan_agent.domain.errors import AwaitingOfferNotFoundError, CheckNotFoundError
from loan_agent.domain.models import (
    AwaitingOffer,
    CeilingSource,
    Check,
    Finances,
    LoanCheck,
    LoanRequest,
    MortgageFolder,
    MortgagePlan,
    MortgageTrack,
    NewCheck,
    Option,
    OptionFigures,
    OptionPrice,
    PlanTerms,
    Reading,
    ReadingKind,
    Recommendation,
    RollingCheck,
    RollingPlan,
    RollingRecommendation,
    TakenLoan,
    TrackCheck,
    track_positions,
)
from loan_agent.ports.engine import (
    Bounds,
    EarlyRepayment,
    EngineError,
    EnginePlan,
    MarketSeries,
    OfferReadings,
    OfferTerm,
    PlanRates,
    PrimeMargin,
    ProposedTerm,
    ScenarioFigures,
    Simulation,
    SteppedSchedule,
)
from loan_agent.ports.events import MESSAGE_ASSISTANT, MESSAGE_USER
from loan_agent.ports.repositories import CheckIds, EventTimes, MessageSpan, StoredEvent

PRIME_TRACK = {
    "principal": "80000",
    "term_months": 48,
    "rate_kind": "prime",
    "prime_spread": "1.5",
    "cpi_linked": False,
    "method": "spitzer",
}
# The tools the engine in mcp-server/ lists.
ENGINE_TOOL_NAMES = {
    "assess_affordability",
    "simulate_loan",
    "shortest_comfortable_term",
    "shortest_comfortable_offer_term",
    "propose_term",
    "propose_offer_term",
    "largest_comfortable_loan",
    "suggest_tracks",
    "offer_readings",
    "market_series",
}
COMFORTABLE_OFFER_TERM = OfferTerm(term_months=24, comfortable=True)
PROPOSED_TERM = ProposedTerm(term_months=24, first_payment=Decimal("1750.00"))
ENGINE_FIXTURES = Path(__file__).parent / "adapters" / "fixtures" / "engine"
NOW = datetime(2026, 10, 27, 9, 0, tzinfo=UTC)


def engine_fixture(name: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads((ENGINE_FIXTURES / f"{name}.json").read_text())
    return result


ASSESSED_BOUNDS = Bounds(
    payment_ceiling=Decimal("4700.00"),
    income_share=Decimal("0.30"),
    ceiling_by_income_share=Decimal("6000.00"),
    disposable_share=Decimal("0.50"),
    ceiling_by_disposable_income=Decimal("4700.00"),
    reasons=(
        "variable_income_minimum_counted",
        "ceiling_by_disposable_income",
        "existing_loans_deducted",
    ),
)
PRIME_SIMULATION = Simulation(
    figures=OptionFigures(
        first_payment=Decimal("1887.99"),
        payment_after_grace=None,
        peak_payment=Decimal("1887.99"),
        worst_peak_payment=Decimal("2038.63"),
        worst_start=date(2022, 4, 1),
        worst_end=date(2026, 3, 1),
        total_paid_low=Decimal("90549.92"),
        total_paid_high=Decimal("96665.48"),
        balloon_due=None,
        total_paid=Decimal("90623.31"),
        rate_as_of=date(2026, 10, 26),
        cpi_as_of=date(2026, 9, 1),
        price=OptionPrice(
            rate_today=Decimal("6.25"),
            against_market="below",
            market_rate=Decimal("7.9"),
            market_rate_month=date(2026, 8, 1),
        ),
        until_change=None,
    ),
    structured=engine_fixture("simulate_loan_unlinked_prime"),
)
BALLOON_SIMULATION = Simulation(
    figures=OptionFigures(
        first_payment=Decimal("1273.80"),
        payment_after_grace=None,
        peak_payment=Decimal("1376.53"),
        worst_peak_payment=Decimal("1482.61"),
        worst_start=date(2021, 5, 1),
        worst_end=date(2025, 4, 1),
        total_paid_low=Decimal("91716.73"),
        total_paid_high=Decimal("101326.32"),
        balloon_due=Decimal("32472.96"),
        total_paid=Decimal("96049.73"),
        rate_as_of=date(2026, 10, 26),
        cpi_as_of=date(2026, 9, 1),
        price=OptionPrice(
            rate_today=Decimal("4.9"),
            against_market=None,
            market_rate=Decimal("7.9"),
            market_rate_month=date(2026, 8, 1),
        ),
        until_change=None,
    ),
    structured=engine_fixture("simulate_loan_linked_balloon"),
)


def simulation_fixture(name: str) -> Simulation:
    result = engine_fixture(name)
    return Simulation(figures=_figures(result), structured=result)


MORTGAGE_FIXED_SIMULATION = simulation_fixture("simulate_loan_mortgage_fixed")
MORTGAGE_PRIME_SIMULATION = simulation_fixture("simulate_loan_mortgage_prime")
MORTGAGE_CHANGING_SIMULATION = simulation_fixture("simulate_loan_mortgage_changing")
SAMPLE_FIXED_SIMULATION = simulation_fixture("simulate_loan_sample_fixed")
SAMPLE_PRIME_SIMULATION = simulation_fixture("simulate_loan_sample_prime")
SAMPLE_LINKED_SIMULATION = simulation_fixture("simulate_loan_sample_linked")
SAMPLE_SIMULATIONS = (SAMPLE_FIXED_SIMULATION, SAMPLE_PRIME_SIMULATION, SAMPLE_LINKED_SIMULATION)
# A held mortgage of three made-up tracks, which SAMPLE_SIMULATIONS price in order: the text a
# folder's conversation holds of it, and the tracks a load takes. Each fixed track states the
# first payment its simulation gives, so it loads with no mismatch.
_SAMPLE_LENDER = "בנק לדוגמא"
_SAMPLE_FIGURES = (
    TrackFigures("fixed", Decimal("4.20"), False, Decimal(250000), 168, None, Decimal(1971)),
    TrackFigures("prime", Decimal("-0.50"), False, Decimal(180000), 240),
    TrackFigures(
        "fixed", Decimal("3.10"), True, Decimal(120000), 120, Decimal(14500), Decimal(1307)
    ),
)
MORTGAGE_SAMPLE = mortgage_text(_SAMPLE_LENDER, _SAMPLE_FIGURES)
SAMPLE_TRACKS = described_tracks(_SAMPLE_LENDER, _SAMPLE_FIGURES)


def reading(
    kind: ReadingKind,
    rate: str,
    first_payment: str,
    total_rate: str,
    principal: str,
    term: int,
    *,
    interest_only: bool = False,
) -> Reading:
    """A reading as the engine prices it: prime readings carry the spread, fixed ones the rate,
    and an interest-only one is a balloon on the whole principal."""
    prime = kind in ("prime_margin", "prime_total")
    return Reading(
        kind=kind,
        track={
            "principal": principal,
            "term_months": term,
            "rate_kind": "prime" if prime else "fixed",
            "annual_rate": None if prime else rate,
            "prime_spread": rate if prime else None,
            "cpi_linked": kind == "fixed_linked",
            "method": "balloon" if interest_only else "spitzer",
            "balloon_amount": principal if interest_only else "0",
        },
        first_payment=Decimal(first_payment),
        total_rate=Decimal(total_rate),
        approximate=False,
    )


def readings_of(*readings: Reading, payment_rate: str | None = None) -> OfferReadings:
    return OfferReadings(
        prime=Decimal("4.75"),
        rate_as_of=date(2026, 11, 15),
        payment_rate=None if payment_rate is None else Decimal(payment_rate),
        readings=readings,
    )


# Leumi's "prime plus 6", 45,000 over 60 months at 972 a month.
LEUMI_READINGS = readings_of(
    reading("prime_margin", "6", "972.81", "10.75", "45000", 60),
    reading("prime_total", "1.25", "869.98", "6", "45000", 60),
    reading("fixed_unlinked", "6", "869.98", "6", "45000", 60),
    reading("fixed_linked", "6", "871.41", "6", "45000", 60),
    payment_rate="5.91",
)


class Clock:
    def __init__(self, value: datetime = NOW) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value


class Ids:
    def __init__(self, prefix: str = "id") -> None:
        self._prefix = prefix
        self._count = 0

    def __call__(self) -> str:
        self._count += 1
        return f"{self._prefix}-{self._count}"


def new_check(
    check_id: str,
    user_id: str,
    at: datetime,
    ceiling: Decimal | None = None,
    source: CeilingSource | None = None,
) -> NewCheck:
    return NewCheck(
        id=check_id,
        user_id=user_id,
        created_at=at,
        payment_ceiling=ceiling,
        ceiling_source=source,
    )


def loan_check(
    check_id: str,
    user_id: str,
    at: datetime,
    loan: LoanRequest,
    term_months: int | None = None,
    ceiling: Decimal | None = None,
    source: CeilingSource | None = None,
) -> LoanCheck:
    return replace(
        new_check(check_id, user_id, at, ceiling, source).with_loan(loan),
        term_months=term_months,
    )


def track_seed(check_id: str, user_id: str, at: datetime) -> LoanCheck:
    """The check of a mortgage track before its folder's plan records it, which makes it a
    track."""
    return loan_check(check_id, user_id, at, LoanRequest(None, Decimal(100000), mortgage=True))


def loan_of(check: Check) -> LoanRequest | None:
    """The loan check holds; None for a check with none."""
    return check.loan if isinstance(check, LoanCheck) else None


def lender_of(check: Check) -> str | None:
    assert isinstance(check, MortgageFolder), f"check {check.id} is no folder"
    return check.lender


def folder_of(check: Check) -> str | None:
    """The folder check's track sits in; None for a check that is no track."""
    return check.folder_id if isinstance(check, TrackCheck) else None


def is_folder(check: Check) -> bool:
    return isinstance(check, MortgageFolder)


class InMemoryFinancesRepository:
    def __init__(self) -> None:
        self.rows: dict[str, Finances] = {}

    async def get(self, user_id: str) -> Finances:
        return self.rows.get(user_id, Finances())

    async def set(self, user_id: str, finances: Finances) -> None:
        self.rows[user_id] = finances


class InMemoryCheckRepository:
    """Keeps checks by id in place of the checks table. clone copies options, awaiting offers and
    the recommendation only when option_store, awaiting_store and recommendation_store are set."""

    def __init__(self) -> None:
        self.rows: dict[str, Check] = {}
        self.event_store: InMemoryCheckEventStore | None = None
        self.option_store: InMemoryOptionRepository | None = None
        self.awaiting_store: InMemoryAwaitingOfferRepository | None = None
        self.recommendation_store: InMemoryRecommendationRepository | None = None
        self.plan_store: InMemoryMortgagePlanRepository | None = None

    async def add(self, check: Check) -> None:
        self.rows[check.id] = check

    async def get(self, user_id: str, check_id: str) -> Check:
        check = self.rows.get(check_id)
        if check is None or check.user_id != user_id:
            raise CheckNotFoundError(check_id)
        return check

    async def list(self, user_id: str) -> list[Check]:
        mine = [check for check in self.rows.values() if check.user_id == user_id]
        return sorted(mine, key=lambda check: check.created_at, reverse=True)

    async def delete(self, check_id: str, kept_type: str, kept_since: datetime) -> None:
        """Options, awaiting offers and recommendations stay in their fakes, where nothing reaches
        them without the check; the Postgres tests prove they go."""
        check = self.rows.pop(check_id)
        assert self.event_store is not None
        self.event_store.forget(check, kept_type, kept_since)
        if self.plan_store is not None:
            self.plan_store.forget(check_id)

    async def set_loan(self, check_id: str, loan: LoanRequest) -> None:
        row = self.rows[check_id]
        assert not isinstance(row, RollingCheck), f"check {check_id} is a rolling check"
        self.rows[check_id] = (
            row.with_loan(loan) if isinstance(row, NewCheck) else replace(row, loan=loan)
        )

    async def set_term(self, check_id: str, term_months: int) -> None:
        self.rows[check_id] = replace(self.rows[check_id], term_months=term_months)

    async def set_ceiling(self, check_id: str, ceiling: Decimal, source: CeilingSource) -> None:
        self.rows[check_id] = replace(
            self.rows[check_id], payment_ceiling=ceiling, ceiling_source=source
        )

    async def set_rolling(self, check_id: str, plan: RollingPlan, purpose: str | None) -> None:
        if check_id not in self.rows:
            raise CheckNotFoundError(check_id)
        row = self.rows[check_id]
        assert isinstance(row, NewCheck | RollingCheck), f"check {check_id} is not new"
        self.rows[check_id] = (
            row.as_rolling(plan, purpose)
            if isinstance(row, NewCheck)
            else replace(row, plan=plan, purpose=purpose)
        )

    async def set_folder(self, check_id: str) -> None:
        if check_id not in self.rows:
            raise CheckNotFoundError(check_id)
        row = self.rows[check_id]
        assert isinstance(row, NewCheck), f"check {check_id} is not new"
        self.rows[check_id] = row.as_folder()

    async def set_folder_lender(self, check_id: str, lender: str) -> None:
        self.rows[check_id] = replace(self.rows[check_id], lender=lender)

    async def archive(self, check_id: str, at: datetime) -> None:
        if check_id not in self.rows:
            raise CheckNotFoundError(check_id)
        self.rows[check_id] = replace(self.rows[check_id], archived_at=at)

    async def restore(self, check_id: str) -> None:
        self.rows[check_id] = replace(self.rows[check_id], archived_at=None)

    async def clone(self, source_id: str, clone: Check, left_out: Collection[str]) -> None:
        if isinstance(clone, RollingCheck):
            raise NotImplementedError(f"rolling check {source_id} is not cloned")
        self.rows[clone.id] = clone
        if self.option_store is not None:
            self.option_store.rows[clone.id] = [
                replace(option, check_id=clone.id)
                for option in self.option_store.rows.get(source_id, [])
            ]
        if self.awaiting_store is not None:
            self.awaiting_store.rows[clone.id] = [
                replace(offer, check_id=clone.id)
                for offer in self.awaiting_store.rows.get(source_id, [])
            ]
        if self.recommendation_store is not None:
            recommendation = self.recommendation_store.rows.get(source_id)
            if recommendation is not None:
                self.recommendation_store.rows[clone.id] = replace(
                    recommendation, check_id=clone.id
                )
        assert self.event_store is not None
        self.event_store.copy(source_id, clone.id, left_out)


class InMemoryMortgagePlanRepository:
    """Keeps each folder's plan in place of the mortgage_plans and mortgage_tracks tables, and
    drops what a deleted check held, as checks tells it."""

    def __init__(self, checks: InMemoryCheckRepository) -> None:
        # Key: the folder's check id.
        self.rows: dict[str, MortgagePlan] = {}
        checks.plan_store = self
        self._checks = checks

    async def of_folder(self, folder_id: str) -> MortgagePlan | None:
        return self.rows.get(folder_id)

    async def track(self, check_id: str) -> MortgageTrack | None:
        for plan in self.rows.values():
            for track in plan.tracks:
                if track.check_id == check_id:
                    return track
        return None

    async def load(
        self,
        folder_id: str,
        plan_id: str,
        terms: PlanTerms,
        at: datetime,
        tracks: Sequence[tuple[str, str | None]],
    ) -> None:
        assert tracks, "a load records at least one track"
        plan = self.rows.get(folder_id)
        if plan is None or not plan.tracks:
            plan = MortgagePlan(plan_id, folder_id, terms, at, ())
        positions = track_positions(
            plan.tracks[-1].position if plan.tracks else 0, [name for _, name in tracks]
        )
        added = [
            MortgageTrack(check_id, position, name)
            for (check_id, name), position in zip(tracks, positions, strict=True)
        ]
        placed = sorted([*plan.tracks, *added], key=lambda track: track.position)
        self.rows[folder_id] = replace(plan, tracks=tuple(placed))
        for check_id, _ in tracks:
            row = self._checks.rows[check_id]
            assert type(row) is LoanCheck, f"check {check_id} is not a loan's check"
            self._checks.rows[check_id] = row.as_track(folder_id)

    async def set_ceiling(self, folder_id: str, ceiling: Decimal) -> None:
        plan = self.rows[folder_id]
        self.rows[folder_id] = replace(plan, terms=replace(plan.terms, payment_ceiling=ceiling))

    def forget(self, check_id: str) -> None:
        """Drops the deleted check's track, or the plan of a deleted folder."""
        self.rows.pop(check_id, None)
        for folder_id, plan in self.rows.items():
            kept = tuple(track for track in plan.tracks if track.check_id != check_id)
            self.rows[folder_id] = replace(plan, tracks=kept)


class InMemoryOptionRepository:
    """Keeps each check's options in the order they were added."""

    def __init__(self) -> None:
        self.rows: dict[str, list[Option]] = {}

    async def add(self, option: Option) -> None:
        self.rows.setdefault(option.check_id, []).append(option)

    async def replace(self, option: Option) -> None:
        options = self.rows[option.check_id]
        (index,) = [i for i, kept in enumerate(options) if kept.id == option.id]
        options[index] = option

    async def list(self, check_id: str) -> list[Option]:
        return list(self.rows.get(check_id, []))

    async def get(self, check_id: str, option_id: str) -> Option:
        for option in self.rows.get(check_id, []):
            if option.id == option_id:
                return option
        raise KeyError(option_id)

    async def remove(self, check_id: str, option_ids: Collection[str]) -> None:
        self.rows[check_id] = [o for o in self.rows[check_id] if o.id not in option_ids]


class InMemoryAwaitingOfferRepository:
    """Keeps each check's offers in the order they were first saved."""

    def __init__(self) -> None:
        self.rows: dict[str, list[AwaitingOffer]] = {}

    async def save(self, offer: AwaitingOffer) -> None:
        offers = self.rows.setdefault(offer.check_id, [])
        held = [i for i, kept in enumerate(offers) if kept.id == offer.id]
        if held:
            (index,) = held
            offers[index] = offer
        else:
            offers.append(offer)

    async def list(self, check_id: str) -> list[AwaitingOffer]:
        return list(self.rows.get(check_id, []))

    async def get(self, check_id: str, awaiting_id: str) -> AwaitingOffer:
        for offer in self.rows.get(check_id, []):
            if offer.id == awaiting_id:
                return offer
        raise AwaitingOfferNotFoundError(check_id, awaiting_id)

    async def remove(self, check_id: str, awaiting_id: str) -> None:
        self.rows[check_id] = [o for o in self.rows[check_id] if o.id != awaiting_id]


def awaiting_offer(
    check_id: str,
    awaiting_id: str,
    lender: str,
    monthly_payment: Decimal | None,
    amount: Decimal = Decimal(45000),
) -> AwaitingOffer:
    """An offer over 60 months whose words name no type, read from a stated 5.83%; quoted for
    45,000 unless amount says otherwise."""
    return AwaitingOffer(
        id=awaiting_id,
        check_id=check_id,
        lender=lender,
        amount=amount,
        term_months=60,
        max_term_months=None,
        stated_rate=Decimal("5.83"),
        monthly_payment=monthly_payment,
        payment_rate=None,
        type_words=(),
        readings=(reading("fixed_unlinked", "5.83", "867.30", "5.83", str(amount), 60),),
        likely=None,
        prime=Decimal("4.75"),
        rate_as_of=date(2026, 10, 20),
        created_at=NOW,
    )


class InMemoryRecommendationRepository:
    """Keeps one recommendation per check, the one saved last."""

    def __init__(self) -> None:
        self.rows: dict[str, Recommendation] = {}

    async def save(self, recommendation: Recommendation) -> None:
        self.rows[recommendation.check_id] = recommendation

    async def latest(self, check_id: str) -> Recommendation | None:
        return self.rows.get(check_id)

    async def remove(self, check_id: str) -> None:
        self.rows.pop(check_id, None)


class InMemoryTakenLoanRepository:
    """Keeps one taken loan per check, the one saved last."""

    def __init__(self) -> None:
        self.rows: dict[str, TakenLoan] = {}

    async def save(self, taken: TakenLoan) -> None:
        self.rows[taken.check_id] = taken

    async def of_check(self, check_id: str) -> TakenLoan | None:
        return self.rows.get(check_id)

    async def confirmed(self, check_ids: Collection[str]) -> dict[str, TakenLoan]:
        return {
            check_id: taken
            for check_id, taken in self.rows.items()
            if check_id in check_ids and taken.confirmed
        }

    async def remove(self, check_id: str) -> None:
        self.rows.pop(check_id, None)


class InMemoryRollingRecommendationRepository:
    """Keeps one recommendation per rolling check, the one saved last."""

    def __init__(self) -> None:
        self.rows: dict[str, RollingRecommendation] = {}

    async def save(self, recommendation: RollingRecommendation) -> None:
        self.rows[recommendation.check_id] = recommendation

    async def latest(self, check_id: str) -> RollingRecommendation | None:
        return self.rows.get(check_id)

    async def remove(self, check_id: str) -> None:
        self.rows.pop(check_id, None)


class InMemoryCheckEventStore:
    """Keeps each check's event log, stamped by the given clock. count_since also counts the kept
    times of a deleted check's events and leaves out the events a clone copied from its source."""

    def __init__(self, checks: InMemoryCheckRepository, clock: Callable[[], datetime]) -> None:
        self._checks = checks
        self._clock = clock
        self.rows: dict[str, list[StoredEvent]] = {}
        checks.event_store = self
        # Key: person and event type. Value: the kept times of a deleted check's events.
        self._kept: dict[tuple[str, str], list[datetime]] = {}
        # Key: id of a check cloned from another. Value: how many of its first events are copies.
        self._copied: dict[str, int] = {}

    def copy(self, source_id: str, target_id: str, left_out: Collection[str]) -> None:
        kept = [event for event in self.rows.get(source_id, []) if event.type not in left_out]
        self.rows[target_id] = [replace(event, seq=seq) for seq, event in enumerate(kept, 1)]
        self._copied[target_id] = len(kept)

    async def append(self, check_id: str, type: str, data: Mapping[str, object]) -> StoredEvent:
        if check_id not in self._checks.rows:
            raise CheckNotFoundError(check_id)
        log = self.rows.setdefault(check_id, [])
        log.append(StoredEvent(len(log) + 1, type, data, self._clock()))
        return log[-1]

    async def list(self, check_id: str, after_seq: int) -> list[StoredEvent]:
        return [event for event in self.rows.get(check_id, []) if event.seq > after_seq]

    async def count_since(self, user_id: str, type: str, since: datetime) -> tuple[int, EventTimes]:
        times = sorted(
            event.created_at
            for check_id, log in self.rows.items()
            if self._checks.rows[check_id].user_id == user_id
            for event in log
            if event.type == type
            and event.created_at > since
            and event.seq > self._copied.get(check_id, 0)
        )
        kept = [time for time in self._kept.get((user_id, type), []) if time > since]
        times = sorted(times + kept)
        return len(times), times

    def forget(self, check: Check, kept_type: str, kept_since: datetime) -> None:
        copied = self._copied.pop(check.id, 0)
        self._kept[(check.user_id, kept_type)] = [
            *self._kept.get((check.user_id, kept_type), []),
            *(
                event.created_at
                for event in self.rows.pop(check.id, [])
                if event.type == kept_type and event.created_at > kept_since and event.seq > copied
            ),
        ]

    async def message_spans(self, user_id: str) -> dict[str, MessageSpan]:
        spans = {}
        for check_id, log in self.rows.items():
            sent = [event.created_at for event in log if event.type == MESSAGE_USER]
            if self._checks.rows[check_id].user_id == user_id and sent:
                said = [event.created_at for event in log if event.type == MESSAGE_ASSISTANT]
                spans[check_id] = MessageSpan(min(sent), max(sent + said))
        return spans

    async def checks_whose_latest(self, type: str, data: Mapping[str, object]) -> CheckIds:
        latest = {}
        for check_id, log in self.rows.items():
            of_type = [event for event in log if event.type == type]
            if of_type:
                latest[check_id] = of_type[-1].data
        return sorted(check_id for check_id, found in latest.items() if found == data)


def _kind(mortgage: bool) -> dict[str, bool]:
    """The mark a call for a mortgage carries; a consumer loan's call carries none, as the engine
    defaults it."""
    return {"mortgage": True} if mortgage else {}


@dataclass
class FakeLoanEngine:
    """Answers in place of the loan engine and records every call in calls.

    simulations are answered in order, an EngineError among them raised in its turn; pricing, when
    set, answers every simulation from its loan instead;
    simulate_error, suggest_error, assess_error and market_error, when set, are raised instead;
    scenarios are answered in order, or scenario_error raised when set; prime_steps are answered
    in order, and so are early_repayments, an EngineError among them raised; suggest answers the
    captured tracks at the principal and term asked for; market_series answers from the captured
    engine result.
    comfortable_terms and largest_loans answer the ceiling searches, None meaning nothing fits;
    offer_terms answers offer_term, or offer_term_error is raised when set; proposed answers the
    offer first-payment search; bounds answers assess. offer_readings answers readings, captured
    from the engine for 45,000 over 60 months at a payment of 969, or raises readings_error when
    it is set."""

    bounds: Bounds = ASSESSED_BOUNDS
    simulations: list[Simulation | EngineError] = field(default_factory=list)
    pricing: Callable[[Mapping[str, object]], Simulation] | None = None
    simulate_error: EngineError | None = None
    suggest_error: EngineError | None = None
    assess_error: EngineError | None = None
    market_error: EngineError | None = None
    prime_margin: PrimeMargin | None = None
    prime_margin_error: EngineError | None = None
    scenarios: list[ScenarioFigures] = field(default_factory=list)
    prime_steps: list[SteppedSchedule] = field(default_factory=list)
    early_repayments: list[EarlyRepayment | EngineError] = field(default_factory=list)
    scenario_error: EngineError | None = None
    offer_terms: OfferTerm = COMFORTABLE_OFFER_TERM
    offer_term_error: EngineError | None = None
    proposed: ProposedTerm = PROPOSED_TERM
    plan: EnginePlan = field(
        default_factory=lambda: mortgage_plan_of(engine_fixture("plan_mortgage"))
    )
    plan_error: EngineError | None = None
    comfortable_terms: int | None = 24
    largest_loans: Decimal | None = Decimal("90000.00")
    readings: OfferReadings = field(
        default_factory=lambda: offer_readings_of(engine_fixture("offer_readings"))
    )
    readings_error: EngineError | None = None
    calls: list[tuple[str, Mapping[str, object]]] = field(default_factory=list)

    async def assess(self, profile: Mapping[str, object]) -> Bounds:
        self.calls.append(("assess", profile))
        if self.assess_error is not None:
            raise self.assess_error
        return self.bounds

    async def simulate(self, loan: Mapping[str, object]) -> Simulation:
        self.calls.append(("simulate", loan))
        if self.simulate_error is not None:
            raise self.simulate_error
        if self.pricing is not None:
            return self.pricing(loan)
        answer = self.simulations.pop(0)
        if isinstance(answer, EngineError):
            raise answer
        return answer

    async def suggest(
        self, principal: Decimal, term_months: int, *, mortgage: bool
    ) -> list[Mapping[str, object]]:
        self.calls.append(
            ("suggest", {"principal": principal, "term_months": term_months, **_kind(mortgage)})
        )
        if self.suggest_error is not None:
            raise self.suggest_error
        tracks: list[Mapping[str, object]] = engine_fixture("suggest_tracks")["tracks"]
        if mortgage:
            # A mortgage's examples are the fixed tracks, unlinked and linked.
            tracks = [track for track in tracks if track["rate_kind"] == "fixed"]
        return [
            {**track, "principal": str(principal), "term_months": term_months, **_kind(mortgage)}
            for track in tracks
        ]

    async def offer_term(self, track: Mapping[str, object], payment_ceiling: Decimal) -> OfferTerm:
        self.calls.append(("offer_term", {"track": track, "payment_ceiling": payment_ceiling}))
        if self.offer_term_error is not None:
            raise self.offer_term_error
        return self.offer_terms

    async def propose_offer_term(
        self, track: Mapping[str, object], payment_limit: Decimal
    ) -> ProposedTerm:
        self.calls.append(("propose_offer_term", {"track": track, "payment_limit": payment_limit}))
        return self.proposed

    async def plan_mortgage(
        self,
        principal: Decimal,
        prime_share: Decimal,
        *,
        term_months: int | None,
        payment_ceiling: Decimal | None,
        rates: PlanRates | None = None,
    ) -> EnginePlan:
        asked: dict[str, object] = {
            "principal": principal,
            "prime_share": prime_share,
            "term_months": term_months,
            "payment_ceiling": payment_ceiling,
        }
        if rates is not None:
            asked["rates"] = rates
        self.calls.append(("plan_mortgage", asked))
        if self.plan_error is not None:
            raise self.plan_error
        return self.plan

    async def comfortable_term(
        self, principal: Decimal, payment_ceiling: Decimal, *, any_track: bool, mortgage: bool
    ) -> int | None:
        self.calls.append(
            (
                "comfortable_term",
                {
                    "principal": principal,
                    "payment_ceiling": payment_ceiling,
                    "any_track": any_track,
                    **_kind(mortgage),
                },
            )
        )
        return self.comfortable_terms

    async def largest_loan(
        self, payment_ceiling: Decimal, term_months: int, *, mortgage: bool
    ) -> Decimal | None:
        self.calls.append(
            (
                "largest_loan",
                {"payment_ceiling": payment_ceiling, "term_months": term_months, **_kind(mortgage)},
            )
        )
        return self.largest_loans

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
        self.calls.append(
            (
                "offer_readings",
                {
                    "principal": principal,
                    "term_months": term_months,
                    "stated_rate": stated_rate,
                    "monthly_payment": monthly_payment,
                    "prime_total": prime_total,
                    **_kind(mortgage),
                    # Carried only when set, as mortgage is.
                    **({"interest_only": True} if interest_only else {}),
                },
            )
        )
        if self.readings_error is not None:
            raise self.readings_error
        return self.readings

    async def simulate_scenario(
        self, loan: Mapping[str, object], scenario: Mapping[str, object]
    ) -> ScenarioFigures:
        self.calls.append(("simulate_scenario", {"loan": loan, "scenario": scenario}))
        if self.scenario_error is not None:
            raise self.scenario_error
        return self.scenarios.pop(0)

    async def simulate_prime_steps(
        self, loan: Mapping[str, object], steps: Sequence[tuple[int, Decimal]]
    ) -> SteppedSchedule:
        self.calls.append(("simulate_prime_steps", {"loan": loan, "steps": list(steps)}))
        return self.prime_steps.pop(0)

    async def simulate_early_repayment(
        self, track: Mapping[str, object], payments_made: int, amount: Decimal
    ) -> EarlyRepayment:
        asked = {"track": track, "payments_made": payments_made, "amount": amount}
        self.calls.append(("simulate_early_repayment", asked))
        answer = self.early_repayments.pop(0)
        if isinstance(answer, EngineError):
            raise answer
        return answer

    async def market_series(self, months: int) -> MarketSeries:
        self.calls.append(("market_series", {"months": months}))
        if self.market_error is not None:
            raise self.market_error
        return replace(
            market_series_of(engine_fixture("market_series")),
            mortgage_prime_margin=self.prime_margin,
        )

    async def set_mortgage_prime_margin(self, entered: PrimeMargin) -> PrimeMargin | None:
        self.calls.append(("set_mortgage_prime_margin", {"entered": entered}))
        if self.prime_margin_error is not None:
            raise self.prime_margin_error
        previous, self.prime_margin = self.prime_margin, entered
        return previous


@dataclass
class InMemoryReminderLog:
    sent_on: date | None = None

    async def last_sent(self) -> date | None:
        return self.sent_on

    async def record(self, day: date) -> None:
        self.sent_on = day


@dataclass(frozen=True)
class SentMail:
    to: tuple[str, ...]
    subject: str
    body: str


@dataclass
class RecordingMailer:
    """Keeps what it was asked to send; error, when set, is raised instead."""

    sent: list[SentMail] = field(default_factory=list)
    error: Exception | None = None

    async def send(self, to: Sequence[str], subject: str, body: str) -> None:
        if self.error is not None:
            raise self.error
        self.sent.append(SentMail(tuple(to), subject, body))


class FakeTextReader:
    """The TextReader port: answers the readings given, in order, and keeps the texts it read."""

    def __init__(self, *readings: Mapping[str, object] | Exception) -> None:
        self.readings = list(readings)
        self.read_texts: list[tuple[str, str, str]] = []

    async def read(self, text: str, *, check_id: str, user_id: str) -> Mapping[str, object]:
        self.read_texts.append((text, check_id, user_id))
        reading = self.readings.pop(0)
        if isinstance(reading, Exception):
            raise reading
        return reading


class SnapshotTransaction:
    """The Transaction port over in-memory fakes: a block that raises puts every given fake back
    as it was when the block opened, and a block inside another joins it."""

    def __init__(self, *fakes: object) -> None:
        self._fakes = fakes
        self._open: ContextVar[bool] = ContextVar("snapshot_open", default=False)

    @property
    def is_open(self) -> bool:
        """Whether this task is inside a block."""
        return self._open.get()

    @asynccontextmanager
    async def __call__(self) -> AsyncIterator[None]:
        if self._open.get():
            yield
            return
        # The fakes hold one another, so each stays itself in the copies of the others.
        kept = {id(fake): fake for fake in self._fakes}
        before = [copy.deepcopy(vars(fake), kept) for fake in self._fakes]
        opened = self._open.set(True)
        try:
            yield
        except BaseException:
            for fake, state in zip(self._fakes, before, strict=True):
                vars(fake).clear()
                vars(fake).update(state)
            raise
        finally:
            self._open.reset(opened)


@dataclass(frozen=True)
class RecordedEvent:
    check_id: str
    type: str
    data: Mapping[str, object]


class RecordingSink:
    """Records the events emitted for storing in events and the live-only ones in live."""

    def __init__(self) -> None:
        self.events: list[RecordedEvent] = []
        self.live: list[RecordedEvent] = []

    async def emit(self, check_id: str, type: str, data: Mapping[str, object]) -> None:
        self.events.append(RecordedEvent(check_id, type, data))

    async def publish_live(self, check_id: str, type: str, data: Mapping[str, object]) -> None:
        self.live.append(RecordedEvent(check_id, type, data))

    async def latest(self, check_id: str, type: str) -> Mapping[str, object] | None:
        of_type = await self.all_of(check_id, type)
        return of_type[-1] if of_type else None

    async def all_of(self, check_id: str, type: str) -> list[Mapping[str, object]]:
        return [e.data for e in self.events if e.check_id == check_id and e.type == type]

    async def since(self, check_id: str, type: str, after: str) -> list[Mapping[str, object]]:
        events = [e for e in self.events if e.check_id == check_id]
        start = max((i for i, event in enumerate(events) if event.type == after), default=-1)
        return [event.data for event in events[start + 1 :] if event.type == type]


class ScriptedChatModel(BaseChatModel):
    """replies are answered in order, one per model call; received holds the messages of each call,
    tool_choices the tool each was bound to choose, tools every tool a bind_tools offered, and
    offered the names of the tools each call was offered. A call raises the next of errors, while
    any is left, in place of answering."""

    replies: list[AIMessage]
    errors: list[Exception] = Field(default_factory=list)
    received: list[list[BaseMessage]] = Field(default_factory=list)
    tools: list[Any] = Field(default_factory=list)
    offered: list[list[str]] = Field(default_factory=list)
    tool_choices: list[str | None] = Field(default_factory=list)
    """The tool each call was bound to choose; None for a free choice, as for an unbound call."""

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        # A structured-output call binds its schema as a plain dict, which is no tool of the graph.
        graph_tools = [tool for tool in tools if isinstance(tool, BaseTool)]
        known = {tool.name for tool in self.tools}
        self.tools += [tool for tool in graph_tools if tool.name not in known]
        if len(graph_tools) != len(tools):
            return self.bind(tool_choice=kwargs.get("tool_choice"))
        return self.bind(
            tool_choice=kwargs.get("tool_choice"), offered=[tool.name for tool in graph_tools]
        )

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        reply = self._next_reply(messages, kwargs)
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def _next_reply(self, messages: list[BaseMessage], kwargs: dict[str, Any]) -> AIMessage:
        """The next scripted reply; a script that answers a forced call with another tool, or
        calls a tool the call was not offered, is a broken test, since a provider never lets the
        model do that."""
        self.received.append(list(messages))
        choice = kwargs.get("tool_choice")
        self.tool_choices.append(choice)
        offered = kwargs.get("offered")
        self.offered.append([] if offered is None else offered)
        if self.errors:
            raise self.errors.pop(0)
        reply = self.replies.pop(0)
        if offered is not None:
            unknown = [call["name"] for call in reply.tool_calls if call["name"] not in offered]
            if unknown:
                raise AssertionError(f"the call was not offered {unknown}; the script calls them")
        if choice is not None and [call["name"] for call in reply.tool_calls] != [choice]:
            raise AssertionError(f"the call was bound to {choice}; the script answers {reply}")
        return reply

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return self._generate(messages, stop, **kwargs)

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        reply = self._next_reply(messages, kwargs)
        chunks = [AIMessageChunk(content=piece, id=reply.id) for piece in _fragments(reply.text)]
        chunks.append(
            AIMessageChunk(
                content="",
                id=reply.id,
                tool_call_chunks=[
                    tool_call_chunk(
                        name=call["name"], args=json.dumps(call["args"]), id=call["id"], index=index
                    )
                    for index, call in enumerate(reply.tool_calls)
                ],
            )
        )
        for chunk in chunks:
            yield ChatGenerationChunk(message=chunk)


def _fragments(text: str, size: int = 4) -> list[str]:
    return [text[start : start + size] for start in range(0, len(text), size)]
