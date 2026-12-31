# Data model

This document details the storage that [Architecture](architecture.md#storage) summarizes: every
table of the agent's Postgres, its keys and what it holds, the metrics views, the engine's market
data file and what the page keeps in the browser.

## Postgres

One Postgres holds the agent's tables (checks, candidate loans, awaiting offers, recommendations,
rolling plans, mortgage plans with their tracks, the event log and the times kept from deleted
checks) and the LangGraph checkpoint tables
([ADR 0004](adr/0004-one-postgres-for-records-and-checkpoints.md)). The `migrate` service applies
both before the agent starts ([Workers' responsibilities and flows](workers.md#migrate)). A check
row holds only what every kind of check has; what one kind holds is in that kind's table, and the
rows a check has tell its kind ([ADR 0021](adr/0021-a-table-per-kind-of-check.md)). The one
per-person record is `person_finances`, the person's two monthly figures, which all their checks
share.

Checks and events carry the Google account's `sub` as their `user_id`; options, awaiting offers,
recommendations, plans and tracks belong to a check. An `awaiting_offers` row, keyed by its check
and its own id, holds the lender and, as JSON, what the lender quoted (amount, term, stated
number, payment), the type words, the readings with the likely one, and the prime they were
priced at; a later save of the same offer replaces the row and keeps its first time, so the list
keeps its order. A clone
copies its source's awaiting offers with its options and recommendation, and
`scripts/tools/sql/reset-people.sql` deletes them with the person's checks.
`./scripts/tools/sql-helper.sh --counts` lists the tables with their row counts.

Each table, with its primary key and its index:

- `person_finances` (`user_id`) — the person's net fixed income and fixed expenses, ₪ a month,
  each null until told; one row per person who told a figure. A check's ceiling derived from them
  stays as it was derived when the figures change later.
- `checks` (`id`; `user_id`) — what every check has: its person, when it was made and when it was
  archived. A check with a `mortgage_folders` row is a mortgage folder; one with a `mortgage_tracks`
  row is a track; one with a `rolling_checks` row is a rolling check; one whose `loan_checks` row
  holds a loan is a loan's check; any other is new.
- `loan_checks` (`check_id`) — what a check holds of one loan: the loan (its purpose, its amount
  and whether it is a track of a mortgage), the term, and the ceiling with its source. A loan's
  check and a track's check each have a row; a new check gets one, with no loan, when its
  ceiling is set. The row is deleted with its check.
- `rolling_checks` (`check_id`) — the plan of a rolling check, one purchase financed by a regular
  loan and a balloon: `price`, `own_capital`, `sale_price` and `months`, the goal (`purpose`, null
  when not given), and the ceiling on the two payments together with its source. The amounts of the
  two loans are derived ([domain rules](domain-rules.md#a-rolling-check)) and not stored. Such a
  check has no `loan_checks` row: a ceiling it held when new moves here. The row is deleted with its
  check.
- `mortgage_folders` (`check_id`) — a mortgage folder, a check that holds no loan, with `lender`,
  the one bank its tracks come from, null until a loaded track names one. The row is deleted
  with its check. A clone of a folder is a folder, a clone of a track stands outside any folder,
  and a copy `sql-helper.sh --clone` makes keeps every kind, each track under the copy of its
  folder.
- `candidate_loans` (`check_id`, `id`; `check_id`) — one priced track of a check, a real offer
  or an example, which the code calls an option: its loan, source, lender, offer date, longest
  term, the engine's figures (for a fixed mortgage track whose rate changes, with what is paid up
  to the change and the balance then) and `existing`, which marks the person's existing loan.
- `awaiting_offers` (`check_id`, `id`) — an offer waiting for its lender's answer, with the
  longest term its lender allows (null for a fixed term), which the offer saved from the answer
  keeps.
- `recommendations` (`check_id`) — the recommendation of a check of one loan, one per check.
- `rolling_recommendations` (`check_id`) — a rolling check's one recommendation, as JSON: for each
  part the preferred option, the alternative and the person's own pick, by option id, with the
  ceiling, the two payments summed, the parts an example stands for and the reasoning. A save of an
  option, a removed option and a changed plan delete the row until code recommends again, as does
  deleting the check. A reset of the person deletes both rolling tables' rows, and
  `sql-helper.sh --clone` copies them under new ids; the page clones no rolling check.
- `taken_loans` (`check_id`) — the loan the person reported taking on one of the check's offers,
  one per check: `offer_id`, the offer it was taken on, which stays in `candidate_loans` as its
  lender quoted it; `started_on`, null while the report awaits the person's confirmation; and, as
  JSON, the lender, the loan as approved, its figures, the balance left after each monthly payment,
  whether the approved terms differ from the offer's, and the day the money was received, null
  when the person gave none. Taking the report back deletes the row,
  as does deleting the check. A reset of the person deletes it, and `sql-helper.sh --clone` copies
  it under the new ids; a clone the page makes starts with none.
- `mortgage_plans` (`id`; unique `folder_id`) — the one plan a mortgage folder holds, made by the
  first load of tracks into it and replaced by a load into a folder left with no track: its
  `state` (`planned` from the plan form at the market's averages, `offered` from the form with a
  bank's offer, `held` for a mortgage loaded from a payoff statement), what the form planned
  with (`amount`, `payment_ceiling`, `term_months`; null when held, except a `payment_ceiling`
  the person stated in the folder's chat, which replaces the form's in a plan of any state, or
  that migration 0020 took from a ceiling stated on the folder's check) and the offer's three rates
  (`offer_fixed_rate`, `offer_prime_margin`, `offer_linked_rate`; set together when offered). A
  later load into the folder joins the plan and leaves these as they are. Deleting the folder
  deletes its plan.
- `mortgage_tracks` (`check_id`; `plan_id`, unique `plan_id` with `position`) — a track of a
  plan, keyed by the check that holds its loan, its figures (in that check's `candidate_loans`
  row) and its chat: its `name` as the bank gives it, null when the person's text left it out,
  and its `position`, which orders the folder's tracks in the checks list and for the agent. A
  load places its tracks after those the plan holds, by the number each name ends with, a name
  with none last. Deleting a track's check deletes its row and leaves the other positions, so
  positions may skip. `sql-helper.sh --clone` copies both tables under new ids, and a reset
  deletes them; a check cloned on the page is no folder's track and copies neither.
- `check_events` (`check_id`, `seq`; `user_id`, `type`, `created_at`) — the check's append-only
  event log ([Events](architecture/agent.md#events)); `copied` marks an event a clone copied from
  its source, which the turn cap does not count again.
- `deleted_event_times` (`id`; `user_id`, `type`, `created_at`) — the times of a deleted check's
  counted messages (`message.counted`), kept only while the turn cap's window still counts them
  ([Turns and the turn cap](architecture/agent.md#turns-and-the-turn-cap)).
- `model_calls` (`id`; `created_at`) — one answered call of the AI model: its check and person,
  its kind (a turn, a follow-up, a retry turn, a statement), the model, the tokens billed at each
  rate with the reasoning tokens among them, its seconds and its dollars. It names the check and
  the person without a foreign key, so deleting the check or resetting the person keeps the
  spend. It is the one record of the model's cost: `docker-helper.sh --costs` and the dashboard
  read it.

- `reminders_sent` (`kind`) — the day the admins were last emailed each kind of reminder; the one
  kind is `prime_average` ([Workers](workers.md#remind_admins)).

The metrics dashboard reads two schemas of regular views over `check_events`, `model_calls` and
LangGraph's `checkpoints`, which store nothing and are created by its deploy, not by the
migration: `metrics` (per round trip, per check, per person, the model's calls, read by the role
`metrics_reader`) and `metrics_public` (totals per hour and each AI round trip's response time,
read by `metrics_reader` and `metrics_guest`). Neither role reads any table.
[Metrics](metrics.md#the-views) lists the views.

## Market data

The engine's market data is one JSON file, `/data/market.json` in the engine's `engine-data`
volume; [Market data](market-data.md#storage) has its format and how a save replaces it.

## The page

The page keeps only browser conveniences: the sign-in nonce in the tab's `sessionStorage`, and in
`localStorage` the recommendation card's width and the count of the landing page's visits, which
decides how long its demo link flashes.
