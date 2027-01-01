# Architecture

This document details the architecture the [README](../README.md) summarizes: the Compose
services, the engine, the agent, the page, EC2, the metrics dashboard, storage and the code's
layout. Each section links the topic document holding the detail; founding decisions are under
[adr/](adr/), running in [Development & deployment](development.md), tests in [Testing](testing.md).

**Contents:** [The parts](#the-parts) · [The loan engine](#the-loan-engine) ·
[The agent](#the-agent) · [The page](#the-page) · [Configuration](#configuration) ·
[The edge](#the-edge) · [Host or guest on EC2](#host-or-guest-on-ec2) ·
[The dashboard](#the-dashboard) · [Storage](#storage) · [Codebase structure](#codebase-structure)

```mermaid
flowchart LR
  U((Person)) --> P["Page - frontend/<br/>React, Hebrew"]
  P -->|"HTTP API, event stream"| A
  subgraph AGENT["Agent - backend/"]
    A["FastAPI and LangGraph loop:<br/>sign-in, checks"] --> DB[(Postgres)]
  end
  A -->|"MCP over Streamable HTTP<br/>bearer token"| E
  subgraph ENGINE["Loan engine - mcp-server/"]
    E["MCP server: tools and rate resources"] --> D[Loan calculations]
    E --> M[(Stored market data)]
  end
  M -.->|daily refresh| S["Bank of Israel and<br/>Central Bureau of Statistics"]
  G["Grafana and Prometheus - metrics/<br/>its own Compose project"] -->|"views only"| DB
  G -.->|"request metrics"| A & E
  style AGENT fill:#eff6ff,stroke:#1d4ed8
  style ENGINE fill:#eff6ff,stroke:#1d4ed8
```

The model chooses what to ask and which tool to call; the engine returns the numbers and the
bounds. The engine knows nothing about people and stores nothing personal: it takes loans, and
for the payment ceiling two monthly figures, and returns results.

## The parts

Each part is a service of `docker-compose.yml`, and the whole stack runs on one machine, the
workstation or one EC2 instance ([ADR 0007](adr/0007-docker-compose-on-one-machine.md)). Every
route a service answers is in [API endpoints](api.md), the work no request waits on in
[Workers' responsibilities and flows](workers.md).

- `engine` — the loan engine's MCP server, built from the repo root with `mcp-server/Dockerfile`.
  The `engine-data` volume is mounted at `/data` and holds the stored market data across
  restarts; a daily refresh keeps it current.
- `db` — Postgres 16 with the `db-data` volume and a `pg_isready` healthcheck.
- `migrate` — a one-shot schema migration from the agent image.
- `agent` — the HTTP API, the event stream and the page, built from the repo root with
  `backend/Dockerfile`. It starts after `db` is healthy, `migrate` has completed and `engine` is
  healthy (it accepts connections, which is after its market data fetch); its healthcheck calls
  `/health`. Its conversation turns run as background tasks in its own memory.

## The loan engine

An MCP server that takes loans and returns numbers. It stores nothing personal and receives no
sign-in credentials: the person's Google token stays with the agent ([sign-in.md](sign-in.md)). The
engine is a service of its own so that every figure comes from code any MCP client can call
([ADR 0001](adr/0001-loan-engine-is-a-standalone-mcp-server.md)). Its tools are in
[API endpoints](api.md#loan-engine-mcp-server-engine-service), its formulas in
[Domain rules](domain-rules.md), its series in [Market data](market-data.md). A worst case replays
every stretch of past months as long as the loan's term starting in the last ten years, so it names
a period a borrower recalls; a loan longer than 84 months looks back far enough for as many
stretches as an 84-month one has
([ADR 0023](adr/0023-a-long-loan-looks-back-far-enough-for-37-windows.md)).

## The agent

A FastAPI service in `backend/`, package `loan_agent`, that runs each check as a LangGraph loop
checkpointed to Postgres. The model leads the conversation instead of a scripted flow
([ADR 0003](adr/0003-model-led-agent-with-a-code-guardrail.md)). A check starts from the loan the
person states, and the payment ceiling, the only household figure, is optional
([ADR 0010](adr/0010-loan-first-with-an-optional-ceiling.md)). A rolling check finances one purchase
with a regular loan and a balloon repaid from its sale, compared apart and tested together against
one ceiling ([ADR 0022](adr/0022-a-rolling-check-is-one-check-of-two-parts.md)). An offer described
in words is read in code: the model extracts its figures, the engine prices each loan they may mean,
and the quoted payment decides between them ([ADR 0011](adr/0011-a-vague-offer-is-read-in-code.md)).
Code chooses the recommended option by its rule, and the model explains it
([ADR 0016](adr/0016-code-chooses-the-recommendation.md)). A held mortgage loads from its payoff
statement, read and confirmed outside the chat, and a turn gets the tools and instructions of its
check's kind alone ([ADR 0020](adr/0020-the-model-loads-no-mortgage.md)). The chat model is
whichever provider `LLM_MODEL` names ([ADR 0006](adr/0006-model-provider-is-a-setting.md)). People
sign in with a Google ID token that the agent verifies on every request and never passes on
([ADR 0005](adr/0005-google-id-token-sign-in.md), [Sign-in](sign-in.md)), and any Google account may
sign in ([ADR 0015](adr/0015-any-google-account-can-sign-in.md)).

Why the agent is built here, how a conversation runs, the recommendation, the turn cap and the
events are in [architecture/agent.md](architecture/agent.md).

## The page

A React app in `frontend/` that the agent serves from the same origin as its API. It holds no
data the agent does not hold: one event stream per open check feeds a reducer the conversation
and the card render from. [architecture/page.md](architecture/page.md) has the layout, the data
flow, the card's sources and the build. Serving the page from the agent keeps page and API
on one origin, which the sign-in cookie needs ([ADR 0008](adr/0008-page-served-by-the-agent.md)).

## Configuration

The services read environment variables that the scripts export from `scripts/lib/`: the
committed `stack-params.sh` and the gitignored `params.sh` and `secrets.sh`; each container gets
only the keys it reads ([Development & deployment](development.md#configuration)).

## The edge

The edge is how a person reaches the stack on EC2: a CloudFront distribution whose `https`
address is the only way in ([ADR 0009](adr/0009-ec2-instance-behind-cloudfront.md)).
`./scripts/deploy.sh --ec2` runs the same Compose stack on the instance, which a CloudFormation
stack, `scripts/template-ec2.yaml`, holds with the distribution;
[The EC2 stack](development.md#the-ec2-stack) has the instance, what the instance's Compose file
changes and how images and settings reach it.

## Host or guest on EC2

One stack is the instance's host, and other Docker Compose repos join it as guests, each with its
own port and CloudFront address ([ADR 0014](adr/0014-any-docker-repo-can-host-the-instance.md)).
A preview of the working tree is a guest with its own database, so a change and production's next
migration run on the real host first ([ADR 0013](adr/0013-a-preview-runs-beside-production.md),
[The preview on EC2](development.md#the-preview-on-ec2)).

## The dashboard

Grafana shows the panels [Metrics](metrics.md) defines: use over time from views over the agent's
tables, and latency and errors per route from Prometheus
([ADR 0018](adr/0018-request-metrics-in-prometheus-through-opentelemetry.md)). It emails the
owner on spend and on slow answers ([Alerts](metrics.md#alerts)). Its own Compose project, and on
EC2 one more guest, it goes up and down without touching the loan analyzer
([ADR 0017](adr/0017-the-dashboard-is-a-guest-stack-over-views.md)).

## Storage

Every table, its keys and what it holds are in [Data model](data-model.md).

- **Postgres** (the `db` service, volume `db-data`) holds the agent's tables, the metrics views and
  LangGraph's checkpoint tables ([ADR 0004](adr/0004-one-postgres-for-records-and-checkpoints.md)).
- **Market data** is one JSON file in the engine's `engine-data` volume.
- **The page** keeps only browser conveniences, in `sessionStorage` and `localStorage`.

## Codebase structure

Each Python package is in layers whose imports point inwards
([Design patterns](design-patterns.md#layers-whose-imports-point-inwards)).

- `mcp-server/` — the loan engine: `src/loan_engine/` in `domain`, `market` and `service` layers,
  its tests and Dockerfile.
- `backend/` — the agent: `src/loan_agent/` in `domain`, `ports`, `application`, `adapters` and
  `platform` layers, `alembic/` migrations, its tests and the Dockerfile that also builds the page.
- `frontend/` — the page: `src/` with `api/`, `auth/`, `shell/`, `check/` and `demo/`, and its
  Vitest tests beside the components.
- `metrics/` — the dashboard: the views' SQL, and Grafana's and Prometheus's images and settings.
- `scripts/` — the scripts ([Development & deployment](development.md#deployment-scripts-scripts)).
- `docs/` — this document, the topic documents, `architecture/` (the agent, the page) and `adr/`.
- `.github/workflows/` — the CI workflow that runs every target of `scripts/test.sh`.
