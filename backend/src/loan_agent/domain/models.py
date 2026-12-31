"""Framework-free types of the loan agent: people, finances, loans, checks, options, offers that
await their lender's answer, and recommendations.

- User, the VerifiedToken that names them, and MessageStatus, their standing against the
  message cap
- Finances (partial until the person has told both figures), LoanRequest
- RollingPlan, the amounts of a rolling check, which derives its two loans: a regular one and a
  balloon, the Parts; RollingPlanError names the amount at fault
- Check, one class per kind of check: new, a loan's, a mortgage folder, a folder's track and a
  rolling check; part_of and part_of_track, the part of a rolling check an option or a track is
  for, and whole_balloon
- Option, which may be the person's existing loan, with its OptionFigures, their OptionPrice
  and UntilChange; Recommendation, and compares_options: whether a recommendation's card ranks
  more than one option
- TakenLoan, the loan the person reported taking on one of the check's offers, with its
  TakenStanding on a day, and payments_made, how many of its payments fell due by a day
- RollingRecommendation, the preferred option of each part of a rolling check, each part's with
  its alternative in a PartChoice
- Reading, one loan an offer of open type may mean; AwaitingOffer, an offer that awaits its
  lender's answer, with its readings; quote_covers, whether what a lender quoted covers the
  check's loan amount and term
- MortgagePlan, the one plan a mortgage folder holds, with its PlanTerms (a PlanState and what
  the plan form planned with, OfferRates among it) and its MortgageTracks in position order;
  track_positions, where the tracks of a load are placed in a plan

Money is Decimal. Datetimes are timezone-aware UTC.
"""

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Final, Literal, cast, get_args

from loan_agent.domain.errors import FinancesError, LoanError

_MONEY_FIELDS = ("net_fixed_income", "fixed_expenses")


def _require_utc(name: str, value: datetime) -> None:
    if value.utcoffset() != timedelta(0):
        raise ValueError(f"{name} must be a timezone-aware UTC datetime")


def _money(name: str, value: object) -> Decimal:
    if isinstance(value, (bool, float)):
        raise FinancesError(
            f"{name} must be a Decimal, an integer or a decimal string, not {value!r}"
        )
    if not isinstance(value, Decimal | int | str):
        raise FinancesError(f"{name} must be a Decimal, an integer or a decimal string")
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        raise FinancesError(f"{name} is not a number: {value!r}") from None
    if not amount.is_finite():
        raise FinancesError(f"{name} must be a finite number")
    if amount < 0:
        raise FinancesError(f"{name} cannot be negative")
    return amount


@dataclass(frozen=True)
class User:
    id: str
    email: str | None
    name: str | None


@dataclass(frozen=True)
class MessageStatus:
    """Where a person stands against the message cap, which counts the messages the model
    answers."""

    limit: int
    left: int
    next_free: datetime | None
    """When a counted message next leaves the window, which raises left by one or, at none left,
    allows the next message; None while the window holds no counted message."""


@dataclass(frozen=True)
class VerifiedToken:
    user: User
    expires_at: datetime


@dataclass(frozen=True)
class Finances:
    """The person's monthly finances in ₪; None marks a figure not yet told.

    Fields run from money coming in to money going out, the order missing() lists them, so the
    agent asks in that order too."""

    net_fixed_income: Decimal | None = None
    fixed_expenses: Decimal | None = None

    def missing(self) -> tuple[str, ...]:
        return tuple(name for name in _MONEY_FIELDS if getattr(self, name) is None)

    def has_figures(self) -> bool:
        """The person has told at least one figure, by taking the help path for the ceiling."""
        return len(self.missing()) < len(_MONEY_FIELDS)

    def merged(self, update: Mapping[str, object]) -> "Finances":
        unknown = sorted(set(update) - set(_MONEY_FIELDS))
        if unknown:
            raise FinancesError(f"Unknown finances field: {', '.join(unknown)}")
        converted = {name: _money(name, value) for name, value in update.items()}
        return replace(self, **converted)

    def engine_profile(self) -> dict[str, str]:
        """The engine's Profile arguments, as decimal strings."""
        missing = self.missing()
        if missing:
            raise FinancesError(f"Finances are incomplete; still missing: {', '.join(missing)}")
        return {name: str(getattr(self, name)) for name in _MONEY_FIELDS}


