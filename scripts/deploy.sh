#!/usr/bin/env bash
#
# Deploy the loan analyzer: build the images and start Postgres, the engine and the agent in
# Docker Compose, then return once the agent answers.
#
#   ./scripts/deploy.sh          on this machine's Docker
#   ./scripts/deploy.sh --ec2    on the stack's EC2 instance, behind CloudFront: its own (created
#                                on the first run, reused afterwards), or another repo's as a guest
#   ./scripts/deploy.sh --ec2 --preview
#                                the working tree beside production on the same instance: stack
#                                loan-analyzer-preview, its own CloudFront address, database and
#                                ports (DEPLOY_PREVIEW of stack-params.sh); production's containers,
#                                images and database are untouched, and like any guest deploy it
#                                may point the host stack's SSH rule at this machine's address
#   ./scripts/deploy.sh --metrics
#                                the metrics stack on this machine: Grafana, with the dashboard
#                                of docs/metrics.md, and Prometheus, which holds the request
#                                metrics. The dashboard answers at localhost:METRICS_HOST_PORT,
#                                where a visitor sees the public dashboard with no credentials
#                                and the site's administrator signs in as admin. It creates or
#                                updates the metrics schemas of views in the loan analyzer's
#                                database, which must be running, and recreates none of the loan
#                                analyzer's containers. Grafana emails its alerts (spend, slow
#                                answers) once SMTP_USER and EMAIL_TO of params.sh and SMTP_PASS
#                                of secrets.sh are filled in
#   ./scripts/deploy.sh --ec2 --metrics
#                                the same beside production on the EC2 instance, as the guest
#                                stack loan-analyzer-metrics with its own CloudFront address
#                                (DEPLOY_METRICS of stack-params.sh)
#   -h, --help                   show this help
#
# Before the agent starts, a one-shot container (the migrate service) brings the agent's Postgres
# tables up to the current schema with Alembic, then exits. The engine fetches the market data
# before it listens, so every start takes a few seconds; when a fetch fails it serves the data
# stored by an earlier start. The agent refuses to start when LLM_MODEL, LLM_API_KEY or
# GOOGLE_CLIENT_ID is blank, so the script checks them first, with the other keys the agent
# needs, and names every one that is blank with its settings file. Every run starts with
# ./scripts/init-env.sh, which creates a missing settings file and keeps the existing ones, so a
# first run creates them all and then stops on the settings left to fill in.
# Stop or inspect the stack with ./scripts/docker-helper.sh (--stop / --logs / --ps), which takes
# --ec2 too.
#
# On this machine the services are published on the loopback interface: the agent at
# localhost:AGENT_HOST_PORT (/health, /ready, /api; localhost is the origin Google sign-in is
# registered for), the engine at ENGINE_URL (MCP Inspector, with the bearer token of secrets.sh)
# and Postgres at 127.0.0.1:DB_HOST_PORT.
#
# --ec2 also needs the access key pair and region in scripts/lib/aws-config.sh, and deploys to
# the account its credentials belong to.
# It creates or updates the CloudFormation stack of scripts/template-ec2.yaml (the git branch
# selects it: loan-analyzer on main, loan-analyzer-fb on any other branch): one ARM instance with
# Docker, a fixed address, and a CloudFront distribution whose https address is the only way in. The
# stack is that instance's host, unless EC2_HOST_STACK of params.sh names another Docker Compose
# repo's host stack: then it is a guest on that stack's instance. It then builds the images here for
# ARM, loads them into the instance's Docker daemon over SSH, and runs Compose against that daemon.
# The settings files stay on this machine; each container's own settings, secrets included, reach
# the instance as part of the container's configuration, which Docker keeps on the instance's
# encrypted disk. The instance type is EC2_INSTANCE_TYPE of stack-params.sh; a change stops and
# starts the same instance. Register the printed address with Google once (docs/sign-in.md).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

TARGET=local
# Only --preview and --metrics select the preview and the metrics stack, never a value left in
# the calling shell.
unset DEPLOY_PREVIEW DEPLOY_METRICS
case "${1:-}" in
  -h|--help) print_help; exit 0 ;;
  --ec2)     TARGET=ec2; shift ;;
esac
case "$#:${1:-}" in
  0:)          ;;
  1:--preview) [[ "$TARGET" == ec2 ]] || { print_help >&2; exit 2; }
               export DEPLOY_PREVIEW=1 ;;
  1:--metrics) export DEPLOY_METRICS=1 ;;
  *)           print_help >&2; exit 2 ;;
esac

"$SCRIPT_DIR/init-env.sh"
load_settings
if [[ "${DEPLOY_METRICS:-}" == 1 ]]; then
  require_metrics_settings
else
  collect_missing_settings stack-params.sh ENGINE_URL
  collect_missing_settings secrets.sh DATABASE_URL ENGINE_BEARER_TOKEN LLM_API_KEY
  collect_missing_settings params.sh LLM_MODEL GOOGLE_CLIENT_ID
  require_collected_settings
fi
require_docker

