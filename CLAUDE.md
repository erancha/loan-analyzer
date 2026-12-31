# CLAUDE.md

The loan analyzer: a standalone Python MCP server of loan calculations over market data (the
loan engine, `mcp-server/`), which a LangGraph agent in `backend/` calls as a tool provider, and a
Hebrew React page in `frontend/` that the agent serves. Layout, layers and parts:
docs/architecture.md. It is the reference repo of the Docker Compose group. The checkout belongs
on the WSL ext4 filesystem, not under `/mnt/c`; docs/development.md explains the cost.

## Operations scripts (scripts/)

Every script sources `scripts/common.sh`, which exports the three settings files under
`scripts/lib/` before it calls Compose: the committed `stack-params.sh`, and the gitignored
`params.sh` and `secrets.sh`, each beside an `.example.sh` that documents its keys. A bare
`docker compose` call therefore has no settings. `.githooks/pre-commit` refuses a commit that
stages one of the gitignored files, a value of `secrets.sh`, or an address of `params.sh` other
than the license contact (`PUBLISHED_SETTINGS` of `lib/settings-guard.sh`).

- Compose hands each container only the keys it reads, listed once per service, and overrides
  `DATABASE_URL` and `ENGINE_URL` with the in-network addresses, so the files hold the host
  forms. Host commands (pytest, uvicorn) run from the repo root, because the agent reads the
  settings files by their path from the working directory.
- `mcp-server/Dockerfile` and `backend/Dockerfile` build from the repo root context, because
  they copy from `mcp-server/` and `backend/` paths. `backend/Dockerfile` also builds
  `frontend/` in a Node stage and sets `AGENT_FRONTEND_DIST` to the copy in the image. Its
  context leaves out `.git`, so `compose()` passes the version and commit date the landing
  page shows as build arguments, from `scripts/lib/build-info.sh`. The version is the release tag
  (`vMAJOR.MINOR`) plus the commits since it, so a checkout needs the tags.
- The demo page is `frontend/demo.html` with `src/demo/`, not `docs/demo/` as global section 7
  says: it is the real app over a recorded check, so it builds and ships with the page.
  `sql-helper.sh --demo-check <id> [loan|mortgage [<earlier-id>]]` writes that demo's recording.
- The layer rules are enforced by `lint-imports` from each `pyproject.toml`: `loan_engine` is
  `service → market → domain`, with `domain` importing no framework but pydantic; `loan_agent`
  is `platform → application → ports → domain`, with `adapters` implementing the ports; of the
  inner layers (`domain`, `ports`, `application`), only `application/agent_graph.py` may import
  `langgraph` and `langchain_core`.
- Money is `Decimal`, never `float`; the page formats it from decimal strings in `money.ts`,
  never through a JS number.
- The MCP SDK is 2.x in the engine (`from mcp.server import MCPServer`, `from mcp import
  Client`; its HTTP client is `httpx2`), while the agent's `langchain-mcp-adapters` requires
  `mcp<2`. The engine and the agent never share a venv: `mcp-server/.venv` and `backend/.venv`
  are separate.
- The checkpoint serializer (`checkpoint_serde` in `platform/checkpointer.py`) passes LangGraph
  an explicit allow-list, `CHECKPOINTED_TYPES`, so it restores LangChain messages natively and
  refuses every other class; a domain class placed in the graph's state must be listed there.
- Before any AWS work, read this account's inventory, the
  `aws-account-inventory-<account ID>.md` under `/mnt/c/Projects/-- docs --/` that lists
  loan-analyzer: it holds the account's state, its ground rules for credentials and changes,
  and the decisions made.
- `test.sh [all|engine|backend|frontend]` (aliases `en`, `be`, `fe`) — the whole quality gate:
  bash syntax check, ruff, mypy, import-linter and pytest for `mcp-server/` and `backend/`;
  oxlint, `tsc`, Vitest and the Vite build for `frontend/`.
- `init-env.sh [--force]` — creates each missing gitignored `scripts/lib/secrets.sh`,
  `params.sh` and `aws-config.sh` from its `.example.sh`, with a generated token and generated
  passwords; an existing file is kept unless `--force` is given, so an older `secrets.sh` gets
  the metrics stack's three `METRICS_` passwords by hand from `secrets.example.sh`.
