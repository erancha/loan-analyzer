"""Tables of the loan agent: checks, each with the table of its kind, a person's finances, the
checks' options, awaiting offers, recommendation, taken loan and event log, a mortgage folder's
plan with its tracks, the times of deleted checks' events, the model's calls with what each cost,
and the days the admins' reminders went out.

Every row belongs to a Google account id; options, awaiting offers, recommendations, plans and
tracks reach it through their check, while events also carry it themselves. Money inside JSONB
columns is a decimal string and dates are ISO strings."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class CheckRow(Base):
    """What every kind of check holds. A check with a mortgage_folders row is a folder, one with
    a mortgage_tracks row a track, one with a rolling_checks row a rolling check, one whose
    loan_checks row holds a loan a loan's check, and any other a new check. Its loan_checks,
    mortgage_folders and rolling_checks rows are deleted with it."""

    __tablename__ = "checks"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoanCheckRow(Base):
    """What a check holds of one loan: of a loan's check and of a track's, and of a new check
    from its first payment ceiling, with no loan yet."""

    __tablename__ = "loan_checks"

    check_id: Mapped[str] = mapped_column(
        ForeignKey("checks.id", ondelete="CASCADE"), primary_key=True
    )
    loan: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    """The requested loan: purpose (nullable), amount as a decimal string, and mortgage; an SQL
    null while the check holds none."""
    term_months: Mapped[int | None] = mapped_column(Integer)
    payment_ceiling: Mapped[Decimal | None] = mapped_column(Numeric)
    ceiling_source: Mapped[str | None] = mapped_column(Text)


class MortgageFolderRow(Base):
    """A mortgage folder, a check that holds no loan."""

    __tablename__ = "mortgage_folders"

    check_id: Mapped[str] = mapped_column(
        ForeignKey("checks.id", ondelete="CASCADE"), primary_key=True
    )
    lender: Mapped[str | None] = mapped_column(Text)
    """The one bank the folder's tracks name; null until a loaded track names one."""


class RollingCheckRow(Base):
    """A rolling check: the plan its two loans derive from, its goal, and the payment ceiling on
    the two together. It holds no loan_checks row."""

    __tablename__ = "rolling_checks"

    check_id: Mapped[str] = mapped_column(
        ForeignKey("checks.id", ondelete="CASCADE"), primary_key=True
    )
    price: Mapped[Decimal] = mapped_column(Numeric)
    own_capital: Mapped[Decimal] = mapped_column(Numeric)
    sale_price: Mapped[Decimal] = mapped_column(Numeric)
    months: Mapped[int] = mapped_column(Integer)
    purpose: Mapped[str | None] = mapped_column(Text)
    payment_ceiling: Mapped[Decimal | None] = mapped_column(Numeric)
    ceiling_source: Mapped[str | None] = mapped_column(Text)


class PersonFinancesRow(Base):
    """A person's monthly finances in ₪, one row per person who told a figure; a figure not yet
    told is null."""

    __tablename__ = "person_finances"

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    net_fixed_income: Mapped[Decimal | None] = mapped_column(Numeric)
    fixed_expenses: Mapped[Decimal | None] = mapped_column(Numeric)


class OptionRow(Base):
    """An Option: one loan a check weighs, a real offer or an example. Its id is unique within its
    check: a cloned check keeps its source's option ids, which its conversation names."""

    __tablename__ = "candidate_loans"

    check_id: Mapped[str] = mapped_column(ForeignKey("checks.id"), primary_key=True, index=True)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    loan: Mapped[dict[str, Any]] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(Text)
    lender: Mapped[str | None] = mapped_column(Text)
    offer_date: Mapped[date | None] = mapped_column(Date)
    max_term_months: Mapped[int | None] = mapped_column(Integer)
    figures: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    existing: Mapped[bool] = mapped_column(Boolean, server_default=false())


