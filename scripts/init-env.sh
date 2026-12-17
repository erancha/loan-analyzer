#!/usr/bin/env bash
#
# Create the gitignored settings files under scripts/lib/ (secrets.sh, params.sh and
# aws-config.sh) from their .example.sh files, filling in the values it generates. An existing
# file is kept unless --force.
#
#   ./scripts/init-env.sh             # create each file that is missing
#   ./scripts/init-env.sh --force     # replace every file, hand-filled keys included
#   -h, --help                        # show this help
#
# In secrets.sh the bearer token is 48 hex characters and the database password and the metrics
# stack's three passwords 32 each, all from openssl, and the agent's database URL is written from
# the ports and database names of scripts/lib/stack-params.sh. LLM_API_KEY of secrets.sh, and
# LLM_MODEL and GOOGLE_CLIENT_ID of params.sh, stay blank for you to fill in (docs/sign-in.md for
# the last), and so do the optional settings, such as the alert email's (SMTP_USER and EMAIL_TO of
# params.sh, SMTP_PASS of secrets.sh). Each file is readable by its owner only. If a written value
# fails its check, the files stay as they were. Then run ./scripts/deploy.sh; MCP Inspector's
# bearer token field takes the token (README).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

FORCE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --force)   FORCE=1 ;;
    -h|--help) print_help; exit 0 ;;
    *) echo "Usage: ./scripts/init-env.sh [--force]" >&2; exit 2 ;;
  esac
  shift
done

# shellcheck source=lib/stack-params.sh
source "$STACK_PARAMS_FILE"

# Each new file is built and verified beside its target and renamed over it only when every one
# is complete, so a failure leaves no partial file. mktemp creates a draft readable by the owner
# only, as the files hold secrets.
drafts=()
trap 'rm -f "${drafts[@]}"' EXIT
draft_of() {  # target; prints the draft's path, or nothing when the target is kept
  local target="$1" draft
  if [ -f "$target" ] && [ "$FORCE" -eq 0 ]; then
    echo "${target#"$ROOT"/} already exists; left as it is (--force overwrites it)." >&2
    return
  fi
  draft="$(mktemp "$target.XXXXXX")"
  cat "${target%.sh}.example.sh" > "$draft"
  printf '%s' "$draft"
}

secrets_draft="$(draft_of "$SECRETS_FILE")"
[ -z "$secrets_draft" ] || drafts+=("$secrets_draft")
params_draft="$(draft_of "$PARAMS_FILE")"
[ -z "$params_draft" ] || drafts+=("$params_draft")
# Only the --ec2 commands read it, so it may stay unfilled on a machine that deploys locally.
aws_draft="$(draft_of "$AWS_CONFIG_FILE")"
[ -z "$aws_draft" ] || drafts+=("$aws_draft")

if [ -n "$secrets_draft" ]; then
  token="$(openssl rand -hex 24)"
  db_password="$(openssl rand -hex 16)"
  database_url="postgresql+psycopg://$POSTGRES_USER:$db_password"
  database_url+="@127.0.0.1:$DB_HOST_PORT/$POSTGRES_DB"
  sed -i "s|^export ENGINE_BEARER_TOKEN=.*|export ENGINE_BEARER_TOKEN=\"$token\"|;
          s|^export POSTGRES_PASSWORD=.*|export POSTGRES_PASSWORD=\"$db_password\"|;
          s|^export DATABASE_URL=.*|export DATABASE_URL=\"$database_url\"|" "$secrets_draft"
  for key in "${METRICS_SECRETS[@]}"; do
    sed -i "s|^export $key=.*|export $key=\"$(openssl rand -hex 16)\"|" "$secrets_draft"
  done
  for key in ENGINE_BEARER_TOKEN POSTGRES_PASSWORD DATABASE_URL "${METRICS_SECRETS[@]}"; do
    # The draft is sourced in a subshell, so a key the example lacks reads as unset here.
    ( unset "$key"
      # shellcheck source=/dev/null
      source "$secrets_draft"
      [ -n "${!key:-}" ] ) \
      || { echo "$key has no value in the new ${SECRETS_FILE#"$ROOT"/}" >&2; exit 1; }
  done
fi

[ -z "$secrets_draft" ] || mv "$secrets_draft" "$SECRETS_FILE"
[ -z "$params_draft" ] || mv "$params_draft" "$PARAMS_FILE"
[ -z "$aws_draft" ] || mv "$aws_draft" "$AWS_CONFIG_FILE"
[ -z "$secrets_draft" ] \
  || echo "Created scripts/lib/secrets.sh with a generated bearer token and generated passwords."
[ -z "$params_draft" ] || echo "Created scripts/lib/params.sh."
[ -z "$aws_draft" ] || echo "Created scripts/lib/aws-config.sh (needed only by the --ec2 commands)."
# The reminder is for a file this run created; a kept file was filled in before.
if [ -n "$secrets_draft$params_draft" ]; then
  echo "Fill in the settings left blank (docs/sign-in.md for GOOGLE_CLIENT_ID);" \
       "./scripts/deploy.sh names each one it still needs."
fi
