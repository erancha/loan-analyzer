"""LoanEngine over the loan engine's MCP tools, reached over HTTP with a bearer token.

- McpLoanEngine: typed calls that parse each tool's structured content, and model_tools() for
  the model, which gets MODEL_ENGINE_TOOLS only
- Parsing helpers that turn the engine's decimal strings and ISO dates into Decimal and date;
  market_series_of() and offer_readings_of() parse a market_series and an offer_readings result

Each call opens its own MCP session, so the adapter holds no connection between calls.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from mcp.types import CallToolResult, TextContent

from loan_agent.domain.models import OptionFigures, OptionPrice, Reading, UntilChange
from loan_agent.ports.engine import (
    Bounds,
    EarlyRepayment,
    EngineError,
    EnginePlan,
    MarketPoint,
    MarketSeries,
    OfferReadings,
    OfferTerm,
    PaymentsAhead,
    PlannedTrack,
    PlanRates,
    PrimeMargin,
    ProposedTerm,
    ScenarioFigures,
    Simulation,
    SteppedSchedule,
)

_SERVER = "engine"
# The engine tools the model calls itself. The ceiling, the term proposals, the searches for a
# term or a loan and the example tracks are called by the check tools, so the model never builds
# a profile, a ceiling or a term rule, and never chooses which examples to save.
MODEL_ENGINE_TOOLS = frozenset({"simulate_loan", "market_series"})


class McpLoanEngine:
    """The LoanEngine port over one MCP client: each method calls one engine tool and parses its
    structured content; an error result of the engine raises EngineError with its text."""

    def __init__(self, url: str, token: str) -> None:
        """url: the engine's MCP endpoint, path included (e.g. http://engine:8020/mcp)."""
        self._client = MultiServerMCPClient(
            {
                _SERVER: {
                    "transport": "streamable_http",
                    "url": url,
                    "headers": {"Authorization": f"Bearer {token}"},
                }
            }
        )

    async def model_tools(self) -> list[BaseTool]:
        """The engine's MODEL_ENGINE_TOOLS for the model. Each tool message carries the engine's
        text as its content (a summary for simulate_loan, the result's JSON for the others) and
        the structured content, schedules included, as its artifact under the key
        structured_content."""
        tools = await self._client.get_tools(server_name=_SERVER)
        return [tool for tool in tools if tool.name in MODEL_ENGINE_TOOLS]

    async def assess(self, profile: Mapping[str, object]) -> Bounds:
        result = await self._call("assess_affordability", {"profile": dict(profile)})
        return Bounds(
            payment_ceiling=_money(result, "payment_ceiling"),
            income_share=Decimal(result["income_share"]),
            ceiling_by_income_share=_money(result, "ceiling_by_income_share"),
            disposable_share=Decimal(result["disposable_share"]),
            ceiling_by_disposable_income=_money(result, "ceiling_by_disposable_income"),
            reasons=tuple(result["reasons"]),
        )

    async def simulate(self, loan: Mapping[str, object]) -> Simulation:
        result = await self._call("simulate_loan", {"loan": dict(loan)})
        return Simulation(figures=_figures(result), structured=result)

    async def suggest(
        self, principal: Decimal, term_months: int, *, mortgage: bool
    ) -> list[Mapping[str, object]]:
        result = await self._call(
            "suggest_tracks",
            {"principal": str(principal), "term_months": term_months, "mortgage": mortgage},
        )
        tracks: list[Mapping[str, object]] = result["tracks"]
        return tracks

    async def offer_term(self, track: Mapping[str, object], payment_ceiling: Decimal) -> OfferTerm:
        result = await self._call(
            "shortest_comfortable_offer_term",
            {"track": dict(track), "payment_ceiling": str(payment_ceiling)},
        )
        return OfferTerm(term_months=result["term_months"], comfortable=result["comfortable"])

    async def propose_offer_term(
        self, track: Mapping[str, object], payment_limit: Decimal
    ) -> ProposedTerm:
        result = await self._call(
            "propose_offer_term", {"track": dict(track), "payment_limit": str(payment_limit)}
        )
        return _proposed(result)

    async def plan_mortgage(
        self,
        principal: Decimal,
        prime_share: Decimal,
        *,
        term_months: int | None,
        payment_ceiling: Decimal | None,
        rates: PlanRates | None = None,
    ) -> EnginePlan:
        arguments: dict[str, Any] = {"principal": str(principal), "prime_share": str(prime_share)}
        if term_months is not None:
            arguments["term_months"] = term_months
        if payment_ceiling is not None:
            arguments["payment_ceiling"] = str(payment_ceiling)
        if rates is not None:
            arguments["rates"] = {
                "fixed_rate": str(rates.fixed_rate),
                "prime_margin": str(rates.prime_margin),
                "linked_rate": str(rates.linked_rate),
            }
        return mortgage_plan_of(await self._call("plan_mortgage", arguments))

    async def comfortable_term(
        self, principal: Decimal, payment_ceiling: Decimal, *, any_track: bool, mortgage: bool
    ) -> int | None:
        result = await self._call(
            "shortest_comfortable_term",
            {
                "principal": str(principal),
                "payment_ceiling": str(payment_ceiling),
                "any_track": any_track,
                "mortgage": mortgage,
            },
        )
        term: int | None = result["term_months"]
        return term

    async def largest_loan(
        self, payment_ceiling: Decimal, term_months: int, *, mortgage: bool
    ) -> Decimal | None:
        result = await self._call(
            "largest_comfortable_loan",
            {
                "payment_ceiling": str(payment_ceiling),
                "term_months": term_months,
                "mortgage": mortgage,
            },
        )
        return _optional_money(result, "loan_amount")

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
        result = await self._call(
            "offer_readings",
            {
                "principal": str(principal),
                "term_months": term_months,
                "stated_rate": None if stated_rate is None else str(stated_rate),
                "monthly_payment": None if monthly_payment is None else str(monthly_payment),
                "prime_total": prime_total,
                "mortgage": mortgage,
                "interest_only": interest_only,
            },
        )
        return offer_readings_of(result)

    async def market_series(self, months: int) -> MarketSeries:
        result = await self._call("market_series", {"prime_months": months, "cpi_months": months})
        return market_series_of(result)

    async def set_mortgage_prime_margin(self, entered: PrimeMargin) -> PrimeMargin | None:
        result = await self._call(
            "set_mortgage_prime_margin",
            {"margin": str(entered.margin), "month": entered.month.isoformat()},
        )
        return _prime_margin(result["previous_margin"], result["previous_month"])

    async def simulate_scenario(
        self, loan: Mapping[str, object], scenario: Mapping[str, object]
    ) -> ScenarioFigures:
        result = await self._call(
            "simulate_scenario", {"loan": dict(loan), "scenario": dict(scenario)}
        )
        chosen = result["scenario"]
        return ScenarioFigures(
            cpi_per_year=_money(chosen, "cpi_per_year"),
            prime_per_year=_money(chosen, "prime_per_year"),
            cpi_like_last_years=chosen["cpi_like_last_years"],
            prime_like_last_years=chosen["prime_like_last_years"],
            first_payment=_money(result, "first_payment"),
            max_payment=_money(result, "max_payment"),
            total_paid=_money(result, "total_paid"),
        )

    async def simulate_prime_steps(
        self, loan: Mapping[str, object], steps: Sequence[tuple[int, Decimal]]
    ) -> SteppedSchedule:
        moves = [{"from_month": month, "points": str(points)} for month, points in steps]
        result = await self._call("simulate_prime_steps", {"loan": dict(loan), "steps": moves})
        (track,) = result["tracks"]
        rows = track["schedule"]
        return SteppedSchedule(
            rate_today=Decimal(track["rate_today"]),
            total_paid=_money(track, "total_paid"),
            payments=tuple(_money(row, "payment") for row in rows),
            balances=tuple(_money(row, "balance") for row in rows),
            rates=tuple(_money(row, "annual_rate") for row in rows),
        )

    async def simulate_early_repayment(
        self, track: Mapping[str, object], payments_made: int, amount: Decimal
    ) -> EarlyRepayment:
        result = await self._call(
            "simulate_early_repayment",
            {"track": dict(track), "payments_made": payments_made, "amount": str(amount)},
        )
        return EarlyRepayment(
            rate_today=Decimal(result["rate_today"]),
            balance=_money(result, "balance"),
            unchanged=_payments_ahead(result["unchanged"]),
            lower_payment=_payments_ahead(result["lower_payment"]),
            shorter_term=_payments_ahead(result["shorter_term"]),
        )

    async def _call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async with self._client.session(_SERVER) as session:
            result = await session.call_tool(tool, arguments)
        if result.isError:
            raise EngineError(_text(result))
        if result.structuredContent is None:
            raise ValueError(f"The engine's {tool} returned no structured content")
        return result.structuredContent


