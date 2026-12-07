# 0017. The dashboard is a guest stack reading views of its own

- Status: Accepted
- Date: 2026-12-06

## Context

Nothing in the app measured its use. On 2026-11-20 two first sessions in production were read
event by event, by hand, to find where each person stopped. `check_events` already held every
step of every check with its time and person. The owner wanted a dashboard for any day, on the
workstation and on the EC2 instance, that could go up and down without touching the loan
simulator, and later a public part of it to demonstrate Grafana live. Options weighed: the views
in the agent's Alembic migrations; Grafana as a service of the loan simulator's Compose project;
a dashboard on the workstation reaching production's database through a tunnel.

## Decision

- Grafana runs in a Compose project of its own, `loan-simulator-metrics`, joined to the loan
  simulator's network. On EC2 it is a guest stack of the shared template, with its own CloudFront
  address and Grafana's sign-in.
- The metrics are regular views in two schemas, `metrics` and `metrics_public`, created by the
  metrics deploy from `metrics/schema.sql`, not by the agent's migrations, so a change to a view
  restarts nothing of the loan simulator. The agent's code does not change.
- Grafana signs in to Postgres as roles that read only those views: `metrics_reader` for the
  owner, `metrics_guest`, limited to per-day totals, for the public organization.

## Consequences

- Deploying, stopping or deleting the metrics stack recreates no container of the loan simulator.
- A migration that drops or retypes a column a view names is refused by Postgres until the view
  changes, so the view changes first.
- Dumps leave the metrics schemas out; after a restore or a copy, the metrics deploy builds them
  again.
- The stack holds one of the host's guest slots.
- What `metrics_guest` may read is what the public can see, whatever its dashboard shows.
