# loan-analyzer

The loan analyzer is a Hebrew-only AI chat assistant that helps a person in Israel decide on a
short- or medium-term loan (a car, a renovation, a consumer purchase): for how long, and on which
track (one part of a loan with its own rate: fixed or tied to the prime rate, linked to the consumer
price index or not). The person states the loan they need, sets its term, and compares the offers
they collected from lenders, which the analyzer reads back on one footing however vaguely a lender
worded them; their household finances come up only if they ask for help with a monthly payment
ceiling. The model leads the conversation and decides what to ask; code computes every number and
sets the bounds the recommendation must respect. The loan engine, a calculation service of its own,
prices each track at what it costs today and at what it would have cost had interest rates and
inflation moved as in the worst stretch of the last ten years; the page shows both. Any Google
account can sign in, and the stack runs on one machine under Docker Compose. This repo holds the
loan engine, the agent (the service that runs the conversations) and the page.

**Observability ([Live Grafana dashboard](https://d1khzvltwbexho.cloudfront.net))**: how much the
analyzer is used and how fast it answers, day by day, open to anyone with no sign-in.

**Contents:** [Overview](#overview) · [Tech stack](#tech-stack) · [Architecture](#architecture) ·
[Getting started](#getting-started) · [Scripts](#scripts) · [Details](#details) ·
[License](#license)

## Overview

- **Sign-in and chat**: a person signs in with a Google account and chats with the assistant in
  Hebrew, on a right-to-left page. Any Google account can sign in, and each person sees only
  their own checks. Each person may send 20 messages per 24 hours as shipped; a setting gives
  the people it lists by email address a limit of their own.
- **Offers first**: a check opens with a card for the type of loan (regular, rolling or mortgage)
  and, for a regular loan, its amount. The mortgage type opens a mortgage folder, which plans a new
  mortgage as a few tracks, or takes the tracks of the mortgage the person already holds, from its
  payoff statement's PDF; each track becomes a check of its own, which may owe from 1,000 ₪, runs
  from 1 to 360 months and shows no worst case. A terms card proposes a term with its first payment
  (with a stated monthly limit, the shortest term that fits it; otherwise the shortest term whose
  first payment is under 1,000 ₪, up to 120 months, or 360 for a mortgage), and the person confirms
  it, changes it or leaves it for later. The offer form follows. An offer entered there is saved as
  it is; one described in words is read back in the analyzer's terms ("prime + 6.45%, which is 11.2%
  today"). When its words fit several loans and its payment does not tell them apart, the person
  sees each and the exact question to ask the lender, and the offer waits for that answer, out of
  the comparison, while other offers are entered. Three example tracks, fixed and prime as most
  lenders offer and a pension fund's fixed loan linked to the CPI, are priced only on request,
  before any offer exists.
- **A rolling loan**: for a car replaced every few years, financed by a regular loan that repays the
  value the car loses and a balloon loan that its sale repays. The person gives the price, their own
  capital, the years and the expected sale price; code derives the two loans, each shown with an
  example until it has an offer, and at the end the person holds the own capital they started with.
  Each loan's offers are compared apart, so each may come from another lender, and the two payments
  are tested together against the ceiling.
- **An optional payment ceiling**: the person may state the highest monthly payment that suits
  them, or ask for help, and the engine derives one from their net income and fixed expenses.
  These figures belong to the check and show as one line above its conversation once given. A
  check can be paused to collect offers and resumed days later, cloned to try a variant beside it (a
  rolling one aside), archived and restored.
- **Worst case, what-ifs and market data**: every option shows today's payment and its worst-case
  payment: the highest payment had rates and inflation moved as in any stretch of past months as
  long as the loan's term, starting in the last ten years (further back for a loan longer than 84
  months), and which stretch that was. A person who
  asks what happens if the CPI or prime rises by a given amount each year gets every offer priced on
  that future, as a table in the chat beside its total today. The market data is refreshed daily
  from public sources: the Bank of Israel rate and its average rates on new consumer loans and on
  new fixed-rate mortgages, and the consumer price index of the Central Bureau of Statistics (CBS).
- **Recommendation**: a card with the loan amount, term and payment, each option's worst case,
  and the ceiling when there is one. Every figure on it comes from the engine's results, never
  from the model's text. The amount recommended is always the amount the person asked for.
  Without a ceiling the card says the recommendation is not yet checked against what the person
  can pay; with one, code recommends the cheapest option whose payment today fits it, and the
  assistant offers a longer term or names the largest loan that fits. The worst case informs and
  decides nothing: an option that passes the ceiling only in the worst past window fits, with
  that payment shown beside it; the "קיצור תקופה" and "הארכת תקופה" chips compare the term with
  two shorter or longer ones.
- **A public usage dashboard**: open to anyone, with no sign-in. It charts the exchanges with
  the assistant and the AI's response times over time, and how far checks get, as totals only.
  The site's administrator has a second dashboard, behind a password, with the non-public data.

## Tech stack

- **Loan engine** — a Python MCP server (MCP SDK 2.x) over Streamable HTTP, with pure `Decimal`
  loan calculations
- **Agent** — Python, FastAPI on uvicorn, LangGraph with the engine's tools through
  `langchain-mcp-adapters`; Anthropic, OpenAI or xAI (Grok), chosen by one setting, `LLM_MODEL`
- **Storage** — Postgres 16 through SQLAlchemy and Alembic, with the LangGraph checkpoints; the
  engine keeps its market data in a Docker volume
- **Page** — React and TypeScript built with Vite, served by the agent; React Aria for the
  date boxes
- **Auth** — Google sign-in, the ID token checked with PyJWT; a bearer token between agent and
  engine
- **Runtime** — Docker Compose: Postgres, a migration run, the engine and the agent, on the
  workstation or on one EC2 instance behind CloudFront (CloudFormation)
- **Metrics** — Grafana over Postgres views and over Prometheus, which holds the request
  metrics the agent and the engine record with OpenTelemetry, in a Compose project of its own
- **Tests** — pytest with Testcontainers, ruff, mypy and import-linter; Vitest and oxlint for the
  page; GitHub Actions runs every target

## Architecture

The page talks to the agent over an HTTP API and an event stream. The agent runs the
conversation as a LangGraph loop, keeps each person's checks in Postgres, and calls the loan
engine's tools over MCP. The engine knows nothing about people: it takes loans, and two monthly
figures for the ceiling, returns numbers and bounds, and refreshes its market data daily from the
Bank of Israel and the Central Bureau of Statistics.

```mermaid
flowchart LR
  U((Person)) --> P[Page]
  P -->|HTTP API, event stream| A[Agent]
  A --> DB[(Postgres)]
  A -->|MCP tools| E[Loan engine]
  E --> M[(Market data)]
  M -.->|daily refresh| S[Bank of Israel and CBS]
```

**[Architecture](docs/architecture.md)** continues from here: the full diagram, the Compose
services, the engine, the agent, the page, the configuration and how the stack is reached on EC2.

## Getting started

Needs Docker; the tests also need Python 3.12+ and Node.js 22.

1. Create a Google OAuth web client in a Google Cloud project of your own, with
   `http://localhost:8101/` as its authorized redirect URI ([Sign-in](docs/sign-in.md) walks the
   console).
2. Run `./scripts/deploy.sh`. The first run creates the gitignored settings files under
   `scripts/lib/` from their `.example.sh` files, which explain each setting, with a generated
   bearer token and database password, then stops and names each setting left to fill in:
   `LLM_MODEL` as `provider:model` (`anthropic`, `openai` or `xai`) and the client id as
   `GOOGLE_CLIENT_ID` in `params.sh`, and that provider's `LLM_API_KEY` in `secrets.sh`.
3. Fill them in and run `./scripts/deploy.sh` again. It builds the images, starts the stack and
   returns once the agent answers.
4. Open http://localhost:8101, sign in, and start a check.
5. To run the stack on AWS instead, on one EC2 instance behind CloudFront, run
   `./scripts/deploy.sh --ec2`. It also names the access key pair and region to fill in in
   `aws-config.sh`, and at the end prints the CloudFront address to add to the Google client
   ([Development & deployment](docs/development.md#deployment-scripts-scripts)).

Any Google account can sign in, on this machine and on EC2 alike: Google admits any account to a
sign-in that asks only for the name and email, and the agent has no allow-list of its own
([who may sign in](docs/sign-in.md#who-may-sign-in)).

To call the engine's tools by hand, run MCP Inspector (`npx @modelcontextprotocol/inspector`, a
browser tool for MCP servers) against http://localhost:8100/mcp with the header
`Authorization: Bearer <ENGINE_BEARER_TOKEN>` from `secrets.sh`. `./scripts/test.sh` runs every
test target. [Development & deployment](docs/development.md) has the addresses, the Inspector
walk-through and the tests.

## Scripts

- `init-env.sh` — creates the gitignored settings files under `scripts/lib/`, with a generated
  bearer token and generated passwords; `deploy.sh` runs it first
- `test.sh` — the checks and tests of the engine, the agent and the page
- `deploy.sh` — builds and starts Postgres, the engine and the agent in Docker; `--ec2` does it
  on one EC2 instance behind CloudFront, `--ec2 --preview` runs the working tree beside it, and
  `--metrics` runs the metrics dashboard beside the stack
- `docker-helper.sh` — stops the stack, follows its logs, shows its status or sums its model
  spend; `--ec2` acts on the EC2 instance

Each script's header comment is its full documentation, and `--help` prints it.

## Details

- [Architecture](docs/architecture.md) — the Compose services, the engine, the agent, the page,
  the edge on EC2, storage and the codebase
- [API endpoints](docs/api.md) — every route of the agent and every tool of the engine, who may
  call it and what it answers
- [Workers' responsibilities and flows](docs/workers.md) — the conversation turns, the admins'
  reminder, the daily market-data refresh and the schema migration
- [The agent](docs/architecture/agent.md) — how a conversation runs, the recommendation, the message
  cap and the events
- [The page](docs/architecture/page.md) — the layout, the data flow and how the page is served
- [Domain rules](docs/domain-rules.md) — every formula and policy number, with its reasoning
- [Design patterns](docs/design-patterns.md) — the layers of each package and how they are
  enforced
- [Data model](docs/data-model.md) — every table, its keys and indexes, and the other stores
- [Market data](docs/market-data.md) — the published series and what happens when one is down
- [Sign-in](docs/sign-in.md) — how sign-in works and how to set up the Google side
- [Metrics](docs/metrics.md) — what each panel of the dashboard counts, the views behind it,
  what the public sees and the alerts emailed to the owner
- [Development & deployment](docs/development.md) — the settings files, the tests, the
  scripts, the addresses and MCP Inspector
- [Testing](docs/testing.md) — what each test layer proves
- [Decisions](docs/adr/) — one record per founding decision: the engine, the worst case, the
  agent, storage, sign-in, the model setting, Compose, the page, EC2, the loan-first flow,
  reading a vague offer in code, the instance shared by several repos, the preview, which repo
  hosts the instance, who may sign in, the recommendation chosen in code, the dashboard as a
  stack of its own, request metrics in Prometheus, and the rolling check of two loans

## License

Source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE). Reading the source,
forking it and running a private deployment are free for anyone, companies included:
[NOTICE](NOTICE) grants that explicitly for evaluating the project or its author. Building a
commercial product or service on it needs a commercial license: erancha@gmail.com.
