"""Input models of the loan engine, which double as the MCP tool schemas.

- Track: one slice of a loan with its own rate, term and repayment method, which may open with
  months of interest alone; a track of a mortgage is marked as one, and a fixed one may name the
  month its rate changes
- min_principal(), min_term(), max_term(): the smallest loan and the shortest and longest term
  of a consumer loan or of a mortgage
- PlanRates: a bank's offered rate per track of a planned mortgage
- Loan: one or more tracks borrowed together
- Profile: the borrower's monthly income and fixed expenses
- Scenario: a future the person names, as a yearly CPI rise and a yearly prime rise;
  DEFAULT_SCENARIO is the one today's figures assume
"""

from decimal import Decimal
from typing import Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from loan_engine.domain.assumptions import DEFAULT_CPI_PER_YEAR, DEFAULT_PRIME_PER_YEAR
from loan_engine.domain.limits import (
    MAX_ANNUAL_RATE,
    MAX_CPI_PER_YEAR,
    MAX_FIRST_PERIOD_DAYS,
    MAX_LIKE_LAST_YEARS,
    MAX_MORTGAGE_TERM,
    MAX_PRIME_PER_YEAR,
    MAX_PRIME_SPREAD,
    MAX_PRIME_STEP,
    MAX_PRINCIPAL,
    MAX_TERM,
    MIN_ANNUAL_RATE,
    MIN_CPI_PER_YEAR,
    MIN_FIRST_PERIOD_DAYS,
    MIN_MORTGAGE_PRINCIPAL,
    MIN_MORTGAGE_TERM,
    MIN_PRIME_PER_YEAR,
    MIN_PRIME_SPREAD,
    MIN_PRIME_STEP,
    MIN_PRINCIPAL,
    MIN_TERM,
)

RateKind = Literal["fixed", "prime"]
Method = Literal["spitzer", "equal_principal", "balloon"]


def min_principal(mortgage: bool) -> int:
    return MIN_MORTGAGE_PRINCIPAL if mortgage else MIN_PRINCIPAL


def min_term(mortgage: bool) -> int:
    return MIN_MORTGAGE_TERM if mortgage else MIN_TERM


def max_term(mortgage: bool) -> int:
    return MAX_MORTGAGE_TERM if mortgage else MAX_TERM


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Track(_Model):
    principal: Decimal = Field(ge=MIN_MORTGAGE_PRINCIPAL, le=MAX_PRINCIPAL)
    term_months: int = Field(ge=MIN_MORTGAGE_TERM, le=MAX_MORTGAGE_TERM)
    rate_kind: RateKind
    annual_rate: Decimal | None = Field(
        default=None,
        ge=MIN_ANNUAL_RATE,
        le=MAX_ANNUAL_RATE,
        description="Nominal annual percent; fixed tracks only",
    )
    prime_spread: Decimal | None = Field(
        default=None,
        ge=MIN_PRIME_SPREAD,
        le=MAX_PRIME_SPREAD,
        description="Percent over prime; prime tracks only",
    )
    cpi_linked: bool
    method: Method
    balloon_amount: Decimal = Field(default=Decimal(0), ge=0)
    grace_months: int = Field(
        default=0,
        ge=0,
        description="Months at the start in which only the interest is paid, counted within "
        "term_months and below it; 0 on a balloon track",
    )
    one_time_fee: Decimal = Field(default=Decimal(0), ge=0)
    monthly_fee: Decimal = Field(default=Decimal(0), ge=0)
    mortgage: bool = Field(
        default=False,
        description=f"True for a track of a mortgage: it may run {MIN_MORTGAGE_TERM} to "
        f"{MAX_MORTGAGE_TERM} months where a consumer loan's runs {MIN_TERM} to {MAX_TERM}, its "
        f"loan may owe from {MIN_MORTGAGE_PRINCIPAL:,} ₪ where a consumer loan's starts at "
        f"{MIN_PRINCIPAL:,}, it is priced with no replay of history, and its rate is compared "
        "with the average of mortgage tracks of its kind",
    )
    rate_changes_after_months: int | None = Field(
        default=None,
        ge=1,
        description="Months paid at annual_rate before the rate changes to one not known today, "
        "below term_months; a fixed mortgage track only. Such a track is priced at annual_rate "
        "and reported up to the change, with no market average beside it",
    )

    first_period_days: int | None = Field(
        default=None,
        ge=MIN_FIRST_PERIOD_DAYS,
        le=MAX_FIRST_PERIOD_DAYS,
        description="Days from the loan's payout to its first payment, for a loan already "
        "taken: month 1 then charges interest for those days of a 365-day year, where it "
        "otherwise charges a twelfth of the annual rate",
    )

    @model_serializer(mode="wrap")
    def _omit_an_uncounted_first_period(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, object]:
        # A track the engine answers with is stored and compared field by field by its caller,
        # and only a taken loan's track counts its first period.
        fields: dict[str, object] = handler(self)
        if self.first_period_days is None:
            del fields["first_period_days"]
        return fields

    @model_validator(mode="after")
    def _check_term(self) -> Self:
        # The field's own bounds refuse a mortgage track outside its range.
        if not self.mortgage and not MIN_TERM <= self.term_months <= MAX_TERM:
            raise ValueError(
                f"term_months is {self.term_months}, must be between {MIN_TERM} and {MAX_TERM} "
                "for a consumer loan"
            )
        return self

    @model_validator(mode="after")
    def _check_rate_fields(self) -> Self:
        if self.rate_kind == "fixed":
            if self.annual_rate is None:
                raise ValueError("annual_rate is required when rate_kind is 'fixed'")
            if self.prime_spread is not None:
                raise ValueError("prime_spread must be omitted when rate_kind is 'fixed'")
        else:
            if self.prime_spread is None:
                raise ValueError("prime_spread is required when rate_kind is 'prime'")
            if self.annual_rate is not None:
                raise ValueError("annual_rate must be omitted when rate_kind is 'prime'")
        return self

    @model_validator(mode="after")
    def _check_rate_change(self) -> Self:
        months = self.rate_changes_after_months
        if months is None:
            return self
        if not self.mortgage or self.rate_kind != "fixed":
            raise ValueError("rate_changes_after_months is for a fixed mortgage track only")
        if months >= self.term_months:
            raise ValueError(
                f"rate_changes_after_months is {months}, must be below term_months "
                f"({self.term_months})"
            )
        return self

    @model_validator(mode="after")
    def _check_balloon(self) -> Self:
        if self.method == "balloon" and self.balloon_amount == 0:
            raise ValueError("balloon_amount must be above 0 when method is 'balloon'")
        if self.method != "balloon" and self.balloon_amount != 0:
            raise ValueError("balloon_amount must be 0 unless method is 'balloon'")
        if self.balloon_amount > self.principal:
            raise ValueError("balloon_amount must be at most principal")
        return self

    @model_validator(mode="after")
    def _check_grace(self) -> Self:
        if self.method == "balloon" and self.grace_months != 0:
            raise ValueError("grace_months must be 0 when method is 'balloon'")
        if self.grace_months >= self.term_months:
            raise ValueError(
                f"grace_months is {self.grace_months}, must be below term_months "
                f"({self.term_months})"
            )
        return self