# The payment assumed for a check with no ceiling: the term card searches it as a ceiling, and
# an open-term offer saved before a term is confirmed keeps its first payment under it.
FIRST_PAYMENT_TARGET = Decimal(1000)


# The longest goal a loan is saved with, so a check's title fits its row of the page's checks
# list. A check saved before the limit may hold a longer one.
PURPOSE_MAX_LENGTH = 12


@dataclass(frozen=True)
class LoanRequest:
    """purpose is the loan's goal, a few words that only name the check, and None when the person
    named none; amount is in ₪. mortgage marks the loan as a
    track of a mortgage, which may run longer than a consumer loan and is priced with no worst
    case."""

    purpose: str | None
    amount: Decimal
    mortgage: bool = False

    def __post_init__(self) -> None:
        if self.amount <= 0:
            raise LoanError("amount must be greater than zero")


CeilingSource = Literal["stated", "finances"]


# The two loans of a rolling check, which run for the same months: the balloon is repaid whole
# from the car's sale, the regular loan repays the value the car loses.
Part = Literal["regular", "balloon"]
PARTS: Final[tuple[Part, ...]] = get_args(Part)

# MIN_PRINCIPAL and MAX_PRINCIPAL of the engine's limits, which the agent cannot import: the engine
# prices no consumer loan outside them, so a part of a rolling check stays within them.
MIN_PART = Decimal(10000)
MAX_PRINCIPAL = Decimal(10000000)
ROLLING_YEARS = range(1, 8)


