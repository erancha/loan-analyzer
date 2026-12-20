"""Checks that the engine times every tool call under the tool's name and its outcome, counts the
calls it refuses as errors, and serves the numbers on a port of their own."""

import socket
import urllib.request
from typing import Any

from mcp import Client
from prometheus_client import REGISTRY

from loan_engine.domain.history import MarketHistory
from loan_engine.service.config import Settings
from loan_engine.service.server import build_server
from loan_engine.service.telemetry import TOOL_DURATION, serve_metrics

PRIME_TRACK: dict[str, Any] = {
    "principal": 31000,
    "term_months": 48,
    "rate_kind": "prime",
    "prime_spread": "2.9",
    "cpi_linked": False,
    "method": "spitzer",
}


def _calls(tool: str, outcome: str) -> float:
    """The calls counted for the tool and outcome, whatever other labels OpenTelemetry adds."""
    wanted = {"tool": tool, "outcome": outcome}
    return sum(
        sample.value
        for metric in REGISTRY.collect()
        for sample in metric.samples
        if sample.name == f"{TOOL_DURATION}_count" and wanted.items() <= sample.labels.items()
    )


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


async def test_a_tool_call_is_timed_under_its_name(
    settings: Settings, history: MarketHistory
) -> None:
    before = _calls("simulate_loan", "ok")
    async with Client(
        build_server(settings, lambda: history, lambda margin, month: None)
    ) as client:
        result = await client.call_tool("simulate_loan", {"loan": {"tracks": [PRIME_TRACK]}})
    assert not result.is_error
    assert _calls("simulate_loan", "ok") == before + 1


async def test_a_failing_tool_is_counted_as_an_error_and_still_fails(
    settings: Settings, short_history: MarketHistory
) -> None:
    before = _calls("simulate_loan", "error")
    async with Client(
        build_server(settings, lambda: short_history, lambda margin, month: None)
    ) as client:
        result = await client.call_tool("simulate_loan", {"loan": {"tracks": [PRIME_TRACK]}})
    assert result.is_error
    assert _calls("simulate_loan", "error") == before + 1


async def test_arguments_the_tool_refuses_are_counted_as_an_error(
    settings: Settings, history: MarketHistory
) -> None:
    before = _calls("simulate_loan", "error")
    async with Client(
        build_server(settings, lambda: history, lambda margin, month: None)
    ) as client:
        result = await client.call_tool(
            "simulate_loan", {"loan": {"tracks": [{**PRIME_TRACK, "term_months": -1}]}}
        )
    assert result.is_error
    assert _calls("simulate_loan", "error") == before + 1


async def test_an_unknown_tool_name_is_counted_without_its_name(
    settings: Settings, history: MarketHistory
) -> None:
    before = _calls("unknown", "error")
    async with Client(
        build_server(settings, lambda: history, lambda margin, month: None)
    ) as client:
        await client.call_tool("no_such_tool_8f3a", {})
    assert _calls("unknown", "error") == before + 1
    assert _calls("no_such_tool_8f3a", "error") == 0


def test_the_metrics_are_served_on_their_own_port() -> None:
    port = _free_port()
    with (
        serve_metrics(port),
        urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics") as response,
    ):
        body = response.read().decode()
    assert "# TYPE" in body
