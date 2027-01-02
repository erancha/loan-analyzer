"""The JSON bodies of the checks routes. Money travels as decimal strings, both ways,
so no amount passes through a binary float; dates and datetimes are ISO strings."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Self, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from loan_agent.application.loaded_tracks import MAX_TRACKS
from loan_agent.application.mortgage_plan import PlanOffer
from loan_agent.application.rolling_tools import awaiting_part
from loan_agent.application.statement import CorrectedTrack
from loan_agent.application.tool_arguments import (
    MAX_ANNUAL_RATE,
    MAX_MORTGAGE_TERM,
    MAX_PRIME_SHARE,
    MAX_PRIME_SPREAD,
    MIN_ANNUAL_RATE,
    MIN_MORTGAGE_TERM,
    MIN_PRIME_SPREAD,
    MIN_TERM,
)
from loan_agent.domain.models import (
    PURPOSE_MAX_LENGTH,
    AwaitingOffer,
    BorrowingCheck,
    CeilingSource,
    Check,
    Finances,
    LoanRequest,
    MortgageFolder,
    MortgageTrack,
    NewCheck,
    Option,
    OptionFigures,
    OptionSource,
    Part,
    PartChoice,
    PlanTotals,
    ReadingKind,
    RollingCheck,
    RollingPlan,
    RollingRecommendation,
    TakenLoan,
    TrackCheck,
)
from loan_agent.domain.models import Recommendation as DomainRecommendation
from loan_agent.ports.engine import PlanRates
from loan_agent.ports.repositories import MessageSpan


class CreatedCheck(BaseModel):
    id: str


class RecommendationSummary(BaseModel):
    preferred_option_id: str
    alternative_option_id: str | None
    loan_amount: Decimal
    payment_ceiling: Decimal | None
    checked: bool
    """The recommendation was checked against a payment ceiling."""
    created_at: datetime

    @classmethod
    def of(cls, recommendation: DomainRecommendation) -> Self:
        return cls.model_validate(recommendation, from_attributes=True)


class Recommendation(RecommendationSummary):
    reasoning: str


class AwaitingSummary(BaseModel):
    """An offer that awaits its lender's answer, as the checks list links to it."""

    id: str
    lender: str
    monthly_payment: Decimal | None

    @classmethod
    def of(cls, offer: AwaitingOffer) -> Self:
        return cls(id=offer.id, lender=offer.lender, monthly_payment=offer.monthly_payment)


class RollingAwaitingSummary(AwaitingSummary):
    """An offer of a rolling check that awaits its lender's answer, with the part it is for."""

    part: Part

    @classmethod
    def of(cls, offer: AwaitingOffer) -> Self:
        return cls(**AwaitingSummary.of(offer).model_dump(), part=awaiting_part(offer))


class RollingPlanView(BaseModel):
    """A rolling check's plan: the figures the person gave, the amount of each of its two loans,
    which run for months, and what the two borrow together."""

    price: Decimal
    own_capital: Decimal
    sale_price: Decimal
    months: int
    regular: Decimal
    balloon: Decimal
    borrowed: Decimal

    @classmethod
    def of(cls, plan: RollingPlan) -> Self:
        return cls(
            price=plan.price,
            own_capital=plan.own_capital,
            sale_price=plan.sale_price,
            months=plan.months,
            regular=plan.amount_of("regular"),
            balloon=plan.amount_of("balloon"),
            borrowed=plan.borrowed,
        )


class PartChoiceView(BaseModel):
    """The offers a rolling recommendation names for one part."""

    preferred_option_id: str | None
    """None while the part has no real offer."""
    alternative_option_id: str | None

    @classmethod
    def of(cls, choice: PartChoice) -> Self:
        return cls(preferred_option_id=choice.preferred, alternative_option_id=choice.alternative)


