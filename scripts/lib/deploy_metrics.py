"""Sets up the public dashboard in a running Grafana, for scripts/deploy.sh --metrics.

The public dashboard is the administrator's dashboard reduced to the panels of PUBLIC_PANELS. It
lives in a Grafana organization of its own, whose one data source signs in to Postgres as
metrics_guest, the role that reads only the metrics_public views (per-hour totals and each AI
round trip's response time, naming no person and no check); a visitor sees it with no
credentials. Each organization opens on its own dashboard. Grafana refuses to start when a
provisioning file names an organization that does not exist yet, so the organization, its data
source and its dashboard are made through Grafana's HTTP API after it starts; every step finds
what an earlier deploy made and updates it, so the deploy can run again.

Building blocks:
- public_dashboard: the reduction of the administrator's dashboard, its panels moved up to the top
- Grafana: the few HTTP API calls the setup needs, as the admin user
- main: the setup, reading the address, the passwords and the database's name and port from the
  environment the deploy script exports
"""

import base64
import copy
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_FILE = ROOT / "metrics" / "provisioning" / "dashboards" / "loan-analyzer.json"

# The panels a visitor sees, by title, in the order of the administrator's dashboard. Every one
# reads only the metrics_public views.
PUBLIC_PANELS = (
    "Checks per $bar",
    "Checks opened",
    "Examples requested",
    "Checks with",
    "Round trips per $bar",
    "Round trips",
    "AI response times per $bar",
    "Median response time",
    "Slowest response time",
)
PUBLIC_ORG = "Public"
# The organization Grafana creates on its first start, which holds the administrator's dashboard.
ADMIN_ORG_ID = 1
PUBLIC_DATA_SOURCE_UID = "loan-analyzer-public-db"
PUBLIC_DASHBOARD_UID = "loan-analyzer-public"
GUEST_ROLE = "metrics_guest"
GRID_WIDTH = 24


def public_dashboard(full: dict[str, Any]) -> dict[str, Any]:
    """The administrator's dashboard with the public panels alone, each on the public data source,
    in its own columns and moved up into the rows the other panels leave."""
    by_title = {panel["title"]: panel for panel in full["panels"]}
    missing = [title for title in PUBLIC_PANELS if title not in by_title]
    if missing:
        raise KeyError(f"public panels missing from {DASHBOARD_FILE.name}: {missing}")
    source = {"type": "grafana-postgresql-datasource", "uid": PUBLIC_DATA_SOURCE_UID}
    panels = []
    # Per grid column, the first row no placed panel covers.
    free_row = [0] * GRID_WIDTH
    for number, panel in enumerate(
        (p for p in full["panels"] if p["title"] in PUBLIC_PANELS), start=1
    ):
        panel = copy.deepcopy(panel)
        grid = panel["gridPos"]
        columns = range(grid["x"], grid["x"] + grid["w"])
        grid["y"] = max(free_row[column] for column in columns)
        for column in columns:
            free_row[column] = grid["y"] + grid["h"]
        panel["id"] = number
        panel["datasource"] = source
        for target in panel["targets"]:
            target["datasource"] = source
        panels.append(panel)
    dashboard = copy.deepcopy(full)
    for variable in dashboard["templating"]["list"]:
        variable["datasource"] = source
    dashboard.update(
        uid=PUBLIC_DASHBOARD_UID,
        title=f"{full['title']}, public",
        panels=panels,
        id=None,
        version=None,
    )
    return dashboard


class Grafana:
    """Grafana's HTTP API as its admin user; a call that fails raises with Grafana's answer."""

    def __init__(self, url: str, password: str) -> None:
        self.url = url.rstrip("/")
        token = base64.b64encode(f"admin:{password}".encode()).decode()
        self.headers = {"Authorization": f"Basic {token}", "Content-Type": "application/json"}

    def call(self, method: str, path: str, body: object = None, org: int | None = None) -> Any:
        headers = dict(self.headers)
        if org is not None:
            headers["X-Grafana-Org-Id"] = str(org)
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data, headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            raise RuntimeError(
                f"Grafana refused {method} {path}: {error.code} {error.read()[:300]!r}"
            ) from None

    def org_id(self, name: str) -> int | None:
        orgs = self.call("GET", "/api/orgs")
        return next((org["id"] for org in orgs if org["name"] == name), None)


def main() -> None:
    env = os.environ
    grafana = Grafana(env["METRICS_URL"], env["METRICS_ADMIN_PASSWORD"])
    org = grafana.org_id(PUBLIC_ORG)
    if org is None:
        org = grafana.call("POST", "/api/orgs", {"name": PUBLIC_ORG})["orgId"]
    source = {
        "name": "Loan analyzer, public",
        "uid": PUBLIC_DATA_SOURCE_UID,
        "type": "grafana-postgresql-datasource",
        "access": "proxy",
        "url": f"db:{env['DB_PORT']}",
        "user": GUEST_ROLE,
        "isDefault": True,
        "jsonData": {
            "database": env["POSTGRES_DB"],
            "sslmode": "disable",
            "postgresVersion": 1600,
            # Below the role's limit of five connections (metrics/schema.sql).
            "maxOpenConns": 4,
        },
        "secureJsonData": {"password": env["METRICS_GUEST_DB_PASSWORD"]},
    }
    existing = {s["uid"] for s in grafana.call("GET", "/api/datasources", org=org)}
    if PUBLIC_DATA_SOURCE_UID in existing:
        grafana.call("PUT", f"/api/datasources/uid/{PUBLIC_DATA_SOURCE_UID}", source, org=org)
    else:
        grafana.call("POST", "/api/datasources", source, org=org)
    full = json.loads(DASHBOARD_FILE.read_text(encoding="utf-8"))
    grafana.call(
        "POST",
        "/api/dashboards/db",
        {"dashboard": public_dashboard(full), "overwrite": True},
        org=org,
    )
    # Each organization opens on its own dashboard; a home dashboard file would be every
    # organization's, the administrator's panels included.
    for org_id, uid in ((ADMIN_ORG_ID, full["uid"]), (org, PUBLIC_DASHBOARD_UID)):
        grafana.call("PUT", "/api/org/preferences", {"homeDashboardUID": uid}, org=org_id)
    print(f"The public dashboard is in Grafana's organization {PUBLIC_ORG!r} (id {org}).")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.exit(str(error))
