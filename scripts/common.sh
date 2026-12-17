#!/usr/bin/env bash
# Shared helpers for the loan-analyzer scripts: repo paths, help text, the settings files under
# scripts/lib/, compose access for the loan analyzer's stack and the metrics stack, and venv
# provisioning for the engine and the agent.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENGINE="$ROOT/mcp-server"
ENGINE_VENV="$ENGINE/.venv"
BACKEND="$ROOT/backend"
BACKEND_VENV="$BACKEND/.venv"
FRONTEND="$ROOT/frontend"
# The stack's settings: stack-params.sh is committed; params.sh (this deployment's own settings)
# and secrets.sh are gitignored and created by init-env.sh from their .example.sh files.
STACK_PARAMS_FILE="$ROOT/scripts/lib/stack-params.sh"
PARAMS_FILE="$ROOT/scripts/lib/params.sh"
SECRETS_FILE="$ROOT/scripts/lib/secrets.sh"
# The deploying user's AWS credentials and region, read only for the EC2 target.
AWS_CONFIG_FILE="$ROOT/scripts/lib/aws-config.sh"
# The Compose files of the target: docker-compose.yml alone on this machine; use_ec2 of
# lib/ec2.sh adds the instance's override.
COMPOSE_FILES=("$ROOT/docker-compose.yml")
# The metrics stack (deploy.sh --metrics): Grafana and Prometheus in a Compose project of their
# own, and the schemas of views Grafana reads in the loan analyzer's database, with the roles it
# signs in as.
METRICS_COMPOSE_FILES=("$ROOT/docker-compose.metrics.yml")
# Its override on the EC2 instance.
METRICS_EC2_COMPOSE_FILE="$ROOT/docker-compose.metrics.ec2.yml"
# Every schema metrics/schema.sql creates; no dump holds them.
METRICS_SCHEMAS=(metrics metrics_public)
METRICS_ROLE='metrics_reader'
METRICS_GUEST_ROLE='metrics_guest'
METRICS_SCHEMA_SQL="$ROOT/metrics/schema.sql"
METRICS_DROP_SQL="$ROOT/metrics/drop.sql"
# The longest a deploy waits for Grafana to become healthy.
METRICS_START_SECONDS=300
# Print the calling script's header comment block as --help text (single source of usage docs).
print_help() { awk 'NR==1 {next} /^#/ {sub(/^# ?/, ""); print; next} {exit}' "$0"; }

# shellcheck source=lib/settings-guard.sh
source "$ROOT/scripts/lib/settings-guard.sh"
# shellcheck source=lib/ec2.sh
source "$ROOT/scripts/lib/ec2.sh"

# Exports every setting of the three files into this shell, which is where docker compose takes
# the ${...} values and each service's keys from. Stops when a gitignored file is missing, when
# git tracks it, or when a tracked file holds one of its secrets or addresses.
load_settings() {
  # shellcheck source=lib/stack-params.sh
  source "$STACK_PARAMS_FILE"
  source_checked_file "$PARAMS_FILE" assert_addresses_untracked
  source_checked_file "$SECRETS_FILE" assert_secrets_untracked
  # The preview and the metrics stack run on production's instance: production's own when
  # production is the host, else the instance production is a guest on.
  if [[ "${DEPLOY_PREVIEW:-}" == 1 || "${DEPLOY_METRICS:-}" == 1 ]]; then
    export HOST_STACK_NAME="${EC2_HOST_STACK:-$EC2_STACK}"
  fi
}

# Adds each listed setting that is blank or still its example's <placeholder> to
# MISSING_SETTINGS, with the file under scripts/lib/ that sets it, so one run names them all.
MISSING_SETTINGS=()
collect_missing_settings() {  # file key...
  local file="$1" key
  shift
  for key in "$@"; do
    [[ -n "${!key:-}" && "${!key}" != "<"*">" ]] || MISSING_SETTINGS+=("$key ($file)")
  done
}

# Stops when collect_missing_settings found any, listing every one of them.
require_collected_settings() {
  [ "${#MISSING_SETTINGS[@]}" -eq 0 ] && return
  echo "Fill in these settings under scripts/lib/, then run the script again:" >&2
  printf '  %s\n' "${MISSING_SETTINGS[@]}" >&2
  exit 1
}

require_docker() {
  docker info >/dev/null 2>&1 \
    || { echo "Docker is not reachable; start it and retry." >&2; exit 1; }
}

# Runs docker compose from the repo root on the files of the named array.
compose_on() {  # files_array_name compose_args...
  local -n compose_files="$1"
  shift
  local file
  local -a files=()
  for file in "${compose_files[@]}"; do files+=(-f "$file"); done
  (cd "$ROOT" && docker compose "${files[@]}" "$@")
}

# Compose reads the ${...} values and the keys each service lists in its environment from this
# shell, so the settings are loaded first, and with them the version and commit date the agent
# image's page shows (lib/build-info.sh).
compose() {
  load_settings
  local build_info line
  build_info="$("$ROOT/scripts/lib/build-info.sh")"
  while IFS= read -r line; do export "$line"; done <<< "$build_info"
  compose_on COMPOSE_FILES "$@"
}

# Compose on the metrics stack's project; compose above stays on the loan analyzer's.
metrics_compose() {
  load_settings
  compose_on METRICS_COMPOSE_FILES "$@"
}

# The metrics stack's passwords, all in secrets.sh. The two database passwords are written into
# SQL statements, so they are held to the characters init-env.sh generates.
METRICS_SECRETS=(METRICS_DB_PASSWORD METRICS_GUEST_DB_PASSWORD METRICS_ADMIN_PASSWORD)
METRICS_DB_SECRETS=(METRICS_DB_PASSWORD METRICS_GUEST_DB_PASSWORD)

