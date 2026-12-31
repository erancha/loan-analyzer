"""The loan engine as the application sees it: affordability, simulation, suggested tracks, the
ceiling searches (terms and the largest loan), prime moving in steps, a sum repaid early, the
readings of an offer of open type and the market data, with money as Decimal.

- LoanEngine: the engine calls
- Bounds, Simulation, ScenarioFigures, SteppedSchedule, EarlyRepayment (PaymentsAhead),
  OfferTerm, ProposedTerm, OfferReadings, MarketSeries, PrimeMargin: their parsed results
- EngineError: a call the engine refused, or a loan of more than one track, which the agent does
  not price; the message names the fault
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, Protocol, runtime_checkable

from loan_agent.domain.models import OptionFigures, Reading


class EngineError(Exception):
    pass


@dataclass(frozen=True)
class Bounds:
    payment_ceiling: Decimal
    """The lower of the two caps below, never below zero."""
    income_share: Decimal
    ceiling_by_income_share: Decimal
    """income_share, a fraction, of the net fixed income."""
    disposable_share: Decimal
    ceiling_by_disposable_income: Decimal
    """disposable_share, a fraction, of the net fixed income minus the fixed expenses."""
    reasons: tuple[str, ...]
    """The engine's reason codes for how the ceiling was set, in order."""


@dataclass(frozen=True)
class Simulation:
    figures: OptionFigures
    structured: Mapping[str, object]
    """The engine's full result, month-by-month schedules included, for the page."""


@dataclass(frozen=True)
class SteppedSchedule:
    """A one-track loan priced on prime moving in dated steps, month by month."""

    rate_today: Decimal
    """The annual percent the track charges before any step."""
    total_paid: Decimal
    payments: tuple[Decimal, ...]
    balances: tuple[Decimal, ...]
    """The balance left after each monthly payment."""
    rates: tuple[Decimal, ...]
    """The annual percent the track charges in each month."""


@dataclass(frozen=True)
class PaymentsAhead:
    """The payments a track still has to make."""

    term_months: int
    payment: Decimal
    """The first of them past any grace period, the monthly fee included."""
    interest: Decimal
    """What they hold beyond the balance they repay and the monthly fees; for a linked track the
    CPI's rise is in it."""
    total_paid: Decimal


@dataclass(frozen=True)
class EarlyRepayment:
    """A one-track loan's payments still ahead, as they are and after a sum repaid early."""

    rate_today: Decimal
    """The annual percent the track charges."""
    balance: Decimal
    """What the track owes after the payments made, before the repayment."""
    unchanged: PaymentsAhead
    lower_payment: PaymentsAhead
    """After the repayment, over the same months."""
    shorter_term: PaymentsAhead
    """After the repayment, over the fewest months whose payment is no higher than unchanged's."""


@dataclass(frozen=True)
class ScenarioFigures:
    """A loan priced on a scenario, with the scenario as the engine filled it in: an unnamed
    value is the engine's default."""

    cpi_per_year: Decimal
    prime_per_year: Decimal
    cpi_like_last_years: int | None
    """The years cpi_per_year averages, when the person described the CPI as the last years."""
    prime_like_last_years: int | None
    first_payment: Decimal
    max_payment: Decimal
    total_paid: Decimal


@dataclass(frozen=True)
class OfferTerm:
    term_months: int
    """The shortest comfortable term of an offer, or its longest term when none is comfortable."""
    comfortable: bool


@dataclass(frozen=True)
class ProposedTerm:
    term_months: int
    first_payment: Decimal
    """The first payment at term_months; the higher of the two unlinked example tracks' for a
    loan without an offer."""


@dataclass(frozen=True)
class PlannedTrack:
    """One track of a mortgage the engine planned."""

    rate_kind: Literal["fixed", "prime"]
    rate: Decimal
    """A fixed track's annual percent; a prime track's margin over prime, negative under it."""
    cpi_linked: bool
    principal: Decimal


@dataclass(frozen=True)
class PlanRates:
    """A bank's offered rates for a planned mortgage, in place of the market's averages: the
    fixed unlinked track's annual percent, the prime track's margin over prime (negative under
    it), and the CPI-linked track's annual percent on top of the CPI."""

    fixed_rate: Decimal
    prime_margin: Decimal
    linked_rate: Decimal


@dataclass(frozen=True)
class EnginePlan:
    """A new mortgage planned for an amount: its tracks, whose principals sum to it, all over
    term_months."""

    term_months: int
    tracks: tuple[PlannedTrack, ...]
    first_payment: Decimal
    """The tracks' first payments together, ₪; above the payment ceiling when no term fits
    it."""


@dataclass(frozen=True)
class OfferReadings:
    prime: Decimal
    """The prime in annual percent the readings are priced at."""
    rate_as_of: date
    payment_rate: Decimal | None
    """The fixed rate that gives the offer's monthly payment; None for an offer without one."""
    readings: tuple[Reading, ...]
    """In the order the offer's card lists them."""


@dataclass(frozen=True)
class MarketPoint:
    month: date
    value: Decimal


@dataclass(frozen=True)
class PrimeMargin:
    """The average margin over prime on new housing loans at a prime rate, in percentage points
    (negative under prime), for a month: the Bank of Israel's figure as an admin entered it."""

    margin: Decimal
    month: date