def _payments_ahead(result: Mapping[str, Any]) -> PaymentsAhead:
    return PaymentsAhead(
        term_months=result["term_months"],
        payment=_money(result, "payment"),
        interest=_money(result, "interest"),
        total_paid=_money(result, "total_paid"),
    )


def mortgage_plan_of(result: Mapping[str, Any]) -> EnginePlan:
    """The engine's plan_mortgage result as the port's EnginePlan."""
    return EnginePlan(
        term_months=result["term_months"],
        tracks=tuple(
            PlannedTrack(
                rate_kind=track["rate_kind"],
                rate=_money(
                    track, "prime_spread" if track["rate_kind"] == "prime" else "annual_rate"
                ),
                cpi_linked=track["cpi_linked"],
                principal=_money(track, "principal"),
            )
            for track in result["tracks"]
        ),
        first_payment=_money(result, "first_payment"),
    )


def _proposed(result: Mapping[str, Any]) -> ProposedTerm:
    return ProposedTerm(
        term_months=result["term_months"], first_payment=_money(result, "first_payment")
    )


def _text(result: CallToolResult) -> str:
    (block,) = result.content
    if not isinstance(block, TextContent):
        raise TypeError(f"Expected a text block from the engine, got {block.type}")
    return block.text


def market_series_of(result: Mapping[str, Any]) -> MarketSeries:
    """The engine's market_series result, parsed."""
    return MarketSeries(
        prime=tuple(_point(row, "prime") for row in result["prime"]),
        rate_as_of=date.fromisoformat(result["rate_as_of"]),
        cpi_change=tuple(_point(row, "change_percent") for row in result["cpi"]),
        cpi_as_of=date.fromisoformat(result["cpi_as_of"]),
        consumer_rate=_money(result, "consumer_rate"),
        consumer_rate_month=date.fromisoformat(result["consumer_rate_month"]),
        above_consumer_rate_from=_money(result, "above_consumer_rate_from"),
        mortgage_fixed_rate=_money(result, "mortgage_fixed_rate"),
        mortgage_linked_rate=_money(result, "mortgage_linked_rate"),
        mortgage_rate_month=date.fromisoformat(result["mortgage_rate_month"]),
        above_mortgage_fixed_rate_from=_money(result, "above_mortgage_fixed_rate_from"),
        mortgage_prime_margin=_prime_margin(
            result["mortgage_prime_margin"], result["mortgage_prime_margin_month"]
        ),
    )


