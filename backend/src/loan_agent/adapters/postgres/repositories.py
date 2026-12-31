"""Postgres implementations of the persistence ports.

Core building blocks:
- PostgresCheckRepository: check rows with their loan, term, ceiling, folder mark, folder
  lender and rolling plan, always read through the owning person; deleting or cloning one takes
  everything it produced in one transaction
- PostgresFinancesRepository: a person's monthly finances, one row per person
- PostgresOptionRepository, PostgresAwaitingOfferRepository, PostgresRecommendationRepository,
  PostgresRollingRecommendationRepository, PostgresTakenLoanRepository: what a check produced; a
  check keeps one recommendation and one taken loan
- PostgresMortgagePlanRepository: a mortgage folder's plan with its tracks, written a load at a
  time
- PostgresCheckEventStore: per-check event log; each append locks the check's row, so sequence
  numbers never collide
- PostgresModelCallStore: the model's answered calls, with what each cost
- PostgresReminderLog: the day the admins' prime average reminder last went out
- Codecs between domain values and JSONB: money as decimal strings, dates as ISO strings

Each call runs in its own session; a write commits before the call returns.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import delete, false, func, literal, select, union_all, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from loan_agent.adapters.postgres.orm import (
    AwaitingOfferRow,
    CheckEventRow,
    CheckRow,
    DeletedEventTimeRow,
    LoanCheckRow,
    ModelCallRow,
    MortgageFolderRow,
    MortgagePlanRow,
    MortgageTrackRow,
    OptionRow,
    PersonFinancesRow,
    RecommendationRow,
    ReminderSentRow,
    RollingCheckRow,
    RollingRecommendationRow,
    TakenLoanRow,
)
from loan_agent.adapters.postgres.sessions import Sessions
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
    OfferRates,
    Option,
    OptionFigures,
    OptionSource,
    PlanState,
    PlanTerms,
    Reading,
    ReadingKind,
    Recommendation,
    RollingCheck,
    RollingPlan,
    RollingRecommendation,
    TakenLoan,
    TrackCheck,
    TypeWord,
    track_positions,
)
from loan_agent.ports.events import MESSAGE_ASSISTANT, MESSAGE_USER
from loan_agent.ports.model_calls import ModelCall
from loan_agent.ports.repositories import CheckIds, EventTimes, MessageSpan, StoredEvent


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _optional_utc(value: datetime | None) -> datetime | None:
    return None if value is None else _utc(value)


def _text_or_none(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _decimal_or_none(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


def _loan_data(loan: LoanRequest) -> dict[str, Any]:
    return {"purpose": loan.purpose, "amount": str(loan.amount), "mortgage": loan.mortgage}


def _loan(data: Mapping[str, Any]) -> LoanRequest:
    return LoanRequest(data["purpose"], Decimal(data["amount"]), data["mortgage"])


def _plan_values(plan: RollingPlan) -> dict[str, Any]:
    return {
        "price": plan.price,
        "own_capital": plan.own_capital,
        "sale_price": plan.sale_price,
        "months": plan.months,
    }


class PostgresCheckRepository:
    """The CheckRepository port over the checks table. delete and clone also write the check's
    options, awaiting offers, recommendation and events, and delete keeps the times of the
    events the message cap still counts."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def add(self, check: Check) -> None:
        async with self._sessions.begin() as session:
            await _add(session, check)

    async def get(self, user_id: str, check_id: str) -> Check:
        async with self._sessions() as session:
            found = (
                await session.execute(
                    _CHECKS_BY_KIND.where(CheckRow.id == check_id, CheckRow.user_id == user_id)
                )
            ).one_or_none()
        if found is None:
            raise CheckNotFoundError(check_id)
        return _check(*found)

    async def list(self, user_id: str) -> list[Check]:
        async with self._sessions() as session:
            rows = await session.execute(
                _CHECKS_BY_KIND.where(CheckRow.user_id == user_id).order_by(
                    CheckRow.created_at.desc()
                )
            )
            return [_check(*found) for found in rows]

    async def delete(self, check_id: str, kept_type: str, kept_since: datetime) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                insert(DeletedEventTimeRow).from_select(
                    ["user_id", "type", "created_at"],
                    select(
                        CheckEventRow.user_id, CheckEventRow.type, CheckEventRow.created_at
                    ).where(
                        CheckEventRow.check_id == check_id,
                        CheckEventRow.type == kept_type,
                        CheckEventRow.created_at > kept_since,
                        CheckEventRow.copied == false(),
                    ),
                )
            )
            await session.execute(
                delete(DeletedEventTimeRow).where(DeletedEventTimeRow.created_at <= kept_since)
            )
            for row in (
                CheckEventRow,
                RecommendationRow,
                RollingRecommendationRow,
                AwaitingOfferRow,
                OptionRow,
            ):
                await session.execute(delete(row).where(row.check_id == check_id))
            # The check's own track, and for a folder its plan with the tracks left in it.
            plans = select(MortgagePlanRow.id).where(MortgagePlanRow.folder_id == check_id)
            await session.execute(
                delete(MortgageTrackRow).where(
                    (MortgageTrackRow.check_id == check_id) | MortgageTrackRow.plan_id.in_(plans)
                )
            )
            await session.execute(
                delete(MortgagePlanRow).where(MortgagePlanRow.folder_id == check_id)
            )
            await session.execute(delete(CheckRow).where(CheckRow.id == check_id))

    async def set_loan(self, check_id: str, loan: LoanRequest) -> None:
        async with self._sessions.begin() as session:
            await _require(session, check_id)
            await _require_not_rolling(session, check_id)
            await _hold(session, check_id, loan=_loan_data(loan))

    async def set_term(self, check_id: str, term_months: int) -> None:
        async with self._sessions.begin() as session:
            await _require(session, check_id)
            result = await session.execute(
                update(LoanCheckRow)
                .where(LoanCheckRow.check_id == check_id, LoanCheckRow.loan.is_not(None))
                .values(term_months=term_months)
            )
            assert result.rowcount == 1, f"check {check_id} holds no loan to set a term on"  # type: ignore[attr-defined]

    async def set_ceiling(self, check_id: str, ceiling: Decimal, source: CeilingSource) -> None:
        async with self._sessions.begin() as session:
            await _require(session, check_id)
            rolling = await session.get(RollingCheckRow, check_id)
            if rolling is None:
                await _hold(session, check_id, payment_ceiling=ceiling, ceiling_source=source)
            else:
                rolling.payment_ceiling = ceiling
                rolling.ceiling_source = source

    async def set_rolling(self, check_id: str, plan: RollingPlan, purpose: str | None) -> None:
        async with self._sessions.begin() as session:
            found = (
                await session.execute(_CHECKS_BY_KIND.where(CheckRow.id == check_id))
            ).one_or_none()
            if found is None:
                raise CheckNotFoundError(check_id)
            check = _check(*found)
            assert isinstance(check, NewCheck | RollingCheck), f"check {check_id} is not new"
            # The ceiling a new check holds moves to its rolling_checks row.
            await session.execute(delete(LoanCheckRow).where(LoanCheckRow.check_id == check_id))
            values = {**_plan_values(plan), "purpose": purpose}
            await session.execute(
                insert(RollingCheckRow)
                .values(
                    check_id=check_id,
                    payment_ceiling=check.payment_ceiling,
                    ceiling_source=check.ceiling_source,
                    **values,
                )
                .on_conflict_do_update(index_elements=[RollingCheckRow.check_id], set_=values)
            )

    async def set_folder(self, check_id: str) -> None:
        async with self._sessions.begin() as session:
            await _require(session, check_id)
            await _require_not_rolling(session, check_id)
            # A folder keeps no ceiling, which a new check may hold before it becomes one.
            await session.execute(delete(LoanCheckRow).where(LoanCheckRow.check_id == check_id))
            await session.execute(
                insert(MortgageFolderRow).values(check_id=check_id).on_conflict_do_nothing()
            )

    async def set_folder_lender(self, check_id: str, lender: str) -> None:
        async with self._sessions.begin() as session:
            await _require(session, check_id)
            result = await session.execute(
                update(MortgageFolderRow)
                .where(MortgageFolderRow.check_id == check_id)
                .values(lender=lender)
            )
            assert result.rowcount == 1, f"check {check_id} is no folder"  # type: ignore[attr-defined]

    async def archive(self, check_id: str, at: datetime) -> None:
        await self._update(check_id, archived_at=at)

    async def restore(self, check_id: str) -> None:
        await self._update(check_id, archived_at=None)

    async def clone(self, source_id: str, clone: Check, left_out: Collection[str]) -> None:
        if isinstance(clone, RollingCheck):
            raise NotImplementedError(f"rolling check {source_id} is not cloned")
        kept = (
            select(
                CheckEventRow,
                func.row_number().over(order_by=CheckEventRow.seq).label("copy_seq"),
            )
            .where(CheckEventRow.check_id == source_id, CheckEventRow.type.not_in(left_out))
            .subquery()
        )
        async with self._sessions.begin() as session:
            await _add(session, clone)
            await session.execute(
                insert(OptionRow).from_select(
                    [
                        "check_id",
                        "id",
                        "loan",
                        "source",
                        "lender",
                        "offer_date",
                        "max_term_months",
                        "figures",
                        "created_at",
                        "existing",
                    ],
                    select(
                        literal(clone.id),
                        OptionRow.id,
                        OptionRow.loan,
                        OptionRow.source,
                        OptionRow.lender,
                        OptionRow.offer_date,
                        OptionRow.max_term_months,
                        OptionRow.figures,
                        OptionRow.created_at,
                        OptionRow.existing,
                    ).where(OptionRow.check_id == source_id),
                )
            )
            await session.execute(
                insert(AwaitingOfferRow).from_select(
                    ["check_id", "id", "lender", "data", "created_at"],
                    select(
                        literal(clone.id),
                        AwaitingOfferRow.id,
                        AwaitingOfferRow.lender,
                        AwaitingOfferRow.data,
                        AwaitingOfferRow.created_at,
                    ).where(AwaitingOfferRow.check_id == source_id),
                )
            )
            await session.execute(
                insert(RecommendationRow).from_select(
                    ["check_id", "data", "created_at"],
                    select(
                        literal(clone.id), RecommendationRow.data, RecommendationRow.created_at
                    ).where(RecommendationRow.check_id == source_id),
                )
            )
            await session.execute(
                insert(CheckEventRow).from_select(
                    ["check_id", "seq", "type", "data", "user_id", "created_at", "copied"],
                    select(
                        literal(clone.id),
                        kept.c.copy_seq,
                        kept.c.type,
                        kept.c.data,
                        kept.c.user_id,
                        kept.c.created_at,
                        literal(True),
                    ),
                )
            )

    async def _update(self, check_id: str, **values: object) -> None:
        async with self._sessions.begin() as session:
            result = await session.execute(
                update(CheckRow).where(CheckRow.id == check_id).values(**values)
            )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise CheckNotFoundError(check_id)


