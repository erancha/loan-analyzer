"""Tool metrics of the engine, recorded with OpenTelemetry and served in Prometheus's text format
for the metrics stack's Prometheus to fetch (docs/metrics.md).

- ToolMetrics: MCP server middleware that times every tool call under the tool's name and its
  outcome; the engine has one HTTP route, /mcp, so its tools stand in for routes
- serve_metrics(): serves the numbers on a port of their own, which Compose never publishes

The numbers live in this process's memory until Prometheus fetches them.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from typing import Any

from mcp.server import MCPServer
from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp_types import CallToolResult
from opentelemetry.exporter.prometheus import PrometheusMetricReader
from opentelemetry.metrics import Histogram
from opentelemetry.sdk.metrics import MeterProvider
from prometheus_client import start_http_server

# The exposition name of the engine.tool.duration histogram, in seconds.
TOOL_DURATION = "engine_tool_duration_seconds"
# The bucket bounds OpenTelemetry advises for HTTP durations in seconds, so the engine's latency
# reads on the same scale as the agent's.
_BUCKETS_SECONDS = (0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1, 2.5, 5, 7.5, 10)
# The label of a call naming no tool of the engine; the caller's text never becomes a label, so the
# number of series stays bounded.
_UNKNOWN_TOOL = "unknown"


@cache
def _tool_duration() -> Histogram:
    """One per process: the reader registers its collector in prometheus_client's registry, which
    refuses a second one, and the tests build many servers in one process."""
    provider = MeterProvider(metric_readers=[PrometheusMetricReader()])
    return provider.get_meter("loan_engine").create_histogram(
        "engine.tool.duration",
        unit="s",
        description="Duration of a tool call, by tool and outcome",
        explicit_bucket_boundaries_advisory=list(_BUCKETS_SECONDS),
    )


class ToolMetrics:
    """Times each tools/call message; a call that raises or answers with an error result counts as
    an error, arguments the tool refuses included."""

    def __init__(self, server: MCPServer[Any]) -> None:
        self._server = server
        self._tools: frozenset[str] | None = None

    async def __call__(
        self, ctx: ServerRequestContext[Any, Any], call_next: CallNext
    ) -> HandlerResult:
        if ctx.method != "tools/call":
            return await call_next(ctx)
        tool = await self._label(ctx.params.get("name") if ctx.params else None)
        started = time.perf_counter()
        outcome = "error"
        try:
            result = await call_next(ctx)
            if not _is_error(result):
                outcome = "ok"
            return result
        finally:
            _tool_duration().record(
                time.perf_counter() - started, {"tool": tool, "outcome": outcome}
            )

    async def _label(self, name: object) -> str:
        if self._tools is None:
            self._tools = frozenset(tool.name for tool in await self._server.list_tools())
        return name if isinstance(name, str) and name in self._tools else _UNKNOWN_TOOL


def _is_error(result: HandlerResult) -> bool:
    match result:
        case CallToolResult(is_error=True) | {"isError": True}:
            return True
        case _:
            return False


@contextmanager
def serve_metrics(port: int) -> Iterator[None]:
    server, thread = start_http_server(port)
    try:
        yield
    finally:
        server.shutdown()
        thread.join()
