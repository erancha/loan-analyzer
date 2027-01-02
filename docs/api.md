# API endpoints

This document details every route behind the entry points that
[Architecture](architecture.md#the-parts) summarizes: who may call it, what it takes and answers,
and its limits. The page reaches the `agent` service over an HTTP API and an event stream; the
agent reaches the `engine` service over MCP. The turns a route starts run as workers
([Workers' responsibilities and flows](workers.md)).

## Agent HTTP API (`agent` service)

FastAPI in `backend/src/loan_agent/platform/` (`app.py` and the routers under `api/`). Every
route under `/api/checks`, and `GET /api/account-data`, needs the session cookie that
`POST /api/auth/session` sets, and acts only on the signed-in person's checks;
[Sign-in](sign-in.md#how-it-works) has the cookie's lifetime and the 401 that ends it. The check
routes share their errors: 404 for a check, or an awaiting offer, the person does not hold; 409
while the check runs a turn, on an archived check, for a restore of a check that is open, for a
folder of a check that holds a loan or a message of the person's other than those that built a
rolling plan in the chat, for an opening on a folder or a rolling check, for a rolling plan on a
check that is no longer new, for a term, a term ceiling or a clone of a rolling check, and for a
term, a ceiling or an offer saved on a mortgage's track, which changes in its folder alone;
422 naming the figure, or what the engine or a tool refused; 429 over the message cap, with the
time of the next allowed message in the body and in `Retry-After`
([Turns and the turn cap](architecture/agent.md#turns-and-the-turn-cap)).

### Sign-in

- `GET /api/auth/config` — the public Google client id, for the page; no cookie needed.
- `POST /api/auth/session` — takes the Google ID token as `credential`, verifies it and sets
  the session cookie; answers the person as `GET /api/auth/me` does.
- `GET /api/auth/me` — the signed-in person: id, email, name and `messages`, their standing
  against the message cap (`limit`, `left`, and `next_free`, the time the next message frees,
  null while none is used). The page asks again after each send, so the count it shows is the
  one a send is refused on.
- `DELETE /api/auth/session` — signs out by clearing the cookie (204).

### Checks

- `POST /api/checks` — creates an empty check and answers its id (201).
- `GET /api/account-data` — what the page loads for a signed-in person, in one answer: `finances`,
  the person's two monthly figures, the same in each of their checks; `checks`, the
  person's live checks, newest first; `archived_count`, how many archived checks the person
  holds; and `market_rates`, the same for every check: the engine's
  latest average bank rate on consumer loans (`average`), the rate over which a rate is above it
  (`above_from`), and the examples the offer form's empty rate boxes show: the average rounded down
  to half a percent (`fixed_example`), and the average less today's prime, rounded down the same way
  and half a percent at least (`prime_margin_example`). `mortgage_market_rates` holds the same four
  for a mortgage check, from the average rate on new housing loans at a fixed unlinked rate.
  `mortgage_plan_rates` holds the averages a folder's plan form hints at in a bank's offer: the
  fixed unlinked rate (`fixed_rate`), the CPI-linked rate (`linked_rate`), and the entered average
  margin over prime (`prime_margin`, null while none is entered).
  Each of `checks` has the shape of its kind, which its `kind` names, and every kind has `id`,
  `created_at`, `archived` and `messages`, the times of the person's first message and of the
  latest message (null before the first):
  - `new`, a check with no loan yet: `has_finances`, whether it holds a ceiling or the person
    told a finances figure.
  - `loan`, a check of a loan the person opened: `has_finances`, its `loan`, `term_months`, its
    latest `recommendation` (with whether it names only examples and whether it ranks more than
    one option) and `awaiting_offers`.
  - `track`, the check of a track loaded in a mortgage folder: all of `loan`'s, with `folder_id`,
    its folder, and `track`, the track's `name` as the bank gives it (null when it has none), its
    `position` among its folder's tracks, its rate kind (`fixed`, `prime` or `changing`), rate
    today, CPI linkage, first month's payment and `total_paid`, everything it repays with its
    interest (`track` is null when its stored figures hold no price); and
    `recommends_plan_only`, whether its recommendation names only the track itself in a plan
    priced at the market's averages, which no bank offered.
  - `rolling`, a check of one purchase financed by a regular loan and a balloon: `has_finances`;
    `purpose`, its goal or null; its `plan`, the figures the person gave (`price`, `own_capital`,
    `sale_price`, `months`), the amount of each loan (`regular`, `balloon`) and what the two
    borrow together (`borrowed`); its latest `recommendation`, null until a part has a real offer;
    `compares_options`, whether a part has more than one offer; and `awaiting_offers`, each with
    the `part` it is for, `regular` or `balloon`. The recommendation has, under `regular` and
    `balloon`, the part's `preferred_option_id` and `alternative_option_id` (null where the part
    has none), and then `payment_together`, the two highest monthly payments summed,
    `payment_ceiling`, `checked` (whether there was a ceiling to test the sum against),
    `above_ceiling`, and `example_parts`, the parts whose payment in the sum is an example's.
  - `folder`, a mortgage folder, which holds no loan: `lender`, the bank its tracks come from
    (null until one is named), and `totals`, what the tracks listed with it owe (`balance`), pay
    in their first month (`first_payment`) and repay together (`total_paid`), each the sum of
    the tracks' exact amounts (null for a folder with no track). A live folder totals its open
    tracks, and an archived folder its archived ones.
- `GET /api/archived-checks` — the person's archived checks, newest first, each as in `checks`
  above. The page asks for them when it shows them (the archived group unfolded, an archived check
  opened, or no live check), so its load does not pay for checks kept folded away.
- `GET /api/checks/{check_id}` — one check in the shape of its `kind`: a `new` check with its
  ceiling and the person's finances; a `loan` or a `track` with those and its loan, term,
  options and recommendation, a `track` also with its `folder_id`; a `rolling` check with its
  ceiling, the person's finances, its plan, purpose, awaiting offers, the options of both parts
  and its recommendation, with the `reasoning`; a `folder` with its `lender`.
  Every kind has `id`, `created_at` and `archived`. 404 for a deleted or unknown check.
- `POST /api/checks/{check_id}/clone` — copies an idle check, its conversation and all it
  produced into a new check, and answers the copy's id (201). 409 for a rolling check, which is
  not cloned.
- `POST /api/checks/{check_id}/archive` — closes an idle check (204). A mortgage folder closes
  with the open checks of its tracks, and is refused (409) while one of them runs a turn.
- `POST /api/checks/{check_id}/restore` — reopens an archived check (204). A mortgage folder
  reopens with the tracks closed with it; a track archived on its own stays archived.
- `POST /api/checks/{check_id}/folder` — makes an idle, open check with no loan and no message of
  the person's, but for those that built a rolling plan in the chat, a mortgage folder, which holds
  no loan, and stores `mortgage.folder` (204).
- `DELETE /api/checks/{check_id}` — removes an idle check, its conversation and all it produced
  (204); [Turns and the turn cap](architecture/agent.md#turns-and-the-turn-cap) has the order.
- `PUT /api/checks/{check_id}/finances` — replaces the person's figures the body names (net fixed
  income, fixed expenses) and answers the check, with this check's ceiling derived once both are
  known; the person's other checks keep their ceilings.
- `PUT /api/checks/{check_id}/term` — the term confirmed on the term card, 6 to 120 months (1 to
  360 for a mortgage), with a ceiling typed beside it (204). 409 for a rolling check, whose
  loans run for its plan's years.
- `PUT /api/checks/{check_id}/awaiting-offers/{awaiting_id}` — the reading the person confirms
  on an awaiting offer's card, saved as their offer (204).
- `PUT /api/checks/{check_id}/awaiting-offers/{awaiting_id}/amount` — the lender's answer to an
  offer whose quote does not cover the check's loan amount and term, in a rolling check its part's
  amount and the plan's months: `covers`, with the chosen `reading` (204).

### Messages and cards

Each of these takes the line the person sends as `text`, stores it and answers 202; the reply
arrives on the event stream. Only a message, and a term confirmation or a term ceiling on a check
that holds an option or an awaiting offer, reach the model, and only those count under the cap;
[Tools](architecture/agent.md#tools) has what each does.

- `POST /api/checks/{check_id}/messages` — a message the model answers: `text` the person typed, or
  `offer` from the offer form (`line`, `lender`, `tracks` of `rate_kind`, `rate` and `cpi_linked`,
  `max_term_months`, `method`, which repays every track: `spitzer`, `equal_principal`, or `balloon`,
  the interest alone each month and the whole loan at the end; and optionally `grace_months`, 0 by
  default, the months at the start that pay the interest alone, fewer than the term the offer is
  priced at and 0 with `balloon`), never both. An offer is saved before its line is stored, so the
  model starts from presenting the recommendation, and the save's events follow the line in the
  check's events, so the card of an offer that waits for its lender shows under the person's
  message; 422 with the reason when it cannot be saved. In a rolling check `balloon` makes it an
  offer for the balloon and any other method one for the regular loan, priced at that part's
  amount.
- `POST /api/checks/{check_id}/opening` — the opening card's `amount`, `mortgage` (whether the
  loan is a track of a mortgage) and `purpose` (the loan's goal, up to 12 characters, or null when
  the person typed none), saved as the loan before the line is stored; a mortgage folder and a
  rolling check refuse it.
- `POST /api/checks/{check_id}/rolling` — the opening card's plan of a rolling check, one purchase
  financed by a regular loan and a balloon: `price`, `own_capital` and `sale_price` (the expected
  price at the end), all in ₪ and above 0, `years` (1 to 7) and `purpose` as in the opening. The
  regular loan is the price less the sale price, the balloon the sale price less the own capital,
  and each is 10,000 to 10,000,000 ₪. The plan and an example for each loan are saved
  before the line is stored, and a fixed reply follows with no model call. 409 for a check that
  already holds a loan, is a folder or holds a plan; 422 for amounts that make no plan, with the
  reason in `detail` and the field at fault in `field`, and, with the reason, when the engine
  refuses an example, which leaves the check new.
- `POST /api/checks/{check_id}/rolling-chat` — the opening card's request to build that plan in the
  chat, as `text`: the check is marked as collecting the plan's four figures, and a fixed reply asks
  for the first one with no model call. The messages after it are ordinary ones, counted, which the
  model answers until it opens the plan, or a regular loan in its place. 409 for a check that
  already holds a loan, a plan or a message, or is a folder.
- `POST /api/checks/{check_id}/prime-average` — admins only (`ADMIN_EMAILS`): the `margin`, in
  percentage points over prime, and the `month`, its first day, of the average margin on mortgage
  prime tracks, entered on the form an admin's request shows. The engine records them and a fixed
  reply names the margin recorded and the one it replaces, with no model call; 403 for anyone
  else, 422 with the reason for a figure the engine refuses.
- `POST /api/checks/{check_id}/mortgage-plan` — the plan form of an empty mortgage folder: `amount`,
  `prime_share` (percent of the amount at a prime rate, 0 to 66.66, two decimals at most) and
  exactly one of `term_months` (1 to 360) and `payment_ceiling` (the first payment of all
  tracks together stays within it), and optionally a bank's `offer`: its `lender` (1 to 40
  characters, not blank),
  `fixed_rate` and `linked_rate` (0 to 30) and `prime_margin` (−1.5 to 20, negative under prime),
  two decimals at most. The engine plans the tracks, at the offer's rates when there is one ([domain
  rules](domain-rules.md#a-planned-mortgage)); the plan is stored as the person's message, one
  line of figures per track, and its tracks load as checks of their own with no model call (an
  offer's are then compared with the market's averages as a table in the conversation),
  uncounted, followed by `mortgage.planned`, what the plan asked for, the offer included. With an
  offer, the text and the folder's lender name that bank. Answers 202; 409 for a check that is no
  folder or a folder that holds a track; 422 for a body outside those ranges and, with the reason,
  for a plan the engine refuses, such as one with a track under 1,000 ₪; otherwise the errors of a
  message.
- `POST /api/checks/{check_id}/statement` — the person's payoff statement from their bank, a PDF as
  the request's body, 5 MB at most and 40 pages at most, in an empty mortgage folder or in a check
  with no loan and no message but those that built a rolling plan in the chat, which becomes a
  folder. The file's text is read by a model call of its own
  ([agent](architecture/agent.md#turns-and-the-turn-cap)), counted as a message; the tracks read
  follow on the event stream as `statement.read` and wait for the person's confirmation, and the
  file is not kept. The page's sample statement is read from a stored reading, with no model call,
  and is not counted. Answers 202; 413 for a larger body; 422 with `reason` for a file with no text
  to read (`not_pdf`, `protected`, `no_text`, `too_long`); 409 for a check that holds a loan, a
  rolling plan, a track or any other message; otherwise the errors of a message.
- `PUT /api/checks/{check_id}/statement` — the tracks of the statement last read, as the person
  corrected them on its card: `{tracks}`, every track the card still holds, each with `name`,
  `rate_kind` (`fixed`, `prime` or `changing`), `rate` (for a prime track, the margin),
  `cpi_linked`, `amount`, `end` and `next_change` (months as `YYYY-MM`), `linkage`,
  `next_payment`, `payoff` and `edited`; from 1 to 12 tracks. The corrected tracks follow on the
  event stream as a `statement.read` with `revised` true, each track's payment checked again; no
  turn runs and no message is counted. Answers 204; 409 for a check with no read statement or a
  folder that holds a track; 422 for a body the card could not have sent.
- `POST /api/checks/{check_id}/statement-confirmation` — the person's confirmation of the tracks
  last read from their statement, with no body: the tracks load as checks of their own with no
  model call, uncounted, under the bank the statement names, their text stored as the person's
  message. Answers 202; 409 for a check with no read statement or a folder that holds a track;
  otherwise the errors of a message.
- `POST /api/checks/{check_id}/term-ceiling` — a `payment_ceiling` typed on the term card, which
  decides the term: the card for it is shown and its term saved, then the offer form follows, or,
  on a check that holds an option or an awaiting offer, a model turn. 409 for a rolling check.
- `POST /api/checks/{check_id}/term-confirmation` — the line of a term saved through the term
  route above; a check with no option and no awaiting offer gets the offer form, after the card
  of a term the person typed, and any other a model turn. 409 for a rolling check.
- `POST /api/checks/{check_id}/offer-sample` — the offer chip, answered with the offer form.
- `POST /api/checks/{check_id}/unanswered` — a line nothing answers (a skip of the ceiling
  question or of the term card, the offer form's "אין לי עדיין הצעה" or "ביטול"), stored as the
  person's message with no model call and no reply; the model never reads it.
- `POST /api/checks/{check_id}/market-sample` — the market-data sample, answered from the
  engine's data.
- `POST /api/checks/{check_id}/methods-question` — the question on how שפיצר and קרן שווה
  differ, from the link an option's card offers or typed as given, answered with one fixed text.
- `POST /api/checks/{check_id}/schedule` — a click on an option's total in the comparison table,
  with its `option_id`: answered with the option's month-by-month repayment schedule, built from
  the simulation its total was saved with, so no engine call either; the offer a confirmed loan
  was taken on answers with that loan's schedule. 422 for an option the check does not hold.
- `POST /api/checks/{check_id}/taken` — the confirmation of the loan the person reported taking,
  from the card that shows it, with `started_on`, the day of the loan's first payment, and
  optionally `paid_out_on`, the earlier day the money was received: the loan becomes the check's
  taken loan, priced with its first period counted in the days between the two when both are
  given, and the answer is one fixed line with the first payment, the months left and the
  balance, with no model call. The day may be ahead, for a loan signed before it starts. 404 when
  no report awaits confirmation; 422 for a `paid_out_on` that is not before `started_on` or is
  more than 92 days before it.
- `DELETE /api/checks/{check_id}/taken` — takes back the check's report of a taken loan,
  confirmed or awaiting confirmation, so the check compares its offers again; it starts no turn.
  404 when the check holds no report; 409 while a turn runs, and once every payment of a
  confirmed loan fell due.

### Event stream

- `GET /api/checks/{check_id}/events` — the check's event log replayed, then live events, as
  server-sent events; `Last-Event-ID` resumes after a stored event
  ([Events](architecture/agent.md#events)).

### Probes and the page

- `GET /health` — answers while the process runs.
- `GET /ready` — also needs the database to answer; 503 when it does not.

The built page is served at `/`, behind every route above
([Serving](architecture/page.md#serving)).

## Loan engine MCP server (`engine` service)

The engine serves Streamable HTTP at `/mcp`, stateless, with JSON responses. The agent is its
only caller, with the bearer token `ENGINE_BEARER_TOKEN`; the Host header allow-list
(`ENGINE_ALLOWED_HOSTS`) must name every Host value the engine answers. MCP Inspector calls the
same tools ([Try the engine with MCP Inspector](development.md#try-the-engine-with-mcp-inspector)).

- `simulate_loan` — a short text summary for the model; the full result, schedule included, as
  structured content. Every track borrows from 1,000 ₪ to 10,000,000 ₪. A loan with a track
  marked `mortgage` owes from 1,000 ₪ in all, and such a track may run 1 to 360 months and gets
  no historical window; a consumer loan's tracks run 6 to 120 months and owe from 10,000 ₪ in all.
  No loan owes more than 10,000,000 ₪ in all. Each
  track carries the published average its rate is shown beside (`average_rate`,
  `average_rate_month`) and how the rate stands against it (`against_average`). A fixed mortgage
  track whose rate changes after some months (`rate_changes_after_months`, below its term) gets
  no average; its `until_change` holds those months, what is paid over them and the balance left
  then ([A rate that changes](domain-rules.md#a-rate-that-changes)). A track that names the days
  from its payout to its first payment (`first_period_days`, 1 to 92) charges month 1's interest
  for those days ([A first period counted in
  days](domain-rules.md#a-first-period-counted-in-days)).
- `simulate_scenario` — a loan priced on a scenario the person named (a yearly CPI rise and a
  yearly prime rise, each given as a figure or as the average of the last N years, either one
  defaulting to today's assumption): today's payment, the highest payment and the total repaid,
  with no historical window.
- `simulate_prime_steps` — a loan priced on prime moving in dated steps (`steps`, each a
  `from_month` of the loan and the `points` prime moves from that month's payment to the loan's
  end, −5 to 5, the steps adding up): each track's month-by-month schedule on the steps, its
  total repaid and the rate it charges before any step. A step past a track's last month is
  refused. The agent calls it; the model does not.
- `simulate_early_repayment` — one track priced on a sum repaid early (`amount`) right after
  `payments_made` of its payments: the balance before the sum, and the payments still ahead as
  they are, at a lower payment over the same months, and over the fewest months whose payment is
  no higher than the unchanged one, each with its number of payments, its payment, its interest
  and its total. A balloon track, a track with no payment left and a sum that leaves no balance
  are refused. The agent calls it; the model does not.
- The tools below that take a `mortgage` flag take a mortgage's amounts and terms with it, and
  refuse a consumer loan below 10,000 ₪ or 6 months.
- `suggest_tracks` — a fixed and a prime track priced from the published average bank rate, and a
  pension fund's fixed track linked to the CPI; with `mortgage`, a fixed unlinked track and a
  fixed track linked to the CPI, each at the published average of mortgage tracks of its kind.
- `market_series` — today's prime and, for the latest months, the prime and the CPI's monthly
  change, with the Bank of Israel's latest average rate on new consumer loans, its month, and the
  rate over which a rate is above that average; and its average rates on new housing loans at a
  fixed rate, unlinked and linked to the CPI, with their month and the rate over which a rate
  is above the unlinked one.
- `propose_term` — the shortest term, in 6-month steps, at which the first payment of both
  unlinked suggested tracks is below a limit, else 120 months, with the higher of the two first
  payments at that term; with `mortgage`, up to 360 months.
- `propose_offer_term` — the same search for one real offer, up to the longest term it allows.
- `plan_mortgage` — a new mortgage for an amount as a few tracks, at a term or at the shortest
  term whose first payments together stay within a ceiling, or the longest when none does, with
  the tracks' first payments together
  ([domain rules](domain-rules.md#a-planned-mortgage)).
- `shortest_comfortable_term` — the shortest term, in 6-month steps up to 120, at which the highest
  payment of both unlinked suggested tracks in today's calculation is at or below a ceiling, or
  with `any_track` that of at least one; null when none is. The payment and the ceiling are
  compared in whole shekels ([domain rules](domain-rules.md#fits-the-ceiling)). With `mortgage`
  the search runs up to 360 months.
- `shortest_comfortable_offer_term` — the same search for one real offer, up to the longest term it
  allows, which it answers, marked as not fitting, when no term fits.
- `largest_comfortable_loan` — the largest loan, in whole thousands of shekels, on which at least
  one unlinked suggested track fits a ceiling at a given term, by the same payment; null when none
  does.
- `assess_affordability` — the payment ceiling from net fixed income and fixed expenses, with the
  two caps it is the lower of and reason codes.
- `offer_readings` — the one-track loans an offer may mean, from the number it states or from its
  monthly payment alone, each with its first payment and today's total rate, and the fixed rate the
  payment amounts to. Each is read as equal payments, or with `interest_only` as a balloon on the
  whole loan.

The model calls `simulate_loan` and `market_series`; the agent's own check code calls the
rest, `offer_readings` among them, so the examples, the term card, the ceiling, the reading of
a vague offer, the recommendation and its remedies come from code rather than from the model's
choice of tool ([architecture/agent.md](architecture/agent.md#tools)). The agent calls every
tool but `propose_term`: its term card searches with `shortest_comfortable_term`.

**Resources:** `rates://boi/history`, `rates://cpi/history` and `rates://current`.
