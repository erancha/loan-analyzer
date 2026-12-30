-- What the dashboards read, in two schemas over check_events, LangGraph's checkpoints and the
-- model's calls.
--
-- metrics holds regular views that compute each metric of docs/metrics.md per round trip, per
-- check and per person, and the model's spend per call, with the two functions the alert rules
-- read. The role metrics_reader, which the administrator's Grafana data source signs in as, reads
-- them and the metrics_public views and nothing else, so no message text is within its reach.
--
-- metrics_public holds what names no person and no check, built on the metrics views: totals
-- per hour, and the response time of each AI round trip with its hour. The role metrics_guest,
-- which the public dashboard's data source signs in as, reads only these: a visitor may send any
-- query through Grafana, so what this role may read is what the public can see.
--
-- The metrics stack's deploy applies this file on every run (scripts/deploy.sh --metrics) and
-- sets both roles' passwords.
--
-- The views name columns of check_events and checkpoints, so Postgres refuses a migration that
-- drops or retypes one of them until the view stops naming it; docs/development.md gives the
-- order.
--
-- Every view takes a day or an hour as one in Israel. The events a clone copied (copied) are no
-- one's activity: they count in no round trip and for no person, and only tell which steps a check
-- has.

BEGIN;

-- Both schemas are dropped and created whole, since a replaced view may not change a column's
-- type or order, and no view this file no longer defines may outlive it. They hold no data.
DROP SCHEMA IF EXISTS metrics_public CASCADE;
DROP SCHEMA IF EXISTS metrics CASCADE;
CREATE SCHEMA metrics;
CREATE SCHEMA metrics_public;

-- The hour in Israel a moment falls on, as the local time it starts at: the one place in SQL that
-- names the time zone, which the dashboard's own setting repeats for its range picker. On the night
-- the clocks go back the repeated hour is one hour of the day.
CREATE FUNCTION metrics_public.hour_of(timestamptz) RETURNS timestamp
  LANGUAGE sql STABLE AS $$ SELECT date_trunc('hour', $1 AT TIME ZONE 'Asia/Jerusalem') $$;

-- The day in Israel a moment falls on. It is in the public schema because the public panels call
-- it to turn the chosen range into days.
CREATE FUNCTION metrics_public.day_of(timestamptz) RETURNS date
  LANGUAGE sql STABLE AS $$ SELECT metrics_public.hour_of($1)::date $$;

-- What one bar of a chart over time covers, chosen from the days the range touches so that a
-- chart holds at most about thirty bars: an hour on a range of one day, a day up to a month, a
-- week up to six months, a month up to two years, a quarter beyond.
CREATE FUNCTION metrics_public.bar_unit(first_day date, last_day date) RETURNS text
  LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN last_day = first_day THEN 'hour'
              WHEN last_day - first_day <= 31 THEN 'day'
              WHEN last_day - first_day <= 184 THEN 'week'
              WHEN last_day - first_day <= 731 THEN 'month'
              ELSE 'quarter' END
$$;

-- One row per bar of a chart over the range, a bar with no activity included: its label, and the
-- first and the last hour of the range it covers, so the first and the last bar hold only the
-- range's own days. A week starts on Sunday, as in Israel, and is labelled by that day; an hour is
-- labelled by its time of day.
CREATE FUNCTION metrics_public.bars(range_start timestamptz, range_end timestamptz)
  RETURNS TABLE (starts timestamp, label text, first_hour timestamp, last_hour timestamp)
  LANGUAGE sql STABLE AS $$
  WITH span AS (
    SELECT metrics_public.day_of(range_start) AS first_day,
           metrics_public.day_of(range_end) AS last_day
  ),
  unit AS (
    SELECT first_day, last_day, metrics_public.bar_unit(first_day, last_day) AS unit FROM span
  ),
  first_bar AS (
    SELECT *, CASE unit WHEN 'quarter' THEN interval '3 months'
                        ELSE ('1 ' || unit)::interval END AS step,
           CASE unit WHEN 'week' THEN (first_day - extract(dow FROM first_day)::int)::timestamp
                        ELSE date_trunc(unit, first_day::timestamp) END AS first_start,
           -- Every bar starts on a whole hour, so the last one starts by the range's last hour.
           (last_day + 1)::timestamp - interval '1 hour' AS last_hour
    FROM unit
  )
  SELECT bar,
         to_char(bar, CASE unit WHEN 'hour' THEN 'HH24:00' WHEN 'month' THEN 'YYYY-MM'
                                WHEN 'quarter' THEN 'YYYY "Q"Q' ELSE 'YYYY-MM-DD' END),
         greatest(bar, first_day::timestamp),
         least(bar + step - interval '1 hour', last_hour)
  FROM first_bar, generate_series(first_start, last_hour, step) AS bar