class PlanRates(_Model):
    """A bank's offered rates for a planned mortgage, one per planned track, in place of the
    market's averages."""

    fixed_rate: Decimal = Field(
        ge=MIN_ANNUAL_RATE,
        le=MAX_ANNUAL_RATE,
        decimal_places=2,
        description="The fixed unlinked track's annual percent",
    )
    prime_margin: Decimal = Field(
        ge=MIN_PRIME_SPREAD,
        le=MAX_PRIME_SPREAD,
        decimal_places=2,
        description="The prime track's percent over prime, negative under it",
    )
    linked_rate: Decimal = Field(
        ge=MIN_ANNUAL_RATE,
        le=MAX_ANNUAL_RATE,
        decimal_places=2,
        description="The CPI-linked fixed track's annual percent on top of the CPI",
    )


class Loan(_Model):
    tracks: list[Track] = Field(min_length=1)

    @property
    def principal(self) -> Decimal:
        return sum((track.principal for track in self.tracks), Decimal(0))

    @model_validator(mode="after")
    def _check_principal_limits(self) -> Self:
        smallest = min_principal(any(track.mortgage for track in self.tracks))
        if not smallest <= self.principal <= MAX_PRINCIPAL:
            raise ValueError(
                f"principal (the sum of the tracks' principal) is {self.principal}, "
                f"must be between {smallest} and {MAX_PRINCIPAL}"
            )
        return self


class Profile(_Model):
    net_fixed_income: Decimal = Field(ge=0)
    fixed_expenses: Decimal = Field(ge=0)


class Scenario(_Model):
    """A future held for the whole loan; a value left out keeps the default. A movement may be
    given instead as the last N years of history, which history.resolved turns into its yearly
    figure."""

    cpi_per_year: Decimal = Field(
        default=DEFAULT_CPI_PER_YEAR,
        ge=MIN_CPI_PER_YEAR,
        le=MAX_CPI_PER_YEAR,
        description="How much the CPI rises each year, percent; moves CPI-linked tracks",
    )
    prime_per_year: Decimal = Field(
        default=DEFAULT_PRIME_PER_YEAR,
        ge=MIN_PRIME_PER_YEAR,
        le=MAX_PRIME_PER_YEAR,
        description="How much prime rises each year, percentage points; moves prime tracks",
    )
    cpi_like_last_years: int | None = Field(
        default=None,
        ge=1,
        le=MAX_LIKE_LAST_YEARS,
        description="The CPI rises each year as it did on average over the last this many "
        "years; given in place of cpi_per_year",
    )
    prime_like_last_years: int | None = Field(
        default=None,
        ge=1,
        le=MAX_LIKE_LAST_YEARS,
        description="Prime moves each year as it did on average over the last this many years; "
        "given in place of prime_per_year",
    )

    @model_validator(mode="after")
    def _one_way_per_movement(self) -> Self:
        for movement in ("cpi", "prime"):
            given = {f"{movement}_per_year", f"{movement}_like_last_years"} & self.model_fields_set
            if len(given) == 2:
                raise ValueError(
                    f"give {movement}_per_year or {movement}_like_last_years, not both"
                )
        return self


class PrimeStep(_Model):
    """One change of prime, held from a month of the loan to its end."""

    from_month: int = Field(
        ge=1, description="The month of the loan whose payment is the first at the changed rate"
    )
    points: Decimal = Field(
        ge=MIN_PRIME_STEP,
        le=MAX_PRIME_STEP,
        description="How far prime moves that month, percentage points; negative for a drop",
    )


DEFAULT_SCENARIO = Scenario()
