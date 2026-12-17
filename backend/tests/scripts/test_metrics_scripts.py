"""How the scripts select the metrics stack: --metrics is its own target, never the preview's,
its settings are named when blank, its database passwords reach Postgres only as verifiers, and
no dump carries the metrics schema."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "scripts"
DEPLOY = SCRIPTS / "deploy.sh"
DOCKER_HELPER = SCRIPTS / "docker-helper.sh"
SQL_HELPER = SCRIPTS / "tools" / "sql-helper.sh"


def _run(*command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, check=False)


@pytest.mark.parametrize(
    "command",
    [
        (str(DEPLOY), "--ec2", "--preview", "--metrics"),
        (str(DEPLOY), "--metrics", "--ec2"),
        (str(DEPLOY), "--metrics", "extra"),
        (str(DOCKER_HELPER), "--ec2", "--preview", "--metrics", "--ps"),
        (str(DOCKER_HELPER), "--metrics", "--costs"),
        (str(DOCKER_HELPER), "--metrics", "--stop", "--images"),
        (str(DOCKER_HELPER), "--metrics", "--delete-stack"),
    ],
)
def test_a_wrong_combination_with_metrics_is_refused_as_usage(command: tuple[str, ...]) -> None:
    assert _run(*command).returncode == 2


@pytest.mark.parametrize("script", [DEPLOY, DOCKER_HELPER])
def test_help_names_the_metrics_option(script: Path) -> None:
    shown = _run(str(script), "--help")
    assert shown.returncode == 0
    assert "--metrics" in shown.stdout


def test_every_dump_runs_the_one_dump_command() -> None:
    """The command's exclusions are checked against a real dump in tests/metrics/test_dump.py."""
    script = SQL_HELPER.read_text(encoding="utf-8")
    assert script.count("pg_dump -U") == 1
    assert 'PG_DUMP+=(--exclude-schema="$schema")' in script
    assert script.count('"${PG_DUMP[@]}"') == 3


def test_the_metrics_stack_names_its_blank_settings() -> None:
    refused = _run(
        "bash",
        "-c",
        f'source "{SCRIPTS / "common.sh"}"; METRICS_DB_PASSWORD=""; unset METRICS_ADMIN_PASSWORD;'
        " METRICS_GUEST_DB_PASSWORD=x; require_metrics_settings",
    )
    assert refused.returncode == 1
    assert "METRICS_DB_PASSWORD (secrets.sh)" in refused.stderr
    assert "METRICS_ADMIN_PASSWORD (secrets.sh)" in refused.stderr
    assert "secrets.example.sh" in refused.stderr


def test_a_password_that_would_break_out_of_its_sql_is_refused() -> None:
    refused = _run(
        "bash",
        "-c",
        f'source "{SCRIPTS / "common.sh"}"; METRICS_DB_PASSWORD=x; METRICS_ADMIN_PASSWORD=x;'
        ' METRICS_GUEST_DB_PASSWORD="a\'b"; require_metrics_settings',
    )
    assert refused.returncode == 1
    assert "METRICS_GUEST_DB_PASSWORD" in refused.stderr


def _stack_params(**env: str) -> dict[str, str]:
    output = subprocess.run(
        ["bash", "-c", f'source "{SCRIPTS / "lib" / "stack-params.sh"}"; env -0'],
        capture_output=True,
        check=True,
        env=env,
    ).stdout.decode()
    return dict(entry.split("=", 1) for entry in output.split("\0") if "=" in entry)


def test_the_metrics_stack_is_a_guest_named_after_the_app() -> None:
    metrics = _stack_params(DEPLOY_METRICS="1")
    assert metrics["STACK_NAME"] == "loan-analyzer-metrics"
    assert metrics["EC2_ORIGIN_PORT"] == metrics["METRICS_HOST_PORT"] == "8103"
    assert "COMPOSE_PROJECT_NAME" not in metrics


def test_without_the_flag_the_origin_is_the_agents() -> None:
    app = _stack_params()
    assert app["EC2_ORIGIN_PORT"] == app["AGENT_HOST_PORT"]
    assert "STACK_NAME" not in app


def test_on_the_instance_the_metrics_commands_get_their_address() -> None:
    """Compose refuses every command on the instance's metrics files while the address that
    docker-compose.metrics.ec2.yml requires is unset."""
    printed = _run(
        "bash",
        "-c",
        f'source "{SCRIPTS / "common.sh"}"; EC2_URL=https://d1.example; use_metrics_ec2;'
        ' printf "%s\\n" "$METRICS_PUBLIC_URL" "${METRICS_COMPOSE_FILES[@]}"',
    )
    assert printed.returncode == 0, printed.stderr
    url, *files = printed.stdout.split()
    assert url == "https://d1.example"
    assert [Path(file).name for file in files] == [
        "docker-compose.metrics.yml",
        "docker-compose.metrics.ec2.yml",
    ]


@pytest.mark.parametrize("script", [DEPLOY, DOCKER_HELPER])
def test_the_scripts_select_the_instances_metrics_files_in_one_place(script: Path) -> None:
    text = script.read_text(encoding="utf-8")
    assert "METRICS_EC2_COMPOSE_FILE" not in text
    assert "use_metrics_ec2" in text


def test_the_database_passwords_reach_postgres_only_hashed() -> None:
    sent = _run(
        "bash",
        "-c",
        f'source "{SCRIPTS / "common.sh"}";'
        " METRICS_DB_PASSWORD=reader-plain; METRICS_GUEST_DB_PASSWORD=guest-plain;"
        " db_psql() { cat; }; apply_metrics_schema",
    )
    assert sent.returncode == 0, sent.stderr
    assert "reader-plain" not in sent.stdout
    assert "guest-plain" not in sent.stdout
    assert sent.stdout.count("PASSWORD 'SCRAM-SHA-256$4096:") == 2


def test_the_instance_deploy_checks_the_database_before_building() -> None:
    deploy = DEPLOY.read_text(encoding="utf-8")
    body = deploy[deploy.index("deploy_metrics_ec2() {") :]
    body = body[: body.index("\n}\n")]
    assert body.index("require_app_stack") < body.index("metrics_compose build")


def test_the_help_warns_that_removing_the_metrics_volumes_removes_prometheus_history() -> None:
    help_text = subprocess.run(
        [DOCKER_HELPER, "--help"], capture_output=True, text=True, check=True
    ).stdout
    [metrics_line] = [line for line in help_text.splitlines() if "With --metrics" in line]
    start = help_text.index(metrics_line)
    assert "Prometheus" in help_text[start : start + 400]
