#!/usr/bin/env bash
# Settings of the Compose stack that are neither secret nor private, committed so every checkout
# runs the same stack. Sourced by scripts/common.sh, never executed; the agent started on the host
# reads it too (backend/src/loan_agent/platform/config.py), so every setting is one plain export
# line with a quoted value, which may name a key set above it as ${KEY}. Secrets are in secrets.sh
# and this deployment's own settings in params.sh, both gitignored.
#
# Compose hands each container only the keys it reads, listed per service in docker-compose.yml.
# Engine keys use the ENGINE_ prefix, except ENGINE_URL, the agent's address for the engine. A
# commented-out line shows an optional key at its default; uncomment it to set the key.

# ── Ports ────────────────────────────────────────────────────────────────────────
# The port the engine listens on inside its container.
export ENGINE_PORT="8020"
# Read by docker-compose.yml, by no service: the port published on this machine's loopback
# interface, where MCP Inspector connects; it must be free on the host.
export ENGINE_HOST_PORT="8100"
# Read by docker-compose.yml only: the port the agent listens on inside its container; compose
# passes it to the agent image's start command, not to the agent's settings.
export AGENT_PORT="8000"
# Read by docker-compose.yml, by no service: the loopback port the agent's API is published on;
# the page and sign-in use it. It must be free on the host.
export AGENT_HOST_PORT="8101"
# Read by docker-compose.yml, by no service: the loopback port Postgres is published on, for an
# agent started on the host (DATABASE_URL of secrets.sh names it) or a psql on this machine. It
# must be free on the host.
export DB_HOST_PORT="8102"

# ── Metrics ──────────────────────────────────────────────────────────────────────
# Read by docker-compose.metrics.yml only, for the metrics stack (deploy.sh --metrics): the port
# Grafana listens on inside its container.
export METRICS_PORT="3000"
# The loopback port the dashboard is published on; on the EC2 instance, the port CloudFront
# reaches it at. It must be free on the host.
export METRICS_HOST_PORT="8103"
# The ports the agent and the engine serve their request metrics on inside their containers, for
# the metrics stack's Prometheus, which reaches them in the Compose network. Compose never
# publishes them: the agent's own port is public through CloudFront, so the numbers stay off it.
# Distinct, so an agent and an engine started on the host do not clash.
export AGENT_METRICS_PORT="9464"
export ENGINE_METRICS_PORT="9465"
# The alerts Grafana emails the owner (metrics/provisioning/alerting); a change takes a
# deploy.sh --metrics. One each time the model's total spend passes a further multiple of this
# many dollars.
export METRICS_COST_ALERT_STEP_USD="1"
# One when the AI's answers of the last WINDOW_MINUTES took more than SECONDS on average, counted
# only when at least MIN_RESPONSES answers ended in them.
export METRICS_LATENCY_ALERT_SECONDS="20"
export METRICS_LATENCY_ALERT_MIN_RESPONSES="5"
export METRICS_LATENCY_ALERT_WINDOW_MINUTES="15"
# The SMTP server Grafana sends alerts through, and the agent its admins' reminders; the account
# is SMTP_USER of params.sh.
export SMTP_HOST="smtp.gmail.com"
export SMTP_PORT="587"
# Whether the agent emails its admins (ADMIN_EMAILS of params.sh) the reminder to enter the
# month's average margin on mortgage prime tracks. Off here; docker-compose.ec2.yml sets it from
# EC2_ADMIN_REMINDERS below, on for production alone.
export ADMIN_REMINDERS="false"

# ── EC2 ──────────────────────────────────────────────────────────────────────────
# Read by scripts/lib/ec2.sh and load_settings of common.sh, for the --ec2 commands. The stack's
# name on main; any other branch deploys EC2_STACK-fb.
export EC2_STACK="loan-analyzer"
# Used only when the stack is a host (EC2_HOST_STACK of params.sh blank): the instance's ARM
# type, sized for every stack it runs; a change stops and starts the same instance.
export EC2_INSTANCE_TYPE="t4g.small"

# ── Preview ──────────────────────────────────────────────────────────────────────
# DEPLOY_PREVIEW=1, which the scripts export for --ec2 --preview and clear otherwise, selects the
# preview: the working tree run beside production on the same EC2 instance, as a guest stack
# (load_settings of common.sh names its host) with its own CloudFront address, Compose project
# (so its own database), image names and ports. It comes before every value derived from the
# ports, so those follow.
if [[ "${DEPLOY_PREVIEW:-}" == 1 ]]; then
  export ENGINE_HOST_PORT="8110"
  export AGENT_HOST_PORT="8111"
  export DB_HOST_PORT="8112"
  export STACK_NAME="$EC2_STACK-preview"
  export COMPOSE_PROJECT_NAME="$EC2_STACK-preview"
  # Read by docker-compose.ec2.yml: appended to each built image's name.
  export EC2_IMAGE_SUFFIX="-preview"
  export EC2_ADMIN_REMINDERS="false"
