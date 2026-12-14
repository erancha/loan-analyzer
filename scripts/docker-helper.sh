#!/usr/bin/env bash
#
# Operate the Compose stack: stop it, follow its logs, show its status, sum its model spend, or
# delete its EC2 stack. Bringing it up is deploy.sh's job.
# With --ec2 as the first argument it acts on the stack's EC2 instance instead of this machine;
# --ec2 --preview acts on the preview beside it (deploy.sh --ec2 --preview).
# --metrics, after --ec2 when given, acts on the metrics stack instead (deploy.sh --metrics): it
# takes --stop [--volumes], --logs, --ps and, with --ec2, --delete-stack, which removes the
# metrics stack alone after one confirmation; none of them touches the loan analyzer's
# containers.
#
#   ./scripts/docker-helper.sh --stop [--volumes] [--images]
#       Stop and remove the stack's containers and network. The engine-data volume (market data)
#       and the db-data volume (checks, conversations) are KEPT by default so they
#       survive a restart; --volumes (alias -v) also removes both. --images, with --ec2 only,
#       also removes the images this repo built for the instance (Postgres's is shared, so it
#       stays).
#       With --metrics: stops Grafana and Prometheus; --volumes also removes Grafana's own
#       records, Prometheus's request history (no backup holds it) and the metrics schemas with
#       their roles from the database, when the database is running.
#   ./scripts/docker-helper.sh --logs [-e|--errors]
#       Follow the stack's logs live (last 200 lines). -e filters to ERROR/EXCEPTION/FATAL lines.
#   ./scripts/docker-helper.sh --ps
#       Show the containers' status.
#   ./scripts/docker-helper.sh --costs [--since <age>]
#       The model calls of the stack's model_calls table by UTC day and by kind of call: calls,
#       tokens in, cache reads and writes, tokens out with the reasoning among them, and dollars
#       at the prices in model_costs.py when each call was made, which a provider price change
#       does not reach until the table is updated and deployed. <age> is 30m, 6h or 2d
#       (default 1h). It reads the table through tools/sql-helper.sh on the same target.
#   ./scripts/docker-helper.sh --ec2 --delete-stack
#       Delete the EC2 stack of the git branch, after asking to type the stack's name. A host
#       stack's deletion removes the instance, its address, the security group and the CloudFront
#       distribution; the instance's disk, which holds the database, stays in the account, and the
#       command prints its volume id and how to delete it. A guest stack's deletion removes its
#       port on the host's instance and its distribution. With --ec2 --preview it deletes
#       everything the preview owns, after one confirmation: its containers, database, market
#       data and images on the instance, then its stack (port rule and CloudFront distribution);
#       production is not touched.
#   -h, --help
#       Show this help.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

MODEL_COSTS_SQL="$SCRIPT_DIR/tools/sql/model-costs.sql"

do_stop() {
  local -a down=(down --remove-orphans)
  local images=""
  while [ $# -gt 0 ]; do
    case "$1" in
      -v|--volumes) down+=(-v) ;;
      --images)
        [ "$TARGET" = ec2 ] || { echo "--images needs --ec2 before it" >&2; exit 2; }
        images=1 ;;
      *) echo "Unknown --stop option '$1'" >&2; exit 1 ;;
    esac
    shift
  done
  "$COMPOSE" "${down[@]}"
  # shellcheck disable=SC2046  # one image name per word, none with spaces
  if [ -n "$images" ]; then docker image rm $(ec2_built_images); fi
}

do_stop_metrics() {
  if [ -n "$METRICS_STOP_VOLUMES" ]; then
    metrics_compose down --remove-orphans -v
    drop_metrics_schema
  else
    metrics_compose down --remove-orphans
  fi
}

# Removes everything the preview owns after one typed confirmation: its containers, volumes and
# images on the instance, then its stack (port rule and CloudFront distribution). Production's
# containers, images and volumes have other names, so none of them is touched. The instance is
# reached through the host stack alone, so a preview stack whose creation failed, which has no
# outputs, is removed the same way.
delete_preview() {
  local answer image url
  load_aws_config
  resolve_ec2_stack
  require_ec2_host_stack
  EC2_INSTANCE_ID="$(ec2_stack_output "$HOST_STACK_NAME" InstanceId)"
  EC2_HOST="$(ec2_stack_output "$HOST_STACK_NAME" PublicAddress)"
  url="$(aws cloudformation describe-stacks --stack-name "$STACK_NAME" \
    --query "Stacks[0].Outputs[?OutputKey=='CloudFrontUrl'].OutputValue" --output text \
    2>/dev/null)" || url=""
  echo "This deletes the preview $STACK_NAME: its containers, database, market data and images on"
  echo "the instance, and its stack with its port rule and CloudFront distribution."
  read -r -p "Type the stack's name to continue: " answer
  [ "$answer" = "$STACK_NAME" ] || die "Not deleted."
  COMPOSE_FILES+=("$EC2_COMPOSE_FILE")
  open_ec2_docker
  compose down --remove-orphans -v
  for image in $(ec2_built_images); do
    if docker image inspect "$image" >/dev/null 2>&1; then docker image rm "$image"; fi
  done
  if ec2_stack_exists; then
    aws cloudformation delete-stack --stack-name "$STACK_NAME"
    echo "Waiting for the stack to be deleted (a distribution takes several minutes)..."
    aws cloudformation wait stack-delete-complete --stack-name "$STACK_NAME"
  fi
  echo "The preview is deleted."
  if [ -n "$url" ] && [ "$url" != None ]; then
    echo "Remove $url from the Google OAuth client's origins and redirect URIs."
  fi
}