$$;

-- One row per event, without its type or content: who did anything, in which check, and when.
CREATE VIEW metrics.events AS
SELECT check_id, user_id, created_at AS at, metrics_public.day_of(created_at) AS day
FROM public.check_events
WHERE NOT copied;

-- One row per round trip: from a person's message or card answer to the end of the app's
-- response, the turn.status event that starts the handling to the first one that ends it. Each
-- event is numbered with the round trips started up to it on its check, so a round trip's events
-- are one group and every event is read once.
CREATE VIEW metrics.round_trips AS
WITH numbered AS (
  SELECT check_id, seq, type, data, user_id, created_at,
         type = 'turn.status' AND data->>'status' = 'running' AS starts,
         type = 'turn.status' AND data->>'status' = 'idle' AS ends,
         -- The agent stores message.counted right before the running status of a round trip
         -- that involves the AI, and of no other.
         lag(type) OVER (PARTITION BY check_id ORDER BY seq) = 'message.counted' AS after_counted,
         count(*) FILTER (WHERE type = 'turn.status' AND data->>'status' = 'running')
           OVER (PARTITION BY check_id ORDER BY seq) AS trip
  FROM public.check_events
  WHERE NOT copied
),
placed AS (
  -- An event belongs to its round trip up to the trip's first end; what follows it, such as the
  -- next message, belongs to the next round trip.
  SELECT *,
         count(*) FILTER (WHERE ends) OVER (PARTITION BY check_id, trip ORDER BY seq
           ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) = 0 AS inside
  FROM numbered
  WHERE trip > 0
),
grouped AS (
  SELECT check_id, trip, min(user_id) AS user_id,
         min(created_at) FILTER (WHERE starts) AS started,
         min(created_at) FILTER (WHERE ends AND inside) AS ended,
         coalesce(bool_or(after_counted) FILTER (WHERE starts), false) AS marked_ai,
         -- A round trip the agent's process stopped in is failed too: the agent's next start
         -- stores turn.failed for it, so its span up to that start is never a response time.
         coalesce(bool_or(type = 'turn.failed') FILTER (WHERE inside), false) AS failed,
         count(*) FILTER (WHERE inside AND type = 'option.saved'
                          AND data->>'source' = 'example')::integer AS example_options
  FROM placed
  GROUP BY check_id, trip
),
-- The steps of each check's AI conversation that LangGraph recorded from its own loop (input and
-- loop), as opposed to the steps the app's code wrote (update). A loop always starts with an AI
-- call, so a round trip with such a step in its span involved the AI.
ai_steps AS (
  SELECT thread_id AS check_id, (checkpoint->>'ts')::timestamptz AS at
  FROM public.checkpoints
  WHERE checkpoint_ns = '' AND metadata->>'source' IN ('input', 'loop')
),
-- When the agent first stored message.counted, its statement that a round trip involves the AI.
-- Before it, the checkpoints tell instead; on the round trips that carry the marker, the two agree
-- in production's data of 2026-12-06 (18 of 18).
marker AS (
  SELECT min(created_at) AS since FROM public.check_events WHERE type = 'message.counted'
),
spanned AS (
  SELECT grouped.*,
         coalesce(ended, lead(started) OVER (PARTITION BY check_id ORDER BY trip),
                  'infinity'::timestamptz) AS span_end
  FROM grouped
),
stepped AS (
  SELECT spanned.check_id, spanned.trip, bool_or(ai_steps.at IS NOT NULL) AS ran_ai
  FROM spanned
  LEFT JOIN ai_steps ON ai_steps.check_id = spanned.check_id
    AND ai_steps.at BETWEEN spanned.started AND spanned.span_end
  GROUP BY spanned.check_id, spanned.trip
),
decided AS (
  SELECT spanned.*,
         CASE WHEN marker.since IS NOT NULL AND spanned.started >= marker.since
              THEN spanned.marked_ai ELSE stepped.ran_ai END AS uses_ai
  FROM spanned
  JOIN stepped USING (check_id, trip)
  CROSS JOIN marker
)
SELECT check_id, user_id, started, metrics_public.day_of(started) AS day,
       metrics_public.hour_of(started) AS hour, ended,
       uses_ai, failed,
       CASE WHEN uses_ai AND NOT failed
            THEN round(extract(epoch FROM ended - started)::numeric, 3) END AS response_seconds,
       example_options
