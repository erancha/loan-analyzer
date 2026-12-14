# 0018. Request metrics in Prometheus, recorded with OpenTelemetry

- Status: Accepted
- Date: 2026-12-14

## Context

The dashboard of [ADR 0017](0017-the-dashboard-is-a-guest-stack-over-views.md) read Postgres
alone, through views over the events the agent stores, and its decision held that the agent's
code does not change for it. Response time was known per round trip, but nothing measured a
single HTTP request: no count of requests or errors per route, and no latency per route, for the
agent or the engine. The owner wanted these in a store built for metrics rather than Postgres,
sized for growth rather than for the traffic of the day. Options weighed: Prometheus,
VictoriaMetrics, CloudWatch or a hosted Prometheus; recording with prometheus-client or with
OpenTelemetry.

## Decision

- The agent and the engine record with the OpenTelemetry SDK: the agent each request, by route,
  method and status; the engine each tool call, by tool and outcome, since it has one HTTP route.
- Each serves its numbers in Prometheus's text format on a port of its own that Compose never
  publishes; the agent's own port is public through CloudFront.
- Prometheus runs in the metrics stack beside Grafana, fetches both once a minute and keeps 180
  days or 512 MB, whichever comes first. Grafana reads it as a second data source, for the
  administrator alone.

## Consequences

- The agent's and the engine's code change: each gains the OpenTelemetry packages, a metrics
  port and a few kilobytes of counters in memory. ADR 0017's other decisions stand.
- No request waits on Prometheus: it fetches, the services never send. With the metrics stack
  stopped, the services answer as before.
- Spans, the timed steps inside a request, can be added to the same setup to split a round trip
  into engine and database time (#29).
- The metrics stack runs one more container on the instance, under a 256 MB limit, and its data
  takes up to 512 MB of the instance's disk.
- A different store that reads Prometheus's format can replace Prometheus without a code change.