class RollingRecommendationSummary(BaseModel):
    regular: PartChoiceView
    balloon: PartChoiceView
    payment_together: Decimal
    """The highest monthly payments of the two parts, summed."""
    payment_ceiling: Decimal | None
    checked: bool
    """The two payments together were checked against a payment ceiling."""
    above_ceiling: bool
    example_parts: list[Part]
    """The parts with no real offer, whose payment in the sum is an example's."""

    @classmethod
    def of(cls, recommendation: RollingRecommendation) -> Self:
        return cls(
            regular=PartChoiceView.of(recommendation.regular),
            balloon=PartChoiceView.of(recommendation.balloon),
            payment_together=recommendation.payment_together,
            payment_ceiling=recommendation.payment_ceiling,
            checked=recommendation.checked,
            above_ceiling=recommendation.above_ceiling,
            example_parts=list(recommendation.example_parts),
        )


class RollingRecommendationView(RollingRecommendationSummary):
    reasoning: str

    @classmethod
    def of(cls, recommendation: RollingRecommendation) -> Self:
        summary = RollingRecommendationSummary.of(recommendation)
        return cls(**dict(summary), reasoning=recommendation.reasoning)


class TrackSummary(BaseModel):
    """A loaded mortgage track as its line under its folder shows it."""

    name: str | None
    """The track's name as the bank gives it; None when the person's text left it out."""
    position: int
    """Where the track stands among its folder's; a folder's positions may skip."""
    rate_kind: Literal["fixed", "prime", "changing"]
    """changing for a rate fixed until a change month within the track's term."""
    rate_today: Decimal
    """The annual percent charged in the first month."""
    cpi_linked: bool
    first_payment: Decimal
    """The first month's payment, which the folder totals over its tracks."""
    total_paid: Decimal
    """Everything the track repays over its months, interest included, at its rate and the CPI
    as assumed today; the folder totals it over its tracks."""

    @classmethod
    def of(cls, existing: Option, placed: MortgageTrack) -> Self | None:
        """existing is the option a loaded track's check holds of the person's own loan, and
        placed its track in the folder's plan; None when its stored figures hold no price."""
        price = existing.summary.price
        if price is None:
            return None
        (track,) = cast(list[Mapping[str, object]], existing.loan["tracks"])
        kind = "changing" if "rate_changes_after_months" in track else track["rate_kind"]
        return cls(
            name=placed.name,
            position=placed.position,
            rate_kind=cast(Any, kind),
            rate_today=price.rate_today,
            cpi_linked=cast(bool, track["cpi_linked"]),
            first_payment=existing.summary.first_payment,
            total_paid=existing.summary.total_paid,
        )


class MessageSpanView(BaseModel):
    """When a check's conversation began and when it last moved, as the checks list dates it."""

    first_at: datetime
    last_at: datetime

    @classmethod
    def of(cls, span: MessageSpan) -> Self:
        return cls(first_at=span.first_at, last_at=span.last_at)


class PlanTotalsView(BaseModel):
    """What a folder's tracks owe, pay in their first month and repay together, each the sum of
    the tracks' exact amounts."""

    balance: Decimal
    first_payment: Decimal
    total_paid: Decimal

    @classmethod
    def of(cls, totals: PlanTotals) -> Self:
        return cls(
            balance=totals.balance,
            first_payment=totals.first_payment,
            total_paid=totals.total_paid,
        )


class _Listed(BaseModel):
    """What the checks list holds of a check of any kind."""

    id: str
    created_at: datetime
    archived: bool
    """Closed by the person; the check is read-only until restored."""
    messages: MessageSpanView | None
    """None until the person sends the check a message; before that it shows only the opening
    card."""


class NewCheckSummary(_Listed):
    """A check with no loan yet, which is no folder either."""

    kind: Literal["new"] = "new"
    has_finances: bool
    """The check holds a payment ceiling or the person told a finances figure: something its
    finances line shows."""


class TakenSummary(BaseModel):
    """What the checks list holds of the loan a check's person confirmed taking. The page counts
    the months left from the day it started."""

    lender: str
    started_on: date
    term_months: int

    @classmethod
    def of(cls, taken: TakenLoan) -> Self:
        assert taken.started_on is not None, "the list holds confirmed loans alone"
        return cls(lender=taken.lender, started_on=taken.started_on, term_months=taken.term_months)