FROM decided;

-- One row per check: the steps it has, and for a check with no recommendation over a real offer,
-- the latest step it stopped at. A check cloned in the app is a check like any other. It opens
-- when it is cloned, which the check.cloned event its source keeps tells, so that event is read
-- as the clone's, and it has the steps its copied events hold. A check with copied events alone
-- and no such event is not listed. A mortgage folder, marked by its mortgage.folder event, copied
-- or not, is not listed either: it holds no loan, so none of the steps apply to it. An offer
-- awaits its lender while the latest event naming its id is offer.awaiting: a later
-- offer.settled or offer.dropped ends the wait. A check with a rolling.set event is labelled
-- rolling: that event's plan gives its loans and their term, and its own recommendation event is
-- stored only over a real offer.
CREATE VIEW metrics.checks AS
WITH placed AS (
  SELECT *, CASE WHEN type = 'check.cloned' THEN data->>'clone_id' ELSE check_id END AS subject
  FROM public.check_events
),
steps AS (
  SELECT subject AS check_id,
         min(user_id) FILTER (WHERE NOT copied) AS user_id,
         min(created_at) FILTER (WHERE NOT copied) AS opened,
         max(created_at) FILTER (WHERE NOT copied) AS last_event,
         bool_or(type = 'rolling.set') AS rolling,
         bool_or(type IN ('loan.set', 'rolling.set')) AS has_loan,
         bool_or(type IN ('term.set', 'rolling.set')) AS has_term,
         bool_or(type = 'offer.awaiting'
                 OR (type = 'option.saved' AND data->>'source' = 'offer')) AS has_offer,
         bool_or(type = 'rolling.recommended'
                 OR (type = 'recommendation.presented'
                     AND 'offer' IN (data->'preferred'->>'source',
                                     data->'alternative'->>'source')))
           AS has_recommendation,
         bool_or(type = 'scenario.shown') AS has_simulation,
         bool_or(type = 'mortgage.folder') AS folder
  FROM placed
  GROUP BY subject
),
offer_states AS (
  SELECT DISTINCT ON (subject, data->>'awaiting_id') subject, type
  FROM placed
  WHERE type IN ('offer.awaiting', 'offer.settled', 'offer.dropped')
  ORDER BY subject, data->>'awaiting_id', seq DESC
),
awaiting AS (
  SELECT DISTINCT subject AS check_id FROM offer_states WHERE type = 'offer.awaiting'
)
SELECT check_id, user_id, opened, metrics_public.day_of(opened) AS day,
       metrics_public.hour_of(opened) AS hour,
       last_event, rolling, has_loan, has_term, has_offer, has_recommendation,
       awaiting.check_id IS NOT NULL AS has_awaiting_offer, has_simulation,
       CASE WHEN has_recommendation THEN NULL
            WHEN has_offer THEN 'offer'
            WHEN has_term THEN 'term'
            WHEN has_loan THEN 'loan'
            ELSE 'opened' END AS stopped_at
FROM steps LEFT JOIN awaiting USING (check_id)
WHERE opened IS NOT NULL AND NOT folder;

CREATE VIEW metrics.people AS
SELECT user_id, min(created_at) AS first_event,
       metrics_public.day_of(min(created_at)) AS first_day
FROM public.check_events
WHERE NOT copied
GROUP BY user_id;

-- One row per answered model call: when it was made, what it was for and the dollars it cost.
-- Only the administrator's dashboard reads it; the public sees no spend.
CREATE VIEW metrics.model_calls AS
SELECT metrics_public.day_of(created_at) AS day, metrics_public.hour_of(created_at) AS hour, kind,
       cost
FROM public.model_calls;

-- What the spend alert reads (metrics/provisioning/alerting/cost-alerts.yaml): one row while the
-- model's total spend passed a further multiple of step dollars since the start of the clock hour
-- before as_of, and none otherwise. The row names the multiple passed, as text because the alert
-- takes it as a label, with the total spend, the month's and the day's.
CREATE FUNCTION metrics.cost_step_passed(step numeric, as_of timestamptz)
  RETURNS TABLE (passed_usd text, total float8, month float8, today float8)
  LANGUAGE sql STABLE AS $$
  SELECT trim_scale(steps * step)::text, all_time::float8, this_month::float8, this_day::float8
  FROM (SELECT sum(cost) AS all_time,
               floor(sum(cost) / step) AS steps,
               floor(coalesce(sum(cost) FILTER (
                 WHERE hour < metrics_public.hour_of(as_of - interval '1 hour')), 0) / step)
                 AS steps_before,
               coalesce(sum(cost) FILTER (
                 WHERE day >= date_trunc('month', metrics_public.day_of(as_of))), 0) AS this_month,
               coalesce(sum(cost) FILTER (WHERE day = metrics_public.day_of(as_of)), 0) AS this_day
        FROM metrics.model_calls) spend
  WHERE steps > steps_before
