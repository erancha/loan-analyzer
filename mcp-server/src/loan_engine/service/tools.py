"""The loan-engine tools, described for a language model, with money rounded to agorot
(hundredths of a shekel).

- Output models: Bounds, LoanSimulation (TrackSimulation, UntilChange, Window, MoneyRange,
  MonthRow),
  ScenarioSimulation (PricedScenario, ScenarioTrack), PrimeStepsSimulation (SteppedTrack),
  EarlyRepaymentSimulation (PaymentsAhead),
  ComfortableTerm, OfferTerm, ProposedTerm,
  LargestLoan, TrackSuggestions, MortgagePlan, MarketSeries (PrimeMonth, CpiMonth),
  PrimeMarginRecorded, OfferReadings (Reading)
- register_tools(): adds the tools to a server; each reads market data from history_provider,
  and set_mortgage_prime_margin hands the margin a person entered to record_prime_margin

simulate_loan, simulate_scenario and simulate_prime_steps return their simulation as structured
content and only a short summary as text, so a month-by-month schedule reaches the agent without
filling the model's context.

Argument validation failures, a consumer loan's amount or term below its minimum, the domain's
NoHistoryWindowError, a prime step past a track's last month, an early repayment the track
cannot take and an offer with neither a number nor a payment reach the caller as tool errors
whose message names the field or the term at fault; the MCP SDK withholds the text of any other
exception.
"""

from collections.abc import Callable, Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from loan_engine.domain import affordability, history, policy, readings, schedule
from loan_engine.domain.assumptions import (
    HISTORY_MONTHS,
    PRIME_MARGIN,
    SIMILAR_RATE_POINTS,
)
from loan_engine.domain.limits import (
    MAX_ANNUAL_RATE,
    MAX_MORTGAGE_TERM,
    MAX_PRIME_SHARE,
    MAX_PRIME_SPREAD,
    MAX_PRINCIPAL,
    MAX_TERM,
    MIN_ANNUAL_RATE,
    MIN_MORTGAGE_PRINCIPAL,
    MIN_MORTGAGE_TERM,
    MIN_PRIME_SPREAD,
    MIN_PRINCIPAL,
    MIN_TERM,
)
from loan_engine.domain.models import (
    DEFAULT_SCENARIO,
    Loan,
    PlanRates,
    PrimeStep,
    Profile,
    Scenario,
    Track,
)
from loan_engine.market.boi import (
    CONSUMER_RATE_SERIES,
    MORTGAGE_FIXED_RATE_SERIES,
    MORTGAGE_LINKED_RATE_SERIES,
)

_AGOROT = Decimal("0.01")


def _to_agorot(value: Decimal) -> Decimal:
    return value.quantize(_AGOROT, rounding=ROUND_HALF_UP)


Money = Annotated[Decimal, AfterValidator(_to_agorot)]

_BASE_PATH = (
    f"the base path: today's rates held flat and, for CPI-linked tracks, "
    f"{DEFAULT_SCENARIO.cpi_per_year}% annual inflation"
)

_SCENARIO = (
    "The future to price the loan on, held for the whole loan: cpi_per_year, how much the CPI "
    "rises each year in percent (5 means 5%), and prime_per_year, how much prime rises each year "
    "in percentage points. For a movement the person describes as in recent years, give "
    "cpi_like_last_years or prime_like_last_years, the number of years, in its place. Omit a "
    "movement the person did not name: it keeps today's assumption, "
    f"{DEFAULT_SCENARIO.cpi_per_year}% and {DEFAULT_SCENARIO.prime_per_year}."
)

_PRIME_STEPS = (
    "The changes of prime to price the loan on, one or more: from_month, the month of the loan "
    "whose payment is the first at the changed rate (1 being the first payment), and points, how "
    "far prime moves then in percentage points, negative for a drop. Each change holds to the "
    "loan's end and the changes add up."
)

_PROFILE = (
    "The person's monthly finances, every amount in ₪ per month: net_fixed_income (income after "
    "tax, including the variable income that arrives even in a weak month) and fixed_expenses "
    "(rent, bills, other recurring spending and payments on existing loans)."
)

_LOAN = (
    "The loan as one or more tracks. Per track: principal in ₪; term_months in months "
    f"({MIN_TERM}-{MAX_TERM}, or {MIN_MORTGAGE_TERM}-{MAX_MORTGAGE_TERM} with mortgage true, "
    "which marks a track of a mortgage and prices it with no replay of history); rate_kind "
    "'fixed' with "
    "annual_rate (annual percent, "
    f"{MIN_ANNUAL_RATE} to {MAX_ANNUAL_RATE}: 7.9 means 7.9%), or 'prime' with prime_spread "
    f"(annual percent over prime, {MIN_PRIME_SPREAD} to {MAX_PRIME_SPREAD}), omitting the other "
    "rate field; cpi_linked "
    "true when the balance is indexed to the consumer price index; method 'spitzer' (equal "
    "payments), 'equal_principal', or 'balloon' with balloon_amount (₪ repaid in the last month, "
    "above 0 and at most the principal); grace_months, default 0, the months at the start in "
    "which only the interest is paid, counted within term_months and below it, 0 on a balloon "
    "track; one_time_fee and monthly_fee in ₪; on a fixed mortgage track, "
    "rate_changes_after_months when its rate changes to one not known today after that many "
    "months, below term_months. The tracks' principal sums "
    f"to {MIN_PRINCIPAL:,}-{MAX_PRINCIPAL:,} ₪, or from {MIN_MORTGAGE_PRINCIPAL:,} ₪ when a "
    "track is a mortgage's."
)