class _ListedLoan(_Listed):
    """What the checks list holds of a check with a loan."""

    loan: LoanRequest
    term_months: int | None
    """The term the person confirmed; None until then."""
    recommendation: RecommendationSummary | None
    taken: TakenSummary | None
    """The loan the person confirmed taking; None while the check compares offers."""
    recommends_examples_only: bool
    """Every option the recommendation names is an example nobody can take."""
    compares_options: bool
    """The recommendation's card shows more than one option, so it ranks them; one option alone
    is evaluated, not recommended. False without a recommendation."""
    has_finances: bool
    """The check holds a payment ceiling or the person told a finances figure: something its
    finances line shows."""
    awaiting_offers: list[AwaitingSummary]
    """Oldest first."""


class LoanCheckSummary(_ListedLoan):
    """A check of a loan the person opened."""

    kind: Literal["loan"] = "loan"


class TrackCheckSummary(_ListedLoan):
    """The check of a track loaded in a mortgage folder, which the list nests under it."""

    kind: Literal["track"] = "track"
    folder_id: str
    track: TrackSummary | None
    """The track's line under its folder; None when its stored figures hold no price."""
    recommends_plan_only: bool
    """The recommendation names only the track itself, which a plan priced at the market's
    averages: no bank offered it, so the list marks no offer as evaluated."""


class RollingCheckSummary(_Listed):
    """A check of one purchase financed by a regular loan and a balloon."""

    kind: Literal["rolling"] = "rolling"
    plan: RollingPlanView
    purpose: str | None
    recommendation: RollingRecommendationSummary | None
    """None until a part has a real offer."""
    compares_options: bool
    """A part has more than one offer, so the recommendation ranks them. False without a
    recommendation."""
    has_finances: bool
    """The check holds a payment ceiling or the person told a finances figure: something its
    finances line shows."""
    awaiting_offers: list[RollingAwaitingSummary]
    """Oldest first."""


class FolderSummary(_Listed):
    """A mortgage folder, which holds no loan; its tracks are checks of their own."""

    kind: Literal["folder"] = "folder"
    lender: str | None
    """The one bank the folder's tracks come from, which titles it in the list; None until a
    loaded track names one."""
    totals: PlanTotalsView | None
    """Over the folder's tracks listed with it, the open ones of a live folder and the archived
    ones of an archived folder; None for a folder with none."""


CheckSummary = Annotated[
    NewCheckSummary | LoanCheckSummary | TrackCheckSummary | RollingCheckSummary | FolderSummary,
    Field(discriminator="kind"),
]
"""A check in the checks list, in the shape of its kind, which kind names."""


@dataclass(frozen=True)
class ListedLoan:
    """What the list shows of a check's loan beyond the check itself."""

    recommendation: DomainRecommendation | None
    recommends_examples_only: bool
    compares_options: bool
    awaiting: list[AwaitingOffer]
    track: TrackSummary | None
    """Of a track's check; None for a check the person opened."""
    recommends_plan_only: bool
    """Of a track's check, as TrackCheckSummary states it; False for a check the person opened."""
    taken: TakenLoan | None
    """The loan the person confirmed taking; None while the check compares offers."""


@dataclass(frozen=True)
class HeldRolling:
    """What a rolling check holds beyond the check itself."""

    recommendation: RollingRecommendation | None
    awaiting: list[AwaitingOffer]


