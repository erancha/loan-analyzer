"""Checks how docker-compose.metrics.yml wires Grafana: a Compose project of its own that joins
the loan simulator's network, publishes on the loopback interface, holds its dashboard in its
image, and admits a viewer without sign-in: to the owner's organization on this machine, to the
public one on the EC2 instance."""

import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "deploy_metrics", ROOT / "scripts" / "lib" / "deploy_metrics.py"
)
assert _spec is not None and _spec.loader is not None
deploy_metrics = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(deploy_metrics)
APP = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
METRICS = yaml.safe_load((ROOT / "docker-compose.metrics.yml").read_text(encoding="utf-8"))
GRAFANA = METRICS["services"]["grafana"]


def test_the_metrics_stack_is_a_project_of_its_own() -> None:
    assert METRICS["name"] == f"{APP['name']}-metrics"
    assert set(METRICS["services"]) == {"grafana"}


def test_grafana_joins_the_loan_simulators_network() -> None:
    [network] = GRAFANA["networks"]
    assert METRICS["networks"][network] == {"name": f"{APP['name']}_default", "external": True}


def test_grafana_publishes_on_loopback_through_its_variables() -> None:
    published = (
        "127.0.0.1:${METRICS_HOST_PORT:?set in stack-params.sh}:"
        "${METRICS_PORT:?set in stack-params.sh}"
    )
    assert GRAFANA["ports"] == [published]


def test_nothing_of_the_workstation_is_mounted() -> None:
    assert GRAFANA["volumes"] == ["grafana-data:/var/lib/grafana"]
    assert GRAFANA["build"] == {"context": "metrics"}


def test_grafana_runs_under_a_memory_limit() -> None:
    assert GRAFANA["mem_limit"] == "512m"


def test_a_visitor_sees_the_public_organization_without_sign_in_on_every_target() -> None:
    """Grafana admits visitors without sign-in to one organization only: the public one, on this
    machine as on the instance, where the override leaves the setting as it is."""
    environment = GRAFANA["environment"]
    assert environment["GF_AUTH_ANONYMOUS_ENABLED"] == "true"
    assert environment["GF_AUTH_ANONYMOUS_ORG_NAME"] == deploy_metrics.PUBLIC_ORG
    assert environment["GF_AUTH_ANONYMOUS_ORG_ROLE"] == "Viewer"
    assert not any(key.startswith("GF_AUTH_ANONYMOUS") for key in GRAFANA_EC2["environment"])


def test_the_passwords_are_required_and_come_from_the_settings() -> None:
    environment = GRAFANA["environment"]
    assert environment["METRICS_DB_PASSWORD"] == "${METRICS_DB_PASSWORD:?set in secrets.sh}"
    assert environment["GF_SECURITY_ADMIN_PASSWORD"] == (
        "${METRICS_ADMIN_PASSWORD:?set in secrets.sh}"
    )


class _ComposeLoader(yaml.SafeLoader):
    """Reads Compose's !override tag as the plain value it replaces the base file's with."""


_ComposeLoader.add_constructor(
    "!override",
    lambda loader, node: loader.construct_sequence(node),  # type: ignore[arg-type]
)
EC2 = yaml.load(
    (ROOT / "docker-compose.metrics.ec2.yml").read_text(encoding="utf-8"), Loader=_ComposeLoader
)
GRAFANA_EC2 = EC2["services"]["grafana"]


def test_each_organization_chooses_its_own_home_dashboard() -> None:
    """A home dashboard file would show every organization the owner's panels."""
    assert "GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH" not in GRAFANA["environment"]


def test_on_the_instance_the_image_is_the_arm_build() -> None:
    assert GRAFANA_EC2["image"] == "loan-metrics:ec2"
    assert GRAFANA_EC2["platform"] == "linux/arm64"
    assert GRAFANA_EC2["restart"] == "unless-stopped"


def test_on_the_instance_nothing_is_mounted_from_the_workstation() -> None:
    assert "volumes" not in GRAFANA_EC2


def test_on_the_instance_the_port_is_published_for_cloudfront() -> None:
    assert GRAFANA_EC2["ports"] == [
        "${METRICS_HOST_PORT:?set in stack-params.sh}:${METRICS_PORT:?set in stack-params.sh}"
    ]


def test_on_the_instance_grafana_knows_its_public_address() -> None:
    environment = GRAFANA_EC2["environment"]
    assert environment["GF_SERVER_ROOT_URL"] == "${METRICS_PUBLIC_URL:?set by scripts/deploy.sh}"
    assert environment["GF_SECURITY_COOKIE_SECURE"] == "true"