class PostgresFinancesRepository:
    """The FinancesRepository port over the person_finances table."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def get(self, user_id: str) -> Finances:
        async with self._sessions() as session:
            row = await session.get(PersonFinancesRow, user_id)
        if row is None:
            return Finances()
        return Finances(net_fixed_income=row.net_fixed_income, fixed_expenses=row.fixed_expenses)

    async def set(self, user_id: str, finances: Finances) -> None:
        async with self._sessions.begin() as session:
            await session.merge(
                PersonFinancesRow(
                    user_id=user_id,
                    net_fixed_income=finances.net_fixed_income,
                    fixed_expenses=finances.fixed_expenses,
                )
            )


# Each check's row with the rows that tell its kind: its loan_checks row, its mortgage_folders
# row, its rolling_checks row and the folder of the plan its track belongs to, each None where
# the check has none.
_CHECKS_BY_KIND = (
    select(CheckRow, LoanCheckRow, MortgageFolderRow, RollingCheckRow, MortgagePlanRow.folder_id)
    .outerjoin(LoanCheckRow, LoanCheckRow.check_id == CheckRow.id)
    .outerjoin(MortgageFolderRow, MortgageFolderRow.check_id == CheckRow.id)
    .outerjoin(RollingCheckRow, RollingCheckRow.check_id == CheckRow.id)
    .outerjoin(MortgageTrackRow, MortgageTrackRow.check_id == CheckRow.id)
    .outerjoin(MortgagePlanRow, MortgagePlanRow.id == MortgageTrackRow.plan_id)
)


async def _require(session: AsyncSession, check_id: str) -> None:
    """Raises CheckNotFoundError unless the check exists."""
    if await session.get(CheckRow, check_id) is None:
        raise CheckNotFoundError(check_id)


async def _require_not_rolling(session: AsyncSession, check_id: str) -> None:
    """A check is of one kind, told by its rows, so a rolling check takes no other kind's row."""
    rolling = await session.get(RollingCheckRow, check_id)
    assert rolling is None, f"check {check_id} is a rolling check"