deploy_local() {
  local agent_url="http://localhost:$AGENT_HOST_PORT"
  echo "Building and starting the database, the engine and the agent..."
  compose up -d --build
  wait_for_http "$ENGINE_URL" \
    || { echo "the engine did not answer on $ENGINE_URL; see ./scripts/docker-helper.sh --logs" >&2
         exit 1; }
  wait_for_http "$agent_url/health" \
    || { echo "the agent did not answer on $agent_url; see ./scripts/docker-helper.sh --logs" >&2
         exit 1; }
  echo "The agent answers at $agent_url (health: /health, ready: /ready)."
  echo "The engine answers at $ENGINE_URL (bearer token: ENGINE_BEARER_TOKEN of secrets.sh)."
  echo "  stop it or tail logs:  ./scripts/docker-helper.sh --stop | --logs"
}

deploy_ec2() {
  load_aws_config
  resolve_ec2_stack
  deploy_ec2_stack
  resolve_ec2_host
  COMPOSE_FILES+=("$EC2_COMPOSE_FILE")

  echo "Building the images for linux/arm64 on this machine..."
  compose build
  prepare_ec2_host
  echo "Loading the images into the instance's Docker daemon..."
  # shellcheck disable=SC2046  # one image name per word, none with spaces
  docker save $(ec2_built_images) | gzip | ssh_ec2 "$EC2_HOST_USER@$EC2_HOST" 'gunzip | docker load'

  open_ec2_docker
  echo "Starting the database, the engine and the agent on the instance..."
  compose up -d --no-build --remove-orphans
  # A deploy leaves the previous build's layers behind; the instance's disk is small.
  docker image prune -f >/dev/null
  local helper="./scripts/docker-helper.sh --ec2"
  if [[ "${DEPLOY_PREVIEW:-}" == 1 ]]; then helper+=" --preview"; fi
  wait_for_http "$EC2_URL/health" \
    || { echo "the agent did not answer on $EC2_URL/health; see $helper --logs" >&2
         exit 1; }
  echo "The agent answers at $EC2_URL (health: /health, ready: /ready)."
  echo "  Register it with Google once: $EC2_URL/ as an authorized redirect URI of the OAuth"
  echo "  client (docs/sign-in.md)."
  echo "  stop it or tail logs:  $helper --stop | --logs"
}

dashboard_answers_at() {  # the address Grafana serves at
  echo "The dashboard answers at $1: a visitor sees the public dashboard with no credentials;"
  echo "  the site's administrator signs in as admin with METRICS_ADMIN_PASSWORD (docs/metrics.md)."
}

deploy_metrics_local() {
  local url="http://localhost:$METRICS_HOST_PORT"
  require_app_stack ./scripts/deploy.sh
  echo "Creating the metrics schema, then building and starting Grafana and Prometheus..."
  apply_metrics_schema
  # Waits until Grafana's healthcheck passes; a first start creates its database first.
  metrics_compose up -d --build --wait --wait-timeout "$METRICS_START_SECONDS"
  wait_for_http "$url/api/health" \
    || { echo "Grafana did not answer on $url; see ./scripts/docker-helper.sh --metrics --logs" >&2
         exit 1; }
  reset_metrics_admin_password
  setup_public_dashboard "$url"
  dashboard_answers_at "$url"
  echo "  stop it or tail logs:  ./scripts/docker-helper.sh --metrics --stop | --logs"
}

# The guest stack and its CloudFront distribution are created first: the instance's Docker
# daemon, where the loan analyzer's database is checked, is reached through stacks that only
# deploy_ec2_stack brings up to date (the host's SSH rule follows this machine's address).
deploy_metrics_ec2() {
  local helper="./scripts/docker-helper.sh --ec2 --metrics"
  load_aws_config
  resolve_ec2_stack
  deploy_ec2_stack
  resolve_ec2_host
  COMPOSE_FILES+=("$EC2_COMPOSE_FILE")
  use_metrics_ec2

  prepare_ec2_host
  # The images are built on this machine's Docker daemon, so the instance's is opened for this
  # check alone, and closed again when the subshell ends.
  ( open_ec2_docker
    require_app_stack "./scripts/deploy.sh --ec2" )
  echo "Building Grafana's and Prometheus's images for linux/arm64 on this machine..."
  metrics_compose build
  echo "Loading the image into the instance's Docker daemon..."
  # shellcheck disable=SC2046  # one image name per word, none with spaces
  docker save $(metrics_compose config --images | grep ':ec2$') | gzip |
    ssh_ec2 "$EC2_HOST_USER@$EC2_HOST" 'gunzip | docker load'

  open_ec2_docker
  echo "Creating the metrics schema in production's database, then starting Grafana and"
  echo "Prometheus..."
  apply_metrics_schema
  metrics_compose up -d --no-build --wait --wait-timeout "$METRICS_START_SECONDS"
  docker image prune -f >/dev/null
  wait_for_http "$EC2_URL/api/health" \
    || { echo "Grafana did not answer on $EC2_URL; see $helper --logs" >&2; exit 1; }
  reset_metrics_admin_password
  setup_public_dashboard "$EC2_URL"
  dashboard_answers_at "$EC2_URL"
  echo "  stop it or tail logs:  $helper --stop | --logs"
}

if [[ "${DEPLOY_METRICS:-}" == 1 ]]; then "deploy_metrics_$TARGET"; else "deploy_$TARGET"; fi
