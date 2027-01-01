"""The tools and the rates resources, called through an MCP client connected to the server in
process: structured results with money in agorot, and tool errors that name the fault."""

import json
from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest
from mcp import Client

from loan_engine.domain.history import (
    MarketHistory,
    price,
    price_on_steps,
    resolved,
    simulate,
)
from loan_engine.domain.limits import MAX_MORTGAGE_TERM
from loan_engine.domain.models import PrimeStep, Scenario, Track
from loan_engine.service.config import Settings
from loan_engine.service.server import build_server

TOOLS = {
    "assess_affordability",
    "simulate_loan",
    "simulate_scenario",
    "simulate_prime_steps",
    "simulate_early_repayment",
    "shortest_comfortable_term",
    "shortest_comfortable_offer_term",
    "propose_term",
    "propose_offer_term",
    "plan_mortgage",
    "largest_comfortable_loan",
    "suggest_tracks",
    "market_series",
    "offer_readings",
    "set_mortgage_prime_margin",
}
RESOURCES = {"rates://boi/history", "rates://cpi/history", "rates://current"}

PRIME_TRACK: dict[str, Any] = {
    "principal": 31000,
    "term_months": 48,
    "rate_kind": "prime",
    "prime_spread": "2.9",
    "cpi_linked": False,
    "method": "spitzer",
}