class RecommendationRow(Base):
    __tablename__ = "recommendations"

    check_id: Mapped[str] = mapped_column(ForeignKey("checks.id"), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RollingRecommendationRow(Base):
    """A rolling check's one recommendation, as RollingRecommendation encodes it."""

    __tablename__ = "rolling_recommendations"

    check_id: Mapped[str] = mapped_column(ForeignKey("checks.id"), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class AwaitingOfferRow(Base):
    """An offer that awaits its lender's answer, on its type or on the loan amount; its id is
    unique within its check, which a clone keeps, as it keeps option ids."""

    __tablename__ = "awaiting_offers"

    check_id: Mapped[str] = mapped_column(ForeignKey("checks.id"), primary_key=True)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    lender: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    """Every other field of the offer, its readings included."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TakenLoanRow(Base):
    """The loan a check's person reported taking on one of its offers, one row per check, deleted
    with its check."""

    __tablename__ = "taken_loans"

    check_id: Mapped[str] = mapped_column(
        ForeignKey("checks.id", ondelete="CASCADE"), primary_key=True
    )
    offer_id: Mapped[str] = mapped_column(Text)
    started_on: Mapped[date | None] = mapped_column(Date)
    """Null while the report awaits the person's confirmation."""
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    """The loan as approved: its lender, track, figures, the balance after each payment, whether
    its terms differ from the offer's, and the day it was paid out."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MortgagePlanRow(Base):
    """The one plan a mortgage folder holds while it holds a track: what the plan form planned
    with, null for a mortgage loaded any other way."""

    __tablename__ = "mortgage_plans"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    folder_id: Mapped[str] = mapped_column(ForeignKey("checks.id"), unique=True)
    state: Mapped[str] = mapped_column(Text)
    """planned, offered or held."""
    amount: Mapped[Decimal | None] = mapped_column(Numeric)
    payment_ceiling: Mapped[Decimal | None] = mapped_column(Numeric)
    term_months: Mapped[int | None] = mapped_column(Integer)
    offer_fixed_rate: Mapped[Decimal | None] = mapped_column(Numeric)
    offer_prime_margin: Mapped[Decimal | None] = mapped_column(Numeric)
    offer_linked_rate: Mapped[Decimal | None] = mapped_column(Numeric)
    """The three rates of a bank's offer, set together on an offered plan alone."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MortgageTrackRow(Base):
    """A track of a plan, keyed by the check that holds its loan and its chat. Positions order a
    plan's tracks and may skip, where a track was deleted."""

    __tablename__ = "mortgage_tracks"
    __table_args__ = (UniqueConstraint("plan_id", "position"),)

    check_id: Mapped[str] = mapped_column(ForeignKey("checks.id"), primary_key=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("mortgage_plans.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str | None] = mapped_column(Text)
    """The track's name as the lender gives it; null when the person's text left it out."""


class CheckEventRow(Base):
    __tablename__ = "check_events"
    __table_args__ = (Index("check_events_user_type_time", "user_id", "type", "created_at"),)

    check_id: Mapped[str] = mapped_column(ForeignKey("checks.id"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    type: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    user_id: Mapped[str] = mapped_column(Text)
    """The check's owner, repeated so the per-person message count needs no join."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    copied: Mapped[bool] = mapped_column(Boolean, server_default=false())
    """Copied from the check a clone was made of; the person's message count leaves it out."""


class DeletedEventTimeRow(Base):
    """When a deleted check's event happened, with no content, so a count over time still sees it
    until it falls out of the counted window."""

    __tablename__ = "deleted_event_times"
    __table_args__ = (Index("deleted_event_times_user_type_time", "user_id", "type", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReminderSentRow(Base):
    """The day the admins were last emailed a reminder of this kind."""

    __tablename__ = "reminders_sent"

    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    sent_on: Mapped[date] = mapped_column(Date)


class ModelCallRow(Base):
    """One answered model call. It names its check and person without a foreign key, so deleting
    the check or resetting the person keeps it: the spend happened either way."""

    __tablename__ = "model_calls"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    check_id: Mapped[str] = mapped_column(Text)
    user_id: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cache_read_tokens: Mapped[int] = mapped_column(Integer)
    cache_write_tokens: Mapped[int] = mapped_column(Integer)
    reasoning_tokens: Mapped[int] = mapped_column(Integer)
    seconds: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False))
    cost: Mapped[Decimal] = mapped_column(Numeric(14, 10))
    """Dollars."""