def check_summary(
    check: Check,
    messages: MessageSpan | None,
    finances: Finances,
    loan: ListedLoan | None,
    rolling: HeldRolling | None,
    totals: PlanTotals | None,
) -> CheckSummary:
    """check in the list's shape of its kind. loan is given for a check that holds a loan and
    for no other; rolling for a rolling check alone; totals for a folder that lists tracks."""
    listed = _Listed(
        id=check.id,
        created_at=check.created_at,
        archived=check.archived_at is not None,
        messages=None if messages is None else MessageSpanView.of(messages),
    ).model_dump()
    if isinstance(check, MortgageFolder):
        return FolderSummary(
            **listed,
            lender=check.lender,
            totals=None if totals is None else PlanTotalsView.of(totals),
        )
    assert isinstance(check, BorrowingCheck)
    has_finances = check.payment_ceiling is not None or finances.has_figures()
    if isinstance(check, RollingCheck):
        assert rolling is not None, f"check {check.id} is a rolling check"
        recommendation = rolling.recommendation
        return RollingCheckSummary(
            **listed,
            plan=RollingPlanView.of(check.plan),
            purpose=check.purpose,
            recommendation=None
            if recommendation is None
            else RollingRecommendationSummary.of(recommendation),
            compares_options=recommendation is not None and recommendation.compares_options,
            has_finances=has_finances,
            awaiting_offers=[RollingAwaitingSummary.of(offer) for offer in rolling.awaiting],
        )
    if isinstance(check, NewCheck):
        return NewCheckSummary(**listed, has_finances=has_finances)
    assert loan is not None, f"check {check.id} holds a loan"
    held = _ListedLoan(
        **listed,
        loan=check.loan,
        term_months=check.term_months,
        recommendation=None
        if loan.recommendation is None
        else RecommendationSummary.of(loan.recommendation),
        taken=None if loan.taken is None else TakenSummary.of(loan.taken),
        recommends_examples_only=loan.recommends_examples_only,
        compares_options=loan.compares_options,
        has_finances=has_finances,
        awaiting_offers=[AwaitingSummary.of(offer) for offer in loan.awaiting],
    )
    if isinstance(check, TrackCheck):
        return TrackCheckSummary(
            **dict(held),
            folder_id=check.folder_id,
            track=loan.track,
            recommends_plan_only=loan.recommends_plan_only,
        )
    return LoanCheckSummary(**dict(held))


class OptionView(BaseModel):
    id: str
    source: OptionSource
    lender: str | None
    offer_date: date | None
    max_term_months: int | None
    """The longest term a real offer allows, when it leaves the term open."""
    loan: dict[str, Any]
    """The engine's Loan arguments the option was priced with."""
    figures: OptionFigures
    created_at: datetime

    @classmethod
    def of(cls, option: Option) -> Self:
        return cls(
            id=option.id,
            source=option.source,
            lender=option.lender,
            offer_date=option.offer_date,
            max_term_months=option.max_term_months,
            loan=dict(option.loan),
            figures=option.summary,
            created_at=option.created_at,
        )


class MarketRates(BaseModel):
    """What the page sets an offer's rates against, the same for every check of one kind, a
    consumer loan's or a mortgage track's."""

    average: Decimal
    """The Bank of Israel's latest average rate, annual percent: on new consumer loans, or on
    new housing loans at a fixed unlinked rate."""
    above_from: Decimal
    """The annual percent over which the engine calls a rate above the average, not similar to
    it."""
    fixed_example: Decimal
    """The rate an empty box of the offer form shows for fixed interest: the average, rounded
    down to half a percent."""
    prime_margin_example: Decimal
    """The margin that box shows for a track over prime: the average less today's prime, rounded
    down to half a percent, and half a percent at least."""


class MortgagePlanRates(BaseModel):
    """The market's averages a bank's offer on the plan form starts at: the fixed unlinked rate,
    the CPI-linked rate on top of the CPI, and the entered average margin over prime, None
    while none is entered."""

    fixed_rate: Decimal
    linked_rate: Decimal
    prime_margin: Decimal | None


class AccountData(BaseModel):
    checks: list[CheckSummary]
    """The live checks, newest first."""
    archived_count: int
    """How many archived checks the person holds; the page fetches them when it shows them."""
    market_rates: MarketRates
    """For a consumer loan's check."""
    mortgage_market_rates: MarketRates
    """For a mortgage track's check."""
    mortgage_plan_rates: MortgagePlanRates
    """For a mortgage folder's plan form."""
    finances: Finances
    """The person's finances, shown in each of their checks."""


class _Viewed(BaseModel):
    """What a single check's answer holds of a check of any kind."""

    id: str
    created_at: datetime
    archived: bool


