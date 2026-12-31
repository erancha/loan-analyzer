"""Persistence ports: what the application needs to keep and read back.

- CheckRepository, OptionRepository, AwaitingOfferRepository, RecommendationRepository,
  RollingRecommendationRepository, TakenLoanRepository: a check and what it produced
- MortgagePlanRepository: the plan a mortgage folder holds, with its tracks
- CheckEventStore: the per-check event log, also the source of the per-person message count
- StoredEvent: one logged event as read back

Every method that takes a user id answers only for that person's rows.
"""

from collections.abc import Collection, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol, runtime_checkable

from loan_agent.domain.models import (
    AwaitingOffer,
    CeilingSource,
    Check,
    Finances,
    LoanRequest,
    MortgagePlan,
    MortgageTrack,
    Option,
    PlanTerms,
    Recommendation,
    RollingPlan,
    RollingRecommendation,
    TakenLoan,
)

# Aliases: a list method in a class body shadows the builtin for the annotations after it.
EventTimes = list[datetime]
"""Creation times in ascending order."""
CheckIds = list[str]


@dataclass(frozen=True)
class MessageSpan:
    """When a check's conversation began and when it last moved."""

    first_at: datetime
    """The person's first message."""
    last_at: datetime
    """The latest message, the person's or the assistant's."""


@dataclass(frozen=True)
class StoredEvent:
    seq: int
    """1-based, gapless within one check."""
    type: str
    data: Mapping[str, object]
    created_at: datetime


@runtime_checkable
class CheckRepository(Protocol):
    async def add(self, check: Check) -> None: ...

    async def get(self, user_id: str, check_id: str) -> Check:
        """Raises CheckNotFoundError for an unknown id and for another person's check."""
        ...

    async def list(self, user_id: str) -> list[Check]:
        """Newest first."""
        ...

    async def delete(self, check_id: str, kept_type: str, kept_since: datetime) -> None:
        """Deletes the check, its options, its awaiting offers, its recommendation and its events
        together, and with them its row among a mortgage plan's tracks, or for a folder its plan.
        Only the person and the time of its kept_type events after kept_since stay, for
        count_since; they go at a later delete that finds them older than its own kept_since."""
        ...

    async def set_loan(self, check_id: str, loan: LoanRequest) -> None: ...

    async def set_term(self, check_id: str, term_months: int) -> None: ...

    async def set_ceiling(self, check_id: str, ceiling: Decimal, source: CeilingSource) -> None: ...

    async def set_rolling(self, check_id: str, plan: RollingPlan, purpose: str | None) -> None:
        """Makes a new check a rolling one, or replaces a rolling check's plan and goal; either
        way the check keeps its ceiling."""
        ...

    async def set_folder(self, check_id: str) -> None:
        """Marks the check a mortgage folder; it stays one."""
        ...

    async def set_folder_lender(self, check_id: str, lender: str) -> None:
        """Names the one bank the folder's tracks come from; it stays named."""
        ...

    async def archive(self, check_id: str, at: datetime) -> None: ...

    async def restore(self, check_id: str) -> None:
        """Reopens an archived check."""
        ...

    async def clone(self, source_id: str, clone: Check, left_out: Collection[str]) -> None:
        """Adds the clone, which carries the loan, term, ceiling, folder mark and
        folder lender it starts with, and copies of the source's options, awaiting offers,
        recommendation and events, all in one transaction. Option and awaiting offer ids stay as
        they are, since the conversation names them. Events of the left_out types are not copied;
        the copies keep their times and data, are numbered from 1, and never count in
        count_since. Raises NotImplementedError for a rolling check, which is not cloned."""
        ...


@runtime_checkable
class FinancesRepository(Protocol):
    """A person's finances, one pair of figures per person, shared by all their checks."""

    async def get(self, user_id: str) -> Finances:
        """The figures told so far; empty Finances for a person who told none."""
        ...

    async def set(self, user_id: str, finances: Finances) -> None: ...


@runtime_checkable
class OptionRepository(Protocol):
    async def add(self, option: Option) -> None: ...

    async def replace(self, option: Option) -> None:
        """Replaces the check's option of the same id; raises KeyError when it has none."""
        ...

    async def list(self, check_id: str) -> list[Option]:
        """Oldest first."""
        ...

    async def get(self, check_id: str, option_id: str) -> Option:
        """Raises KeyError for an option the check does not have."""
        ...

    async def remove(self, check_id: str, option_ids: Collection[str]) -> None: ...