# The parameters of the tools that price a consumer loan or, with mortgage true, a mortgage. Their
# field bounds admit a mortgage's range; _check_minimums refuses a consumer loan below its own.
_Principal = Annotated[
    Decimal,
    Field(
        ge=MIN_MORTGAGE_PRINCIPAL,
        le=MAX_PRINCIPAL,
        description=f"Loan amount, ₪: {MIN_PRINCIPAL:,}-{MAX_PRINCIPAL:,}, or from "
        f"{MIN_MORTGAGE_PRINCIPAL:,} with mortgage true",
    ),
]
_Term = Annotated[
    int,
    Field(
        ge=MIN_MORTGAGE_TERM,
        le=MAX_MORTGAGE_TERM,
        description=f"Term, months: {MIN_TERM}-{MAX_TERM}, or "
        f"{MIN_MORTGAGE_TERM}-{MAX_MORTGAGE_TERM} with mortgage true",
    ),
]
_Mortgage = Annotated[
    bool,
    Field(
        description=f"True for a mortgage, whose tracks run {MIN_MORTGAGE_TERM}-"
        f"{MAX_MORTGAGE_TERM} months and may owe from {MIN_MORTGAGE_PRINCIPAL:,} ₪"
    ),
]


def _check_minimums(
    mortgage: bool, *, principal: Decimal | None = None, term_months: int | None = None
) -> None:
    if mortgage:
        return
    if principal is not None and principal < MIN_PRINCIPAL:
        raise ToolError(
            f"principal is {principal}, must be at least {MIN_PRINCIPAL:,} for a consumer loan"
        )
    if term_months is not None and term_months < MIN_TERM:
        raise ToolError(
            f"term_months is {term_months}, must be at least {MIN_TERM} for a consumer loan"
        )


class _Output(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)


class Bounds(_Output):
    payment_ceiling: Money = Field(
        description="Highest monthly loan payment the person can carry, ₪ per month"
    )
    counted_income: Money = Field(description="Monthly income the ceiling is based on, ₪ per month")
    income_share: Decimal = Field(description="Fraction of the income one loan payment may take")
    ceiling_by_income_share: Money = Field(
        description="The cap that is income_share of the income, ₪ per month"
    )
    disposable_share: Decimal = Field(
        description="Fraction of the income left after fixed expenses a payment may take"
    )
    ceiling_by_disposable_income: Money = Field(
        description="The cap that is disposable_share of the income minus the fixed expenses, "
        "₪ per month; negative when the expenses exceed the income"
    )
    reasons: list[affordability.Reason] = Field(description="How the ceiling was set, in order")


class MonthRow(_Output):
    month: int = Field(description="Month number, 1 being the first payment")
    annual_rate: Decimal = Field(description="Annual percent applied this month")
    payment: Money = Field(description="Payment this month including the monthly fee, ₪")
    interest: Money = Field(description="Interest charged this month, ₪")
    principal: Money = Field(description="Principal repaid this month, ₪")
    balance: Money = Field(description="Balance after this month's payment, ₪")


_PAYMENT_AFTER_GRACE = (
    "Payment of the first month past the grace period, ₪; null for a track with no grace period"
)
_BALLOON_DUE = (
    "Balloon cleared in the last month on top of that month's recurring payment, ₪; null when the "
    "track has no balloon"
)


class Window(_Output):
    start: date = Field(description="First month of the historical window")
    end: date = Field(description="Last month of the historical window")
    max_payment: Money = Field(
        description="Highest recurring monthly payment in this window, without the balloon, ₪"
    )
    balloon_due: Money | None = Field(description=f"{_BALLOON_DUE}; indexed by this window's CPI")
    total_paid: Money = Field(description="Total repaid in this window, ₪")


class MoneyRange(_Output):
    low: Money
    high: Money


class UntilChange(_Output):
    months: int = Field(description="Monthly payments at today's rate before the rate changes")
    paid: Money = Field(description="Total of those payments, ₪")
    balance: Money = Field(description="Balance left when the rate changes, ₪")


_CONSUMER_RATE = (
    "the Bank of Israel average annual percent on new unindexed household consumer loans"
)
_MORTGAGE_RATES = (
    "the Bank of Israel average annual percent on new housing loans at a fixed rate, unlinked "
    "or linked to the CPI"
)


class TrackSimulation(_Output):
    rate_today: Decimal = Field(
        description="Annual percent the track charges in month 1: the fixed rate, or today's "
        "prime plus the spread; for a CPI-linked track, the rate on top of the CPI"
    )
    average_rate: Decimal | None = Field(
        description=f"The average the track's rate is shown beside: {_CONSUMER_RATE}; for a "
        f"mortgage's fixed track, {_MORTGAGE_RATES}, as the track is; for a mortgage's unlinked "
        "prime track, today's prime plus the entered average margin on such tracks; null for "
        "that track while no margin is entered, for a mortgage's linked prime track and for a "
        "track whose rate changes, which are set against no average"
    )
    average_rate_month: date | None = Field(description="Month of average_rate")
    against_average: policy.RateAgainstMarket | None = Field(
        description="rate_today against average_rate, similar within "
        f"{SIMILAR_RATE_POINTS} percentage points; null without an average, and for a consumer "
        "loan's CPI-linked track, whose rate is not comparable with the unlinked average"
    )
    first_payment: Money = Field(description=f"Payment in month 1 on {_BASE_PATH}, ₪")
    payment_after_grace: Money | None = Field(
        description=f"{_PAYMENT_AFTER_GRACE}; on {_BASE_PATH}"
    )
    max_base_payment: Money = Field(
        description=f"Highest recurring monthly payment on {_BASE_PATH}, without the balloon, ₪"
    )
    balloon_due: Money | None = Field(description=f"{_BALLOON_DUE}; on {_BASE_PATH}")
    total_paid: Money = Field(
        description=f"Total repaid on {_BASE_PATH}, including fees and the balloon, ₪; for a "
        "track whose rate changes, as if today's rate held to the end, which is not a forecast"
    )
    until_change: UntilChange | None = Field(
        description="What is paid up to the rate change and the balance then, on "
        f"{_BASE_PATH}; null for a track whose rate does not change"
    )
    worst: Window | None = Field(
        description="Historical window with the highest peak recurring payment; null for a fixed "
        "unlinked track, whose payment cannot move, and for a mortgage track, which is not "
        "replayed"
    )
    max_payment_range: MoneyRange | None = Field(
        description="Lowest and highest peak recurring monthly payment across the historical "
        "windows, ₪"
    )
    total_paid_range: MoneyRange | None = Field(
        description="Lowest and highest total repaid across the historical windows, ₪"
    )
    windows: int = Field(description="Number of historical windows replayed")
    schedule: list[MonthRow] = Field(description=f"Month by month on {_BASE_PATH}")

    @classmethod
    def of(
        cls, track: Track, outcome: history.TrackOutcome, market: history.MarketHistory
    ) -> "TrackSimulation":
        average = policy.market_average(track, market)
        return cls(
            rate_today=history.rate_today(track, market),
            average_rate=None if average is None else average.rate,
            average_rate_month=None if average is None else average.month,
            against_average=policy.rate_against_market(track, market),
            first_payment=outcome.base.first_payment,
            payment_after_grace=outcome.base.payment_after_grace,
            max_base_payment=outcome.base.max_payment,
            balloon_due=outcome.base.balloon_due,
            total_paid=outcome.base.total_paid,
            until_change=_until_change(track, outcome.base),
            worst=None if outcome.worst is None else Window.model_validate(outcome.worst),
            max_payment_range=_range(outcome.max_payment_range),
            total_paid_range=_range(outcome.total_paid_range),
            windows=outcome.windows,
            schedule=[MonthRow.model_validate(row) for row in outcome.base.rows],
        )