def _prime_margin(margin: str | None, month: str | None) -> PrimeMargin | None:
    """The engine's margin and its month, which are null together until one is entered."""
    if margin is None:
        return None
    assert month is not None, "the engine gives a margin its month"
    return PrimeMargin(Decimal(margin), date.fromisoformat(month))


def offer_readings_of(result: Mapping[str, Any]) -> OfferReadings:
    """The engine's offer_readings result, parsed; each reading is on the wire as Reading encodes
    it."""
    return OfferReadings(
        prime=_money(result, "prime"),
        rate_as_of=date.fromisoformat(result["rate_as_of"]),
        payment_rate=_optional_money(result, "payment_rate"),
        readings=tuple(Reading.from_json(reading) for reading in result["readings"]),
    )


def _point(row: Mapping[str, Any], key: str) -> MarketPoint:
    return MarketPoint(month=date.fromisoformat(row["month"]), value=_money(row, key))


def _money(data: Mapping[str, Any], key: str) -> Decimal:
    value = data[key]
    if not isinstance(value, str):
        raise TypeError(f"The engine sent {key} as {value!r}, not a decimal string")
    return Decimal(value)


def _optional_money(data: Mapping[str, Any], key: str) -> Decimal | None:
    return None if data[key] is None else _money(data, key)


def _figures(simulation: Mapping[str, Any]) -> OptionFigures:
    """The loan's totals with its single track's worst window, range of totals across the
    windows, balloon, payment after a grace period, price and figures up to a change of its
    rate."""
    tracks = simulation["tracks"]
    if len(tracks) != 1:
        raise EngineError("multi-track loans are not supported in phase 1")
    (track,) = tracks
    worst = track["worst"]
    totals = track["total_paid_range"]
    change = track["until_change"]
    return OptionFigures(
        first_payment=_money(simulation, "first_payment"),
        payment_after_grace=_optional_money(track, "payment_after_grace"),
        peak_payment=_money(simulation, "max_base_payment"),
        worst_peak_payment=None if worst is None else _money(worst, "max_payment"),
        worst_start=None if worst is None else date.fromisoformat(worst["start"]),
        worst_end=None if worst is None else date.fromisoformat(worst["end"]),
        total_paid_low=None if totals is None else _money(totals, "low"),
        total_paid_high=None if totals is None else _money(totals, "high"),
        balloon_due=_optional_money(track, "balloon_due"),
        total_paid=_money(simulation, "total_paid"),
        rate_as_of=date.fromisoformat(simulation["rate_as_of"]),
        cpi_as_of=date.fromisoformat(simulation["cpi_as_of"]),
        price=OptionPrice(
            rate_today=_money(track, "rate_today"),
            against_market=track["against_average"],
            market_rate=_optional_money(track, "average_rate"),
            market_rate_month=(
                None
                if track["average_rate_month"] is None
                else date.fromisoformat(track["average_rate_month"])
            ),
        ),
        until_change=(
            None
            if change is None
            else UntilChange(
                months=change["months"],
                paid=_money(change, "paid"),
                balance=_money(change, "balance"),
            )
        ),
    )