@runtime_checkable
class AwaitingOfferRepository(Protocol):
    async def save(self, offer: AwaitingOffer) -> None:
        """Adds the offer, or replaces the check's offer of the same id, which keeps its place in
        list."""
        ...

    async def list(self, check_id: str) -> list[AwaitingOffer]:
        """Oldest first."""
        ...

    async def get(self, check_id: str, awaiting_id: str) -> AwaitingOffer:
        """Raises AwaitingOfferNotFoundError for an offer the check does not hold."""
        ...

    async def remove(self, check_id: str, awaiting_id: str) -> None: ...


@runtime_checkable
class RecommendationRepository(Protocol):
    async def save(self, recommendation: Recommendation) -> None:
        """Replaces the check's previous recommendation."""
        ...

    async def latest(self, check_id: str) -> Recommendation | None: ...

    async def remove(self, check_id: str) -> None:
        """Leaves the check with no recommendation; a check that has none is left as it is."""
        ...


@runtime_checkable
class RollingRecommendationRepository(Protocol):
    """The recommendation of a rolling check, in place of a loan's Recommendation."""

    async def save(self, recommendation: RollingRecommendation) -> None:
        """Replaces the check's previous recommendation."""
        ...

    async def latest(self, check_id: str) -> RollingRecommendation | None: ...

    async def remove(self, check_id: str) -> None:
        """Leaves the check with no recommendation; a check that has none is left as it is."""
        ...


@runtime_checkable
class TakenLoanRepository(Protocol):
    """The loan a check's person reported taking, one per check. A clone starts without one."""

    async def save(self, taken: TakenLoan) -> None:
        """Replaces the check's previous report."""
        ...

    async def of_check(self, check_id: str) -> TakenLoan | None: ...

    async def confirmed(self, check_ids: Collection[str]) -> dict[str, TakenLoan]:
        """The confirmed taken loan of each of the checks that holds one, by check id."""
        ...

    async def remove(self, check_id: str) -> None:
        """Leaves the check with no report; a check that has none is left as it is."""
        ...


@runtime_checkable
class CheckEventStore(Protocol):
    async def append(self, check_id: str, type: str, data: Mapping[str, object]) -> StoredEvent:
        """Returns the event as stored, with its sequence number within the check and its
        time."""
        ...

    async def list(self, check_id: str, after_seq: int) -> list[StoredEvent]: ...

    async def count_since(self, user_id: str, type: str, since: datetime) -> tuple[int, EventTimes]:
        """How many events of this type the person logged strictly after the given time, across
        all their checks, deleted ones included, with their times in ascending order."""
        ...

    async def message_spans(self, user_id: str) -> dict[str, MessageSpan]:
        """The span of each of the person's checks that holds a message of theirs, by check id,
        copied messages included."""
        ...

    async def checks_whose_latest(self, type: str, data: Mapping[str, object]) -> CheckIds:
        """Ids of the checks, of every person, whose latest event of this type has this data."""
        ...


@runtime_checkable
class MortgagePlanRepository(Protocol):
    """A mortgage folder holds one plan, made by the first load of tracks into it. Deleting a
    track's check removes its track, and deleting the folder removes the plan (CheckRepository's
    delete)."""

    async def of_folder(self, folder_id: str) -> MortgagePlan | None:
        """None for a folder no track was loaded into."""
        ...

    async def track(self, check_id: str) -> MortgageTrack | None:
        """None for a check that is no plan's track, which a track's check is until its load
        records it, and stays when the load was cut short."""
        ...

    async def load(
        self,
        folder_id: str,
        plan_id: str,
        terms: PlanTerms,
        at: datetime,
        tracks: Sequence[tuple[str, str | None]],
    ) -> None:
        """Records the tracks loaded into the folder by one message, each as its check's id and
        its name, in loading order, all in one transaction. While the folder's plan holds a
        track they join it, placed after its tracks (track_positions), and plan_id, terms and at
        go unused, so a plan keeps the terms it was made with. Otherwise they make the folder's
        plan anew under plan_id, with terms, made at at, in place of a plan left with no
        track."""
        ...

    async def set_ceiling(self, folder_id: str, ceiling: Decimal) -> None:
        """States the mortgage's payment ceiling, the most its tracks' first payments together
        may be, in place of any the folder's plan held. The folder holds a plan."""
        ...


class Transaction(Protocol):
    """Opens one save of everything written inside its block: all of it is kept when the block
    ends, and none of it when the block raises. A save opened inside another joins it."""

    def __call__(self) -> AbstractAsyncContextManager[None]: ...