def _until_change(track: Track, priced: schedule.Schedule) -> UntilChange | None:
    months = track.rate_changes_after_months
    if months is None:
        return None
    rows = priced.rows[:months]
    return UntilChange(
        months=months,
        paid=sum((row.payment for row in rows), Decimal(0)),
        balance=rows[-1].balance,
    )


class LoanSimulation(_Output):
    tracks: list[TrackSimulation] = Field(description="One result per track, in input order")
    first_payment: Money = Field(
        description=f"Today's monthly payment of the whole loan on {_BASE_PATH}, ₪"
    )
    max_base_payment: Money = Field(
        description=f"Highest recurring monthly payment of the whole loan on {_BASE_PATH}, "
        "without the tracks' balloons, ₪"
    )
    total_paid: Money = Field(description=f"Total repaid for the whole loan on {_BASE_PATH}, ₪")
    rate_as_of: date = Field(description="Date of the Bank of Israel rate used")
    cpi_as_of: date = Field(description="Month of the latest consumer price index used")


class ScenarioTrack(_Output):
    first_payment: Money = Field(description="Payment in month 1 on the scenario, ₪")
    payment_after_grace: Money | None = Field(
        description=f"{_PAYMENT_AFTER_GRACE}; on the scenario"
    )
    max_payment: Money = Field(
        description="Highest recurring monthly payment on the scenario, without the balloon, ₪"
    )
    balloon_due: Money | None = Field(description=f"{_BALLOON_DUE}; on the scenario")
    total_paid: Money = Field(
        description="Total repaid on the scenario, including fees and the balloon, ₪"
    )

    @classmethod
    def of(cls, priced: schedule.Schedule) -> "ScenarioTrack":
        return cls(
            first_payment=priced.first_payment,
            payment_after_grace=priced.payment_after_grace,
            max_payment=priced.max_payment,
            balloon_due=priced.balloon_due,
            total_paid=priced.total_paid,
        )


class PricedScenario(_Output):
    """The scenario as priced: every movement as its yearly figure, and the years it was taken
    from when the person described it as the last years."""

    cpi_per_year: Decimal = Field(description="The CPI's yearly rise priced, percent")
    prime_per_year: Decimal = Field(description="Prime's yearly rise priced, percentage points")
    cpi_like_last_years: int | None = Field(description="The years cpi_per_year averages, if any")
    prime_like_last_years: int | None = Field(
        description="The years prime_per_year averages, if any"
    )


class ScenarioSimulation(_Output):
    scenario: PricedScenario = Field(description="The scenario priced, with its defaults filled in")
    tracks: list[ScenarioTrack] = Field(description="One result per track, in input order")
    first_payment: Money = Field(description="Today's monthly payment of the whole loan, ₪")
    max_payment: Money = Field(
        description="Highest recurring monthly payment of the whole loan on the scenario, "
        "without the tracks' balloons, ₪"
    )
    total_paid: Money = Field(description="Total repaid for the whole loan on the scenario, ₪")
    rate_as_of: date = Field(description="Date of the Bank of Israel rate the scenario starts at")


class SteppedTrack(_Output):
    rate_today: Decimal = Field(
        description="Annual percent the track charges before any step: the fixed rate, or "
        "today's prime plus the spread"
    )
    total_paid: Money = Field(description="Total repaid on the steps, including fees, ₪")
    schedule: list[MonthRow] = Field(description="Month by month on the steps")


class PrimeStepsSimulation(_Output):
    tracks: list[SteppedTrack] = Field(description="One result per track, in input order")
    rate_as_of: date = Field(description="Date of the Bank of Israel rate the steps start from")


class PaymentsAhead(_Output):
    term_months: int = Field(description="Payments still ahead")
    payment: Money = Field(
        description="The first of them past any grace period, including the monthly fee, ₪"
    )
    interest: Money = Field(
        description="What they hold beyond the balance they repay and the monthly fees, ₪; for "
        "a CPI-linked track the CPI's rise is in it"
    )
    total_paid: Money = Field(description="Their total, including the monthly fees, ₪")

    @classmethod
    def of(cls, priced: schedule.Schedule, owed: Decimal, monthly_fee: Decimal) -> "PaymentsAhead":
        months = len(priced.rows)
        return cls(
            term_months=months,
            payment=priced.lasting_payment,
            interest=priced.total_paid - owed - monthly_fee * months,
            total_paid=priced.total_paid,
        )


