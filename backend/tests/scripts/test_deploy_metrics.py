"""The public dashboard is the administrator's dashboard reduced to the public panels, and none of
its queries reaches a view that names a person or a check."""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "lib" / "deploy_metrics.py"
_spec = importlib.util.spec_from_file_location("deploy_metrics", SCRIPT)
assert _spec is not None and _spec.loader is not None
deploy_metrics = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(deploy_metrics)

FULL: dict[str, Any] = json.loads(deploy_metrics.DASHBOARD_FILE.read_text(encoding="utf-8"))
PUBLIC: dict[str, Any] = deploy_metrics.public_dashboard(FULL)


def test_the_public_dashboard_holds_exactly_the_public_panels() -> None:
    assert [panel["title"] for panel in PUBLIC["panels"]] == [
        "Checks per $bar",
        "Checks opened",
        "Examples requested",
        "Checks with",
        "Round trips per $bar",
        "Round trips",
        "AI response times per $bar",
        "Median response time",
        "Slowest response time",
    ]
    assert set(deploy_metrics.PUBLIC_PANELS) == {panel["title"] for panel in PUBLIC["panels"]}


def test_every_public_title_names_a_panel_of_the_source() -> None:
    titles = {panel["title"] for panel in FULL["panels"]}
    assert set(deploy_metrics.PUBLIC_PANELS) <= titles


def test_a_public_title_the_source_lacks_is_refused() -> None:
    renamed = {**FULL, "panels": [p for p in FULL["panels"] if p["title"] != "Round trips"]}
    with pytest.raises(KeyError, match="Round trips"):
        deploy_metrics.public_dashboard(renamed)


def test_the_public_dashboard_is_its_own_dashboard_on_the_public_data_source() -> None:
    assert PUBLIC["uid"] == "loan-analyzer-public"
    assert PUBLIC["uid"] != FULL["uid"]
    assert PUBLIC["timezone"] == FULL["timezone"]
    for panel in PUBLIC["panels"]:
        assert panel["datasource"]["uid"] == deploy_metrics.PUBLIC_DATA_SOURCE_UID
        for target in panel["targets"]:
            assert target["datasource"]["uid"] == deploy_metrics.PUBLIC_DATA_SOURCE_UID


def test_no_public_query_reaches_a_private_view() -> None:
    for panel in PUBLIC["panels"]:
        for target in panel["targets"]:
            sql = target["rawSql"]
            assert "metrics_public." in sql, panel["title"]
            assert "metrics." not in sql.replace("metrics_public.", ""), panel["title"]


def test_the_public_panels_do_not_overlap() -> None:
    taken: set[tuple[int, int]] = set()
    for panel in PUBLIC["panels"]:
        grid = panel["gridPos"]
        assert grid["x"] + grid["w"] <= 24
        cells = {
            (x, y)
            for x in range(grid["x"], grid["x"] + grid["w"])
            for y in range(grid["y"], grid["y"] + grid["h"])
        }
        assert not cells & taken, panel["title"]
        taken |= cells


def test_the_public_panels_keep_the_administrators_columns_and_start_at_the_top() -> None:
    source = {panel["title"]: panel["gridPos"] for panel in FULL["panels"]}
    for panel in PUBLIC["panels"]:
        grid = panel["gridPos"]
        assert (grid["x"], grid["w"], grid["h"]) == tuple(
            source[panel["title"]][key] for key in ("x", "w", "h")
        ), panel["title"]
    assert min(panel["gridPos"]["y"] for panel in PUBLIC["panels"]) == 0


def test_the_range_numbers_stand_beside_their_chart() -> None:
    grids = {panel["title"]: panel["gridPos"] for panel in PUBLIC["panels"]}
    for chart, numbers in (
        ("Round trips per $bar", ("Round trips",)),
        ("AI response times per $bar", ("Median response time", "Slowest response time")),
        ("Checks per $bar", ("Checks opened", "Checks with")),
        ("Checks per $bar", ("Examples requested", "Checks with")),
    ):
        top, bottom = grids[chart]["y"], grids[chart]["y"] + grids[chart]["h"]
        beside = grids[chart]["x"] + grids[chart]["w"]
        assert grids[numbers[0]]["y"] == top, chart
        assert grids[numbers[-1]]["y"] + grids[numbers[-1]]["h"] == bottom, chart
        for title in numbers:
            assert grids[title]["x"] >= beside, title


def test_the_public_dashboard_opens_with_the_checks() -> None:
    first = PUBLIC["panels"][0]
    assert first["title"] == "Checks per $bar"
    assert (first["gridPos"]["x"], first["gridPos"]["y"]) == (0, 0)


def test_the_source_dashboard_is_left_as_it_was() -> None:
    before = json.dumps(FULL, sort_keys=True)
    deploy_metrics.public_dashboard(FULL)
    assert json.dumps(FULL, sort_keys=True) == before


def test_the_script_needs_only_the_standard_library() -> None:
    """The script runs on the deployer's machine with the standard library alone."""
    imported = {
        line.split()[1].split(".")[0]
        for line in SCRIPT.read_text(encoding="utf-8").splitlines()
        if line.startswith(("import ", "from "))
    }
    assert imported <= set(sys.stdlib_module_names) | {"__future__"}


class _FakeGrafana:
    """Records the calls main makes and answers as a Grafana with only its first organization."""

    def __init__(self, url: str, password: str) -> None:
        self.calls: list[tuple[str, str, object, int | None]] = []
        _FakeGrafana.made = self

    made: "_FakeGrafana"

    def call(self, method: str, path: str, body: object = None, org: int | None = None) -> Any:
        self.calls.append((method, path, body, org))
        if path == "/api/orgs" and method == "POST":
            return {"orgId": 2}
        return []

    def org_id(self, name: str) -> int | None:
        return None


def test_each_organization_opens_on_its_own_dashboard(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in {
        "METRICS_URL": "http://grafana",
        "METRICS_ADMIN_PASSWORD": "a",
        "METRICS_GUEST_DB_PASSWORD": "b",
        "DB_PORT": "5432",
        "POSTGRES_DB": "loan",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(deploy_metrics, "Grafana", _FakeGrafana)
    deploy_metrics.main()
    homes = {
        org: body
        for method, path, body, org in _FakeGrafana.made.calls
        if (method, path) == ("PUT", "/api/org/preferences")
    }
    assert homes == {
        1: {"homeDashboardUID": FULL["uid"]},
        2: {"homeDashboardUID": deploy_metrics.PUBLIC_DASHBOARD_UID},
    }


def test_the_public_dashboard_refreshes_as_the_administrators_does() -> None:
    assert PUBLIC["refresh"] == FULL["refresh"]
    assert PUBLIC["timepicker"] == FULL["timepicker"]