class NewCheckView(_Viewed):
    kind: Literal["new"] = "new"
    payment_ceiling: Decimal | None
    ceiling_source: CeilingSource | None
    finances: Finances
    """The person's finances, the same in each of their checks."""


class _ViewedLoan(_Viewed):
    """What a single check's answer holds of a check with a loan."""

    loan: LoanRequest
    term_months: int | None
    payment_ceiling: Decimal | None
    ceiling_source: CeilingSource | None
    finances: Finances
    """The person's finances, the same in each of their checks."""
    options: list[OptionView]
    """Oldest first."""
    recommendation: Recommendation | None


class LoanCheckView(_ViewedLoan):
    kind: Literal["loan"] = "loan"


class TrackCheckView(_ViewedLoan):
    kind: Literal["track"] = "track"
    folder_id: str


class RollingCheckView(_Viewed):
    kind: Literal["rolling"] = "rolling"
    plan: RollingPlanView
    purpose: str | None
    payment_ceiling: Decimal | None
    """On the two payments together."""
    ceiling_source: CeilingSource | None
    finances: Finances
    """The person's finances, the same in each of their checks."""
    options: list[OptionView]
    """Both parts' real offers and examples, oldest first."""
    recommendation: RollingRecommendationView | None
    """None until a part has a real offer."""
    awaiting_offers: list[RollingAwaitingSummary]
    """Oldest first."""


class FolderView(_Viewed):
    """A mortgage folder, which holds no loan."""

    kind: Literal["folder"] = "folder"
    lender: str | None
    """The one bank the folder's tracks come from; None until a loaded track names one."""


CheckView = Annotated[
    NewCheckView | LoanCheckView | TrackCheckView | RollingCheckView | FolderView,
    Field(discriminator="kind"),
]
"""One check, in the shape of its kind, which kind names."""


def check_view(
    check: Check,
    finances: Finances,
    options: list[Option],
    recommendation: DomainRecommendation | None,
    rolling: HeldRolling | None,
) -> CheckView:
    """check in a single check's shape of its kind. options are those of a check that holds a
    loan or a rolling plan, recommendation that of a loan's alone, and rolling is given for a
    rolling check alone."""
    viewed = _Viewed(
        id=check.id, created_at=check.created_at, archived=check.archived_at is not None
    ).model_dump()
    if isinstance(check, MortgageFolder):
        return FolderView(**viewed, lender=check.lender)
    assert isinstance(check, BorrowingCheck)
    if isinstance(check, RollingCheck):
        assert rolling is not None, f"check {check.id} is a rolling check"
        return RollingCheckView(
            **viewed,
            plan=RollingPlanView.of(check.plan),
            purpose=check.purpose,
            payment_ceiling=check.payment_ceiling,
            ceiling_source=check.ceiling_source,
            finances=finances,
            options=[OptionView.of(option) for option in options],
            recommendation=None
            if rolling.recommendation is None
            else RollingRecommendationView.of(rolling.recommendation),
            awaiting_offers=[RollingAwaitingSummary.of(offer) for offer in rolling.awaiting],
        )
    if isinstance(check, NewCheck):
        return NewCheckView(
            **viewed,
            payment_ceiling=check.payment_ceiling,
            ceiling_source=check.ceiling_source,
            finances=finances,
        )
    held = _ViewedLoan(
        **viewed,
        loan=check.loan,
        term_months=check.term_months,
        payment_ceiling=check.payment_ceiling,
        ceiling_source=check.ceiling_source,
        finances=finances,
        options=[OptionView.of(option) for option in options],
        recommendation=None if recommendation is None else Recommendation.of(recommendation),
    )
    if isinstance(check, TrackCheck):
        return TrackCheckView(**dict(held), folder_id=check.folder_id)
    return LoanCheckView(**dict(held))


class Message(BaseModel):
    text: str

    @field_validator("text")
    @classmethod
    def _not_blank(cls, text: str) -> str:
        if not text.strip():
            raise ValueError("text is empty")
        return text


