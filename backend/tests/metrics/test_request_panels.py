"""The Requests row of the administrator's dashboard: its four panels read Prometheus, chart the
metrics the agent and the engine serve, leave the event stream out of latency and stay off the
public dashboard."""

import ast
import importlib.util
import json
from pathlib import Path
from typing import Any

from loan_agent.platform.telemetry import REQUEST_DURATION

ROOT = Path(__file__).resolve().parents[3]
DASHBOARD = json.loads(
    (ROOT / "metrics" / "provisioning" / "dashboards" / "loan-analyzer.json").read_text(
        encoding="utf-8"
    )
)
_spec = importlib.util.spec_from_file_location(
    "deploy_metrics", ROOT / "scripts" / "lib" / "deploy_metrics.py"
)
assert _spec is not None and _spec.loader is not None
deploy_metrics = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(deploy_metrics)

PROMETHEUS_UID = "loan-analyzer-prometheus"
REQUEST_PANELS = ["Latency per route", "Requests per route", "Errors per route", "Routes"]
LATENCY_PANELS = ["Latency per route", "Routes"]
EVENT_STREAM_ROUTE = "/api/checks/{check_id}/events"


def _engine_constant(name: str) -> str:
    """A string constant of the engine's telemetry module, which lives in the engine's own venv."""
    source = ROOT / "mcp-server" / "src" / "loan_engine" / "service" / "telemetry.py"
    for node in ast.parse(source.read_text(encoding="utf-8")).body:
        if not isinstance(node, ast.Assign):
            continue
        names = [target.id for target in node.targets if isinstance(target, ast.Name)]
        if names == [name]:
            assert isinstance(node.value, ast.Constant)
            return str(node.value.value)
    raise KeyError(name)


TOOL_DURATION = _engine_constant("TOOL_DURATION")


def _panel(title: str) -> dict[str, Any]:
    [panel] = [panel for panel in DASHBOARD["panels"] if panel["title"] == title]
    return panel


def test_the_request_panels_follow_their_row_in_order() -> None:
    titles = [panel["title"] for panel in DASHBOARD["panels"]]
    start = titles.index("Requests")
    assert DASHBOARD["panels"][start]["type"] == "row"
    assert titles[start + 1 : start + 5] == REQUEST_PANELS


def test_the_request_row_follows_the_response_times() -> None:
    titles = [panel["title"] for panel in DASHBOARD["panels"]]
    assert titles.index("Requests") == titles.index("Slowest response time") + 1


def test_the_request_panels_read_prometheus() -> None:
    for title in REQUEST_PANELS:
        panel = _panel(title)
        assert panel["datasource"]["uid"] == PROMETHEUS_UID, title
        for target in panel["targets"]:
            assert target["datasource"]["uid"] == PROMETHEUS_UID, title


def test_the_request_panels_read_both_services_metrics() -> None:
    for title in REQUEST_PANELS:
        exprs = " ".join(target["expr"] for target in _panel(title)["targets"])
        assert REQUEST_DURATION in exprs, title
        assert TOOL_DURATION in exprs, title


def test_the_event_stream_is_left_out_of_latency() -> None:
    for title in LATENCY_PANELS:
        for target in _panel(title)["targets"]:
            if "_bucket" in target["expr"]:
                assert f'http_route!="{EVENT_STREAM_ROUTE}"' in target["expr"], title


def test_the_request_panels_are_the_administrators_alone() -> None:
    assert not {"Requests", *REQUEST_PANELS} & set(deploy_metrics.PUBLIC_PANELS)


def test_no_panel_overlaps_another() -> None:
    cells: set[tuple[int, int]] = set()
    for panel in DASHBOARD["panels"]:
        grid = panel["gridPos"]
        covered = {
            (x, y)
            for x in range(grid["x"], grid["x"] + grid["w"])
            for y in range(grid["y"], grid["y"] + grid["h"])
        }
        assert not covered & cells, panel["title"]
        cells |= covered


def test_the_page_files_have_a_route_name_of_their_own() -> None:
    """The page's files are served by a mount, which OpenTelemetry labels with an empty route."""
    for title in REQUEST_PANELS:
        for target in _panel(title)["targets"]:
            if REQUEST_DURATION in target["expr"]:
                assert '"http_route", "(page files)", "http_route", "^$"' in target["expr"], title


def test_a_latency_with_no_requests_is_left_out_rather_than_shown_as_nan() -> None:
    """histogram_quantile answers NaN for a route without requests; no comparison holds for NaN."""
    for title in LATENCY_PANELS:
        for target in _panel(title)["targets"]:
            if "histogram_quantile" in target["expr"]:
                assert target["expr"].endswith(">= 0"), title


def test_the_routes_table_lists_only_routes_with_requests() -> None:
    [requests] = [t for t in _panel("Routes")["targets"] if t["refId"] == "A"]
    assert requests["expr"].endswith("> 0")


def test_the_routes_table_says_its_counts_are_estimates() -> None:
    assert "estimate" in _panel("Routes")["description"]


def test_the_routes_table_counts_only_errors_that_happened() -> None:
    """A route whose only error is older than the range would otherwise add a row without
    requests."""
    [errors] = [t for t in _panel("Routes")["targets"] if t["refId"] == "B"]
    assert errors["expr"].endswith("> 0")