async def _hold(session: AsyncSession, check_id: str, **values: object) -> None:
    """Sets values on the check's loan_checks row, which the first of them creates."""
    await session.execute(
        insert(LoanCheckRow)
        .values(check_id=check_id, **values)
        .on_conflict_do_update(index_elements=[LoanCheckRow.check_id], set_=values)
    )


async def _add(session: AsyncSession, check: Check) -> None:
    """Adds the rows of a check that is no track yet: a track's check is stored as a loan's, and
    the plan's load makes it a track. A new check gets a loan_checks row only for a ceiling."""
    assert not isinstance(check, TrackCheck), "a check becomes a track through its plan's load"
    session.add(
        CheckRow(
            id=check.id,
            user_id=check.user_id,
            created_at=check.created_at,
            archived_at=check.archived_at,
        )
    )
    await session.flush()
    if isinstance(check, MortgageFolder):
        session.add(MortgageFolderRow(check_id=check.id, lender=check.lender))
        return
    if isinstance(check, RollingCheck):
        session.add(
            RollingCheckRow(
                check_id=check.id,
                purpose=check.purpose,
                payment_ceiling=check.payment_ceiling,
                ceiling_source=check.ceiling_source,
                **_plan_values(check.plan),
            )
        )
        return
    assert isinstance(check, NewCheck | LoanCheck)
    if isinstance(check, NewCheck) and check.payment_ceiling is None:
        return
    held = LoanCheckRow(
        check_id=check.id,
        payment_ceiling=check.payment_ceiling,
        ceiling_source=check.ceiling_source,
    )
    if isinstance(check, LoanCheck):
        held.loan = _loan_data(check.loan)
        held.term_months = check.term_months
    session.add(held)
    await session.flush()