@dataclass(frozen=True)
class MarketSeries:
    """The latest months of each series, oldest first."""

    prime: tuple[MarketPoint, ...]
    """The prime in annual percent in effect on the first of each month."""
    rate_as_of: date
    cpi_change: tuple[MarketPoint, ...]
    """Each month's change of the consumer price index, percent."""
    cpi_as_of: date
    consumer_rate: Decimal
    """The Bank of Israel's latest average rate on new household consumer loans, annual percent:
    the fixed example track's rate, and the rate the prime example's margin is set from."""
    consumer_rate_month: date
    above_consumer_rate_from: Decimal
    """The annual percent over which the engine calls a rate above consumer_rate, not similar to
    it."""
    mortgage_fixed_rate: Decimal
    """The Bank of Israel's latest average rate on new housing loans at a fixed unlinked rate,
    annual percent: the rate of a mortgage's unlinked example track."""
    mortgage_linked_rate: Decimal
    """The same for a fixed rate linked to the CPI, on top of the CPI: the rate of a mortgage's
    linked example track."""
    mortgage_rate_month: date
    above_mortgage_fixed_rate_from: Decimal
    """The annual percent over which the engine calls a rate above mortgage_fixed_rate."""
    mortgage_prime_margin: PrimeMargin | None
    """None until an admin enters one."""


@runtime_checkable
class LoanEngine(Protocol):
    async def assess(self, profile: Mapping[str, object]) -> Bounds:
        """profile: the engine's Profile arguments (net_fixed_income, fixed_expenses)."""
        ...

    async def simulate(self, loan: Mapping[str, object]) -> Simulation:
        """loan: the engine's Loan arguments; the agent prices one-track loans only."""
        ...

    async def suggest(
        self, principal: Decimal, term_months: int, *, mortgage: bool
    ) -> list[Mapping[str, object]]:
        """A fixed and a prime track, both unlinked, then a pension fund's fixed track linked to
        the CPI, as engine Loan track arguments; a mortgage gets the first two alone, marked as
        mortgage tracks."""
        ...

    async def offer_term(self, track: Mapping[str, object], payment_ceiling: Decimal) -> OfferTerm:
        """track: an engine Loan track whose term_months is the longest the offer allows."""
        ...

    async def propose_offer_term(
        self, track: Mapping[str, object], payment_limit: Decimal
    ) -> ProposedTerm:
        """track: an engine Loan track whose term_months is the longest the offer allows."""
        ...

    async def plan_mortgage(
        self,
        principal: Decimal,
        prime_share: Decimal,
        *,
        term_months: int | None,
        payment_ceiling: Decimal | None,
        rates: PlanRates | None = None,
    ) -> EnginePlan:
        """A mortgage of principal with prime_share percent of it at a prime rate, over
        term_months or, given payment_ceiling instead, over the shortest term whose first payments
        together stay within it. Exactly one of the two is given. Its tracks take the market's
        averages, or rates, a bank's offer, when given. Raises EngineError for a plan the engine
        refuses, such as one with a track under the smallest it prices."""
        ...

    async def comfortable_term(
        self, principal: Decimal, payment_ceiling: Decimal, *, any_track: bool, mortgage: bool
    ) -> int | None:
        """The shortest term whose highest payment stays within the ceiling, on both unlinked
        example tracks or, with any_track, on at least one; None when no term the engine prices
        for a consumer loan, or with mortgage for a mortgage track, fits."""
        ...

    async def largest_loan(
        self, payment_ceiling: Decimal, term_months: int, *, mortgage: bool
    ) -> Decimal | None:
        """The largest loan the ceiling carries at the term on an unlinked example track; None
        when even the smallest loan the engine prices does not fit."""
        ...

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
        """The loans an offer of open type may mean: from stated_rate when it is given, with
        prime_total also as prime's total rate today, otherwise from monthly_payment; with
        mortgage, each as a mortgage track. Each repays by equal payments, or with interest_only
        as a balloon on the whole loan."""
        ...

    async def market_series(self, months: int) -> MarketSeries:
        """The latest months of the prime and of the CPI's monthly change."""
        ...

    async def set_mortgage_prime_margin(self, entered: PrimeMargin) -> PrimeMargin | None:
        """Records the margin an admin entered and returns the one it replaces, None when there
        was none. Raises EngineError for a margin or a month the engine refuses."""
        ...

    async def simulate_prime_steps(
        self, loan: Mapping[str, object], steps: Sequence[tuple[int, Decimal]]
    ) -> SteppedSchedule:
        """The one-track loan priced on prime moving in steps: each a month of the loan and the
        percentage points prime moves from that month's payment to the loan's end, the steps
        adding up. Raises EngineError for a step the engine refuses."""
        ...

    async def simulate_early_repayment(
        self, track: Mapping[str, object], payments_made: int, amount: Decimal
    ) -> EarlyRepayment:
        """track: an engine Loan track, priced on amount repaid right after payments_made of its
        payments. Raises EngineError for a balloon track, for a track with no payment left and
        for an amount that leaves no balance."""
        ...

    async def simulate_scenario(
        self, loan: Mapping[str, object], scenario: Mapping[str, object]
    ) -> ScenarioFigures:
        """The loan priced on the scenario the person named: cpi_per_year and prime_per_year as
        decimal strings, or cpi_like_last_years and prime_like_last_years as years, each left out
        when the person did not name it."""
        ...
