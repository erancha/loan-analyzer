# Metrics

This document details the metrics dashboard that [Architecture](architecture.md#the-dashboard)
summarizes: what each panel counts and from which events, the request metrics Prometheus holds, the
views that compute the rest, what the public sees, the alerts Grafana emails the owner, the limits
of the numbers, and where the dashboard answers. How the stack is deployed and removed is in
[Development & deployment](development.md#the-metrics-stack); why it is a stack of its own is in
[ADR 0017](adr/0017-the-dashboard-is-a-guest-stack-over-views.md), why the request metrics are in
Prometheus in [ADR 0018](adr/0018-request-metrics-in-prometheus-through-opentelemetry.md).

**Contents:** [The metrics](#the-metrics) · [Requests](#requests) · [The views](#the-views) ·
[The public dashboard](#the-public-dashboard) · [Alerts](#alerts) · [Limits](#limits) ·
[Where it answers](#where-it-answers)

## The metrics

Every metric comes from `check_events`, the event log every check keeps
([Events](architecture/agent.md#events)), except whether an early round trip involved the AI, which
LangGraph's checkpoints tell (below), and the model's cost, which comes from `model_calls`, one row
per answered model call with the dollars it cost at the model's listed prices then. A check cloned
in the app is a check like any other: it opens when it is cloned and has the steps of its source.
The events it copied (`copied`) are no round trips and no one's activity, so what was done once is
counted once. A mortgage folder (`mortgage.folder`), which holds no loan, is not a check here, nor
is its clone; the round trips of its chat count as any others. A day is a day in Israel, and every
panel counts the whole days the chosen range touches, so panels side by side cover the same span;
the default range is the last 14 days, today included, and the range menu offers whole days only,
from today alone to the last 5 years. A chart over time has one bar per hour on a range of one day,
per day up to a month, per week (from Sunday) up to six months, per month up to two years and per
quarter beyond, and a bar for each of them, with or without activity; its title names which. An open
dashboard refreshes every minute, and its menu offers 1, 5 or 10 minutes; Grafana refuses any
refresh shorter than a minute, an address that asks for one included, since every refresh runs each
panel's query on the loan analyzer's database.

A **round trip** is one exchange: everything from a person's action, a typed message or an answer
on a card, until the app has finished responding and waits for the person again, however many
steps it took in between. It starts with a `turn.status` event of status `running` and ends with
the next `turn.status` of status `idle` on the same check. An **AI round trip** is one whose
response involved the AI, in one call or several. The agent marks it by storing `message.counted`
right before its `running`; for the round trips before the agent stored that marker (2026-11-26 in
production), the check's LangGraph checkpoints tell instead: a step of the AI's own loop (source
`input` or `loop`) within the round trip's span means the AI ran, while a step the app's code
wrote (source `update`) does not. On every round trip that carries the marker, the two agreed in
production's data on 2026-12-06. A **non-AI round trip** is one the app's own code answered, as it
does most card answers. A round trip's **response time** runs from its start to its end.

| Panel | What it counts | The question it answers |
|---|---|---|
| People | People with any event in the range | How many people used the app? |
| New people | People whose first event ever is in the range | Is the app reaching anyone new? |
| Returning people | People with an event in the range whose first event is before it | Do people come back? |
| Checks opened | Checks whose first event is in the range | How much is the app used? |
| Checks per hour, day, week, month or quarter | The checks opened, over time: a bar's height is the checks whose first event is in it | When do people start a check? |
| Round trips | Round trips started in the range: all of them, those that involved the AI and those the app's code answered | How much do people do in a check, and how many responses needed the AI, the ones that cost money? |
| Failed AI round trips | AI round trips with a `turn.failed` before their end, one a restart cut short included, since the agent's next start stores `turn.failed` for it | How often does the app fail a person? |
| Examples requested | Round trips that saved example options (`option.saved` with source `example`), once per round trip however many it saved | How often do people ask for example offers? |
| Round trips per hour, day, week, month or quarter | The same three counts over time: a bar's height is its round trips, split into AI and non-AI | When is the app used, and how much of that needs the AI? |
| Median response time, Slowest response time | The response times of the AI round trips that ended with an answer, over the range | How long do people wait for an answer? |
| AI response times per hour, day, week, month or quarter | The same, over time: a median and a slowest bar each | Is the app getting faster or slower? |
| Model cost | The dollars of the AI model's answered calls in the range, and how many calls they were | What does the AI cost? |
| Model cost per hour, day, week, month or quarter | The same dollars over time: a bar's height is the cost of the calls made in it | When does the AI cost the most, and is the cost growing? |
| Model call cost per hour, day, week, month or quarter | Below the model cost chart, on the same time axis: a bar's height is the average cost of one call made in it | Did a change of model or prompt make each call dearer? |
| Model calls per hour, day, week, month or quarter | Beside the call cost chart: a bar's height is how many calls were made in it | When is the AI called most? |
| Checks with | Of the checks opened in the range, how many have a term (`term.set`), a real offer (`option.saved` with source `offer`, or `offer.awaiting`), a pending offer (an `offer.awaiting` that no later `offer.settled` or `offer.dropped` of the same id answered) and a simulation (`scenario.shown`) | How far do checks get, do people come back with the lender's answer, and do they simulate? |
| Unfinished checks stopped at | Of the checks opened in the range with no recommendation over a real offer, the latest of offer, term and loan each has, or "opened" | Where do people stop? |
| Checks | One row per check opened in the range: the account ID, when it opened, the steps it has, its round trips, AI round trips and slowest response time | What happened in a given check? |

Response times count AI round trips that ended with an answer only. A non-AI round trip takes a
few milliseconds and a failed one may span a deploy's minutes, so neither shifts them. Each step
of "Checks with" is counted by itself, and examples are neither an offer nor a recommendation.
A check opens at the person's first action, almost always the loan's purpose and amount, so
"Checks with" has no bar for the loan. It has none for the recommendation either: the app
recommends as soon as it holds a calculated real offer, so that bar would repeat the offers.
A pending offer is the one case in between, an offer the app cannot calculate until the lender
clarifies its terms; many of them would mean people do not come back with the lender's answer.
Each public panel's description explains its terms to a visitor.

## Requests

The Requests row, below the response times, is the administrator's alone and reads Prometheus,
not Postgres. Grafana only displays it: Prometheus is the one store of these numbers.

The agent records each request with OpenTelemetry under its route, its method and its status
code; the health probes are left out. The engine has one HTTP route, `/mcp`, so it records each
tool call instead, under the tool's name and whether it succeeded: a call that raises, answers
with an error or is refused for its arguments is a failure, and a name the engine has no tool for
is recorded as `unknown`. Each service keeps the numbers in its memory and serves them on a port
of its own (`AGENT_METRICS_PORT`, `ENGINE_METRICS_PORT`) that Compose never publishes, since the
agent's own port is public. Prometheus fetches both once a minute.

A **route** is an agent request path with its method, such as `agent POST
/api/checks/{check_id}/messages`, or an engine tool, such as `engine simulate_loan`. Every request
the page's files answer is one route, `agent GET (page files)`: the files themselves, and any path
no API route matches, which the page answers too.

| Panel | What it shows | The question it answers |
|---|---|---|
| Latency per route | The 95th percentile of each route's latency over time: 95 of every 100 requests were faster | Which route is slow, and since when? |
| Requests per route | Each route's requests per minute over time | Where does the traffic go? |
| Errors per route | Per minute: the agent's server errors (5xx), its refusals (4xx) and the engine's failed tool calls | Is a route failing? |
| Routes | One row per route over the range: requests, errors (5xx and failed tool calls), median and 95th-percentile latency | Which routes matter most, and how do they behave? |

The event stream (`GET /api/checks/{check_id}/events`) stays open for a whole visit, so it has no
latency in these panels. `POST /api/checks/{check_id}/messages` answers once the message is
accepted, so its latency is that acceptance; the time a person waits for the answer is in the
response-time panels. Most 4xx answers are expected, such as a reached message cap or an ended
session, so they are a line of their own and are not counted among the table's errors.
Prometheus estimates a count over a range from its samples, taken once a minute, so a small
count in the table reads approximately; a route with no requests in the range is left out.

## The views

[`metrics/schema.sql`](../metrics/schema.sql) computes the metrics as regular views, which store
nothing and are current on every read. The metrics deploy applies it each time it runs.

- `metrics.events` — every event's person, check and time, without its type or content.
- `metrics.round_trips` — one row per round trip: its check, person, start and end, whether it
  involved the AI, whether it failed, its response time and the example options it saved.
- `metrics.checks` — one row per check, mortgage folders left out: its person, when it opened,
  whether it is a rolling check, the steps it has (a rolling check's plan gives both its loan and
  its term), whether an offer of it awaits its lender, whether it has a simulation, and where it
  stopped.
- `metrics.people` — each person's first event.
- `metrics.model_calls` — one row per answered model call: its day, hour, kind and dollars.
- `metrics_public.hours` — the totals of each hour, with its day: checks opened, checks with each
  step, with a pending offer and with a simulation, round trips, AI and non-AI round trips, and
  requests for examples.
- `metrics_public.response_times` — one row per AI round trip that ended with an answer, with its
  day, hour and response time; a median over a range cannot be built from the hours' medians.

The public views are built on the others, so each definition is written once. No view holds a
message's text. The data source of the dashboard the site's administrator signs in to reads as the
Postgres role `metrics_reader`, which reads both schemas and no table; `backend/tests/metrics/`
checks each definition on seeded events.

## The public dashboard

The site's administrator shows the dashboard live without showing who used the app. The public
dashboard opens with the checks (opened over time, Checks opened, Examples requested and Checks with
beside the chart), then shows the round trips (over time, and the three counts in one panel) and the
response times (over time, median, slowest). The People counts, Failed AI round trips, the model's
cost, Unfinished checks stopped at and the Checks table are the administrator's alone.

A viewer of a Grafana organization can send any query to its data sources, so hiding panels alone
would protect nothing. The public dashboard lives in a Grafana organization of its own, `Public`,
whose one data source signs in as `metrics_guest`, which reads only `metrics_public`: totals per
hour, and each AI round trip's hour and response time, none of which names a person or a check. On a
day with one active person, those rows describe the hours of that person's day, without naming them.
A visitor needs no credentials, on this machine as on the EC2 instance: Grafana admits anyone,
read-only, to this organization alone, so whatever a visitor asks for, the database answers only
what `metrics_guest` may read. Each organization opens on its own dashboard.

[`scripts/lib/deploy_metrics.py`](../scripts/lib/deploy_metrics.py) derives the public dashboard
from the one dashboard file by keeping the panels of its list of public titles, so the public
panels are defined once. Each keeps its columns and moves up into the rows the administrator's
own panels leave. Grafana refuses to start on a provisioning file that names an organization not
yet created, so the deploy creates the organization, its data source and its dashboard through
Grafana's HTTP API after Grafana starts, and updates them on later deploys.

## Alerts

Grafana's server evaluates two rules every minute, with no dashboard open, and emails the
deployment's owner when one fires. The rules, the email contact point and the policy that routes
every alert to it are files in the image (`metrics/provisioning/alerting/`). Each rule reads one
function of `metrics/schema.sql`, which holds its arithmetic, and each threshold is a setting of
`scripts/lib/stack-params.sh` that the image's build writes into the rule, since Grafana fills
no environment value inside a rule's query. The build also writes the deployment's name, `local`
or `production` (`docker-compose.metrics.ec2.yml`), into each rule as its `stack` label and at
the head of its summary, so an email says which stack it is about.

| Alert | Fires when | Settings |
| --- | --- | --- |
| Model cost passed a further step | The model's total spend passed a further multiple of the step, 1 USD. The email names the multiple, the total, the month's spend and the day's. | `METRICS_COST_ALERT_STEP_USD` |
| AI response time high | The AI round trips that ended with an answer in the last 15 minutes took more than 20 seconds on average, and were at least 5. | `METRICS_LATENCY_ALERT_SECONDS`, `METRICS_LATENCY_ALERT_WINDOW_MINUTES`, `METRICS_LATENCY_ALERT_MIN_RESPONSES` |

- The spend rule (`metrics.cost_step_passed`) answers a row while the total passed a multiple
  since the start of the previous clock hour. The multiple is the alert's label, so each multiple
  is an alert of its own with its own email, and a Grafana that was down for up to an hour while
  the total passed one still reports it.
- The response time rule (`metrics.recent_response_average`) averages rather than counts slow
  answers: about one answer in seven takes over 20 seconds on an ordinary day, so a count would
  grow with use. The minimum keeps one very slow answer beside a few quick ones from alerting.
- An alert that stops firing sends no email. A rule that finds no row, or whose query fails
  while the database restarts, alerts nobody.
- Email goes through the SMTP server of `stack-params.sh` (`SMTP_HOST`, `SMTP_PORT`) as the
  account `SMTP_USER` of `params.sh`, whose password is `SMTP_PASS` of `secrets.sh` (for Gmail, an
  app password), to `EMAIL_TO` of `params.sh`. With these blank the rules still evaluate and
  no email is sent.
- The alerts exist only where the metrics stack runs, and only in the administrator's
  organization.

## Limits

- A deleted check's events are deleted with it, so a past day's numbers would shrink. The page
  therefore deletes only a check not yet started, which has no events; the API's delete route
  deletes any.
- A sign-in that takes no action stores no event, so "People" counts people who did something.
- A clone made with `sql-helper.sh --clone` copies a person's events with their original times,
  so it counts as the target account's activity on those days.
- The model's cost starts on 2026-12-10, when the agent began to record each call; a deleted
  check's calls and a reset person's calls stay, since the money was spent.
- Prometheus keeps 180 days of request metrics or 512 MB of them, whichever comes first. A
  service's restart loses at most the requests since Prometheus's last fetch, a minute's worth.

## Where it answers

- **On this machine**: `http://localhost:8103` after `./scripts/deploy.sh --metrics`.
- **On the EC2 instance**: the CloudFront address `./scripts/deploy.sh --ec2 --metrics` prints.

At either address a visitor sees the public dashboard with no credentials. The site's administrator
signs in, through Grafana's sign-in link (`/login`), as `admin` with `METRICS_ADMIN_PASSWORD` of
`secrets.sh`, sees the administrator's dashboard at `/d/loan-analyzer`, and switches between the two
organizations in Grafana's menu.