def _check(
    row: CheckRow,
    held: LoanCheckRow | None,
    folder: MortgageFolderRow | None,
    rolling: RollingCheckRow | None,
    folder_id: str | None,
) -> Check:
    """row as the class of its kind; folder_id is the folder of the plan that holds its track."""
    created_at, archived_at = _utc(row.created_at), _optional_utc(row.archived_at)
    if folder is not None:
        assert held is None and rolling is None and folder_id is None, (
            f"folder {row.id} holds a loan's rows"
        )
        return MortgageFolder(
            id=row.id,
            user_id=row.user_id,
            created_at=created_at,
            archived_at=archived_at,
            lender=folder.lender,
        )
    ceiling = held if rolling is None else rolling
    new = NewCheck(
        id=row.id,
        user_id=row.user_id,
        created_at=created_at,
        archived_at=archived_at,
        payment_ceiling=None if ceiling is None else ceiling.payment_ceiling,
        ceiling_source=(
            None if ceiling is None else cast(CeilingSource | None, ceiling.ceiling_source)
        ),
    )
    if rolling is not None:
        assert held is None and folder_id is None, f"rolling check {row.id} holds a loan's rows"
        plan = RollingPlan(
            price=rolling.price,
            own_capital=rolling.own_capital,
            sale_price=rolling.sale_price,
            months=rolling.months,
        )
        return new.as_rolling(plan, rolling.purpose)
    if held is None or held.loan is None:
        assert folder_id is None, f"track {row.id} holds no loan"
        return new
    loan = replace(new.with_loan(_loan(held.loan)), term_months=held.term_months)
    return loan if folder_id is None else loan.as_track(folder_id)