class EarlyRepaymentSimulation(_Output):
    rate_today: Decimal = Field(
        description="Annual percent the track charges: the fixed rate, or today's prime plus "
        "the spread"
    )
    balance: Money = Field(
        description="What the track owes after the payments made, before the repayment, ₪"
    )
    unchanged: PaymentsAhead = Field(description="The payments ahead with no repayment")
    lower_payment: PaymentsAhead = Field(
        description="After the repayment, over the same months: a lower monthly payment"
    )
    shorter_term: PaymentsAhead = Field(
        description="After the repayment, over the fewest months whose payment is no higher "
        "than the unchanged one"
    )
    rate_as_of: date = Field(description="Date of the Bank of Israel rate the track is priced at")


class ComfortableTerm(_Output):
    term_months: int | None = Field(
        description="The shortest comfortable term, months; null when no term up to the longest "
        "the analyzer prices fits"
    )


class OfferTerm(_Output):
    term_months: int = Field(
        description="The term to price the offer at: the shortest comfortable term, or the "
        "offer's longest term when none is comfortable"
    )
    comfortable: bool = Field(description="Whether term_months keeps the payment within the limit")


class ProposedTerm(_Output):
    term_months: int = Field(
        description="The shortest term whose first payment, past any grace period, is under the "
        "limit"
    )
    first_payment: Money = Field(
        description="The higher first payment of the two unlinked tracks at that term on "
        f"{_BASE_PATH}, ₪"
    )


class MortgagePlan(_Output):
    term_months: int = Field(description="The term of every track, months")
    tracks: list[Track] = Field(
        description="A fixed unlinked track, a prime track unless its share is 0, and a fixed "
        "track linked to the CPI, whose amounts sum to the principal"
    )
    first_payment: Money = Field(
        description="The tracks' first payments together, ₪ per month; with a payment_ceiling, "
        "above it when no term fits it"
    )


class LargestLoan(_Output):
    loan_amount: Money | None = Field(
        description="The largest loan on which at least one track fits the ceiling at the term, "
        "₪; null when even the smallest loan does not fit"
    )


class TrackSuggestions(_Output):
    tracks: list[Track] = Field(
        description="A fixed track and a prime track, both unlinked, then a pension fund's fixed "
        "track linked to the CPI; for a mortgage, a fixed unlinked track, then a fixed track "
        "linked to the CPI"
    )
    as_of: date = Field(description="Month of the average rate the tracks are priced from")
    source: str


class PrimeMonth(_Output):
    month: date
    prime: Decimal = Field(description="Prime in annual percent in effect on the first of month")


class CpiMonth(_Output):
    month: date
    change_percent: Decimal = Field(
        description="That month's change of the consumer price index, percent, to one decimal"
    )


class MarketSeries(_Output):
    current_prime: Decimal = Field(description="Today's prime, annual percent")
    rate_as_of: date = Field(description="Date of the latest Bank of Israel rate")
    prime: list[PrimeMonth] = Field(
        description="The latest months, oldest first, ending with today's prime under the "
        "current month"
    )
    cpi_as_of: date = Field(description="Month of the latest consumer price index")
    cpi: list[CpiMonth] = Field(description="The latest months, oldest first")
    consumer_rate: Decimal = Field(
        description="The Bank of Israel's latest average rate on new household consumer loans, "
        "annual percent"
    )
    consumer_rate_month: date = Field(description="Month of consumer_rate")
    above_consumer_rate_from: Decimal = Field(
        description="The annual percent over which a rate is above consumer_rate, not similar to it"
    )
    mortgage_fixed_rate: Decimal = Field(
        description="The Bank of Israel's latest average rate on new housing loans at a fixed "
        "unlinked rate, annual percent"
    )
    mortgage_linked_rate: Decimal = Field(
        description="The same for a fixed rate linked to the CPI, annual percent on top of the CPI"
    )
    mortgage_rate_month: date = Field(description="Month of the two mortgage rates")
    above_mortgage_fixed_rate_from: Decimal = Field(
        description="The annual percent over which a rate is above mortgage_fixed_rate, not "
        "similar to it"
    )
    mortgage_prime_margin: Decimal | None = Field(
        description="The average margin over prime on new housing loans at a prime rate, in "
        "percentage points (-0.59 is prime minus 0.59), as a person entered it from the Bank of "
        "Israel's monthly report; null when none was entered"
    )
    mortgage_prime_margin_month: date | None = Field(
        description="Month of mortgage_prime_margin; null with it"
    )


class PrimeMarginRecorded(_Output):
    margin: Decimal = Field(description="The margin recorded, percentage points over prime")
    month: date = Field(description="Its month")
    previous_margin: Decimal | None = Field(
        description="The margin it replaces; null when none was entered before"
    )
    previous_month: date | None = Field(description="Month of previous_margin; null with it")


class Reading(_Output):
    kind: readings.ReadingKind
    track: Track = Field(description="The offer as one track under this reading")
    first_payment: Money = Field(description=f"Payment in month 1 on {_BASE_PATH}, ₪")
    total_rate: Decimal = Field(description="Annual percent the reading charges today")
    approximate: bool = Field(
        description="True for a linked reading priced at the rate of an unlinked payment"
    )


class OfferReadings(_Output):
    prime: Decimal = Field(description="Today's prime, annual percent")
    rate_as_of: date = Field(description="Date of the Bank of Israel rate used")
    payment_rate: Decimal | None = Field(
        description="Annual percent at which a fixed unlinked track starts with the quoted "
        "payment; null without a payment or when no priced rate gives it"
    )
    readings: list[Reading] = Field(
        description="The loans the offer may mean, each within the priced ranges"
    )


_ONE_DECIMAL = Decimal("0.1")


def _summary(loan: LoanSimulation, tracks: Sequence[Track]) -> str:
    lines = [f"Figures are on {_BASE_PATH}, except in a named historical window."]
    lines += [
        _track_summary(number, track, priced)
        for number, (track, priced) in enumerate(zip(tracks, loan.tracks, strict=True), start=1)
    ]
    held = (
        " if every rate held to the end"
        if any(track.until_change is not None for track in loan.tracks)
        else ""
    )
    lines.append(
        f"Loan: first payment {loan.first_payment} ₪; peak recurring payment "
        f"{loan.max_base_payment} ₪; total repaid{held} {loan.total_paid} ₪."
    )
    lines.append(
        f"Market data: Bank of Israel rate as of {loan.rate_as_of}, CPI as of "
        f"{loan.cpi_as_of:%Y-%m}. The month-by-month schedule is in the structured content."
    )
    return "\n".join(lines)