def cents(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def client(settings: Settings, history: MarketHistory) -> Client:
    return Client(build_server(settings, lambda: history, lambda margin, month: None))


async def test_lists_tools_and_resources(settings: Settings, history: MarketHistory) -> None:
    async with client(settings, history) as c:
        tools = (await c.list_tools()).tools
        resources = (await c.list_resources()).resources
    assert {tool.name for tool in tools} == TOOLS
    for tool in tools:
        assert tool.description and tool.output_schema, tool.name
    assert {str(resource.uri) for resource in resources} == RESOURCES


async def test_assess_affordability_reference_user(
    settings: Settings, history: MarketHistory
) -> None:
    profile = {
        "net_fixed_income": 8600,
        "fixed_expenses": 5500,
    }
    async with client(settings, history) as c:
        result = await c.call_tool("assess_affordability", {"profile": profile})
    assert not result.is_error, result.content
    assert result.structured_content == {
        "payment_ceiling": "1550.00",
        "counted_income": "8600.00",
        "income_share": "0.30",
        "ceiling_by_income_share": "2580.00",
        "disposable_share": "0.50",
        "ceiling_by_disposable_income": "1550.00",
        "reasons": ["ceiling_by_disposable_income"],
    }


async def test_simulate_loan_returns_summary_schedule_and_data_dates(
    settings: Settings, history: MarketHistory
) -> None:
    fixed = {
        "principal": 20000,
        "term_months": 24,
        "rate_kind": "fixed",
        "annual_rate": "7.9",
        "cpi_linked": False,
        "method": "spitzer",
        "one_time_fee": 300,
    }
    async with client(settings, history) as c:
        result = await c.call_tool("simulate_loan", {"loan": {"tracks": [PRIME_TRACK, fixed]}})
    assert not result.is_error, result.content
    loan = result.structured_content
    assert loan is not None

    prime_outcome = simulate(Track.model_validate(PRIME_TRACK), history)
    fixed_outcome = simulate(Track.model_validate(fixed), history)
    prime, fixed_sim = loan["tracks"]
    assert prime["first_payment"] == cents(prime_outcome.base.first_payment)
    assert prime["total_paid"] == cents(prime_outcome.base.total_paid)
    assert prime["windows"] == 120 - 48 + 1
    assert prime_outcome.worst is not None and prime_outcome.max_payment_range is not None
    assert prime["worst"] == {
        "start": prime_outcome.worst.start.isoformat(),
        "end": prime_outcome.worst.end.isoformat(),
        "max_payment": cents(prime_outcome.worst.max_payment),
        "balloon_due": None,
        "total_paid": cents(prime_outcome.worst.total_paid),
    }
    assert prime["balloon_due"] is None
    assert prime["max_payment_range"] == {
        "low": cents(prime_outcome.max_payment_range[0]),
        "high": cents(prime_outcome.max_payment_range[1]),
    }
    assert len(prime["schedule"]) == 48
    first_row = prime_outcome.base.rows[0]
    assert prime["schedule"][0] == {
        "month": 1,
        "annual_rate": str(first_row.annual_rate),
        "payment": cents(first_row.payment),
        "interest": cents(first_row.interest),
        "principal": cents(first_row.principal),
        "balance": cents(first_row.balance),
    }
    assert fixed_sim["worst"] is None and fixed_sim["windows"] == 0

    prime_rows, fixed_rows = prime_outcome.base.rows, fixed_outcome.base.rows
    assert loan["first_payment"] == cents(prime_rows[0].payment + fixed_rows[0].payment)
    assert loan["max_base_payment"] == cents(
        max(prime_rows[m].payment + (fixed_rows[m].payment if m < 24 else 0) for m in range(48))
    )
    assert loan["total_paid"] == cents(
        prime_outcome.base.total_paid + fixed_outcome.base.total_paid
    )
    assert (loan["rate_as_of"], loan["cpi_as_of"]) == ("2026-10-20", "2026-09-01")


async def test_simulate_loan_prices_each_track_against_the_average_of_its_kind(
    settings: Settings, history: MarketHistory
) -> None:
    linked = {**PRIME_TRACK, "rate_kind": "fixed", "annual_rate": "4", "cpi_linked": True}
    del linked["prime_spread"]
    async with client(settings, history) as c:
        result = await c.call_tool("simulate_loan", {"loan": {"tracks": [PRIME_TRACK, linked]}})
    assert not result.is_error, result.content
    loan = result.structured_content
    assert loan is not None
    prime, linked_sim = loan["tracks"]
    for track in (prime, linked_sim):
        assert (track["average_rate"], track["average_rate_month"]) == ("7.9", "2026-08-01")
    # Today's prime is 3.25 + 1.5, so prime + 2.9 charges 7.65: within a quarter point of 7.9.
    assert (prime["rate_today"], prime["against_average"]) == ("7.65", "similar")
    assert (linked_sim["rate_today"], linked_sim["against_average"]) == ("4", None)
    (block,) = result.content
    assert block.type == "text"
    assert "rate today 7.65%, similar to the average consumer loan rate of 7.9%" in block.text
    assert "rate today 4% on top of the CPI" in block.text


async def test_simulate_loan_reports_balloon_apart_from_peak_payment(
    settings: Settings, history: MarketHistory
) -> None:
    balloon = {**PRIME_TRACK, "cpi_linked": True, "method": "balloon", "balloon_amount": 15000}
    async with client(settings, history) as c:
        result = await c.call_tool("simulate_loan", {"loan": {"tracks": [balloon]}})
    assert not result.is_error, result.content
    loan = result.structured_content
    assert loan is not None

    outcome = simulate(Track.model_validate(balloon), history)
    assert outcome.base.balloon_due is not None and outcome.worst is not None
    assert outcome.worst.balloon_due is not None
    (track,) = loan["tracks"]
    assert track["max_base_payment"] == cents(outcome.base.max_payment)
    assert track["balloon_due"] == cents(outcome.base.balloon_due)
    assert track["worst"]["max_payment"] == cents(outcome.worst.max_payment)
    assert track["worst"]["balloon_due"] == cents(outcome.worst.balloon_due)
    assert loan["max_base_payment"] == cents(outcome.base.max_payment)
    assert Decimal(loan["max_base_payment"]) < Decimal(track["schedule"][-1]["payment"])


async def test_simulate_loan_reports_the_payment_after_grace(
    settings: Settings, history: MarketHistory
) -> None:
    grace = {**PRIME_TRACK, "grace_months": 3}
    loan_of = {"loan": {"tracks": [grace, PRIME_TRACK]}}
    async with client(settings, history) as c:
        result = await c.call_tool("simulate_loan", loan_of)
        scenario = await c.call_tool("simulate_scenario", {**loan_of, "scenario": {}})
    assert not result.is_error, result.content
    loan = result.structured_content
    assert loan is not None and scenario.structured_content is not None

    deferred, plain = loan["tracks"]
    assert deferred["payment_after_grace"] == deferred["schedule"][3]["payment"]
    assert plain["payment_after_grace"] is None
    assert [track["payment_after_grace"] for track in scenario.structured_content["tracks"]] == [
        deferred["payment_after_grace"],
        None,
    ]
    (block,) = result.content
    assert block.type == "text"
    assert (
        f"interest alone for the first 3 months, then {deferred['payment_after_grace']} ₪"
    ) in block.text
    assert block.text.count("interest alone") == 1


async def test_a_one_month_grace_period_reads_as_the_first_month(
    settings: Settings, history: MarketHistory
) -> None:
    loan_of = {"loan": {"tracks": [{**PRIME_TRACK, "grace_months": 1}]}}
    async with client(settings, history) as c:
        result = await c.call_tool("simulate_loan", loan_of)
    assert not result.is_error, result.content

    (block,) = result.content
    assert block.type == "text"
    assert "interest alone for the first month, then " in block.text


async def test_simulate_loan_text_is_a_summary_and_schedule_is_structured(
    settings: Settings, history: MarketHistory
) -> None:
    balloon = {**PRIME_TRACK, "method": "balloon", "balloon_amount": 15000}
    async with client(settings, history) as c:
        tools = {tool.name: tool for tool in (await c.list_tools()).tools}
        result = await c.call_tool("simulate_loan", {"loan": {"tracks": [PRIME_TRACK, balloon]}})
    assert not result.is_error, result.content
    output_schema = tools["simulate_loan"].output_schema
    assert output_schema is not None and "tracks" in output_schema["properties"]
    loan = result.structured_content
    assert loan is not None
    assert [len(track["schedule"]) for track in loan["tracks"]] == [48, 48]

    (block,) = result.content
    assert block.type == "text"
    text = block.text
    assert "{" not in text and '"schedule"' not in text
    second_row = loan["tracks"][0]["schedule"][1]
    assert second_row["interest"] not in text and second_row["balance"] not in text
    prime, balloon_sim = loan["tracks"]
    for value in (
        prime["first_payment"],
        prime["max_base_payment"],
        prime["total_paid"],
        prime["worst"]["start"][:7],
        prime["worst"]["end"][:7],
        prime["worst"]["max_payment"],
        balloon_sim["balloon_due"],
        balloon_sim["worst"]["balloon_due"],
        loan["first_payment"],
        loan["max_base_payment"],
        loan["total_paid"],
        loan["rate_as_of"],
        loan["cpi_as_of"][:7],
    ):
        assert value in text, value
    assert text.count("balloon") == 2
    totals, peaks = prime["total_paid_range"], prime["max_payment_range"]
    assert (
        f"total repaid across the historical windows {totals['low']} to {totals['high']} ₪"
    ) in text
    assert f"peak recurring payment across them {peaks['low']} to {peaks['high']} ₪" in text


async def test_simulate_loan_without_history_window_is_tool_error(
    settings: Settings, short_history: MarketHistory
) -> None:
    async with client(settings, short_history) as c:
        result = await c.call_tool("simulate_loan", {"loan": {"tracks": [PRIME_TRACK]}})
    assert result.is_error
    assert "term of 48 months exceeds the 30 months of history" in result.content[0].text


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        (
            {"method": "balloon", "balloon_amount": 31001},
            "balloon_amount must be at most principal",
        ),
        ({"one_time_fee": -1}, "one_time_fee"),
        ({"term_months": 121}, "term_months"),
        (
            {"method": "equal_principal", "balloon_amount": 5000},
            "balloon_amount must be 0 unless method is 'balloon'",
        ),
        ({"method": "balloon"}, "balloon_amount must be above 0 when method is 'balloon'"),
        ({"rate_kind": "fixed", "prime_spread": None, "annual_rate": -1}, "annual_rate"),
        ({"prime_spread": 21}, "prime_spread"),
    ],
)
async def test_invalid_track_is_tool_error_naming_field(
    settings: Settings, history: MarketHistory, overrides: dict[str, Any], field: str
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool(
            "simulate_loan", {"loan": {"tracks": [{**PRIME_TRACK, **overrides}]}}
        )
    assert result.is_error
    assert field in result.content[0].text


async def test_suggest_tracks_names_source_and_month(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool("suggest_tracks", {"principal": 31000, "term_months": 48})
    assert not result.is_error, result.content
    suggestions = result.structured_content
    assert suggestions is not None
    assert suggestions["as_of"] == "2026-08-01"
    assert "BNK_99010_LR_BIR_1893" in suggestions["source"]
    assert "pension fund" in suggestions["source"]
    fixed, prime, pension = suggestions["tracks"]
    assert (fixed["rate_kind"], fixed["annual_rate"]) == ("fixed", "7.9")
    assert (prime["rate_kind"], prime["prime_spread"]) == ("prime", "2.9")
    assert (pension["rate_kind"], pension["annual_rate"], pension["cpi_linked"]) == (
        "fixed",
        "4",
        True,
    )


async def test_offer_readings_prices_each_reading_with_money_in_agorot(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool(
            "offer_readings",
            {"principal": 45000, "term_months": 60, "stated_rate": 6, "prime_total": True},
        )
    assert not result.is_error, result.content
    offer = result.structured_content
    assert offer is not None
    assert (offer["prime"], offer["rate_as_of"], offer["payment_rate"]) == (
        "4.75",
        "2026-10-20",
        None,
    )
    margin, total, fixed, linked = offer["readings"]
    assert margin == {
        "kind": "prime_margin",
        "track": {
            "principal": "45000",
            "term_months": 60,
            "rate_kind": "prime",
            "annual_rate": None,
            "prime_spread": "6",
            "cpi_linked": False,
            "method": "spitzer",
            "balloon_amount": "0",
            "grace_months": 0,
            "one_time_fee": "0",
            "monthly_fee": "0",
            "mortgage": False,
            "rate_changes_after_months": None,
        },
        "first_payment": "972.81",
        "total_rate": "10.75",
        "approximate": False,
    }
    assert [r["kind"] for r in (total, fixed, linked)] == [
        "prime_total",
        "fixed_unlinked",
        "fixed_linked",
    ]
    assert all(len(r["first_payment"].split(".")[1]) == 2 for r in offer["readings"])


async def test_offer_readings_reads_an_interest_only_offer_as_a_whole_balloon(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool(
            "offer_readings",
            {"principal": 40000, "term_months": 48, "monthly_payment": 200, "interest_only": True},
        )
    assert not result.is_error, result.content
    offer = result.structured_content
    assert offer is not None
    fixed = offer["readings"][0]
    assert Decimal(offer["payment_rate"]) == 6
    assert (fixed["kind"], fixed["first_payment"]) == ("fixed_unlinked", "200.00")
    assert (fixed["track"]["method"], fixed["track"]["balloon_amount"]) == ("balloon", "40000")


async def test_offer_readings_without_a_number_or_a_payment_is_tool_error(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool("offer_readings", {"principal": 45000, "term_months": 60})
    assert result.is_error
    assert "stated_rate" in result.content[0].text
    assert "monthly_payment" in result.content[0].text


async def test_offer_readings_without_history_window_is_tool_error(
    settings: Settings, short_history: MarketHistory
) -> None:
    async with client(settings, short_history) as c:
        result = await c.call_tool(
            "offer_readings", {"principal": 45000, "term_months": 48, "stated_rate": 6}
        )
    assert result.is_error
    assert "term of 48 months exceeds the 30 months of history" in result.content[0].text


async def test_shortest_comfortable_term_names_the_term(
    settings: Settings, history: MarketHistory
) -> None:
    arguments = {"principal": 31000, "payment_ceiling": 1000}
    async with client(settings, history) as c:
        result = await c.call_tool("shortest_comfortable_term", arguments)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    assert result.structured_content["term_months"] % 6 == 0


async def test_shortest_comfortable_term_is_null_when_no_term_fits(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        nothing_fits = await c.call_tool(
            "shortest_comfortable_term", {"principal": 31000, "payment_ceiling": 100}
        )
        too_large = await c.call_tool(
            "shortest_comfortable_term", {"principal": 500000, "payment_ceiling": 2000}
        )
    for result in (nothing_fits, too_large):
        assert not result.is_error, result.content
        assert result.structured_content == {"term_months": None}


async def test_offer_term_is_the_shortest_comfortable_term_under_the_maximum(
    settings: Settings, history: MarketHistory
) -> None:
    arguments = {"track": {**PRIME_TRACK, "term_months": 84}, "payment_ceiling": 2000}
    async with client(settings, history) as c:
        result = await c.call_tool("shortest_comfortable_offer_term", arguments)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    assert result.structured_content["comfortable"] is True
    assert result.structured_content["term_months"] < 84


async def test_offer_term_falls_back_to_the_maximum_when_no_term_is_comfortable(
    settings: Settings, history: MarketHistory
) -> None:
    arguments = {"track": {**PRIME_TRACK, "term_months": 84}, "payment_ceiling": 100}
    async with client(settings, history) as c:
        result = await c.call_tool("shortest_comfortable_offer_term", arguments)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    assert result.structured_content["comfortable"] is False
    assert result.structured_content["term_months"] == 84


async def test_market_series_returns_the_latest_months_ending_with_today_s_prime(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool("market_series", {"prime_months": 3, "cpi_months": 2})
    assert not result.is_error, result.content
    assert result.structured_content == {
        "current_prime": "4.75",
        "rate_as_of": "2026-10-20",
        "prime": [
            {"month": "2009-11-01", "prime": "6.25"},
            {"month": "2009-12-01", "prime": "6.375"},
            {"month": "2026-10-01", "prime": "4.75"},
        ],
        "cpi_as_of": "2026-09-01",
        "cpi": [
            {"month": "2009-11-01", "change_percent": "0.2"},
            {"month": "2009-12-01", "change_percent": "0.2"},
        ],
        "consumer_rate": "7.9",
        "consumer_rate_month": "2026-08-01",
        "above_consumer_rate_from": "8.15",
        "mortgage_fixed_rate": "4.62",
        "mortgage_linked_rate": "3.29",
        "mortgage_rate_month": "2026-08-01",
        "above_mortgage_fixed_rate_from": "4.87",
        "mortgage_prime_margin": None,
        "mortgage_prime_margin_month": None,
    }


async def test_market_series_returns_the_prime_margin_entered(
    settings: Settings, history: MarketHistory
) -> None:
    entered = replace(
        history,
        mortgage_prime_margin=Decimal("-0.59"),
        mortgage_prime_margin_month=date(2026, 9, 1),
    )
    async with client(settings, entered) as c:
        result = await c.call_tool("market_series", {"prime_months": 1, "cpi_months": 1})
    assert result.structured_content["mortgage_prime_margin"] == "-0.59"
    assert result.structured_content["mortgage_prime_margin_month"] == "2026-09-01"


async def test_set_mortgage_prime_margin_records_the_margin_and_returns_the_one_it_replaces(
    settings: Settings, history: MarketHistory
) -> None:
    recorded: list[tuple[Decimal, date]] = []
    entered = replace(
        history,
        mortgage_prime_margin=Decimal("-0.61"),
        mortgage_prime_margin_month=date(2026, 8, 1),
    )
    server = build_server(
        settings, lambda: entered, lambda margin, month: recorded.append((margin, month))
    )
    async with Client(server) as c:
        result = await c.call_tool(
            "set_mortgage_prime_margin", {"margin": "-0.59", "month": "2026-09-01"}
        )
    assert not result.is_error, result.content
    assert recorded == [(Decimal("-0.59"), date(2026, 9, 1))]
    assert result.structured_content == {
        "margin": "-0.59",
        "month": "2026-09-01",
        "previous_margin": "-0.61",
        "previous_month": "2026-08-01",
    }


@pytest.mark.parametrize(
    ("month", "named"),
    [("2026-11-01", "after"), ("2026-09-15", "first day")],
)
async def test_set_mortgage_prime_margin_refuses_a_month_that_cannot_be_published(
    settings: Settings, history: MarketHistory, month: str, named: str
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool("set_mortgage_prime_margin", {"margin": "-0.59", "month": month})
    assert result.is_error
    assert named in result.content[0].text


async def test_set_mortgage_prime_margin_refuses_a_margin_out_of_range(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool(
            "set_mortgage_prime_margin", {"margin": "-2", "month": "2026-09-01"}
        )
    assert result.is_error
    assert "margin" in result.content[0].text


async def test_market_series_refuses_more_months_than_the_history_holds(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool("market_series", {"prime_months": 121, "cpi_months": 12})
    assert result.is_error
    assert "prime_months" in result.content[0].text


async def test_rates_resources_return_json_with_as_of(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        boi = json.loads((await c.read_resource("rates://boi/history")).contents[0].text)
        cpi = json.loads((await c.read_resource("rates://cpi/history")).contents[0].text)
        current = json.loads((await c.read_resource("rates://current")).contents[0].text)
    assert boi["as_of"] == "2026-10-20"
    assert len(boi["months"]) == 120
    assert boi["months"][1] == {"month": "2000-02-01", "boi_rate": "0.125"}
    assert cpi["as_of"] == "2026-09-01"
    assert cpi["months"][0] == {"month": "2000-01-01", "inflation": "0.002"}
    assert current == {
        "boi_rate": "3.25",
        "prime": "4.75",
        "rate_as_of": "2026-10-20",
        "cpi_as_of": "2026-09-01",
        "consumer_rate": "7.9",
        "consumer_rate_month": "2026-08-01",
        "mortgage_fixed_rate": "4.62",
        "mortgage_linked_rate": "3.29",
        "mortgage_rate_month": "2026-08-01",
    }


async def test_propose_term_returns_the_term_and_its_first_payment_in_agorot(
    settings: Settings, history: MarketHistory
) -> None:
    arguments = {"principal": 31000, "payment_limit": 1000}
    async with client(settings, history) as c:
        result = await c.call_tool("propose_term", arguments)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    assert result.structured_content["term_months"] % 6 == 0
    first = Decimal(str(result.structured_content["first_payment"]))
    assert first < 1000 and first == first.quantize(Decimal("0.01"))


async def test_propose_offer_term_proposes_the_maximum_when_none_is_under_the_limit(
    settings: Settings, history: MarketHistory
) -> None:
    arguments = {"track": {**PRIME_TRACK, "term_months": 84}, "payment_limit": 100}
    async with client(settings, history) as c:
        result = await c.call_tool("propose_offer_term", arguments)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    assert result.structured_content["term_months"] == 84


async def test_largest_comfortable_loan_is_null_for_a_ceiling_of_200(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool(
            "largest_comfortable_loan", {"payment_ceiling": 200, "term_months": 60}
        )
    assert not result.is_error, result.content
    assert result.structured_content == {"loan_amount": None}


LINKED_TRACK: dict[str, Any] = {
    "principal": 40000,
    "term_months": 36,
    "rate_kind": "fixed",
    "annual_rate": "3",
    "cpi_linked": True,
    "method": "spitzer",
}


async def test_simulate_prime_steps_returns_each_tracks_schedule_on_the_steps(
    settings: Settings, history: MarketHistory
) -> None:
    steps = [{"from_month": 7, "points": "-0.25"}, {"from_month": 13, "points": "-0.25"}]
    async with client(settings, history) as c:
        result = await c.call_tool(
            "simulate_prime_steps", {"loan": {"tracks": [PRIME_TRACK]}, "steps": steps}
        )
        base = await c.call_tool("simulate_loan", {"loan": {"tracks": [PRIME_TRACK]}})
        late = await c.call_tool(
            "simulate_prime_steps",
            {"loan": {"tracks": [PRIME_TRACK]}, "steps": [{"from_month": 49, "points": "1"}]},
        )
    assert not result.is_error, result.content
    stepped, plain = result.structured_content, base.structured_content
    assert stepped is not None and plain is not None

    track = Track.model_validate(PRIME_TRACK)
    priced = price_on_steps(track, history, [PrimeStep.model_validate(one) for one in steps])
    (on_steps,), (on_base,) = stepped["tracks"], plain["tracks"]
    assert on_steps["rate_today"] == on_base["rate_today"]
    assert on_steps["total_paid"] == cents(priced.total_paid)
    assert on_steps["schedule"][:6] == on_base["schedule"][:6]
    assert Decimal(on_steps["schedule"][12]["annual_rate"]) == (
        Decimal(on_base["rate_today"]) - Decimal("0.5")
    )
    assert stepped["rate_as_of"] == plain["rate_as_of"]
    assert late.is_error


async def test_simulate_early_repayment_prices_the_payments_ahead_both_ways(
    settings: Settings, history: MarketHistory
) -> None:
    asked = {"track": PRIME_TRACK, "payments_made": 12, "amount": "10000"}
    async with client(settings, history) as c:
        result = await c.call_tool("simulate_early_repayment", asked)
        base = await c.call_tool("simulate_loan", {"loan": {"tracks": [PRIME_TRACK]}})
        whole = await c.call_tool("simulate_early_repayment", asked | {"amount": "31000"})
    assert not result.is_error, result.content
    repaid, plain = result.structured_content, base.structured_content
    assert repaid is not None and plain is not None

    (on_base,) = plain["tracks"]
    rows = on_base["schedule"]
    assert repaid["rate_today"] == on_base["rate_today"]
    assert repaid["balance"] == rows[11]["balance"]
    unchanged, lower, shorter = (
        repaid[name] for name in ("unchanged", "lower_payment", "shorter_term")
    )
    assert unchanged["term_months"] == lower["term_months"] == 36
    assert unchanged["payment"] == rows[12]["payment"]
    interest_ahead = sum((Decimal(row["interest"]) for row in rows[12:]), Decimal(0))
    assert Decimal(unchanged["interest"]) == pytest.approx(interest_ahead, abs=Decimal("0.2"))
    assert Decimal(lower["payment"]) < Decimal(unchanged["payment"])
    assert shorter["term_months"] < 36
    assert Decimal(shorter["payment"]) <= Decimal(unchanged["payment"])
    assert Decimal(shorter["interest"]) < Decimal(lower["interest"])
    assert whole.is_error


async def test_simulate_scenario_prices_each_track_on_the_scenario_alone(
    settings: Settings, history: MarketHistory
) -> None:
    scenario = {"cpi_per_year": "5", "prime_per_year": "1"}
    async with client(settings, history) as c:
        result = await c.call_tool(
            "simulate_scenario",
            {"loan": {"tracks": [PRIME_TRACK, LINKED_TRACK]}, "scenario": scenario},
        )
    assert not result.is_error, result.content
    loan = result.structured_content
    assert loan is not None

    chosen = Scenario.model_validate(scenario)
    prime = price(Track.model_validate(PRIME_TRACK), history, chosen)
    linked = price(Track.model_validate(LINKED_TRACK), history, chosen)
    assert [track["total_paid"] for track in loan["tracks"]] == [
        cents(prime.total_paid),
        cents(linked.total_paid),
    ]
    assert loan["tracks"][1]["max_payment"] == cents(linked.max_payment)
    assert loan["first_payment"] == cents(prime.first_payment + linked.first_payment)
    assert loan["total_paid"] == cents(prime.total_paid + linked.total_paid)
    assert loan["scenario"] == {
        "cpi_per_year": "5",
        "prime_per_year": "1",
        "cpi_like_last_years": None,
        "prime_like_last_years": None,
    }
    assert "windows" not in loan["tracks"][0]
    (text,) = result.content
    assert "5% a year" in text.text  # type: ignore[union-attr]


async def test_simulate_scenario_fills_an_unnamed_value_from_the_default(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool(
            "simulate_scenario", {"loan": {"tracks": [LINKED_TRACK]}, "scenario": {}}
        )
    assert result.structured_content is not None
    default = simulate(Track.model_validate(LINKED_TRACK), history).base
    assert result.structured_content["total_paid"] == cents(default.total_paid)
    assert result.structured_content["scenario"] == {
        "cpi_per_year": "2.0",
        "prime_per_year": "0",
        "cpi_like_last_years": None,
        "prime_like_last_years": None,
    }


async def test_simulate_scenario_out_of_range_is_tool_error_naming_the_value(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool(
            "simulate_scenario",
            {"loan": {"tracks": [LINKED_TRACK]}, "scenario": {"cpi_per_year": 30}},
        )
    assert result.is_error
    assert "cpi_per_year" in json.dumps([c.model_dump() for c in result.content])


async def test_simulate_scenario_prices_a_movement_like_the_last_years(
    settings: Settings, history: MarketHistory
) -> None:
    async with client(settings, history) as c:
        result = await c.call_tool(
            "simulate_scenario",
            {"loan": {"tracks": [LINKED_TRACK]}, "scenario": {"cpi_like_last_years": 3}},
        )
    assert not result.is_error, result.content
    chosen = resolved(Scenario(cpi_like_last_years=3), history)
    assert result.structured_content is not None
    assert result.structured_content["scenario"]["cpi_per_year"] == str(chosen.cpi_per_year)
    assert result.structured_content["scenario"]["cpi_like_last_years"] == 3
    priced = price(Track.model_validate(LINKED_TRACK), history, chosen)
    assert result.structured_content["total_paid"] == cents(priced.total_paid)


async def test_a_mortgage_is_searched_and_suggested_past_a_consumer_loans_longest_term(
    settings: Settings, history: MarketHistory
) -> None:
    loan = {"principal": 500000, "payment_ceiling": 5000}
    async with client(settings, history) as c:
        consumer = await c.call_tool("shortest_comfortable_term", loan)
        mortgage = await c.call_tool("shortest_comfortable_term", {**loan, "mortgage": True})
        assert mortgage.structured_content is not None
        term = mortgage.structured_content["term_months"]
        suggested = await c.call_tool(
            "suggest_tracks", {"principal": 500000, "term_months": term, "mortgage": True}
        )
    assert consumer.structured_content == {"term_months": None}
    assert 84 < term <= 360
    assert not suggested.is_error, suggested.content
    assert suggested.structured_content is not None
    fixed, linked = suggested.structured_content["tracks"]
    assert (fixed["mortgage"], linked["mortgage"]) == (True, True)
    assert (fixed["term_months"], linked["term_months"]) == (term, term)
    assert (fixed["annual_rate"], fixed["cpi_linked"]) == ("4.62", False)
    assert (linked["annual_rate"], linked["cpi_linked"]) == ("3.29", True)
    assert suggested.structured_content["as_of"] == "2026-08-01"


async def test_a_mortgages_fixed_track_is_priced_against_the_average_of_its_kind(
    settings: Settings, history: MarketHistory
) -> None:
    track = {**PRIME_TRACK, "term_months": 240, "mortgage": True, "rate_kind": "fixed"}
    del track["prime_spread"]
    tracks = [{**track, "annual_rate": "5"}, {**track, "annual_rate": "3", "cpi_linked": True}]
    async with client(settings, history) as c:
        result = await c.call_tool("simulate_loan", {"loan": {"tracks": tracks}})
    assert not result.is_error, result.content
    assert result.structured_content is not None
    fixed, linked = result.structured_content["tracks"]
    assert (fixed["average_rate"], fixed["against_average"]) == ("4.62", "above")
    assert (linked["average_rate"], linked["against_average"]) == ("3.29", "below")
    text = result.content[0].text
    assert "rate today 5%, above the average fixed unlinked mortgage track rate of 4.62%" in text
    assert (
        "rate today 3% on top of the CPI, below the average fixed CPI-linked mortgage track "
        "rate of 3.29% as of 2026-08"
    ) in text


async def test_a_mortgage_track_is_simulated_with_no_historical_window(
    settings: Settings, history: MarketHistory
) -> None:
    track = {**PRIME_TRACK, "term_months": 240, "mortgage": True}
    async with client(settings, history) as c:
        result = await c.call_tool("simulate_loan", {"loan": {"tracks": [track]}})
        refused = await c.call_tool(
            "simulate_loan", {"loan": {"tracks": [{**track, "mortgage": False}]}}
        )
    assert not result.is_error, result.content
    assert result.structured_content is not None
    (priced,) = result.structured_content["tracks"]
    assert priced["worst"] is None
    assert priced["windows"] == 0
    assert (priced["average_rate"], priced["against_average"]) == (None, None)
    assert len(priced["schedule"]) == 240
    assert "a mortgage track is not replayed" in result.content[0].text
    assert refused.is_error
    assert "between 6 and 120 for a consumer loan" in refused.content[0].text


async def test_a_mortgage_track_is_suggested_below_a_consumer_loans_smallest_principal(
    settings: Settings, history: MarketHistory
) -> None:
    small = {"principal": 8000, "term_months": 84}
    async with client(settings, history) as c:
        mortgage = await c.call_tool("suggest_tracks", {**small, "mortgage": True})
        consumer = await c.call_tool("suggest_tracks", {**small, "mortgage": False})
    assert not mortgage.is_error, mortgage.content
    assert consumer.is_error
    assert "10,000" in consumer.content[0].text


async def test_a_track_whose_rate_changes_reports_its_cost_up_to_the_change(
    settings: Settings, history: MarketHistory
) -> None:
    track = {
        "principal": 120000,
        "term_months": 120,
        "rate_kind": "fixed",
        "annual_rate": "3.5",
        "cpi_linked": False,
        "method": "spitzer",
        "mortgage": True,
    }
    async with client(settings, history) as c:
        result = await c.call_tool(
            "simulate_loan",
            {"loan": {"tracks": [{**track, "rate_changes_after_months": 36}, track]}},
        )
    assert not result.is_error, result.content
    assert result.structured_content is not None
    changing, steady = result.structured_content["tracks"]
    rows = simulate(Track(**track), history).base.rows  # type: ignore[arg-type]
    assert changing["until_change"] == {
        "months": 36,
        "paid": cents(sum((row.payment for row in rows[:36]), Decimal(0))),
        "balance": cents(rows[35].balance),
    }
    assert (
        changing["average_rate"],
        changing["average_rate_month"],
        changing["against_average"],
    ) == (None, None, None)
    assert steady["until_change"] is None
    assert steady["against_average"] is not None
    text = result.content[0].text
    first, second = (line for line in text.splitlines() if line.startswith("Track "))
    assert first.endswith("rate changes after 36 months; the cost after that is unknown.")
    assert "total repaid" not in first
    assert "total repaid" in second
    assert "Loan: first payment" in text and "total repaid if every rate held to the end" in text


async def test_plan_mortgage_returns_the_term_and_tracks(
    settings: Settings, history: MarketHistory
) -> None:
    arguments = {"principal": 900000, "prime_share": "33.33", "term_months": 240}
    async with client(settings, history) as c:
        result = await c.call_tool("plan_mortgage", arguments)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    assert result.structured_content["term_months"] == 240
    tracks = result.structured_content["tracks"]
    assert [(t["rate_kind"], t["cpi_linked"]) for t in tracks] == [
        ("fixed", False),
        ("prime", False),
        ("fixed", True),
    ]
    assert sum(Decimal(str(t["principal"])) for t in tracks) == 900000
    assert Decimal(str(result.structured_content["first_payment"])) > 0


async def test_plan_mortgage_prices_its_tracks_at_offered_rates(
    settings: Settings, history: MarketHistory
) -> None:
    rates = {"fixed_rate": "4.92", "prime_margin": "-0.29", "linked_rate": "3.59"}
    arguments = {"principal": 900000, "prime_share": "33.33", "term_months": 240, "rates": rates}
    async with client(settings, history) as c:
        result = await c.call_tool("plan_mortgage", arguments)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    fixed, prime, linked = result.structured_content["tracks"]
    assert Decimal(str(fixed["annual_rate"])) == Decimal("4.92")
    assert Decimal(str(prime["prime_spread"])) == Decimal("-0.29")
    assert Decimal(str(linked["annual_rate"])) == Decimal("3.59")


async def test_plan_mortgage_refuses_an_offered_margin_below_the_lowest(
    settings: Settings, history: MarketHistory
) -> None:
    rates = {"fixed_rate": "4.92", "prime_margin": "-1.6", "linked_rate": "3.59"}
    arguments = {"principal": 900000, "prime_share": "33.33", "term_months": 240, "rates": rates}
    async with client(settings, history) as c:
        result = await c.call_tool("plan_mortgage", arguments)
    assert result.is_error


async def test_plan_mortgage_no_term_fits_gives_the_longest_term_and_its_first_payment(
    settings: Settings, history: MarketHistory
) -> None:
    arguments = {"principal": 1500000, "prime_share": "33.33", "payment_ceiling": 1000}
    async with client(settings, history) as c:
        result = await c.call_tool("plan_mortgage", arguments)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    assert result.structured_content["term_months"] == MAX_MORTGAGE_TERM
    plan = result.structured_content
    assert Decimal(str(plan["first_payment"])) > 1000
    assert "peak_payment" not in plan


@pytest.mark.parametrize(
    "terms", [{}, {"term_months": 240, "payment_ceiling": 5000}], ids=["neither", "both"]
)
async def test_plan_mortgage_refuses_both_or_neither_of_term_and_ceiling(
    settings: Settings, history: MarketHistory, terms: dict[str, int]
) -> None:
    arguments = {"principal": 900000, "prime_share": "33.33", **terms}
    async with client(settings, history) as c:
        result = await c.call_tool("plan_mortgage", arguments)
    assert result.is_error
    assert "exactly one of term_months and payment_ceiling" in str(result.content)


async def test_plan_mortgage_refuses_a_prime_share_over_two_thirds(
    settings: Settings, history: MarketHistory
) -> None:
    arguments = {"principal": 900000, "prime_share": "66.67", "term_months": 240}
    async with client(settings, history) as c:
        result = await c.call_tool("plan_mortgage", arguments)
    assert result.is_error