class PostgresMortgagePlanRepository:
    """The MortgagePlanRepository port over the mortgage_plans and mortgage_tracks tables."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def set_ceiling(self, folder_id: str, ceiling: Decimal) -> None:
        async with self._sessions.begin() as session:
            result = await session.execute(
                update(MortgagePlanRow)
                .where(MortgagePlanRow.folder_id == folder_id)
                .values(payment_ceiling=ceiling)
            )
            assert result.rowcount == 1, f"folder {folder_id} holds no plan"  # type: ignore[attr-defined]

    async def of_folder(self, folder_id: str) -> MortgagePlan | None:
        async with self._sessions() as session:
            plan = await session.scalar(
                select(MortgagePlanRow).where(MortgagePlanRow.folder_id == folder_id)
            )
            if plan is None:
                return None
            return _plan(plan, await _track_rows(session, plan.id))

    async def track(self, check_id: str) -> MortgageTrack | None:
        async with self._sessions() as session:
            row = await session.get(MortgageTrackRow, check_id)
        return None if row is None else _track(row)

    async def load(
        self,
        folder_id: str,
        plan_id: str,
        terms: PlanTerms,
        at: datetime,
        tracks: Sequence[tuple[str, str | None]],
    ) -> None:
        assert tracks, "a load records at least one track"
        async with self._sessions.begin() as session:
            # Locked, so two loads into a folder that holds a plan place their tracks one after
            # the other; of two first loads, the second fails on the unique folder_id.
            plan = await session.scalar(
                select(MortgagePlanRow)
                .where(MortgagePlanRow.folder_id == folder_id)
                .with_for_update()
            )
            held = [] if plan is None else await _track_rows(session, plan.id)
            if plan is None or not held:
                if plan is not None:
                    await session.delete(plan)
                    await session.flush()
                plan = _plan_row(plan_id, folder_id, terms, at)
                session.add(plan)
                await session.flush()
            positions = track_positions(
                held[-1].position if held else 0, [name for _, name in tracks]
            )
            for (check_id, name), position in zip(tracks, positions, strict=True):
                session.add(
                    MortgageTrackRow(
                        check_id=check_id, plan_id=plan.id, position=position, name=name
                    )
                )


async def _track_rows(session: AsyncSession, plan_id: str) -> list[MortgageTrackRow]:
    """The plan's tracks in position order."""
    rows = await session.scalars(
        select(MortgageTrackRow)
        .where(MortgageTrackRow.plan_id == plan_id)
        .order_by(MortgageTrackRow.position)
    )
    return list(rows)


def _track(row: MortgageTrackRow) -> MortgageTrack:
    return MortgageTrack(row.check_id, row.position, row.name)


def _plan_row(plan_id: str, folder_id: str, terms: PlanTerms, at: datetime) -> MortgagePlanRow:
    offer = terms.offer
    return MortgagePlanRow(
        id=plan_id,
        folder_id=folder_id,
        state=terms.state,
        amount=terms.amount,
        payment_ceiling=terms.payment_ceiling,
        term_months=terms.term_months,
        offer_fixed_rate=None if offer is None else offer.fixed_rate,
        offer_prime_margin=None if offer is None else offer.prime_margin,
        offer_linked_rate=None if offer is None else offer.linked_rate,
        created_at=at,
    )


def _plan(row: MortgagePlanRow, tracks: Sequence[MortgageTrackRow]) -> MortgagePlan:
    offer = None
    if row.state == "offered":
        # An offered plan's three rates are written together (_plan_row).
        offer = OfferRates(
            cast(Decimal, row.offer_fixed_rate),
            cast(Decimal, row.offer_prime_margin),
            cast(Decimal, row.offer_linked_rate),
        )
    terms = PlanTerms(
        cast(PlanState, row.state), row.amount, row.payment_ceiling, row.term_months, offer
    )
    return MortgagePlan(
        row.id, row.folder_id, terms, _utc(row.created_at), tuple(_track(each) for each in tracks)
    )


