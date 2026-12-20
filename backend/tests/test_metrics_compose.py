"""Checks how docker-compose.metrics.yml wires Grafana and Prometheus: a Compose project of its
own that joins the loan analyzer's network, publishes Grafana on the loopback interface and
Prometheus nowhere, and holds the dashboard, the alert rules with their thresholds and
Prometheus's settings in its images. Grafana sends alert email as the account of the settings and
admits a viewer without sign-in to the public organization alone, on this machine as on the EC2
instance."""

import importlib.util
import re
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
PROMETHEUS = METRICS["services"]["prometheus"]
APP_EC2_FILE = ROOT / "docker-compose.ec2.yml"
PROMETHEUS_DATA_SOURCE = yaml.safe_load(
    (ROOT / "metrics" / "provisioning" / "datasources" / "prometheus.yaml").read_text(
        encoding="utf-8"
    )
)
METRICS_PORT_KEYS = {"agent": "AGENT_METRICS_PORT", "engine": "ENGINE_METRICS_PORT"}


def test_the_metrics_stack_is_a_project_of_its_own() -> None:
    assert METRICS["name"] == f"{APP['name']}-metrics"
    assert set(METRICS["services"]) == {"grafana", "prometheus"}


def test_grafana_joins_the_loan_analyzers_network() -> None:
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
    assert GRAFANA["build"]["context"] == "metrics"


def test_the_alert_thresholds_are_required_and_built_into_the_image() -> None:
    """Grafana fills no environment value inside a rule's query, so each threshold the image's
    build writes into the rule files comes from stack-params.sh as a build argument."""
    arguments = dict(GRAFANA["build"]["args"])
    dockerfile = (ROOT / "metrics" / "Dockerfile").read_text(encoding="utf-8")
    assert set(arguments) == set(re.findall(r"^ARG (\w+)$", dockerfile, re.MULTILINE))
    del arguments["METRICS_STACK_LABEL"]
    for name, value in arguments.items():
        assert value.startswith(f"${{{name}:?set in"), name


def test_each_alert_email_names_its_deployment() -> None:
    """The owner gets the alerts of a workstation's stack and of production at one address."""
    assert GRAFANA["build"]["args"]["METRICS_STACK_LABEL"] == "local"
    assert EC2["services"]["grafana"]["build"]["args"] == {"METRICS_STACK_LABEL": "production"}
    for name in ("cost-alerts.yaml", "latency-alerts.yaml"):
        rules = yaml.safe_load(
            (ROOT / "metrics/provisioning/alerting" / name).read_text(encoding="utf-8")
        )
        for group in rules["groups"]:
            for rule in group["rules"]:
                assert rule["labels"] == {"stack": "${METRICS_STACK_LABEL}"}
                assert rule["annotations"]["summary"].startswith("[${METRICS_STACK_LABEL}] ")


def test_alert_email_is_sent_as_the_account_of_the_settings() -> None:
    environment = GRAFANA["environment"]
    assert environment["GF_SMTP_ENABLED"] == "true"
    assert environment["GF_SMTP_USER"] == environment["GF_SMTP_FROM_ADDRESS"] == "${SMTP_USER:-}"
    assert environment["GF_SMTP_PASSWORD"] == "${SMTP_PASS:-}"
    assert environment["EMAIL_TO"] == "${EMAIL_TO:-}"
    assert "GF_UNIFIED_ALERTING_ENABLED" not in environment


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
    """A home dashboard file would show every organization the administrator's panels."""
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
    assert environment["GF_SERVER_ROOT_URL"] == "${METRICS_PUBLIC_URL:?set by scripts/common.sh}"
    assert environment["GF_SECURITY_COOKIE_SECURE"] == "true"


def test_prometheus_joins_the_network_and_publishes_nothing() -> None:
    assert PROMETHEUS["networks"] == GRAFANA["networks"]
    assert "ports" not in PROMETHEUS


def test_prometheus_runs_under_a_memory_limit() -> None:
    assert PROMETHEUS["mem_limit"] == "256m"


def test_prometheus_keeps_180_days_within_512_mb() -> None:
    assert "--storage.tsdb.retention.time=180d" in PROMETHEUS["command"]
    assert "--storage.tsdb.retention.size=512MB" in PROMETHEUS["command"]


def test_prometheus_keeps_its_data_in_a_volume_and_its_settings_in_its_image() -> None:
    assert PROMETHEUS["volumes"] == ["prometheus-data:/prometheus"]
    assert PROMETHEUS["build"]["context"] == "metrics/prometheus"


def test_prometheus_fetches_the_ports_the_services_serve_their_metrics_on() -> None:
    assert PROMETHEUS["build"]["args"] == {
        key: f"${{{key}:?set in stack-params.sh}}" for key in METRICS_PORT_KEYS.values()
    }
    for service, key in METRICS_PORT_KEYS.items():
        assert key in APP[f"x-{service}-env"], service


def test_the_metrics_ports_are_never_published() -> None:
    for compose_file in (ROOT / "docker-compose.yml", APP_EC2_FILE):
        text = compose_file.read_text(encoding="utf-8")
        for key in METRICS_PORT_KEYS.values():
            assert f"${{{key}" not in text, (compose_file.name, key)


def test_grafana_reads_prometheus_in_the_network() -> None:
    [source] = PROMETHEUS_DATA_SOURCE["datasources"]
    assert source["uid"] == "loan-analyzer-prometheus"
    assert source["type"] == "prometheus"
    assert source["url"] == "http://prometheus:9090"
    assert not source.get("isDefault", False)


def test_on_the_instance_prometheus_is_the_arm_build() -> None:
    prometheus = EC2["services"]["prometheus"]
    assert prometheus["image"] == "loan-prometheus:ec2"
    assert prometheus["platform"] == "linux/arm64"
    assert prometheus["restart"] == "unless-stopped"
    assert "volumes" not in prometheus and "ports" not in prometheus


def test_grafana_knows_how_often_prometheus_fetches() -> None:
    """Grafana sizes its rate windows from the fetch interval; assuming 15 s, a short range would
    hold one sample per window and its charts would break up."""
    template = (ROOT / "metrics" / "prometheus" / "prometheus.yml.template").read_text(
        encoding="utf-8"
    )
    [source] = PROMETHEUS_DATA_SOURCE["datasources"]
    interval = source["jsonData"]["timeInterval"]
    assert f"scrape_interval: {interval}\n" in template