FormMethod = Literal["spitzer", "equal_principal", "balloon"]


class FormTrack(BaseModel):
    """One track of the offer form: the annual percent of a fixed track, or the margin over prime
    of a prime one, negative under prime."""

    rate_kind: Literal["fixed", "prime"]
    rate: Decimal
    cpi_linked: bool


class FormOffer(BaseModel):
    """An offer the page's form filled in, with the line the chat shows for it. Every track is
    repaid by the one method the form asks for: equal payments, equal principal, or a balloon on
    the whole loan, the interest alone each month and the principal at the end. grace_months are
    the months at the start in which only the interest is paid, within the offer's term."""

    line: str = Field(min_length=1)
    lender: str = Field(min_length=1)
    tracks: list[FormTrack] = Field(min_length=1)
    method: FormMethod
    grace_months: int = Field(default=0, ge=0)
    max_term_months: int = Field(ge=MIN_TERM, le=MAX_MORTGAGE_TERM)
    """Within the longest term of any check; the check's own longest term is the tools' to hold."""


class ChatMessage(BaseModel):
    """What the person sends in the chat: free text the model reads, or an offer from the form,
    which the server saves before the turn; never both."""

    text: str | None = None
    offer: FormOffer | None = None

    @model_validator(mode="after")
    def _text_or_offer(self) -> Self:
        if (self.text is None) == (self.offer is None):
            raise ValueError("send either text or offer")
        if self.text is not None and not self.text.strip():
            raise ValueError("text is empty")
        return self


Goal = Annotated[str, Field(min_length=1, max_length=PURPOSE_MAX_LENGTH)]


class Opening(Message):
    """The opening card's amount, its goal when the person typed one, and whether the loan is a
    track of a mortgage, with the line that tells them."""

    purpose: Goal | None
    amount: Decimal = Field(gt=0)
    mortgage: bool


class RollingOpening(Message):
    """The opening card's four amounts of a rolling check and its goal when the person typed one,
    with the line that tells them. Whether the amounts make a plan is RollingPlan's to say."""

    price: Decimal = Field(gt=0)
    own_capital: Decimal = Field(gt=0)
    years: int
    sale_price: Decimal = Field(gt=0)
    """The price the person expects to sell the purchase for once the years pass."""
    purpose: Goal | None


class PrimeAverage(Message):
    """The average margin on mortgage prime tracks an admin entered on its form, in percentage
    points over prime, and the first day of its month, with the line that tells them."""

    margin: Decimal
    month: date


class MortgageOffer(BaseModel):
    """A bank's offer the plan form prices the mortgage at: the bank's name and its rate per
    track, the prime track's as a margin over prime, negative under it."""

    lender: str = Field(min_length=1, max_length=40)
    fixed_rate: Decimal = Field(ge=MIN_ANNUAL_RATE, le=MAX_ANNUAL_RATE, decimal_places=2)
    prime_margin: Decimal = Field(ge=MIN_PRIME_SPREAD, le=MAX_PRIME_SPREAD, decimal_places=2)
    linked_rate: Decimal = Field(ge=MIN_ANNUAL_RATE, le=MAX_ANNUAL_RATE, decimal_places=2)

    @field_validator("lender")
    @classmethod
    def _named(cls, lender: str) -> str:
        if not lender.strip():
            raise ValueError("the bank's name is empty")
        return lender.strip()

    def planned(self) -> PlanOffer:
        return PlanOffer(
            self.lender, PlanRates(self.fixed_rate, self.prime_margin, self.linked_rate)
        )


class MortgagePlanRequest(BaseModel):
    """The folder's plan form: the mortgage's amount, the largest part of it at a prime rate in
    percent, either the term or the ceiling on the highest payment of all its tracks together, and a
    bank's offer when the person has one."""

    amount: Decimal = Field(gt=0)
    prime_share: Decimal = Field(ge=0, le=MAX_PRIME_SHARE, decimal_places=2)
    term_months: int | None = Field(default=None, ge=MIN_MORTGAGE_TERM, le=MAX_MORTGAGE_TERM)
    payment_ceiling: Decimal | None = Field(default=None, gt=0)
    offer: MortgageOffer | None = None

    @model_validator(mode="after")
    def _one_of_term_and_ceiling(self) -> Self:
        if (self.term_months is None) == (self.payment_ceiling is None):
            raise ValueError("give exactly one of term_months and payment_ceiling")
        return self


_MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"


def _first_of(month: str) -> date:
    return date.fromisoformat(f"{month}-01")


class StatementTrackCorrection(BaseModel):
    """A track of a read statement as the person left it on its card: the track's own fields in
    statement.read, without the months left, which end gives. Whether its figures can load is
    for the payment check that follows, so the card can say what is wrong with them."""

    name: str | None = Field(max_length=80)
    rate_kind: Literal["fixed", "prime", "changing"]
    rate: Decimal = Field(allow_inf_nan=False)
    """Annual percent; for a prime track, the margin over prime."""
    cpi_linked: bool
    amount: Decimal = Field(allow_inf_nan=False)
    end: str = Field(pattern=_MONTH)
    """The month of the last payment, YYYY-MM."""
    linkage: Decimal | None = Field(allow_inf_nan=False)
    next_payment: Decimal | None = Field(allow_inf_nan=False)
    next_change: str | None = Field(pattern=_MONTH)
    payoff: Decimal | None = Field(allow_inf_nan=False)
    edited: bool

    def corrected(self) -> CorrectedTrack:
        return CorrectedTrack(
            name=self.name,
            rate_kind=self.rate_kind,
            rate=self.rate,
            cpi_linked=self.cpi_linked,
            amount=self.amount,
            end=_first_of(self.end),
            linkage=self.linkage,
            next_payment=self.next_payment,
            next_change=None if self.next_change is None else _first_of(self.next_change),
            payoff=self.payoff,
            edited=self.edited,
        )


class StatementCorrection(BaseModel):
    """The tracks of the statement last read, all of them, as its card holds them after the
    person's corrections; a track they removed is left out."""

    tracks: list[StatementTrackCorrection] = Field(min_length=1, max_length=MAX_TRACKS)


class Schedule(Message):
    """The option whose repayment schedule the person asked for by clicking its total, with the
    line that asks for it."""

    option_id: str = Field(min_length=1)


class TakenConfirmation(Message):
    """The day of the first payment of the loan the person reported taking and, when they gave
    it, the earlier day the loan was paid out, with the line that confirms the loan."""

    started_on: date
    paid_out_on: date | None = None

    @model_validator(mode="after")
    def _paid_out_before_the_first_payment(self) -> Self:
        if self.paid_out_on is not None and self.paid_out_on >= self.started_on:
            raise ValueError("paid_out_on must be a day before started_on")
        return self


class TermCeiling(Message):
    """A payment ceiling the person typed on the term card, with the line that tells it."""

    payment_ceiling: Decimal = Field(gt=0)


class TermConfirmation(BaseModel):
    """The term confirmed on the term card, with the payment ceiling typed beside it, if any."""

    term_months: int = Field(ge=MIN_MORTGAGE_TERM, le=MAX_MORTGAGE_TERM)
    """Within the terms of any check; save_term refuses one outside the check's own."""
    payment_ceiling: Decimal | None = Field(default=None, gt=0)


class ReadingConfirmation(BaseModel):
    """The reading the person confirms on an awaiting offer's card."""

    reading: ReadingKind


class AmountAnswer(BaseModel):
    """The lender's answer to an offer whose quote does not cover the check: whether it lends the
    loan amount for the check's term on the same terms, with the reading chosen on a card of
    several."""

    covers: bool
    reading: ReadingKind | None = None


class FinancesUpdate(BaseModel):
    """The figures to replace; a figure left out keeps its value."""

    model_config = ConfigDict(extra="forbid")

    net_fixed_income: str | None = None
    fixed_expenses: str | None = None

    def sent(self) -> dict[str, object]:
        """The figures the body named, an explicit null included, which the finances refuse."""
        return self.model_dump(exclude_unset=True)