- `deploy.sh` — runs `init-env.sh` first and stops on a list of every required setting still
  blank, then builds and runs Postgres (with its schema migration), the engine and the agent in
  Docker Compose, and returns once the agent answers; `--ec2` does it on the stack's EC2
  instance behind CloudFront (`template-ec2.yaml`, `docker-compose.ec2.yml`), in the account of
  the gitignored `lib/aws-config.sh`; `--ec2 --preview` runs the working tree beside it as the
  guest stack `loan-analyzer-preview` (its own address, database and ports; `DEPLOY_PREVIEW` of
  `stack-params.sh` selects it). `[--ec2] --metrics` runs Grafana and Prometheus
  (`docs/metrics.md`) in their own Compose project beside the running stack, recreating none of
  its containers; on EC2 it is the guest stack `loan-analyzer-metrics` (`DEPLOY_METRICS`). It
  applies `metrics/schema.sql` (the views and roles Grafana reads) and sets up the public
  organization (`lib/deploy_metrics.py`), which visitors see with no credentials, locally and on
  EC2. Grafana emails the owner on spend and slow answers (`metrics/provisioning/alerting/`); the
  thresholds of `stack-params.sh` are written into the image, so a change takes this deploy.
  A migration that drops a column a view names is refused: change the view first.
- `docker-helper.sh [--ec2] [--preview | --metrics]` — `--stop [--volumes] [--images]`,
  `--logs [-e]`, `--ps`, `--costs [--since <age>]` (model spend by day and kind, from the
  `model_calls` table through `tools/sql-helper.sh`, printed by `lib/docker_helper.py`; the
  interface is common to the Docker repos, the store is this repo's); `--ec2 --delete-stack`
  deletes the EC2 stack (a host's leaves its disk; with `--preview` or `--metrics`, that guest
  alone).
- `lib/ec2.sh` — the EC2 target: the stack's deploy, SSH with an Instance Connect key, Compose
  against the instance's daemon. The stack is a host, with an instance of its own, or a guest on
  another Docker Compose repo's instance (`EC2_HOST_STACK` of `params.sh`); `template-ec2.yaml`,
  `lib/ec2.sh`, `lib/settings-guard.sh` and the pre-commit hook are shared with them byte for byte,
  so change them in all four.
- `lib/settings-guard.sh` — the checks behind the pre-commit hook.
- `tools/sql-helper.sh [--ec2]` — psql on the stack's database; `--counts`, `--rows`, `--backup
  <file>`, `--restore <file>`, `--people`, `--reset <account-id>`, `--reset-all`, `--clone <from>
  <to>` (refuses a target with records), `--demo-check <id> [loan|mortgage [<earlier-id>]]`; `--ec2
  --preview` acts on the preview, and `--ec2 --preview --copy-live` copies production's database
  into it and migrates it; `--copy-live` alone does the same into the local database. No dump holds
  the metrics schemas; `deploy.sh --metrics` builds them again after a restore or a copy.
- `tools/lock.sh` — recompiles each component's `requirements.txt` inside its Dockerfile's
  Python image after editing a dependency list.
- `tools/turn-timing.sh [--scenario one-track|two-tracks|words-60|words-36|five-offers|
  mortgage-folder|mortgage-changes|rolling|demo-car|demo-mortgage|demo-mortgage-earlier]
  [--ask TEXT] [--replies] [--runs N] [--pause S] [--keep-as ACCOUNT_ID]` — times the agent's turns
  on one fixed scenario (a one-track offer from the form; a two-track offer, then ceilings of 1,000
  and 2,000; as `words-60` and `words-36`, a ceiling typed on the term card and an offer described
  in words, confirmed on its card; as `five-offers`, two offers from the form and three typed in
  words that wait on their lenders, answered on their cards; as `mortgage-folder`, a folder loaded
  from the page's sample payoff statement, then questions about its tracks; as `mortgage-changes`,
  the same folder, then a ceiling and changes of terms in its chat and one asked of a track's chat;
  as `rolling`, a rolling check with two offers from the form for its regular loan and one typed for
  its balloon, a ceiling under the payments of every pair, and a wish to end with less capital; or,
  as `demo-car`, the check the demo replays, a dealer's offer typed with no rate against a pension
  fund's from the form, the shorter term the recommendation suggests, then the fund's loan reported
  as taken and a question about prime falling; or, as `demo-mortgage`,
  the folder the mortgage demo replays, planned from a bank's offer a little above each market
  average, with no model call; or, as `demo-mortgage-earlier`, the folder that demo lists from its
  start, the same plan under a lower ceiling), N times on the local stack with the real model, and
  checks each recommendation and that every option runs for the check's term, in a rolling check
  that its plan's amounts stay as they were, and in a folder that each turn called its tool and
  stated the amount code computes; `--ask` adds a turn the person types after the scenario, and
  prints the tools the model called and its answer; `--replies` prints what the person read in every
  turn; `--keep-as` signs in as that account and keeps the run's check, to read on the local page;
  it starts its own agent on port 8111 that signs in with a test key, so it needs no Google sign-in
  and never runs on the preview or production.