class PostgresOptionRepository:
    """The OptionRepository port over the candidate_loans table; an option is found by its
    check's id and its own."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def add(self, option: Option) -> None:
        async with self._sessions.begin() as session:
            session.add(_option_row(option))

    async def replace(self, option: Option) -> None:
        async with self._sessions.begin() as session:
            existing = await session.get(OptionRow, (option.check_id, option.id))
            if existing is None:
                raise KeyError(option.id)
            await session.merge(_option_row(option))

    async def list(self, check_id: str) -> list[Option]:
        async with self._sessions() as session:
            rows = await session.scalars(
                select(OptionRow)
                .where(OptionRow.check_id == check_id)
                .order_by(OptionRow.created_at, OptionRow.id)
            )
            return [_option(row) for row in rows]

    async def get(self, check_id: str, option_id: str) -> Option:
        async with self._sessions() as session:
            row = await session.scalar(
                select(OptionRow).where(OptionRow.check_id == check_id, OptionRow.id == option_id)
            )
        if row is None:
            raise KeyError(option_id)
        return _option(row)

    async def remove(self, check_id: str, option_ids: Collection[str]) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                delete(OptionRow).where(
                    OptionRow.check_id == check_id, OptionRow.id.in_(option_ids)
                )
            )


def _option_row(option: Option) -> OptionRow:
    return OptionRow(
        id=option.id,
        check_id=option.check_id,
        loan=dict(option.loan),
        source=option.source,
        lender=option.lender,
        offer_date=option.offer_date,
        max_term_months=option.max_term_months,
        figures=option.summary.to_json(),
        created_at=option.created_at,
        existing=option.existing,
    )


def _option(row: OptionRow) -> Option:
    return Option(
        id=row.id,
        check_id=row.check_id,
        loan=row.loan,
        source=cast(OptionSource, row.source),
        lender=row.lender,
        offer_date=row.offer_date,
        max_term_months=row.max_term_months,
        summary=OptionFigures.from_json(row.figures),
        created_at=_utc(row.created_at),
        existing=row.existing,
    )


class PostgresAwaitingOfferRepository:
    """The AwaitingOfferRepository port over the awaiting_offers table."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def save(self, offer: AwaitingOffer) -> None:
        """A replacement keeps the time of the first save, so the offer keeps its place."""
        values = {"lender": offer.lender, "data": _awaiting_data(offer)}
        statement = insert(AwaitingOfferRow).values(
            check_id=offer.check_id, id=offer.id, created_at=offer.created_at, **values
        )
        statement = statement.on_conflict_do_update(
            index_elements=[AwaitingOfferRow.check_id, AwaitingOfferRow.id], set_=values
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def list(self, check_id: str) -> list[AwaitingOffer]:
        async with self._sessions() as session:
            rows = await session.scalars(
                select(AwaitingOfferRow)
                .where(AwaitingOfferRow.check_id == check_id)
                .order_by(AwaitingOfferRow.created_at, AwaitingOfferRow.id)
            )
            return [_awaiting(row) for row in rows]

    async def get(self, check_id: str, awaiting_id: str) -> AwaitingOffer:
        async with self._sessions() as session:
            row = await session.get(AwaitingOfferRow, (check_id, awaiting_id))
        if row is None:
            raise AwaitingOfferNotFoundError(check_id, awaiting_id)
        return _awaiting(row)

    async def remove(self, check_id: str, awaiting_id: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                delete(AwaitingOfferRow).where(
                    AwaitingOfferRow.check_id == check_id, AwaitingOfferRow.id == awaiting_id
                )
            )


def _awaiting_data(offer: AwaitingOffer) -> dict[str, Any]:
    return {
        "amount": str(offer.amount),
        "term_months": offer.term_months,
        "max_term_months": offer.max_term_months,
        "stated_rate": _text_or_none(offer.stated_rate),
        "monthly_payment": _text_or_none(offer.monthly_payment),
        "payment_rate": _text_or_none(offer.payment_rate),
        "type_words": list(offer.type_words),
        "readings": [reading.to_json() for reading in offer.readings],
        "likely": offer.likely,
        "prime": str(offer.prime),
        "rate_as_of": offer.rate_as_of.isoformat(),
    }


def _awaiting(row: AwaitingOfferRow) -> AwaitingOffer:
    data = row.data
    return AwaitingOffer(
        id=row.id,
        check_id=row.check_id,
        lender=row.lender,
        amount=Decimal(data["amount"]),
        term_months=data["term_months"],
        max_term_months=data["max_term_months"],
        stated_rate=_decimal_or_none(data["stated_rate"]),
        monthly_payment=_decimal_or_none(data["monthly_payment"]),
        payment_rate=_decimal_or_none(data["payment_rate"]),
        type_words=tuple(cast(list[TypeWord], data["type_words"])),
        readings=tuple(Reading.from_json(reading) for reading in data["readings"]),
        likely=cast(ReadingKind | None, data["likely"]),
        prime=Decimal(data["prime"]),
        rate_as_of=date.fromisoformat(data["rate_as_of"]),
        created_at=_utc(row.created_at),
    )


class PostgresRecommendationRepository:
    """The RecommendationRepository port over the recommendations table: one row per check,
    which a save replaces."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def save(self, recommendation: Recommendation) -> None:
        data = {
            "preferred_option_id": recommendation.preferred_option_id,
            "alternative_option_id": recommendation.alternative_option_id,
            "reasoning": recommendation.reasoning,
            "loan_amount": str(recommendation.loan_amount),
            "payment_ceiling": _text_or_none(recommendation.payment_ceiling),
            "person_choice": recommendation.person_choice,
        }
        statement = insert(RecommendationRow).values(
            check_id=recommendation.check_id, data=data, created_at=recommendation.created_at
        )
        statement = statement.on_conflict_do_update(
            index_elements=[RecommendationRow.check_id],
            set_={"data": data, "created_at": recommendation.created_at},
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def latest(self, check_id: str) -> Recommendation | None:
        async with self._sessions() as session:
            row = await session.get(RecommendationRow, check_id)
        if row is None:
            return None
        data = row.data
        return Recommendation(
            check_id=row.check_id,
            preferred_option_id=data["preferred_option_id"],
            alternative_option_id=data["alternative_option_id"],
            reasoning=data["reasoning"],
            loan_amount=Decimal(data["loan_amount"]),
            payment_ceiling=_decimal_or_none(data["payment_ceiling"]),
            created_at=_utc(row.created_at),
            person_choice=data["person_choice"],
        )

    async def remove(self, check_id: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                delete(RecommendationRow).where(RecommendationRow.check_id == check_id)
            )


class PostgresTakenLoanRepository:
    """The TakenLoanRepository port over the taken_loans table: one row per check, which a save
    replaces."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def save(self, taken: TakenLoan) -> None:
        values = {
            "offer_id": taken.offer_id,
            "started_on": taken.started_on,
            "data": {
                "lender": taken.lender,
                "loan": dict(taken.loan),
                "figures": taken.summary.to_json(),
                "balances": [str(balance) for balance in taken.balances],
                "differs": taken.differs,
                "paid_out_on": (
                    None if taken.paid_out_on is None else taken.paid_out_on.isoformat()
                ),
            },
            "created_at": taken.created_at,
        }
        statement = insert(TakenLoanRow).values(check_id=taken.check_id, **values)
        statement = statement.on_conflict_do_update(
            index_elements=[TakenLoanRow.check_id], set_=values
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def of_check(self, check_id: str) -> TakenLoan | None:
        async with self._sessions() as session:
            row = await session.get(TakenLoanRow, check_id)
        return None if row is None else _taken_loan(row)

    async def confirmed(self, check_ids: Collection[str]) -> dict[str, TakenLoan]:
        async with self._sessions() as session:
            rows = await session.scalars(
                select(TakenLoanRow).where(
                    TakenLoanRow.check_id.in_(check_ids), TakenLoanRow.started_on.is_not(None)
                )
            )
            return {row.check_id: _taken_loan(row) for row in rows}

    async def remove(self, check_id: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(TakenLoanRow).where(TakenLoanRow.check_id == check_id))


def _taken_loan(row: TakenLoanRow) -> TakenLoan:
    data = row.data
    # The key is optional: a row may hold none, as a loan confirmed without the day holds no
    # value.
    paid_out_on = data.get("paid_out_on")
    return TakenLoan(
        check_id=row.check_id,
        offer_id=row.offer_id,
        lender=data["lender"],
        loan=data["loan"],
        summary=OptionFigures.from_json(data["figures"]),
        balances=tuple(Decimal(balance) for balance in data["balances"]),
        differs=data["differs"],
        started_on=row.started_on,
        created_at=_utc(row.created_at),
        paid_out_on=None if paid_out_on is None else date.fromisoformat(paid_out_on),
    )


class PostgresRollingRecommendationRepository:
    """The RollingRecommendationRepository port over the rolling_recommendations table: one row
    per check, which a save replaces."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def save(self, recommendation: RollingRecommendation) -> None:
        data = recommendation.to_json()
        async with self._sessions.begin() as session:
            await session.execute(
                insert(RollingRecommendationRow)
                .values(check_id=recommendation.check_id, data=data)
                .on_conflict_do_update(
                    index_elements=[RollingRecommendationRow.check_id], set_={"data": data}
                )
            )

    async def latest(self, check_id: str) -> RollingRecommendation | None:
        async with self._sessions() as session:
            row = await session.get(RollingRecommendationRow, check_id)
        return None if row is None else RollingRecommendation.from_json(row.data)

    async def remove(self, check_id: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                delete(RollingRecommendationRow).where(
                    RollingRecommendationRow.check_id == check_id
                )
            )


class PostgresCheckEventStore:
    """The CheckEventStore port over the check_events table: appends an event under its check's
    next sequence number, lists a check's log, and counts a person's events of one type, those
    of deleted checks included."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def append(self, check_id: str, type: str, data: Mapping[str, object]) -> StoredEvent:
        async with self._sessions.begin() as session:
            owner = await session.scalar(
                select(CheckRow.user_id).where(CheckRow.id == check_id).with_for_update()
            )
            if owner is None:
                raise CheckNotFoundError(check_id)
            last = await session.scalar(
                select(func.coalesce(func.max(CheckEventRow.seq), 0)).where(
                    CheckEventRow.check_id == check_id
                )
            )
            assert last is not None, "coalesce(max(seq), 0) always yields a row"
            row = CheckEventRow(
                check_id=check_id, seq=last + 1, type=type, data=dict(data), user_id=owner
            )
            session.add(row)
            # The database stamps the time, so the row is read back before the session closes.
            await session.flush()
            await session.refresh(row)
            return StoredEvent(row.seq, row.type, row.data, _utc(row.created_at))

    async def list(self, check_id: str, after_seq: int) -> list[StoredEvent]:
        async with self._sessions() as session:
            rows = await session.scalars(
                select(CheckEventRow)
                .where(CheckEventRow.check_id == check_id, CheckEventRow.seq > after_seq)
                .order_by(CheckEventRow.seq)
            )
            return [StoredEvent(r.seq, r.type, r.data, _utc(r.created_at)) for r in rows]

    async def count_since(self, user_id: str, type: str, since: datetime) -> tuple[int, EventTimes]:
        async with self._sessions() as session:
            times = await session.scalars(
                union_all(
                    select(CheckEventRow.created_at).where(
                        CheckEventRow.user_id == user_id,
                        CheckEventRow.type == type,
                        CheckEventRow.created_at > since,
                        CheckEventRow.copied == false(),
                    ),
                    select(DeletedEventTimeRow.created_at).where(
                        DeletedEventTimeRow.user_id == user_id,
                        DeletedEventTimeRow.type == type,
                        DeletedEventTimeRow.created_at > since,
                    ),
                ).order_by("created_at")
            )
            created = [_utc(t) for t in times]
        return len(created), created

    async def message_spans(self, user_id: str) -> dict[str, MessageSpan]:
        first_at = func.min(CheckEventRow.created_at).filter(CheckEventRow.type == MESSAGE_USER)
        async with self._sessions() as session:
            rows = await session.execute(
                select(CheckEventRow.check_id, first_at, func.max(CheckEventRow.created_at))
                .where(
                    CheckEventRow.user_id == user_id,
                    CheckEventRow.type.in_((MESSAGE_USER, MESSAGE_ASSISTANT)),
                )
                .group_by(CheckEventRow.check_id)
                .having(first_at.is_not(None))
            )
            return {
                check_id: MessageSpan(_utc(first), _utc(last)) for check_id, first, last in rows
            }

    async def checks_whose_latest(self, type: str, data: Mapping[str, object]) -> CheckIds:
        latest = (
            select(CheckEventRow.check_id, func.max(CheckEventRow.seq).label("seq"))
            .where(CheckEventRow.type == type)
            .group_by(CheckEventRow.check_id)
            .subquery()
        )
        async with self._sessions() as session:
            ids = await session.scalars(
                select(CheckEventRow.check_id)
                .join(
                    latest,
                    (CheckEventRow.check_id == latest.c.check_id)
                    & (CheckEventRow.seq == latest.c.seq),
                )
                .where(CheckEventRow.data == dict(data))
                .order_by(CheckEventRow.check_id)
            )
            return list(ids)


PRIME_AVERAGE_REMINDER = "prime_average"


class PostgresReminderLog:
    """The ReminderLog port over the reminders_sent row of the prime average reminder."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def last_sent(self) -> date | None:
        async with self._sessions() as session:
            return await session.scalar(
                select(ReminderSentRow.sent_on).where(
                    ReminderSentRow.kind == PRIME_AVERAGE_REMINDER
                )
            )

    async def record(self, day: date) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                insert(ReminderSentRow)
                .values(kind=PRIME_AVERAGE_REMINDER, sent_on=day)
                .on_conflict_do_update(index_elements=["kind"], set_={"sent_on": day})
            )


class PostgresModelCallStore:
    """The ModelCallStore port over the model_calls table."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def add(self, call: ModelCall) -> None:
        async with self._sessions.begin() as session:
            session.add(
                ModelCallRow(
                    check_id=call.check_id,
                    user_id=call.user_id,
                    kind=call.kind,
                    model=call.model,
                    input_tokens=call.usage.input_tokens,
                    output_tokens=call.usage.output_tokens,
                    cache_read_tokens=call.usage.cache_read_tokens,
                    cache_write_tokens=call.usage.cache_write_tokens,
                    reasoning_tokens=call.usage.reasoning_tokens,
                    seconds=round(call.seconds, 2),
                    cost=call.cost,
                )
            )