$$;

-- What the response time alert reads (metrics/provisioning/alerting/latency-alerts.yaml): the
-- average response time of the AI round trips that ended with an answer in the minutes up to
-- as_of, and how many they were; no row when they were fewer than min_responses, so one slow
-- answer is not an average.
CREATE FUNCTION metrics.recent_response_average(minutes int, min_responses int, as_of timestamptz)
  RETURNS TABLE (average float8, responses int)
  LANGUAGE sql STABLE AS $$
  SELECT avg(response_seconds)::float8, count(*)::int
  FROM metrics.round_trips
  WHERE response_seconds IS NOT NULL
    AND ended > as_of - make_interval(mins => minutes) AND ended <= as_of
  HAVING count(*) >= min_responses
$$;

-- The totals of an hour: of the checks opened in it, how many have each step, an offer awaiting
-- its lender or a simulation, and of the round trips started in it, how many involved the AI, how
-- many did not, and how many asked for examples. The day it falls on lets a panel pick whole days.
CREATE VIEW metrics_public.hours AS
WITH opened AS (
  SELECT hour, count(*) AS checks_opened,
         count(*) FILTER (WHERE has_loan) AS with_loan,
         count(*) FILTER (WHERE has_term) AS with_term,
         count(*) FILTER (WHERE has_offer) AS with_offer,
         count(*) FILTER (WHERE has_recommendation) AS with_recommendation,
         count(*) FILTER (WHERE has_awaiting_offer) AS with_awaiting_offer,
         count(*) FILTER (WHERE has_simulation) AS with_simulation
  FROM metrics.checks
  GROUP BY hour
),
sent AS (
  SELECT hour, count(*) AS round_trips,
         count(*) FILTER (WHERE uses_ai) AS ai_round_trips,
         count(*) FILTER (WHERE NOT uses_ai) AS non_ai_round_trips,
         count(*) FILTER (WHERE example_options > 0) AS examples_requested
  FROM metrics.round_trips
  GROUP BY hour
)
SELECT hour::date AS day, hour,
       coalesce(checks_opened, 0) AS checks_opened,
       coalesce(with_loan, 0) AS with_loan,
       coalesce(with_term, 0) AS with_term,
       coalesce(with_offer, 0) AS with_offer,
       coalesce(with_recommendation, 0) AS with_recommendation,
       coalesce(with_awaiting_offer, 0) AS with_awaiting_offer,
       coalesce(with_simulation, 0) AS with_simulation,
       coalesce(round_trips, 0) AS round_trips,
       coalesce(ai_round_trips, 0) AS ai_round_trips,
       coalesce(non_ai_round_trips, 0) AS non_ai_round_trips,
       coalesce(examples_requested, 0) AS examples_requested
FROM opened FULL JOIN sent USING (hour);

-- One row per AI round trip that ended with an answer, with its day, hour and response time and
-- nothing else: a median over a range cannot be built from the hours' medians.
CREATE VIEW metrics_public.response_times AS
SELECT day, hour, response_seconds
FROM metrics.round_trips
WHERE response_seconds IS NOT NULL;

DO $$
DECLARE
  role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['metrics_reader', 'metrics_guest'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('CREATE ROLE %I LOGIN', role_name);
    END IF;
  END LOOP;
END
$$;

-- Any query a dashboard or an alert rule sends runs as one of these roles, the public's included,
-- so a slow query ends after five seconds and a role holds at most five of the database's
-- connections. Each data source opens at most four.
ALTER ROLE metrics_reader CONNECTION LIMIT 5;
ALTER ROLE metrics_reader SET statement_timeout = '5s';
ALTER ROLE metrics_guest CONNECTION LIMIT 5;
ALTER ROLE metrics_guest SET statement_timeout = '5s';

GRANT USAGE ON SCHEMA metrics TO metrics_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA metrics TO metrics_reader;
GRANT USAGE ON SCHEMA metrics_public TO metrics_reader, metrics_guest;
GRANT SELECT ON ALL TABLES IN SCHEMA metrics_public TO metrics_reader, metrics_guest;

COMMIT;