# Removes everything the metrics stack owns after one typed confirmation: Grafana's and Prometheus's
# containers, their data and their images on the instance, the metrics schemas and roles in
# production's database, then the guest stack (port rule and CloudFront distribution). The loan
# analyzer's containers are not touched.
delete_metrics() {
  local answer
  load_aws_config
  resolve_ec2_stack
  resolve_ec2_host
  echo "This deletes the metrics stack $STACK_NAME: Grafana and its records and Prometheus and"
  echo "its request history on the instance, the metrics views and roles in production's database,"
  echo "and its stack with its port rule and CloudFront distribution."
  read -r -p "Type the stack's name to continue: " answer
  [ "$answer" = "$STACK_NAME" ] || die "Not deleted."
  COMPOSE_FILES+=("$EC2_COMPOSE_FILE")
  use_metrics_ec2
  open_ec2_docker
  metrics_compose down --remove-orphans -v --rmi all
  drop_metrics_schema
  aws cloudformation delete-stack --stack-name "$STACK_NAME"
  echo "Waiting for the stack to be deleted (a distribution takes several minutes)..."
  aws cloudformation wait stack-delete-complete --stack-name "$STACK_NAME"
  echo "The metrics stack is deleted."
}

do_logs() {
  case "${1:-}" in
    "")           "$COMPOSE" logs -f --tail=200 ;;
    -e|--errors)  "$COMPOSE" logs -f --tail=200 | grep -Eai '(error|exception|fatal)' ;;
    *) echo "Unknown --logs option '$1'" >&2; exit 1 ;;
  esac
}

# --since takes minutes, hours or days, as in the AWS repos, and becomes a Postgres interval.
do_costs() {
  local since=1h
  case "$#:${1:-}" in
    0:) ;;
    2:--since) since="$2" ;;
    *) echo "--costs takes only --since <age>: $*" >&2; exit 2 ;;
  esac
  [[ "$since" =~ ^[0-9]+[mhd]$ ]] || { echo "--since takes 30m, 6h or 2d, not $since" >&2; exit 2; }
  local interval
  case "$since" in
    *m) interval="${since%m} minutes" ;;
    *h) interval="${since%h} hours" ;;
    *d) interval="${since%d} days" ;;
  esac
  local target=()
  if [ "$TARGET" = ec2 ]; then target+=(--ec2); fi
  if [ "${DEPLOY_PREVIEW:-}" = 1 ]; then target+=(--preview); fi
  # The rows are read whole first, so a failed query prints no table.
  local rows
  rows="$("$SCRIPT_DIR/tools/sql-helper.sh" "${target[@]}" -f "$MODEL_COSTS_SQL" -At -F '|' \
    -v since="$interval")"
  printf '%s' "${rows:+$rows$'\n'}" | python3 "$SCRIPT_DIR/lib/docker_helper.py"
}

TARGET=local
if [ "${1:-}" = --ec2 ]; then TARGET=ec2; shift; fi
# Only --preview and --metrics select the preview and the metrics stack, never a value left in
# the calling shell.
unset DEPLOY_PREVIEW DEPLOY_METRICS
# The Compose project the commands act on: the loan analyzer's, or the metrics stack's.
COMPOSE=compose
case "${1:-}" in
  --preview)
    [ "$TARGET" = ec2 ] || { echo "--preview needs --ec2 before it" >&2; exit 2; }
    export DEPLOY_PREVIEW=1
    shift ;;
  --metrics)
    export DEPLOY_METRICS=1
    COMPOSE=metrics_compose
    shift ;;
esac
mode="${1:-}"
case "$mode" in
  -h|--help) print_help; exit 0 ;;
  "")        print_help; exit 1 ;;
  --preview|--metrics)
    echo "--preview and --metrics select different stacks; give one of them" >&2; exit 2 ;;
esac
shift
if [ "${DEPLOY_METRICS:-}" = 1 ]; then
  case "$mode" in
    --stop|--logs|--ps|--delete-stack) ;;
    *) echo "With --metrics the command is --stop [--volumes], --logs, --ps or --delete-stack," \
         "not $mode" >&2
       exit 2 ;;
  esac
  if [ "$mode" = --stop ]; then
    case "$#:${1:-}" in
      0:)               METRICS_STOP_VOLUMES="" ;;
      1:-v|1:--volumes) METRICS_STOP_VOLUMES=1 ;;
      *) echo "With --metrics, --stop takes only --volumes: $*" >&2; exit 2 ;;
    esac
  fi
fi
if [ "$mode" = --delete-stack ] && [ "$TARGET" != ec2 ]; then
  echo "--delete-stack needs --ec2 before it" >&2
  exit 2
fi

# sql-helper.sh reads the settings and reaches the target itself.
if [ "$mode" = --costs ]; then
  do_costs "$@"
  exit 0
fi
# Every refusal of the arguments above comes before the settings are read, so a wrong command is
# reported as one on a checkout with no settings files too.
load_settings
if [ "$mode" = --delete-stack ]; then
  if [ "${DEPLOY_PREVIEW:-}" = 1 ]; then delete_preview
  elif [ "${DEPLOY_METRICS:-}" = 1 ]; then delete_metrics
  else delete_ec2_stack; fi
  exit 0
fi
if [ "$TARGET" = ec2 ]; then
  use_ec2
  use_metrics_ec2
fi
require_docker
case "$mode" in
  --stop)
    if [ "${DEPLOY_METRICS:-}" = 1 ]; then do_stop_metrics; else do_stop "$@"; fi ;;
  --logs) do_logs "$@" ;;
  --ps)   "$COMPOSE" ps "$@" ;;
  *) echo "Unknown command: $mode (expected --stop | --logs | --ps | --costs | --delete-stack;" \
       "see -h)" >&2
     exit 1 ;;
esac