def _track_summary(number: int, asked: Track, track: TrackSimulation) -> str:
    parts = [
        _rate_summary(asked, track),
        f"first payment {track.first_payment} ₪",
        f"peak recurring payment {track.max_base_payment} ₪",
    ]
    if track.payment_after_grace is not None:
        months = "month" if asked.grace_months == 1 else f"{asked.grace_months} months"
        parts.insert(
            2, f"interest alone for the first {months}, then {track.payment_after_grace} ₪"
        )
    if track.balloon_due is not None:
        parts.append(f"balloon of {track.balloon_due} ₪ due in the last month")
    if track.until_change is None:
        parts.append(f"total repaid {track.total_paid} ₪")
    else:
        change = track.until_change
        parts.append(
            f"paid over the first {change.months} months {change.paid} ₪, leaving a balance of "
            f"{change.balance} ₪"
        )
    if track.worst is None and asked.mortgage:
        parts.append("no historical window: a mortgage track is not replayed")
    elif track.worst is None:
        parts.append("no historical risk: a fixed unlinked payment cannot move")
    else:
        worst = track.worst
        risk = (
            f"worst of {track.windows} historical windows {worst.start:%Y-%m} to {worst.end:%Y-%m} "
            f"with peak recurring payment {worst.max_payment} ₪"
        )
        if worst.balloon_due is not None:
            risk += f" and a balloon of {worst.balloon_due} ₪"
        parts.append(risk)
        assert track.total_paid_range is not None and track.max_payment_range is not None
        totals, peaks = track.total_paid_range, track.max_payment_range
        parts.append(
            f"total repaid across the historical windows {totals.low} to {totals.high} ₪, "
            f"peak recurring payment across them {peaks.low} to {peaks.high} ₪"
        )
    if track.until_change is not None:
        parts.append(
            f"rate changes after {track.until_change.months} months; the cost after that is unknown"
        )
    return f"Track {number}: " + "; ".join(parts) + "."


def _rate_summary(asked: Track, track: TrackSimulation) -> str:
    rate = f"rate today {track.rate_today}%" + (" on top of the CPI" if asked.cpi_linked else "")
    if track.against_average is None:
        return rate
    assert track.average_rate_month is not None
    against = {"above": "above", "similar": "similar to", "below": "below"}
    if asked.mortgage:
        kind = f"fixed {'CPI-linked' if asked.cpi_linked else 'unlinked'} mortgage track"
    else:
        kind = "consumer loan"
    return (
        f"{rate}, {against[track.against_average]} the average {kind} rate of "
        f"{track.average_rate}% as of {track.average_rate_month:%Y-%m}"
    )


def _range(bounds: tuple[Decimal, Decimal] | None) -> MoneyRange | None:
    return None if bounds is None else MoneyRange(low=bounds[0], high=bounds[1])


def _proposed(tracks: Sequence[Track], term: int, market: history.MarketHistory) -> ProposedTerm:
    first = max(history.simulate(track, market).base.first_payment for track in tracks)
    return ProposedTerm(term_months=term, first_payment=first)


def _monthly_totals(schedules: Sequence[schedule.Schedule]) -> list[Decimal]:
    """Summed recurring payment of all tracks for each month until the longest track ends."""
    payments = [s.recurring_payments for s in schedules]
    months = max(len(p) for p in payments)
    return [sum((p[m] for p in payments if m < len(p)), Decimal(0)) for m in range(months)]