# Stops, naming each with its file, when a password the metrics stack needs is blank or holds a
# character an SQL statement would not keep.
require_metrics_settings() {
  local key
  collect_missing_settings secrets.sh "${METRICS_SECRETS[@]}"
  if [ "${#MISSING_SETTINGS[@]}" -gt 0 ]; then
    echo "The metrics stack's passwords are not set. Copy the METRICS_ lines from" \
      "scripts/lib/secrets.example.sh to secrets.sh and give each a value: openssl rand -hex 16" >&2
  fi
  require_collected_settings
  for key in "${METRICS_DB_SECRETS[@]}"; do
    [[ "${!key}" =~ ^[A-Za-z0-9]+$ ]] ||
      die "$key of secrets.sh may hold letters and digits only; generate one: openssl rand -hex 16"
  done
}

# Runs psql in the loan analyzer's database container, as the database's owner; SQL comes
# through stdin.
db_psql() {
  compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -q "$@"
}

# Stops unless the loan analyzer's database runs on the target, since the metrics stack reads it
# and joins its network.
require_app_stack() {  # the deploy command that starts it
  [ -n "$(compose ps -q --status running db)" ] ||
    die "The loan analyzer's stack is not running; start it first: $1"
}

# Creates or updates the metrics schemas and sets the passwords the two Grafana data sources sign
# in to Postgres with. Postgres receives each password as its SCRAM verifier only
# (lib/scram_verifier.py), so no server log can hold it; the passwords travel through stdin, so
# they appear on no command line.
apply_metrics_schema() {
  local reader guest
  reader="$(python3 "$ROOT/scripts/lib/scram_verifier.py" <<< "$METRICS_DB_PASSWORD")"
  guest="$(python3 "$ROOT/scripts/lib/scram_verifier.py" <<< "$METRICS_GUEST_DB_PASSWORD")"
  { cat "$METRICS_SCHEMA_SQL"
    printf "ALTER ROLE %s PASSWORD '%s';\n" "$METRICS_ROLE" "$reader"
    printf "ALTER ROLE %s PASSWORD '%s';\n" "$METRICS_GUEST_ROLE" "$guest"
  } | db_psql
}

# Sets Grafana's admin password to METRICS_ADMIN_PASSWORD on every deploy, since Grafana reads
# its admin password setting only when it first creates its database. The password goes through
# stdin, so it appears on no command line.
reset_metrics_admin_password() {
  metrics_compose exec -T grafana grafana cli admin reset-admin-password --password-from-stdin \
    <<< "$METRICS_ADMIN_PASSWORD" >/dev/null
}

# Selects the metrics stack's files on the EC2 instance, once use_ec2 or resolve_ec2_host has set
# EC2_URL: its override, and the address Grafana serves at, which the override requires.
use_metrics_ec2() {
  METRICS_COMPOSE_FILES+=("$METRICS_EC2_COMPOSE_FILE")
  export METRICS_PUBLIC_URL="$EC2_URL"
}

# Sets up the public dashboard's organization, data source and dashboard in the running Grafana
# at the given address (lib/deploy_metrics.py).
setup_public_dashboard() {  # url
  METRICS_URL="$1" python3 "$ROOT/scripts/lib/deploy_metrics.py"
}

# Removes the metrics schemas and their roles from a running database; a stopped one keeps them
# until the next deploy or removal.
drop_metrics_schema() {
  if [ -n "$(compose ps -q --status running db)" ]; then
    db_psql < "$METRICS_DROP_SQL"
  else
    echo "The loan analyzer's database is not running, so the metrics schemas stay in it." >&2
  fi
}

# Waits up to about a minute until the URL answers with any HTTP status; the engine's /mcp answers
# 401 without its token, which still shows it is serving.
wait_for_http() {  # url
  curl -s --retry 60 --retry-all-errors --retry-delay 1 --max-time 2 -o /dev/null "$1"
}

# A project's venv holds the runtime dependencies at the exact pins the image installs
# (requirements.txt as a constraint), so the suite runs on what ships; the dev tools float within
# pyproject.toml. It is current only when installed from both files as they stand now: the stamp is
# a copy taken after the last successful install, so editing either forces a reinstall. The import
# and executable probe still catches a venv broken with the stamp intact. The engine and the agent
# never share a venv: their mcp majors differ.
ensure_venv() {  # project_dir venv_dir import_name server_executable
  local project="$1" venv="$2" module="$3" executable="$4"
  [ -d "$venv" ] || python3 -m venv "$venv"
  local stamp="$venv/.dependencies.stamp"
  if ! cat "$project/pyproject.toml" "$project/requirements.txt" | cmp -s - "$stamp" \
     || ! { "$venv/bin/python" -c "import $module" 2>/dev/null \
            && [ -x "$venv/bin/$executable" ] && [ -x "$venv/bin/pytest" ]; }; then
    echo "Installing dependencies into ${project#"$ROOT"/}/.venv..."
    ( cd "$project" && "$venv/bin/pip" install --quiet --disable-pip-version-check \
        --constraint requirements.txt -e ".[dev]" )
    cat "$project/pyproject.toml" "$project/requirements.txt" > "$stamp"
  fi
}

ensure_engine_venv() { ensure_venv "$ENGINE" "$ENGINE_VENV" loan_engine uvicorn; }
ensure_backend_venv() { ensure_venv "$BACKEND" "$BACKEND_VENV" loan_agent uvicorn; }
