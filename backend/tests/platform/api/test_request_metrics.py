"""Checks that the agent records each request per route template and serves the numbers on a port
of its own, never on the app's port, which CloudFront makes public."""

import socket
import urllib.request
from pathlib import Path

from app_world import World
from fastapi.testclient import TestClient
from prometheus_client import generate_latest

from loan_agent.platform.telemetry import REQUEST_DURATION, serve_metrics


def _exposition() -> str:
    return generate_latest().decode()


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_a_request_is_counted_under_its_route_template(client: TestClient) -> None:
    client.get("/api/checks/no-such-check")
    text = _exposition()
    assert f"{REQUEST_DURATION}_count{{" in text
    assert 'http_route="/api/checks/{check_id}"' in text
    assert "no-such-check" not in text


def test_the_probes_are_not_counted(client: TestClient) -> None:
    client.get("/health")
    client.get("/ready")
    text = _exposition()
    assert 'http_route="/health"' not in text
    assert 'http_route="/ready"' not in text


def test_a_response_is_counted_with_its_status_code(client: TestClient) -> None:
    assert client.get("/api/checks/no-such-check").status_code == 404
    assert 'http_response_status_code="404"' in _exposition()


def test_the_app_does_not_serve_its_metrics(client: TestClient) -> None:
    assert REQUEST_DURATION not in client.get("/metrics").text


def test_two_apps_in_one_process_both_record(world: World, public_key: Path) -> None:
    for _ in range(2):
        with world.client(public_key) as client:
            client.get("/api/auth/config")
    assert 'http_route="/api/auth/config"' in _exposition()


def test_the_metrics_are_served_on_their_own_port() -> None:
    port = _free_port()
    with (
        serve_metrics(port),
        urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics") as response,
    ):
        body = response.read().decode()
    assert "# TYPE" in body


def test_the_app_serves_its_metrics_on_the_port_its_settings_name(
    world: World, public_key: Path
) -> None:
    port = _free_port()
    with world.client(public_key, agent_metrics_port=port) as client:
        client.get("/api/auth/config")
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics") as response:
            assert REQUEST_DURATION in response.read().decode()


def test_an_unknown_path_never_becomes_a_label(client: TestClient) -> None:
    client.get("/no/such/path/8f3a")
    assert "8f3a" not in _exposition()