def register_tools(
    server: MCPServer[Any],
    history_provider: Callable[[], history.MarketHistory],
    record_prime_margin: Callable[[Decimal, date], None],
) -> None:
    @server.tool()
    def assess_affordability(profile: Annotated[Profile, Field(description=_PROFILE)]) -> Bounds:
        """Call this once the person's monthly income and obligations are known, before any loan
        amount or payment is discussed. Returns the highest monthly payment the person can carry,
        the income counted, the two caps it is the lower of, each with its share, and reason
        codes for how the payment was set.
        """
        return Bounds.model_validate(affordability.assess_affordability(profile))

    @server.tool()
    def simulate_loan(
        loan: Annotated[Loan, Field(description=_LOAN)],
    ) -> Annotated[CallToolResult, LoanSimulation]:
        """Call this to price a loan the person is considering, made of one or more tracks.
        Returns today's payment, the highest recurring payment and total repaid for the loan and
        per track, each track's rate today and how it stands against the published average of
        its kind where one is comparable, each balloon track's balloon due in its last month,
        each variable track's worst historical window and range, and the dates of the market data
        used. The text is a summary; the structured content also holds the month-by-month
        schedule, for the page.
        """
        market = history_provider()
        try:
            outcomes = [history.simulate(track, market) for track in loan.tracks]
        except history.NoHistoryWindowError as error:
            raise ToolError(str(error)) from error
        monthly = _monthly_totals([outcome.base for outcome in outcomes])
        simulation = LoanSimulation(
            tracks=[
                TrackSimulation.of(track, outcome, market)
                for track, outcome in zip(loan.tracks, outcomes, strict=True)
            ],
            first_payment=monthly[0],
            max_base_payment=max(monthly),
            total_paid=sum((outcome.base.total_paid for outcome in outcomes), Decimal(0)),
            rate_as_of=market.rate_as_of,
            cpi_as_of=market.cpi_as_of,
        )
        return CallToolResult(
            content=[TextContent(type="text", text=_summary(simulation, loan.tracks))],
            structured_content=simulation.model_dump(mode="json"),
        )

    @server.tool()
    def simulate_scenario(
        loan: Annotated[Loan, Field(description=_LOAN)],
        scenario: Annotated[Scenario, Field(description=_SCENARIO)],
    ) -> Annotated[CallToolResult, ScenarioSimulation]:
        """Call this to price a loan on a future the person names: the CPI rising cpi_per_year
        percent a year and prime rising prime_per_year points a year, for the whole loan. Returns
        today's payment, the highest recurring payment and the total repaid, for the loan and per
        track. It replays no historical window; simulate_loan gives those.
        """
        market = history_provider()
        try:
            scenario = history.resolved(scenario, market)
        except history.NoHistoryWindowError as error:
            raise ToolError(str(error)) from error
        priced = [history.price(track, market, scenario) for track in loan.tracks]
        monthly = _monthly_totals(priced)
        simulation = ScenarioSimulation(
            scenario=PricedScenario.model_validate(scenario.model_dump()),
            tracks=[ScenarioTrack.of(one) for one in priced],
            first_payment=monthly[0],
            max_payment=max(monthly),
            total_paid=sum((one.total_paid for one in priced), Decimal(0)),
            rate_as_of=market.rate_as_of,
        )
        text = (
            f"On the scenario of the CPI rising {scenario.cpi_per_year}% a year and prime "
            f"{scenario.prime_per_year} points a year from {market.rate_as_of}: first payment "
            f"{simulation.first_payment} ₪; peak recurring payment {simulation.max_payment} ₪; "
            f"total repaid {simulation.total_paid} ₪."
        )
        return CallToolResult(
            content=[TextContent(type="text", text=text)],
            structured_content=simulation.model_dump(mode="json"),
        )

    @server.tool()
    def simulate_prime_steps(
        loan: Annotated[Loan, Field(description=_LOAN)],
        steps: Annotated[list[PrimeStep], Field(description=_PRIME_STEPS)],
    ) -> Annotated[CallToolResult, PrimeStepsSimulation]:
        """Call this to price a loan on prime moving in dated steps, each held from its month
        of the loan to the loan's end. Returns each track's month-by-month schedule on the
        steps, its total repaid and the rate it charges before any step. A fixed track is priced
        as it is. Refuses a step past a track's last month.
        """
        market = history_provider()
        try:
            priced = [history.price_on_steps(track, market, steps) for track in loan.tracks]
        except ValueError as error:
            raise ToolError(str(error)) from error
        simulation = PrimeStepsSimulation(
            tracks=[
                SteppedTrack(
                    rate_today=history.rate_today(track, market),
                    total_paid=one.total_paid,
                    schedule=[MonthRow.model_validate(row) for row in one.rows],
                )
                for track, one in zip(loan.tracks, priced, strict=True)
            ],
            rate_as_of=market.rate_as_of,
        )
        moves = ", ".join(f"{step.points} points from month {step.from_month}" for step in steps)
        total = sum((one.total_paid for one in priced), Decimal(0))
        text = (
            f"On prime moving {moves}, from the rate of {market.rate_as_of}: total repaid "
            f"{_to_agorot(total)} ₪."
        )
        return CallToolResult(
            content=[TextContent(type="text", text=text)],
            structured_content=simulation.model_dump(mode="json"),
        )

    @server.tool()
    def simulate_early_repayment(
        track: Annotated[Track, Field(description="The loan's one track, as it was taken")],
        payments_made: Annotated[
            int, Field(ge=0, description="Monthly payments already paid; 0 for a loan not started")
        ],
        amount: Annotated[Decimal, Field(gt=0, description="The sum repaid early, ₪")],
    ) -> EarlyRepaymentSimulation:
        """Call this to price a sum repaid early on a loan, right after the payments already
        made: the balance before it, and the payments still ahead as they are, with the sum
        lowering the monthly payment over the same months, and with it shortening the loan at
        a payment no higher than today's. Priced on today's rates, before any fee the lender
        charges for an early repayment. Refuses a balloon track, a track with no payment left
        and a sum that leaves no balance.
        """
        market = history_provider()
        try:
            repaid = history.repay_early(track, market, payments_made, amount)
        except ValueError as error:
            raise ToolError(str(error)) from error
        return EarlyRepaymentSimulation(
            rate_today=history.rate_today(track, market),
            balance=repaid.balance,
            unchanged=PaymentsAhead.of(repaid.unchanged, repaid.balance, track.monthly_fee),
            lower_payment=PaymentsAhead.of(
                repaid.lower_payment, repaid.balance - amount, track.monthly_fee
            ),
            shorter_term=PaymentsAhead.of(
                repaid.shorter_term, repaid.balance - amount, track.monthly_fee
            ),
            rate_as_of=market.rate_as_of,
        )

    @server.tool()
    def market_series(
        prime_months: Annotated[
            int, Field(ge=1, le=HISTORY_MONTHS, description="How many latest months of prime")
        ],
        cpi_months: Annotated[
            int,
            Field(ge=1, le=HISTORY_MONTHS, description="How many latest months of CPI change"),
        ],
    ) -> MarketSeries:
        """Call this when the person asks about the prime rate or the consumer price index: today's
        prime, how it moved, or how prices rose. Returns today's prime and, oldest first, the prime
        and the CPI's monthly change for the latest months, from the Bank of Israel and the
        Central Bureau of Statistics data the loans are priced with, and the Bank of Israel's
        latest average rates on new consumer loans and on new fixed-rate housing loans.
        """
        market = history_provider()
        # The aligned months end at the latest published CPI, which trails the daily rate by
        # weeks; the rate's own month closes the prime series, so the series reaches today.
        prime_window = list(zip(market.months, market.boi_rate, strict=True))
        this_month = market.rate_as_of.replace(day=1)
        if this_month > market.months[-1]:
            prime_window.append((this_month, market.current_boi_rate))
        cpi_window = zip(market.months, market.monthly_inflation, strict=True)
        return MarketSeries(
            current_prime=market.current_boi_rate + PRIME_MARGIN,
            rate_as_of=market.rate_as_of,
            prime=[
                PrimeMonth(month=month, prime=rate + PRIME_MARGIN)
                for month, rate in prime_window[-prime_months:]
            ],
            cpi_as_of=market.cpi_as_of,
            cpi=[
                CpiMonth(
                    month=month,
                    change_percent=(inflation * 100).quantize(_ONE_DECIMAL, ROUND_HALF_UP),
                )
                for month, inflation in list(cpi_window)[-cpi_months:]
            ],
            consumer_rate=market.consumer_rate,
            consumer_rate_month=market.consumer_rate_month,
            above_consumer_rate_from=market.consumer_rate + SIMILAR_RATE_POINTS,
            mortgage_fixed_rate=market.mortgage_fixed_rate,
            mortgage_linked_rate=market.mortgage_linked_rate,
            mortgage_rate_month=market.mortgage_rate_month,
            above_mortgage_fixed_rate_from=market.mortgage_fixed_rate + SIMILAR_RATE_POINTS,
            mortgage_prime_margin=market.mortgage_prime_margin,
            mortgage_prime_margin_month=market.mortgage_prime_margin_month,
        )

    @server.tool()
    def set_mortgage_prime_margin(
        margin: Annotated[
            Decimal,
            Field(
                ge=MIN_PRIME_SPREAD,
                le=MAX_PRIME_SPREAD,
                decimal_places=2,
                description="The average margin over prime, percentage points; negative under "
                "prime",
            ),
        ],
        month: Annotated[date, Field(description="The month the average is for, its first day")],
    ) -> PrimeMarginRecorded:
        """Call this to record the average margin over prime on new housing loans at a prime rate
        that the Bank of Israel published for a month, which no fetched series holds. Returns the
        margin and month recorded and the ones they replace. Refuses a month after the month of
        the latest Bank of Israel rate.
        """
        market = history_provider()
        if month.day != 1:
            raise ToolError(f"month must be the first day of its month, not {month}")
        if month > market.rate_as_of.replace(day=1):
            raise ToolError(
                f"month {month:%Y-%m} is after {market.rate_as_of:%Y-%m}, the month of the "
                "latest Bank of Israel rate"
            )
        record_prime_margin(margin, month)
        return PrimeMarginRecorded(
            margin=margin,
            month=month,
            previous_margin=market.mortgage_prime_margin,
            previous_month=market.mortgage_prime_margin_month,
        )

    @server.tool()
    def shortest_comfortable_term(
        principal: _Principal,
        payment_ceiling: Annotated[
            Decimal,
            Field(gt=0, description="assess_affordability's payment_ceiling, ₪ per month"),
        ],
        any_track: Annotated[
            bool,
            Field(description="True to fit when at least one track does, not every track"),
        ] = False,
        mortgage: _Mortgage = False,
    ) -> ComfortableTerm:
        """Call this to choose the term of the example tracks: the shortest term, in steps of
        6 months, at which suggest_tracks' unlinked fixed and prime tracks keep their highest
        payment in today's calculation within the payment ceiling, or with
        any_track at least one of them; the pension fund track is left out, as few lenders offer
        it. term_months is null when no term up to the longest the analyzer prices fits.
        """
        _check_minimums(mortgage, principal=principal)
        market = history_provider()
        term = policy.shortest_comfortable_term(
            principal, payment_ceiling, market, any_track=any_track, mortgage=mortgage
        )
        return ComfortableTerm(term_months=term)

    @server.tool()
    def shortest_comfortable_offer_term(
        track: Annotated[
            Track,
            Field(
                description="The real offer as one track, with term_months the longest term the "
                "offer allows"
            ),
        ],
        payment_ceiling: Annotated[
            Decimal,
            Field(gt=0, description="assess_affordability's payment_ceiling, ₪ per month"),
        ],
    ) -> OfferTerm:
        """Call this when a real offer lets the person choose the term up to a maximum ("up to 84
        months"): a longer term only adds interest, so the offer is priced at the shortest term,
        in steps of 6 months up to its maximum, that keeps its highest payment in today's
        calculation within the payment ceiling. When no term does, returns the
        offer's maximum with comfortable false.
        """
        market = history_provider()
        term = policy.shortest_comfortable_offer_term(track, payment_ceiling, market)
        return OfferTerm(
            term_months=track.term_months if term is None else term,
            comfortable=term is not None,
        )

    @server.tool()
    def propose_term(
        principal: _Principal,
        payment_limit: Annotated[
            Decimal, Field(gt=0, description="The first payment must be below this, ₪ per month")
        ],
        mortgage: _Mortgage = False,
    ) -> ProposedTerm:
        """Call this to choose the term of the example tracks from the first payment the person
        wants to stay under: the shortest term, in steps of 6 months, at which suggest_tracks'
        unlinked fixed and prime tracks both start below the limit, or the longest the analyzer
        prices when none does. Returns that term and the higher first payment of the two.
        """
        _check_minimums(mortgage, principal=principal)
        market = history_provider()
        term = policy.proposed_term(principal, payment_limit, market, mortgage=mortgage)
        tracks = policy.lender_tracks(principal, term, market, mortgage=mortgage)
        return _proposed(tracks, term, market)

    @server.tool()
    def plan_mortgage(
        principal: _Principal,
        prime_share: Annotated[
            Decimal,
            Field(
                ge=0,
                le=MAX_PRIME_SHARE,
                decimal_places=2,
                description="The part of the mortgage at a prime rate, percent of the principal",
            ),
        ],
        term_months: Annotated[
            int | None,
            Field(ge=MIN_MORTGAGE_TERM, le=MAX_MORTGAGE_TERM, description="Term, months"),
        ] = None,
        payment_ceiling: Annotated[
            Decimal | None,
            Field(
                gt=0,
                description="The first payment of all tracks together must stay within "
                "this, ₪ per month",
            ),
        ] = None,
        rates: Annotated[
            PlanRates | None,
            Field(
                description="A bank's offered rate per track, in place of the averages; the "
                "term search runs at them"
            ),
        ] = None,
    ) -> MortgagePlan:
        """Call this to plan a new mortgage for an amount as a few tracks: a prime track at
        prime_share of it, and the rest split evenly between a fixed unlinked track and a fixed
        track linked to the CPI, each fixed track at the Bank of Israel's latest average rate on
        new housing loans of its kind and the prime track at the entered average margin, or at
        prime while none is entered. Pass exactly one of term_months and payment_ceiling: with
        a ceiling, the term is the shortest, in steps of 6 months, at which the tracks' first
        payments together stay within it, or the longest the analyzer prices when none does;
        the plan's first_payment then tells which. With rates, a bank's offer, each track takes
        its offered rate in place of the average. Refuses a plan with a track under the smallest
        mortgage track.
        """
        if (term_months is None) == (payment_ceiling is None):
            raise ToolError("pass exactly one of term_months and payment_ceiling")
        market = history_provider()
        try:
            if term_months is None:
                assert payment_ceiling is not None
                term_months = policy.planned_term(
                    principal, prime_share, payment_ceiling, market, rates
                )
            tracks = policy.planned_tracks(principal, prime_share, term_months, market, rates)
        except ValueError as refused:
            raise ToolError(str(refused)) from refused
        return MortgagePlan(
            term_months=term_months,
            tracks=tracks,
            first_payment=policy.planned_first_payment(tracks, market),
        )

    @server.tool()
    def propose_offer_term(
        track: Annotated[
            Track,
            Field(
                description="The real offer as one track, with term_months the longest term the "
                "offer allows"
            ),
        ],
        payment_limit: Annotated[
            Decimal, Field(gt=0, description="The first payment must be below this, ₪ per month")
        ],
    ) -> ProposedTerm:
        """Call this when a real offer lets the person choose the term up to a maximum and wants
        to stay under a first payment: the shortest term, in steps of 6 months up to the
        offer's maximum and past its grace period, at which the offer's first payment past any
        grace period is below the limit, or the offer's maximum when none is. Returns that term
        and the payment in month 1 at it.
        """
        market = history_provider()
        term = policy.proposed_offer_term(track, payment_limit, market)
        return _proposed([track.model_copy(update={"term_months": term})], term, market)

    @server.tool()
    def largest_comfortable_loan(
        payment_ceiling: Annotated[
            Decimal,
            Field(gt=0, description="assess_affordability's payment_ceiling, ₪ per month"),
        ],
        term_months: _Term,
        mortgage: _Mortgage = False,
    ) -> LargestLoan:
        """Call this to tell the person the largest loan their payment ceiling carries at a term:
        the largest amount for which suggest_tracks' unlinked fixed or prime track keeps its
        highest payment in today's calculation within the ceiling. loan_amount is null
        when even the smallest loan the analyzer prices does not fit.
        """
        _check_minimums(mortgage, term_months=term_months)
        loan = policy.largest_comfortable_loan(
            payment_ceiling, term_months, history_provider(), mortgage=mortgage
        )
        return LargestLoan(loan_amount=loan)

    @server.tool()
    def offer_readings(
        principal: _Principal,
        term_months: _Term,
        stated_rate: Annotated[
            Decimal | None,
            Field(
                ge=MIN_PRIME_SPREAD,
                le=MAX_ANNUAL_RATE,
                description="The annual percent the offer states, whatever it is of",
            ),
        ] = None,
        monthly_payment: Annotated[
            Decimal | None, Field(gt=0, description="The monthly payment the offer quotes, ₪")
        ] = None,
        prime_total: Annotated[
            bool,
            Field(description="True to also read stated_rate as prime's total rate today"),
        ] = False,
        mortgage: _Mortgage = False,
        interest_only: Annotated[
            bool,
            Field(
                description="True for an offer whose months pay the interest alone, with the whole "
                "principal repaid at the end"
            ),
        ] = False,
    ) -> OfferReadings:
        """Call this to read a lender's offer whose type its words leave open. With stated_rate X
        returns prime + X, optionally prime totalling X today, fixed X and fixed X linked; with
        only monthly_payment, the fixed rate that gives the payment read as fixed, as prime and
        as linked. Each reading is one track with its first payment: spitzer, or with
        interest_only a balloon on the whole principal.
        """
        _check_minimums(mortgage, principal=principal, term_months=term_months)
        market = history_provider()
        try:
            offer = readings.offer_readings(
                principal,
                term_months,
                stated_rate,
                monthly_payment,
                prime_total,
                market,
                mortgage=mortgage,
                interest_only=interest_only,
            )
        except (readings.NoOfferFigureError, history.NoHistoryWindowError) as error:
            raise ToolError(str(error)) from error
        return OfferReadings(
            prime=offer.prime,
            rate_as_of=market.rate_as_of,
            payment_rate=offer.payment_rate,
            readings=[Reading.model_validate(reading) for reading in offer.readings],
        )

    @server.tool()
    def suggest_tracks(
        principal: _Principal,
        term_months: _Term,
        mortgage: _Mortgage = False,
    ) -> TrackSuggestions:
        """Call this when the person has no loan offer yet and needs typical tracks to simulate,
        with the term shortest_comfortable_term gave unless the person asked for another. Returns
        a fixed and a prime track priced from the Bank of Israel's latest average rate on
        household consumer loans, and the month of that rate, then the fixed track linked to the
        CPI that a pension, provident or study fund lends its members at. A mortgage gets a fixed
        unlinked track and a fixed track linked to the CPI, each at the Bank of Israel's latest
        average rate on new housing loans of its kind.
        """
        _check_minimums(mortgage, principal=principal, term_months=term_months)
        market = history_provider()
        tracks = policy.suggest_tracks(principal, term_months, market, mortgage=mortgage)
        if mortgage:
            return TrackSuggestions(
                tracks=tracks,
                as_of=market.mortgage_rate_month,
                source=(
                    "Bank of Israel average rates on new housing loans at a fixed rate, series "
                    f"{MORTGAGE_FIXED_RATE_SERIES} (unlinked) and {MORTGAGE_LINKED_RATE_SERIES} "
                    "(linked to the CPI)"
                ),
            )
        return TrackSuggestions(
            tracks=tracks,
            as_of=market.consumer_rate_month,
            source=(
                "Bank of Israel average rate on new unindexed household consumer loans, "
                f"series {CONSUMER_RATE_SERIES}; the linked track at the upper end of the rate a "
                "large pension fund publishes for loans to its members"
            ),
        )
