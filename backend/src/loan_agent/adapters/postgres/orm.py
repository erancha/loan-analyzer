"""Tables of the loan agent: checks with their options, awaiting offers, recommendation and event
log, a mortgage folder's plan with its tracks, the times of deleted checks' events, the model's
calls with what each cost, and the days the admins' reminders went out.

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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class CheckRow(Base):
    __tablename__ = "checks"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    loan: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    """The requested loan: purpose (nullable), amount as a decimal string, and mortgage."""
    term_months: Mapped[int | None] = mapped_column(Integer)
    payment_ceiling: Mapped[Decimal | None] = mapped_column(Numeric)
    ceiling_source: Mapped[str | None] = mapped_column(Text)
    finances: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    """The finances told so far, money as decimal strings; a figure not yet told is null."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    folder: Mapped[bool] = mapped_column(Boolean, server_default=false())
    """A mortgage folder, which holds no loan."""
    folder_lender: Mapped[str | None] = mapped_column(Text)
    """The one bank a folder's tracks name; null until a loaded track names one."""
    folder_id: Mapped[str | None] = mapped_column(Text, index=True)
    """The folder a loaded track's check belongs to; no foreign key, so a folder deleted through
    the API leaves its tracks' checks, which the page never does."""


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


class MortgagePlanRow(Base):
    """The one plan a mortgage folder holds while it holds a track: what the plan form planned
    with, null for a mortgage loaded any other way."""

    __tablename__ = "mortgage_plans"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    folder_id: Mapped[str] = mapped_column(ForeignKey("checks.id"), unique=True)
    state: Mapped[str] = mapped_column(Text)
    """planned, offered or held."""
    amount: Mapped[Decimal | None] = mapped_column(Numeric)
    payment_limit: Mapped[Decimal | None] = mapped_column(Numeric)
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