else
  export EC2_IMAGE_SUFFIX=""
  # Read by docker-compose.ec2.yml as the agent's ADMIN_REMINDERS: production alone emails the
  # admins their reminders, so the preview and a workstation's stack never send a second copy.
  export EC2_ADMIN_REMINDERS="true"
fi

# The port CloudFront reaches this stack at on the instance; every stack on the instance has its
# own.
export EC2_ORIGIN_PORT="${AGENT_HOST_PORT}"

# ── Metrics stack on EC2 ─────────────────────────────────────────────────────────
# DEPLOY_METRICS=1, which the scripts export for --metrics and clear otherwise, selects the
# metrics stack: on the EC2 instance, a guest stack with its own CloudFront address in front of
# Grafana's port. It keeps the loan analyzer's Compose project name, since its deploy reaches
# the loan analyzer's database through it; Grafana's own project is named in
# docker-compose.metrics.yml.
if [[ "${DEPLOY_METRICS:-}" == 1 ]]; then
  export STACK_NAME="$EC2_STACK-metrics"
  export EC2_ORIGIN_PORT="${METRICS_HOST_PORT}"
fi

# ── Engine access ────────────────────────────────────────────────────────────────
# The Host header values the engine answers, comma separated, none empty: the address inside the
# Compose network, plus localhost and 127.0.0.1 at ENGINE_HOST_PORT, for MCP Inspector on this
# machine.
export ENGINE_ALLOWED_HOSTS="engine:${ENGINE_PORT},localhost:${ENGINE_HOST_PORT},127.0.0.1:${ENGINE_HOST_PORT}"
# The base URL callers reach the engine at: http or https, no /mcp, no trailing slash.
export ENGINE_PUBLIC_URL="http://localhost:${ENGINE_HOST_PORT}"
# The engine's MCP endpoint as the agent reaches it, path included. Compose replaces it with the
# in-network address (http://engine:<ENGINE_PORT>/mcp); the value here serves an agent started on
# the host.
export ENGINE_URL="${ENGINE_PUBLIC_URL}/mcp"

# ── Database ─────────────────────────────────────────────────────────────────────
# The port Postgres listens on inside its container, where the agent and Grafana reach it: read by
# docker-compose.yml, docker-compose.metrics.yml and lib/deploy_metrics.py.
export DB_PORT="5432"
# The Postgres user and database the agent's tables live in, set when the database volume is first
# created: read by docker-compose.yml (and POSTGRES_DB by the metrics stack), by init-env.sh, and
# by the scripts that run psql.
export POSTGRES_USER="loan"
export POSTGRES_DB="loan"

# ── Sign-in ──────────────────────────────────────────────────────────────────────
# The issuer every ID token must name.
# export AUTH_ISSUER="https://accounts.google.com"
# Where the issuer publishes the keys that sign its tokens.
# export AUTH_JWKS_URL="https://www.googleapis.com/oauth2/v3/certs"
# Tests only: a PEM public key file that verifies tokens instead of the published keys, so a test
# signs its own tokens and never reaches Google.
# export AUTH_PUBLIC_KEY_FILE=""

# ── Turn cap ─────────────────────────────────────────────────────────────────────
# Messages the model answers that one person may send, across all their checks, in any rolling
# window; each costs model calls. AGENT_TURN_LIMIT_OVERRIDES of params.sh replaces it per person.
# export AGENT_TURN_LIMIT="20"
# The length of that rolling window, in hours.
# export AGENT_TURN_WINDOW_HOURS="24"

# ── Model ────────────────────────────────────────────────────────────────────────
# How long an OpenAI reasoning model thinks (none, minimal, low, medium or high; a model accepts
# some of them, and LLM_MODEL's refuses a call that names another) on the model calls that act on
# tool results rather than read the person's message, every call after a turn's first; blank
# keeps the provider's default. A turn's first call, which reads what the person wrote, keeps the
# default.
export LLM_FOLLOW_UP_EFFORT="none"

# ── Sign-in cookie ───────────────────────────────────────────────────────────────
# True where people reach the agent only over HTTPS that ends before it, so the sign-in cookie is
# marked Secure; docker-compose.ec2.yml sets it for the EC2 instance behind CloudFront.
# export AGENT_HTTPS_ONLY="false"

# ── Logging ──────────────────────────────────────────────────────────────────────
# The agent's log level: DEBUG, INFO, WARNING, ERROR or CRITICAL.
# export AGENT_LOG_LEVEL="WARNING"

# ── Page ─────────────────────────────────────────────────────────────────────────
# The built page's folder. The agent image sets it to its own copy and compose does not pass this
# key. An agent started on the host sets it to frontend/dist, or leaves it unset to serve the API
# only.
# export AGENT_FRONTEND_DIST=""

# ── Storage ──────────────────────────────────────────────────────────────────────
# Folder holding the engine's stored market data (market.json); compose mounts the engine-data
# volume at /data, the default.
# export ENGINE_DATA_DIR="/data"
