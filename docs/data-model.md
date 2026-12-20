# Data model

This document details the storage that [Architecture](architecture.md#storage) summarizes: every
table of the agent's Postgres, its keys and what it holds, the metrics views, the engine's market
data file and what the page keeps in the browser.

## Postgres

One Postgres holds the agent's tables (checks, candidate loans, awaiting offers, recommendations,
the event log and the times kept from deleted checks) and the LangGraph checkpoint tables
([ADR 0004](adr/0004-one-postgres-for-records-and-checkpoints.md)). The `migrate` service applies
both before the agent starts ([Workers' responsibilities and flows](workers.md#migrate)). A check
row holds the loan, the confirmed term, the ceiling with its source, the two finances figures,
and whether it is a mortgage folder, with the bank its tracks come from; there is no per-person
record.

Checks and events carry the Google account's `sub` as their `user_id`; options, awaiting offers
and recommendations belong to a check. An `awaiting_offers` row, keyed by its check and its own
id, holds the lender and, as JSON, what the lender quoted (amount, term, stated number, payment),
the type words, the readings with the likely one, and the prime they were priced at; a later save
of the same offer replaces the row and keeps its first time, so the list keeps its order. A clone
copies its source's awaiting offers with its options and recommendation, and
`scripts/tools/sql/reset-people.sql` deletes them with the person's checks.
`./scripts/tools/sql-helper.sh --counts` lists the tables with their row counts.

Each table, with its primary key and its index:

- `checks` (`id`; `user_id`) — the check's loan (its purpose, its amount and whether it is a track
  of a mortgage), term, ceiling with its source, finances, when it was archived, `folder`, which
  marks a mortgage folder, a check that holds no loan, `folder_lender`, the one bank its tracks
  come from, null until a loaded track names one, and `folder_id`, the folder a loaded track's
  check belongs to (indexed, no foreign key); a clone keeps the first two and stands outside any
  folder, and a copy `sql-helper.sh --clone` makes keeps all three, each track under the copy of
  its folder.
- `candidate_loans` (`check_id`, `id`; `check_id`) — one priced track of a check, a real offer
  or an example, which the code calls an option: its loan, source, lender, offer date, longest
  term, the engine's figures (for a fixed mortgage track whose rate changes, with what is paid up
  to the change and the balance then) and `existing`, which marks the person's existing loan.
- `awaiting_offers` (`check_id`, `id`) — an offer waiting for its lender's answer, with the
  longest term its lender allows (null for a fixed term), which the offer saved from the answer
  keeps.
- `recommendations` (`check_id`) — the check's recommendation, one per check.
- `check_events` (`check_id`, `seq`; `user_id`, `type`, `created_at`) — the check's append-only
  event log ([Events](architecture/agent.md#events)); `copied` marks an event a clone copied from
  its source, which the turn cap does not count again.
- `deleted_event_times` (`id`; `user_id`, `type`, `created_at`) — the times of a deleted check's
  counted messages (`message.counted`), kept only while the turn cap's window still counts them
  ([Turns and the turn cap](architecture/agent.md#turns-and-the-turn-cap)).
- `model_calls` (`id`; `created_at`) — one answered call of the AI model: its check and person,
  its kind (a turn, a follow-up, a retry turn), the model, the tokens billed at each rate with the
  reasoning tokens among them, its seconds and its dollars. It names the check and the person
  without a foreign key, so deleting the check or resetting the person keeps the spend. It is the
  one record of the model's cost: `docker-helper.sh --costs` and the dashboard read it.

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