class RollingPlanError(ValueError):
    """Amounts that make no rolling plan; field names the one at fault."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class RollingPlan:
    """A purchase financed by the two loans of a rolling check, amounts in ₪. The sale at the end
    repays the balloon and leaves the person their own capital."""

    price: Decimal
    own_capital: Decimal
    sale_price: Decimal
    """The price the person expects to sell the purchase for when the loans end."""
    months: int

    def __post_init__(self) -> None:
        if self.price <= 0:
            raise RollingPlanError("price", "price must be greater than zero")
        if self.own_capital <= 0:
            raise RollingPlanError("own_capital", "own_capital must be greater than zero")
        if self.borrowed < len(PARTS) * MIN_PART:
            raise RollingPlanError(
                "own_capital",
                f"own_capital leaves under {MIN_PART} to each loan at any sale_price",
            )
        for part in PARTS:
            if self.amount_of(part) < MIN_PART:
                raise RollingPlanError(
                    "sale_price", f"sale_price leaves the {part} loan under {MIN_PART}"
                )
        if self.amount_of("regular") > MAX_PRINCIPAL:
            raise RollingPlanError("price", f"price makes a regular loan over {MAX_PRINCIPAL}")
        if self.amount_of("balloon") > MAX_PRINCIPAL:
            raise RollingPlanError(
                "sale_price", f"sale_price makes a balloon loan over {MAX_PRINCIPAL}"
            )
        if self.months % 12 != 0 or self.months // 12 not in ROLLING_YEARS:
            raise RollingPlanError(
                "months",
                f"months must be whole years, {ROLLING_YEARS[0]} to {ROLLING_YEARS[-1]}",
            )

    def amount_of(self, part: Part) -> Decimal:
        if part == "balloon":
            return self.sale_price - self.own_capital
        return self.price - self.sale_price

    @property
    def borrowed(self) -> Decimal:
        """What the two loans borrow together."""
        return self.price - self.own_capital

    def to_json(self) -> dict[str, object]:
        return {
            "price": str(self.price),
            "own_capital": str(self.own_capital),
            "sale_price": str(self.sale_price),
            "months": self.months,
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> "RollingPlan":
        return cls(
            price=Decimal(data["price"]),
            own_capital=Decimal(data["own_capital"]),
            sale_price=Decimal(data["sale_price"]),
            months=data["months"],
        )


@dataclass(frozen=True, kw_only=True)
class Check:
    """What every kind of check shares; a check is always one of the subclasses. archived_at is
    set when the person archives the check, which makes it read-only; an archived check can
    always be restored."""

    id: str
    user_id: str
    created_at: datetime
    archived_at: datetime | None = None

    def __post_init__(self) -> None:
        assert type(self) is not Check, "a check is one of the kinds"
        _require_utc("created_at", self.created_at)
        if self.archived_at is not None:
            _require_utc("archived_at", self.archived_at)

    def copied(self, check_id: str, at: datetime) -> "Check":
        """This check as a new, open check of the same person made at at, with what it holds."""
        raise NotImplementedError


@dataclass(frozen=True, kw_only=True)
class _Borrowing(Check):
    """A check that may hold a payment ceiling. The ceiling is either stated by the person or
    derived from their finances, and ceiling_source says which; the two are set together."""

    payment_ceiling: Decimal | None = None
    ceiling_source: CeilingSource | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        assert (self.payment_ceiling is None) == (self.ceiling_source is None), (
            "payment_ceiling and ceiling_source are set together"
        )


@dataclass(frozen=True, kw_only=True)
class NewCheck(_Borrowing):
    """A check with no loan yet. It becomes a loan's check, a mortgage folder or a rolling check,
    once."""

    def with_loan(self, loan: LoanRequest) -> "LoanCheck":
        return LoanCheck(
            id=self.id,
            user_id=self.user_id,
            created_at=self.created_at,
            archived_at=self.archived_at,
            payment_ceiling=self.payment_ceiling,
            ceiling_source=self.ceiling_source,
            loan=loan,
        )

    def as_rolling(self, plan: RollingPlan, purpose: str | None) -> "RollingCheck":
        return RollingCheck(
            id=self.id,
            user_id=self.user_id,
            created_at=self.created_at,
            archived_at=self.archived_at,
            payment_ceiling=self.payment_ceiling,
            ceiling_source=self.ceiling_source,
            plan=plan,
            purpose=purpose,
        )

    def as_folder(self) -> "MortgageFolder":
        """The folder this check becomes; a folder keeps no ceiling."""
        return MortgageFolder(
            id=self.id,
            user_id=self.user_id,
            created_at=self.created_at,
            archived_at=self.archived_at,
        )

    def copied(self, check_id: str, at: datetime) -> "NewCheck":
        return replace(self, id=check_id, created_at=at, archived_at=None)


@dataclass(frozen=True, kw_only=True)
class LoanCheck(_Borrowing):
    """A check of one loan. Its term is None until set."""

    loan: LoanRequest
    term_months: int | None = None

    def as_track(self, folder_id: str) -> "TrackCheck":
        return TrackCheck(
            id=self.id,
            user_id=self.user_id,
            created_at=self.created_at,
            archived_at=self.archived_at,
            payment_ceiling=self.payment_ceiling,
            ceiling_source=self.ceiling_source,
            loan=self.loan,
            term_months=self.term_months,
            folder_id=folder_id,
        )

    def copied(self, check_id: str, at: datetime) -> "LoanCheck":
        """A copy sits in no folder, so a track's copy is a loan's check."""
        return LoanCheck(
            id=check_id,
            user_id=self.user_id,
            created_at=at,
            payment_ceiling=self.payment_ceiling,
            ceiling_source=self.ceiling_source,
            loan=self.loan,
            term_months=self.term_months,
        )


@dataclass(frozen=True, kw_only=True)
class TrackCheck(LoanCheck):
    """The check of one track of a mortgage, in the folder its plan belongs to."""

    folder_id: str


@dataclass(frozen=True, kw_only=True)
class MortgageFolder(Check):
    """A check that stands for the person's whole mortgage: it holds no loan, and the tracks
    loaded into it open as checks of their own. lender is the one bank the folder's tracks name,
    set when the first of them load; None while no loaded track named one."""

    lender: str | None = None

    def copied(self, check_id: str, at: datetime) -> "MortgageFolder":
        return replace(self, id=check_id, created_at=at, archived_at=None)


@dataclass(frozen=True, kw_only=True)
class RollingCheck(_Borrowing):
    """A check of one purchase financed by a regular loan and a balloon for the same months. Its
    ceiling is on the two payments together. purpose is the goal of both loans, None when the
    person named none. A rolling check is not cloned, so copied raises."""

    plan: RollingPlan
    purpose: str | None = None

    def part_check(self, part: Part) -> LoanCheck:
        """The loan check of one part, under this check's id, so what prices and saves a loan's
        offers does the same for a part. It holds no ceiling, which no part has on its own."""
        return LoanCheck(
            id=self.id,
            user_id=self.user_id,
            created_at=self.created_at,
            archived_at=self.archived_at,
            loan=LoanRequest(self.purpose, self.plan.amount_of(part)),
            term_months=self.plan.months,
        )


# A check that may hold a ceiling: every kind but a folder.
BorrowingCheck = NewCheck | LoanCheck | RollingCheck


# An example illustrates a loan before any lender's offer; nobody can take it, and a check that
# holds a real offer of its loan amount holds no example.
OptionSource = Literal["example", "offer"]


# How a loan's rate today stands against the published average rate of its kind: the engine
# calls it similar within a set band of percentage points.
RateAgainstMarket = Literal["above", "similar", "below"]


@dataclass(frozen=True)
class OptionPrice:
    """The loan's rate today against the market, as the engine priced it."""

    rate_today: Decimal
    """The annual percent charged in the first month; on top of the CPI for a linked loan."""
    against_market: RateAgainstMarket | None
    """None for a consumer loan linked to the CPI, whose rate is not comparable with the unlinked
    average, and for a loan with no average."""
    market_rate: Decimal | None
    """The Bank of Israel average annual percent the rate is shown beside: on new unlinked
    household consumer loans, or for a mortgage's fixed track on new housing loans at a fixed
    rate linked as it is, or for a mortgage's unlinked prime track today's prime plus the
    entered average margin on such tracks. None, with its month, for a loan with no average."""
    market_rate_month: date | None

    def to_json(self) -> dict[str, str | None]:
        return {
            "rate_today": str(self.rate_today),
            "against_market": self.against_market,
            "market_rate": None if self.market_rate is None else str(self.market_rate),
            "market_rate_month": (
                None if self.market_rate_month is None else self.market_rate_month.isoformat()
            ),
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> "OptionPrice":
        against = data["against_market"]
        if against is not None and against not in get_args(RateAgainstMarket):
            raise ValueError(f"Unknown rate comparison: {against!r}")
        return cls(
            rate_today=Decimal(data["rate_today"]),
            against_market=against,
            market_rate=None if data["market_rate"] is None else Decimal(data["market_rate"]),
            market_rate_month=(
                None
                if data["market_rate_month"] is None
                else date.fromisoformat(data["market_rate_month"])
            ),
        )


@dataclass(frozen=True)
class UntilChange:
    """A fixed mortgage track's figures up to the month its rate changes to one not known
    today."""

    months: int
    """The monthly payments at today's rate before the change."""
    paid: Decimal
    """The total of those payments."""
    balance: Decimal
    """The balance left when the rate changes."""

    def to_json(self) -> dict[str, object]:
        return {"months": self.months, "paid": str(self.paid), "balance": str(self.balance)}

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> "UntilChange":
        return cls(
            months=data["months"], paid=Decimal(data["paid"]), balance=Decimal(data["balance"])
        )


@dataclass(frozen=True)
class OptionFigures:
    first_payment: Decimal
    payment_after_grace: Decimal | None
    """The payment of the first month past the grace period; None for a track with no grace
    period, and in figures stored by a release whose engine reported no such payment."""
    peak_payment: Decimal
    worst_peak_payment: Decimal | None
    worst_start: date | None
    worst_end: date | None
    total_paid_low: Decimal | None
    total_paid_high: Decimal | None
    """The lowest and highest total repaid across the historical windows; None, like the worst
    window, for a payment that never moves."""
    balloon_due: Decimal | None
    total_paid: Decimal
    rate_as_of: date
    cpi_as_of: date
    price: OptionPrice | None
    """None when the stored figures hold no price: those of an option saved by a release whose
    engine reported no rates."""
    until_change: UntilChange | None
    """None for a track whose rate never changes to an unknown one, and in figures stored by a
    release whose engine reported no rate change."""

    @property
    def lasting_payment(self) -> Decimal:
        """The first payment that repays by the track's method, past any grace period."""
        if self.payment_after_grace is not None:
            return self.payment_after_grace
        return self.first_payment

    def to_json(self) -> dict[str, object]:
        """The one encoding of the figures, stored and sent to the page alike: money as decimal
        strings, dates as ISO strings."""
        return {
            "first_payment": str(self.first_payment),
            "payment_after_grace": _text_or_none(self.payment_after_grace),
            "peak_payment": str(self.peak_payment),
            "worst_peak_payment": _text_or_none(self.worst_peak_payment),
            "worst_start": _iso_or_none(self.worst_start),
            "worst_end": _iso_or_none(self.worst_end),
            "total_paid_low": _text_or_none(self.total_paid_low),
            "total_paid_high": _text_or_none(self.total_paid_high),
            "balloon_due": _text_or_none(self.balloon_due),
            "total_paid": str(self.total_paid),
            "rate_as_of": self.rate_as_of.isoformat(),
            "cpi_as_of": self.cpi_as_of.isoformat(),
            "price": None if self.price is None else self.price.to_json(),
            "until_change": None if self.until_change is None else self.until_change.to_json(),
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> "OptionFigures":
        # payment_after_grace, price and until_change are the keys stored figures may lack.
        after_grace = data.get("payment_after_grace")
        price = data.get("price")
        until_change = data.get("until_change")
        return cls(
            first_payment=Decimal(data["first_payment"]),
            payment_after_grace=_decimal_or_none(after_grace),
            peak_payment=Decimal(data["peak_payment"]),
            worst_peak_payment=_decimal_or_none(data["worst_peak_payment"]),
            worst_start=_date_or_none(data["worst_start"]),
            worst_end=_date_or_none(data["worst_end"]),
            total_paid_low=_decimal_or_none(data["total_paid_low"]),
            total_paid_high=_decimal_or_none(data["total_paid_high"]),
            balloon_due=_decimal_or_none(data["balloon_due"]),
            total_paid=Decimal(data["total_paid"]),
            rate_as_of=date.fromisoformat(data["rate_as_of"]),
            cpi_as_of=date.fromisoformat(data["cpi_as_of"]),
            price=None if price is None else OptionPrice.from_json(price),
            until_change=None if until_change is None else UntilChange.from_json(until_change),
        )


def _decimal_or_none(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


def _text_or_none(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _date_or_none(value: str | None) -> date | None:
    return None if value is None else date.fromisoformat(value)


def _iso_or_none(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


@dataclass(frozen=True)
class Option:
    id: str
    check_id: str
    loan: Mapping[str, object]
    source: OptionSource
    lender: str | None
    offer_date: date | None
    max_term_months: int | None
    """For a real offer that leaves its term open, the longest term its lender allows; the offer
    is priced at the check's term up to it."""
    summary: OptionFigures
    created_at: datetime
    existing: bool = False
    """Marks the person's existing loan, a track of a mortgage they already hold, as against an
    offer or an example they may take."""

    def __post_init__(self) -> None:
        _require_utc("created_at", self.created_at)

    @property
    def principal(self) -> Decimal:
        """The loan's total principal; a saved loan's principals are decimal strings or
        integers."""
        tracks = cast(list[Mapping[str, object]], self.loan["tracks"])
        return sum((Decimal(cast(str | int, track["principal"])) for track in tracks), Decimal(0))

    @property
    def interest_cost(self) -> Decimal:
        """What the loan costs over its principal at today's terms: its total paid on the base
        path minus the principal, so for a linked loan the CPI's rise is in it too."""
        return self.summary.total_paid - self.principal

    def for_term(self, term_months: int | None) -> bool:
        """Whether the option is one for the check's term: every track runs for it, or the check
        has no term yet. Options of different terms are never compared, since a term alone moves
        the payment and the total."""
        if term_months is None:
            return True
        tracks = cast(list[Mapping[str, object]], self.loan["tracks"])
        return all(track["term_months"] == term_months for track in tracks)


def whole_balloon(track: Mapping[str, object]) -> bool:
    """Whether the track pays the interest alone each month and all its principal at the end."""
    return track["method"] == "balloon" and Decimal(str(track["balloon_amount"])) == Decimal(
        str(track["principal"])
    )


def part_of(option: Option) -> Part:
    """The part of a rolling check an option is for."""
    (track,) = cast(list[Mapping[str, object]], option.loan["tracks"])
    return part_of_track(track)


def part_of_track(track: Mapping[str, object]) -> Part:
    """The part of a rolling check a track is for, told by its repayment method: a balloon on
    the whole principal is the balloon part, any other loan the regular part."""
    return "balloon" if whole_balloon(track) else "regular"


def quote_covers(
    amount: Decimal,
    term_months: int,
    max_term_months: int | None,
    loan_amount: Decimal,
    check_term_months: int | None,
) -> bool:
    """Whether what a lender quoted covers the check's loan as it stands: at least the loan
    amount, for the check's term. A fixed term covers only itself and an open one every term up
    to its maximum; a check with no term yet takes any. An offer that does not cover the check
    waits for its lender's answer, since only the lender can say it lends the loan amount for
    the check's term on the same terms."""
    if amount < loan_amount:
        return False
    if check_term_months is None:
        return True
    if max_term_months is None:
        return term_months == check_term_months
    return max_term_months >= check_term_months


def compares_options(
    options: Iterable[Option], named_ids: Collection[str], term_months: int | None
) -> bool:
    """Whether a recommendation compares more than one option: the options its card shows, those
    it names and every other one for the check's term, number more than one. One option alone
    is evaluated, not recommended."""
    shown = [option for option in options if option.id in named_ids or option.for_term(term_months)]
    return len(shown) > 1


@dataclass(frozen=True)
class Recommendation:
    check_id: str
    preferred_option_id: str
    alternative_option_id: str | None
    reasoning: str
    loan_amount: Decimal
    payment_ceiling: Decimal | None
    created_at: datetime
    # What the person said when they chose the preferred option themselves, in their words;
    # None when the rule chose it.
    person_choice: str | None = None

    def __post_init__(self) -> None:
        _require_utc("created_at", self.created_at)

    @property
    def checked(self) -> bool:
        return self.payment_ceiling is not None

    @property
    def named_option_ids(self) -> tuple[str, ...]:
        """The preferred option's id, then the alternative's when there is one."""
        if self.alternative_option_id is None:
            return (self.preferred_option_id,)
        return (self.preferred_option_id, self.alternative_option_id)


@dataclass(frozen=True)
class TakenLoan:
    """The loan the person reported taking on one of the check's offers, priced on the terms its
    lender approved, which may differ from the offer's. It is a report until the person confirms
    it with the day of its first payment and, when they know it, the day the loan was paid out,
    which prices its first period by the day. A check holds one at most."""

    check_id: str
    offer_id: str
    """The offer the loan was taken on, which stays in the check as its lender quoted it."""
    lender: str
    loan: Mapping[str, object]
    """The loan as approved: one track for the check's loan amount."""
    summary: OptionFigures
    balances: tuple[Decimal, ...]
    """The balance left after each monthly payment, on the figures the loan was priced with."""
    differs: bool
    """Whether the approved terms are other than the offer's."""
    started_on: date | None
    """The day the person gave for the loan's start, which is the day of its first payment; None
    while the report awaits the person's confirmation."""
    created_at: datetime
    paid_out_on: date | None = None
    """The day the lender paid the loan out, from which the first payment's interest is counted;
    None while the report awaits confirmation, and for a loan confirmed with its first payment's
    day alone, which is priced with a whole first month."""

    def __post_init__(self) -> None:
        _require_utc("created_at", self.created_at)

    @property
    def confirmed(self) -> bool:
        return self.started_on is not None

    @property
    def term_months(self) -> int:
        (track,) = cast(list[Mapping[str, object]], self.loan["tracks"])
        return cast(int, track["term_months"])

    def standing(self, today: date) -> "TakenStanding":
        """Where the confirmed loan stands on today: the months left to pay and the balance
        left, the whole principal before the first payment."""
        assert self.started_on is not None, "only a confirmed loan has started"
        paid = payments_made(self.started_on, today, self.term_months)
        if paid == 0:
            (track,) = cast(list[Mapping[str, object]], self.loan["tracks"])
            balance = Decimal(cast(str | int, track["principal"]))
        else:
            balance = self.balances[paid - 1]
        return TakenStanding(months_left=self.term_months - paid, balance=balance)


@dataclass(frozen=True)
class TakenStanding:
    months_left: int
    balance: Decimal


def payments_made(started_on: date, today: date, term_months: int) -> int:
    """How many monthly payments of a loan fell due by today: the first on the day the loan
    started, which is the day the person gave for it, then one on that day of every month, up to
    the loan's term."""
    months = (today.year - started_on.year) * 12 + today.month - started_on.month
    if today.day < started_on.day:
        months -= 1
    return max(0, min(months + 1, term_months))


@dataclass(frozen=True)
class PartChoice:
    """What a rolling recommendation names for one part, by option id."""

    preferred: str | None
    """None while the part has no real offer."""
    alternative: str | None
    person_choice: str | None
    """The option the person picked for the part themselves; None when the rule chose it."""


def shekels(amount: Decimal) -> Decimal:
    """The amount to the shekel, as the person reads it."""
    return amount.quantize(Decimal(1), ROUND_HALF_UP)


def within_ceiling(payment: Decimal, ceiling: Decimal) -> bool:
    """Whether a payment fits a ceiling. Both are compared in whole shekels, as the person reads
    them, so a payment is never above a ceiling stated as the same figure."""
    return shekels(payment) <= shekels(ceiling)


def within_ceiling_together(payment_together: Decimal, ceiling: Decimal | None) -> bool:
    """Whether the two payments of a rolling check, summed, fit its ceiling; every sum does when
    there is no ceiling."""
    return ceiling is None or within_ceiling(payment_together, ceiling)


@dataclass(frozen=True)
class RollingRecommendation:
    """The options a rolling check recommends, one of each part, and the two payments its
    ceiling is tested against."""

    check_id: str
    regular: PartChoice
    balloon: PartChoice
    payment_ceiling: Decimal | None
    ceiling_source: CeilingSource | None
    payment_together: Decimal
    """The monthly payments of the two parts, summed."""
    example_parts: tuple[Part, ...]
    """The parts with no real offer, whose payment in the sum is an example's."""
    reasoning: str

    def choice(self, part: Part) -> PartChoice:
        return self.regular if part == "regular" else self.balloon

    @property
    def checked(self) -> bool:
        return self.payment_ceiling is not None

    @property
    def above_ceiling(self) -> bool:
        """The two payments together pass the ceiling; False without one."""
        return not within_ceiling_together(self.payment_together, self.payment_ceiling)

    @property
    def compares_options(self) -> bool:
        """A part has more than one offer, so the recommendation ranks them; one offer per part
        is evaluated, not recommended."""
        return any(self.choice(part).alternative is not None for part in PARTS)

    def to_json(self) -> dict[str, object]:
        return {
            "check_id": self.check_id,
            "regular": asdict(self.regular),
            "balloon": asdict(self.balloon),
            "payment_ceiling": _text_or_none(self.payment_ceiling),
            "ceiling_source": self.ceiling_source,
            "payment_together": str(self.payment_together),
            "example_parts": list(self.example_parts),
            "reasoning": self.reasoning,
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> "RollingRecommendation":
        return cls(
            check_id=data["check_id"],
            regular=PartChoice(**data["regular"]),
            balloon=PartChoice(**data["balloon"]),
            payment_ceiling=_decimal_or_none(data["payment_ceiling"]),
            ceiling_source=data["ceiling_source"],
            payment_together=Decimal(data["payment_together"]),
            example_parts=tuple(data["example_parts"]),
            reasoning=data["reasoning"],
        )


# The loans an offer of open type may mean, in the order its card lists them. prime_margin is
# prime plus the stated number, prime_total prices prime at the stated number's total rate
# today, fixed_unlinked and fixed_linked are a fixed rate without and with linkage to the CPI.
ReadingKind = Literal["prime_margin", "prime_total", "fixed_unlinked", "fixed_linked"]
_READING_KINDS: tuple[str, ...] = get_args(ReadingKind)
# The words of an offer that name its type, which the offer says in Hebrew.
TypeWord = Literal["prime", "fixed", "linked"]


@dataclass(frozen=True)
class Reading:
    kind: ReadingKind
    track: Mapping[str, object]
    """The engine's Track arguments of this reading's loan."""
    first_payment: Decimal
    total_rate: Decimal
    """The annual percent charged today."""
    approximate: bool
    """Set for the linked reading of an offer that quotes only its payment, whose rate is the one
    that gives the payment unlinked."""

    def to_json(self) -> dict[str, object]:
        """The one encoding of a reading, in the engine's results, the events and the store."""
        return {
            "kind": self.kind,
            "track": dict(self.track),
            "first_payment": str(self.first_payment),
            "total_rate": str(self.total_rate),
            "approximate": self.approximate,
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> "Reading":
        kind = data["kind"]
        if kind not in _READING_KINDS:
            raise ValueError(f"Unknown reading kind: {kind!r}")
        return cls(
            kind=kind,
            track=data["track"],
            first_payment=Decimal(data["first_payment"]),
            total_rate=Decimal(data["total_rate"]),
            approximate=data["approximate"],
        )


def grace_months_of(track: Mapping[str, object]) -> int:
    """The months at the track's start that pay the interest alone. A track with no grace period
    may leave grace_months out."""
    return cast(int, track.get("grace_months", 0))


@dataclass(frozen=True)
class AwaitingOffer:
    """A lender's offer that waits on its lender's answer, kept with its readings: one whose words
    leave its type open, until the person tells which reading the lender meant, or one whose
    quote does not cover the check (less than its loan, or another term than its own), until the
    lender says whether it lends the loan amount for the check's term on the same terms. The
    offer states a rate, quotes a payment, or both."""

    id: str
    check_id: str
    lender: str
    amount: Decimal
    """The amount the lender quoted, which may differ from the check's loan."""
    term_months: int
    max_term_months: int | None
    """The longest term the lender allows, kept for the saved offer; None for an offer of a fixed
    term, as one described in words is."""
    stated_rate: Decimal | None
    monthly_payment: Decimal | None
    payment_rate: Decimal | None
    """The fixed rate that gives monthly_payment; None when the offer quotes no payment."""
    type_words: tuple[TypeWord, ...]
    readings: tuple[Reading, ...]
    likely: ReadingKind | None
    """The reading the offer's words point to, when they point to one."""
    prime: Decimal
    rate_as_of: date
    created_at: datetime

    def __post_init__(self) -> None:
        _require_utc("created_at", self.created_at)

    def covers(self, loan_amount: Decimal, check_term_months: int | None) -> bool:
        return quote_covers(
            self.amount, self.term_months, self.max_term_months, loan_amount, check_term_months
        )


# planned: computed on the folder's form at the market's averages. offered: computed there at a
# bank's rates. held: the person's own mortgage, loaded from its payoff statement.
PlanState = Literal["planned", "offered", "held"]


@dataclass(frozen=True)
class OfferRates:
    """The rates a bank offered a mortgage at, annual percent: its unlinked fixed rate, its
    margin over prime (negative under it) and its CPI-linked fixed rate."""

    fixed_rate: Decimal
    prime_margin: Decimal
    linked_rate: Decimal


@dataclass(frozen=True)
class PlanTerms:
    """What a mortgage plan was made with. The amount, the payment ceiling and the term are the
    plan form's, None for a mortgage loaded any other way and where the form gave none; only an
    offered plan holds an offer. A plan of any state may hold a ceiling the person
    stated in the folder's chat, which replaces the form's."""

    state: PlanState
    amount: Decimal | None
    payment_ceiling: Decimal | None
    term_months: int | None
    offer: OfferRates | None

    def __post_init__(self) -> None:
        assert (self.state == "offered") == (self.offer is not None), (
            "an offered plan, and only one, holds the offer's rates"
        )


HELD_TERMS = PlanTerms("held", None, None, None, None)


@dataclass(frozen=True)
class MortgageTrack:
    """A track of a mortgage plan: the check that holds its loan and its chat, its place in the
    plan, and its name as the lender gives it, None when the person's text left it out."""

    check_id: str
    position: int
    name: str | None


@dataclass(frozen=True)
class MortgagePlan:
    """The plan a mortgage folder holds, with its tracks in position order. Positions are
    unique and may skip: a deleted track leaves a gap."""

    id: str
    folder_id: str
    terms: PlanTerms
    created_at: datetime
    tracks: tuple[MortgageTrack, ...]

    def __post_init__(self) -> None:
        _require_utc("created_at", self.created_at)
        positions = [track.position for track in self.tracks]
        assert positions == sorted(set(positions)), "tracks are in position order, each its own"


@dataclass(frozen=True)
class PlanTotals:
    """What tracks of a mortgage owe, pay in their first month and repay together, each the sum
    of the tracks' exact amounts. A total is rounded for reading after the tracks are added, so
    it may stand 1 ₪ from the sum of the tracks' own rounded figures."""

    balance: Decimal
    first_payment: Decimal
    total_paid: Decimal


def plan_totals(tracks: Iterable[Option]) -> PlanTotals:
    """tracks holds each track's own loan as its check prices it."""
    balance = payment = paid = Decimal(0)
    for track in tracks:
        balance += track.principal
        payment += track.summary.first_payment
        paid += track.summary.total_paid
    return PlanTotals(balance, payment, paid)


_NAME_NUMBER = re.compile(r"\d+$")


def track_positions(last: int, names: Sequence[str | None]) -> list[int]:
    """The position of each track of a load, by its name in the order given, in a plan whose
    last position is last (0 for a plan with no track): the tracks are placed after it by the
    number each name ends with, as a bank's statement lists them, and those whose name ends
    with none, or that have no name, follow; equal numbers keep the order given."""

    def number(name: str | None) -> float:
        found = None if name is None else _NAME_NUMBER.search(name)
        return float("inf") if found is None else int(found.group())

    placed = sorted(range(len(names)), key=lambda index: number(names[index]))
    positions = [0] * len(names)
    for place, index in enumerate(placed, last + 1):
        positions[index] = place
    return positions
