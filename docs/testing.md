# Testing

What each layer of tests proves, and how to run it; this page details the tests behind
[Development & deployment](development.md#backend-tests).

```bash
./scripts/test.sh            # every target (engine, backend and frontend)
./scripts/test.sh engine     # script syntax, ruff lint and format, mypy, import-linter, pytest
./scripts/test.sh backend    # the same gates for the agent
./scripts/test.sh frontend   # oxlint, Vitest, tsc, the Vite build (needs Node.js 22)
```

`.github/workflows/ci.yml` runs each target of `./scripts/test.sh` on every push and pull request.

No test reaches the Bank of Israel or the Central Bureau of Statistics: fetchers run against
recorded responses, and the server against stored histories built in the tests. No test reaches
Google or a model provider either: tests sign their own tokens and script the chat model. No
frontend test reaches the network: `fetch` and `EventSource` are stubbed. The Postgres tests start a
`postgres:16` container through testcontainers, so the backend target needs Docker.

## Engine

**Static gates** fail the run before any test: `bash -n` on every script, ruff lint, ruff format
in check mode, mypy, and the import-linter contracts that keep `service → market → domain`
pointing inwards and the loan arithmetic off the affordability module.

**Domain** tests run on plain values: schedules for each repayment method with changing rates and
CPI, the historical replay and its worst window, the payment ceiling, and the term and loan
searches (the first-payment proposal, the comfortable terms with and without `any_track`, an
offer's own maximum, the largest loan, and the 120-month limit), each against hand-computed figures
from [domain-rules.md](domain-rules.md); the searches price the two unlinked examples, never the
pension fund's linked one. The readings of an offer are proved on a flat history
whose prime is 4.75%: each reading of a stated number with its first payment, the total-rate
reading only when asked, Max's prime + 6.45% at 934.01 ₪, the rate a payment alone gives
(Avis's 969 ₪ as 10.58%, prime + 5.83%, and the linked reading marked approximate), a reading
outside the priced ranges left out, a payment no rate gives with no reading, and an offer with
neither a number nor a payment refused. An interest-only offer is read both ways on the same
history: 6% on 40,000 ₪ starts at 200 ₪ and 200 ₪ gives 6%, and the rate a payment gives pays it
back in whole shekels up to the largest loan priced. A track's rate today is its first month's rate
on the base path, and an unlinked one is set against the average consumer rate: prime + 6% at a
prime of 4.75% is above 7.9%, rates 0.25 points either side of it are similar and one beyond is
above or below, while a linked track gets no comparison; a mortgage's fixed track is set against
the mortgage average of its kind, and its prime track against none.

**Market** tests drive the parsers with recorded Bank of Israel and CBS responses, the monthly
alignment, the stored-series fallback when a source fails, and the failure when nothing is stored
([market-data.md](market-data.md)).

**Service** tests call the tools and resources through an MCP client against the real HTTP app: the
bearer token is required, the host allow-list holds, results are rounded to agorot, `offer_readings`
prices each reading in agorot and answers a tool error for an offer with neither figure or a term
with no history window, `simulate_loan` gives each track's rate today against the average consumer
rate with the average and its month, in its structured content and its text, and startup and the
daily refresh fail loudly. `test_tool_metrics.py` proves that a tool call is timed under its name,
that a call that fails or whose arguments the tool refuses counts as an error, that a name the
engine has no tool for is counted as `unknown`, and that the numbers are served on a port of their
own.

**Deployment files** are checked without Docker: `test_settings_files.py` requires the settings
files under `scripts/lib/` to document every engine setting and no other `ENGINE_` key (the
agent's test owns the rest), and `init-env.sh` to write settings the engine accepts, to keep an
existing file without `--force`, and to leave no settings file when a written value fails its
check; `test_compose.py` requires that the engine's published port binds to `127.0.0.1`
through the `ENGINE_HOST_PORT` and `ENGINE_PORT` variables, that the market data volume is mounted
and that the engine's container receives only its own keys; and `test_requirements_lock.py`
requires the lock to match `pyproject.toml` and the image.

## Backend

**Static gates** are the same as the engine's: `bash -n`, ruff, mypy and import-linter contracts
that keep `platform → application → ports → domain` pointing inwards, adapters off `application`
and `platform`, and the inner layers free of frameworks, except `langgraph` and `langchain_core`
in `application/agent_graph.py`.

**Domain and application** tests run on plain values and fakes: the finances' missing figures and
their refusals, a loan of 0 refused, a ceiling held only with its source, the option figures' JSON
encoding with their price, and figures stored without one decoding to no price, an option's interest
cost as its total minus its principal, which options are for the check's term, the market-data
answer's lines (an unchanged prime, a single change, a falling CPI), and the check tools, each
refusal with the message the model reads. The loan and term tools prove the saved loan, an amount
the engine does not price, the ceiling deciding a car's term, the same search for the assumed
payment without one, the basis each card carries (the assumed payment or the ceiling, and whether
the term fits it), a term outside 6 to 120 months, and that the term the last card showed is refused
as a new card while another term gets one. The comparison tests prove the classes of a gap (זניח,
במקצת, ברור) on the figures of a real conversation, and that options of another term are not
compared. The offer tests prove an open offer priced at the confirmed term or at its shorter
maximum, a term change that prices open offers again and leaves fixed ones, an engine refusal there
that saves nothing, an option saved again with the same figures refused while another lender's is
saved, and a corrected offer taking the place of the saved offer it names, while a refused
correction keeps it and a correction naming no saved offer of the check is refused. For a new loan
amount they prove that the recommendation and the options of the old amount go, that a larger amount
puts each real offer to its lender under the same id, saved only by the lender's yes, and that a
smaller amount saves each offer again at it; for a new term, that the recommendation goes, that the
offers whose lender allows it are priced again and the others await their lenders; that an offer
quoted for another term awaits its lender and is saved at the check's term by a yes, that a
fixed-term offer of another term is sent to `read_offer`, or with a balloon or a grace period to a
question for its lender, and that an open offer whose longest term is below the check's awaits; that
a recommended offer above the ceiling which fits on the terms card is left to that card; and each
case in which a recommendation is due. The ceiling and finances tools prove a stated ceiling, a
derived one that replaces it, a bad figure or an engine refusal that saves nothing, and the note
that code recommends again after a ceiling change. The recommendation's tests prove the rule: the
cheapest in total with the next as the alternative, an unchecked recommendation without a ceiling
and a checked one within it, the option that fits over a cheaper one above the ceiling, the card's
sentence for each case, the person's choice kept while it fits and given up once it does not,
`choose_option` refusing an option of another amount or term, an unknown one with the options it can
choose, an option above the ceiling and empty words, and each answer when nothing fits: a
recommendation presented above the ceiling with its remedy, a longer term, the largest loan when 120
months do not fit, and none for a ceiling too low for any loan; for a check with offers, the longer
term an open offer allows or the turn to the lenders, with no example search; an offer that fits
today and passes the ceiling only in the worst window fits it; and a balloon is judged on its
recurring payment. An explanation quoting a shekel amount no tool result gave is refused, naming the
amounts it may quote, while the tools' amounts rounded to the shekel pass. The terms comparison
prices the recommended offer at the next two shorter or longer terms in whole 6-month steps, leaves
out a shorter term whose payment today passes the ceiling by more than 1% of it, keeps a near miss,
stops at the longest term the lender allows, and is refused, with the reason, for an offer of a
fixed term, a check with no recommendation, no term in that direction, or no shorter term within the
ceiling, which names the nearest shorter term. A saved offer deletes the check's examples with a
recommendation that names one, and the examples are refused once the check holds an offer. The
examples' tests prove that one call saves every track the engine suggests, that an engine refusal of
one saves none, that an example already saved is kept while the missing ones are added, and that the
call waits for a confirmed term. The ask tool's tests prove the emitted question and its fixed
result, and its refusals: a field the check already holds, named with its value, and English in the
text. The offer form's tool tests prove the question it emits, with what the person said or with
nothing, and its refusal of a check with no loan. The price tests prove that a recommendation gives
each named option's interest cost and rate against the market, a linked one's rate on top of the
CPI, an option saved before the engine priced rates its interest cost alone, and a saved offer its
price with its figures; and that a recommendation of one real offer alone tells the model to
evaluate it, never to call it preferred or recommended. The state block's tests prove the loan,
term, ceiling and recommendation states, a recommendation of one option alone marked so, the
person's figures shown in each of their checks, the counts of real offers and examples, and the
lines of the saved offers with their price and the awaiting ones.

The decision between an offer's readings (`test_offer_reading.py`) proves that one fitting reading
is identified, that the payment decides over type words that contradict it, that several fits, no
payment or no stated number go to a card, that a number fitting nothing, or no reading at all, is
not recognized, that a payment exactly 1% away fits, and how the type words narrow a card: פריים
keeps the prime readings when the card has some, קבוע marks the unlinked fixed reading likely and
צמוד the linked one over it. The `read_offer` tool's tests run the offers of a tester's car loan:
Leumi identified as prime + 6% (10.75%) with the total-rate reading asked for; Max identified as
prime + 6.45% (11.2%) on its own 20,000 ₪ and 24 months, saved on the check's 45,000 ₪, and its 934
₪ not taken as a ceiling; Avis awaiting with three readings, and a later "קבוע" moving the likely
reading without confirming it. They also prove that an awaiting offer removes the examples and
refuses a new one, that a number fitting nothing saves nothing and leaves an awaiting offer as it
is, that an awaiting offer is identified once its number is known, that an awaiting offer with a
balloon or a grace period is never read again, that the same offer described again is refused with
the awaiting offer's id, each refusal with what to do, and that confirming a reading saves it as the
offer while an unknown offer or kind is refused.

The agent graph runs against a scripted fake chat model, which proves tool wiring, that every tool
the system prompt names is bound, ask among them, that it lists the same loan sources as the page,
the model's retry after a refusal, an engine tool's result of content blocks going back to the
model, resuming a saved conversation, and that the person's ID token never reaches a checkpoint (a
test scans every saved blob). For ask it proves that the turn ends after a successful ask, even
beside a failed sibling call, and that each refusal returns to the model as an error result: two
asks in one message, a question with both or neither of field and text, an empty question, a single
choice. For a stated recommendation it proves that one written on a check with no recommendation is
discarded and redone once, and that it stands once the check has one; a reply promising results
later is rewritten once the same way. It proves that code recommends an option no recommendation
covers before the model's call, recorded as a `recommend` call, that such a turn still reads the
person on its first call, that a person's choice moves the card, and that each model call publishes
its step and the tools it chose. For the state block it proves that a figure the page saved reaches
the model without a tool call, that the block is built fresh at each model call within a turn and is
absent from the checkpoint, and that `ask_term` ends the turn like `ask`, refused beside a second
question. For `read_offer` it proves that an offer carded on the screen ends the turn, while an
identified one, a refusal, or a card beside an identified offer goes back to the model; that its
schema takes only the three type words; and Harel's offer, saved directly from the form and,
described in words without a term, opening the form filled in.

**Rolling checks.** The domain tests prove the plan's two derived amounts, each of its limits with
the figure it names at fault, and a part seen as a loan's check with no ceiling.
`test_rolling_tools.py` proves the part an offer is for by its method, a partial balloon refused, an
offer quoted for more priced at the part's amount and one quoted for less waiting on its lender, and
one example per part that leaves with that part's first offer and returns once the part is emptied.
A balloon in words is proved to be read as paying the interest alone, saved only by the person's
confirmation or its lender's yes, read again with a later detail, and refused when the call names no
part or another part than the waiting offer's.
It proves the pair rule: the cheapest pair with no ceiling, the pair that fits a ceiling between
two, the lowest payments when none fits, an example's payment in the sum, and a pick that holds
while its sum fits, refused above the ceiling and dropped by a changed plan. For a changed plan it
proves every offer priced again at its part's new amount and months, an offer whose lender stated a
shorter longest term held for that lender with its term as stated and the amount it quoted, also
when an earlier change priced the offer at another amount, and nothing kept when the engine refuses
or a write fails. The opening, the save of a smaller offer and a lender's answer each leave nothing
behind when the engine fails. Every test there also fails when the engine is called while a save is
open, since a save holds a database transaction. The graph's tests prove the tools and instructions
a rolling turn alone gets, and that a plan change beside an offer in one reply, in either order, or
two corrections, take effect in the reply's order while every read and price lets other tasks run;
the runner's, the opening's fixed reply with no model call, the ceiling asked once and none of a
loan's cards about the term; the API's, each route a rolling check refuses.

**Repayment schedule.** `tests/application/test_schedule_table.py` builds an option's schedule table
from a simulation: an unlinked track keeps the engine's rows but an agora of rounding, a linked
track's indexation lands in the interest column, the principals sum to the loan, the totals are the
option's own figures with fees kept out of the interest, and a simulation of another total is
refused. `test_check_tools.py` proves that the table comes from the simulation of the option's
latest save with no engine call, and that an option the check does not hold is refused.
`test_check_runner.py` and `test_checks_api.py` prove the route: it answers 202 and emits the table
with no model call, the next turn reads that the schedule was shown, an unknown option records
nothing, and a send's guards hold.

**Adapters** tests cover the engine client against a stub MCP server, its `offer_readings` call and
parsing among them, Google token verification against tokens signed in the tests, and the Postgres
repositories on a real database: a check's loan, term and ceiling round trip, a person's finances
round trip and replace the ones before, and a clone copies the check's figures. An awaiting offer
round trips, a second save replaces it in its place and keeps its first time, one the check does not
hold is not found, and removing one leaves the others. A model call is kept with its tokens and
exact dollars; the recorder bills cached and reasoning tokens at their own rates, names the check
and person of the run, records nothing for a call the provider failed, and fails a call whose record
cannot be written. The domain tests prove a reading's JSON encoding both ways, the refusal of an
unknown reading kind, and of an awaiting offer with a time that is not UTC.

**Platform** tests drive the HTTP API through the real app with fake infrastructure: sign-in and the
401 answer on every route outside a short public list and the 404 answers, the check routes and `PUT
/api/checks/{check_id}/finances` and `/term` (with and without a ceiling) with their 404, 409 and
422 answers, the event stream's replay, each stored frame's time, Last-Event-ID resume and its
dropping of fragments the replay already sent complete, the turn cap with its per-person overrides,
the conflict answers, deleting a check with its conversation, which gives no messages back under the
cap, cloning a check with its log and conversation, whose copied messages use none of the cap, with
the handoff event left on the source and not copied to a later clone, the refusal of a message to an
archived check, archiving by the person and restoring, the runner's streaming and failure events, a
turn after a model failure, the turn step limit, a turn ended at the third identical tool call, the
market-data sample answered from the data with no model call and kept in the conversation, the
question on the repayment methods answered with its fixed text and no model call, the offer chip
answered with the offer form and no model call and recorded for the next turn, the ceiling typed on
the term card saved with the term it decides and the offer form after it and no model call, or a
model turn on a check with options, the ceiling question the runner asks once after a recommendation
without a ceiling, and not over a question of the model's or an offer's readings card or
unrecognized offer, restart recovery, settings validation, and that the migration builds the tables,
`awaiting_offers` among them, matches the ORM, downgrades, refuses to run its loan-first step on
a database that still holds checks, and builds each folder's plan and tracks from its stored
events. The runner's three replies without the model are proved with
their routes: the opening card saves the loan and shows the term card, while a refused loan records
nothing and answers 422 and a check that holds a loan is refused; a confirmed term opens the offer
form for a check with no option, after the card of a term the person typed, and runs the model for
one with examples, a saved or an awaiting offer; the form has no skip route; each passes the send
guards and costs no message under the cap, and another person's check answers 404.
`test_request_metrics.py` proves that a request is counted under its route's template with its
status code, that the probes are not counted and an unknown path never becomes a label, and that the
numbers are served on the port the settings name, never by the app itself. The confirmation route
saves the chosen reading as the offer before any message, and answers 404 for an unknown offer, a
second confirmation or another person's check, 409 on an archived check or while a turn runs, and
422 for a reading the offer lacks. The checks list carries each check's awaiting offers, oldest
first, and whether its recommendation compares more than one option: not with one offer alone or a
second option that is an example of another term, but with a second offer or an example of the
check's term.

**Deployment files** are checked without Docker, as for the engine: each service's
`test_settings_files.py` requires the settings files to document its keys and nothing else (together
every key is owned once), the committed `stack-params.sh` to hold no secret, and `init-env.sh` to
write settings the services accept; `backend/tests/test_compose.py` requires every published port to
bind to `127.0.0.1` through its variable, the agent to wait for the database, the migration and the
engine, and each container to receive only the keys it reads.

**Metrics** tests (`tests/metrics/`) build the views of `metrics/schema.sql` on the migrated
database and seeded events: each round trip's response time, failure and examples, each check's
steps and where it stopped, the bars of a range, each hour's totals, the model's cost over a range,
and that `metrics_guest` reads nothing that names a person or a cost. Every panel query runs as its
role, the default range and the refresh menu are checked, the Requests panels are held to
Prometheus, to both services' metrics and to the administrator's dashboard, a dump restores where
the metrics roles are gone, and Postgres receives each role's password only as its SCRAM verifier.
The alert tests (`test_alerts.py`) prove the two functions the rules read, a multiple of the step
passed since the previous clock hour and the average of enough recent answers, that the image's
build writes in every setting a rule file names, that a rule with no row or a failed query alerts
nobody, and that the contact point emails the settings' address with no "resolved" email.
`tests/scripts/` checks the public dashboard the deploy derives, the `--metrics` options of the
scripts and the `--costs` sums; `test_metrics_compose.py` and `test_ec2_template.py` check the
metrics stack's Compose files and the EC2 template.

**The API document** is checked against the router: `tests/platform/api/test_api_doc.py` reads
every route the app declares and fails, naming the route, when [API endpoints](api.md) leaves one
out or names one the app does not declare.

## Frontend

**Static gates**: oxlint (including the rules of hooks) fails the run before any test; after the
tests, `tsc -b` over the app and the config, then the Vite build the Docker image also runs.

**Reducer.** `events.test.ts` replays recorded events into the state: a replay builds the
conversation in order, a reply fragment is replaced by its complete message and ignored after it, a
repeated sequence number changes nothing, a second save of one option keeps its place, options saved
after a recommendation are tracked until the next recommendation, removed examples leave the options
with the recommendation when it named one, and a turn end is counted only when a running turn goes
idle. Its liveness tests prove that a question becomes an entry that is live once the turn is idle,
that no question is live while a turn runs, and that status and finances events leave it open while
a person's message closes it. The loan, term, ceiling and finances events set the check's figures,
and an archive and a restore add and drop the closing note. An awaiting offer becomes a card entry,
a second emit of it replaces the card where it stands, an answered offer that waits again gets a new
card while the answered one stays, a settled offer marks its card and leaves the awaiting offers,
identified and unrecognized offers are entries of their own, a later message leaves a card
unanswered, and a check counts as holding an offer with a saved or an awaiting one, not with
examples alone. The terms chips wait for a recommendation, show both for an example, none for an
offer of a fixed term, and only the shorter one at the longest term the lender allows.

**Card.** `card.test.ts` maps stored results to what the card shows: the decision sentence, the
method chip and the amber chip for each kind of track (prime, linked, balloon, equal principal), the
track line naming the method alone on a card, the offer and example sources (the bank average, and a
pension fund's terms for the linked example), the three group titles, the three check states
(unchecked, fits with the ceiling and its source, above with both payments), an option marked when
its payment today passes the ceiling and not for its worst period alone, the decision sentence
naming the check's term, the options of another term left out of the group, offers included, the
other options cheapest first, the awaiting offers listed by lender and kept out of the options, a
real offer's price (its interest cost, its rate above, similar to or below the market average, a
linked rate on top of the CPI, and an offer stored without a price showing its interest cost alone),
the frame with no label and no comparison for one option alone, and the error for a recommended
option that is not saved. `RecommendationCard.test.tsx` renders the model: the labelled options, a
payment today above the ceiling in red with its tooltip and no other, a real offer's price lines and
none on an example, the chip that marks an example and not a real offer, the method chip's two icons
with a tooltip each, the link under a method's name and under its chip's words, which takes no click
while the check takes no request, the open and closable fold, the empty states, the awaiting line in
place of a recommendation for a check whose only offers await, and the awaiting offers noted under a
recommendation's options.

**Event stream hook.** `useCheckEvents.test.ts` runs the hook against a fake `EventSource`:
frames reduce into state, a fragment carries no sequence number, a malformed frame is reported
and skipped, switching checks closes the old stream, and a closed stream signals sign-out.

**Figures panel.** `FinancesPanel.test.tsx` proves that a save puts the figure and then sends its
update line, that a refused save shows the rejection and sends nothing, that the panel shows a
stated or a derived ceiling with its source, and that a read-only panel takes no edit.

**Chat.** `ThinkingBubble.test.tsx` proves the thinking bubble's line: the seconds counted from the
turn's start, or from the bubble's appearance when the turn has no start time, the step, what a
step's tools do, the hint that lists the turn's steps, and a tool with no text shown as thinking and
logged. `Chat.test.tsx` proves the bubbles, the thinking bubble, the input locked while a turn runs,
the cursor back in it once the reply to its message has come, Enter against Shift+Enter, the text
kept when a send is refused, and that the log follows new and streamed text and content that grows
by itself until the reader scrolls up. It also proves that a question is its own turn with a control
only while live, that a question ending the conversation is announced with its lead-in and label,
that the "דוגמאות" chip shows with a loan, a term and no offer and fills the chat box, and goes once
an offer is saved or awaits, that the offer chip shows once the check has a loan and a term and
sends its sentence at once, that the terms chips show as offered and send their sentence at once,
that the simulation and monthly payment chips fill the chat box, that the market chip stays at every
stage but gives way when every other chip shows, and is the only chip while an offer form that
cannot be declined waits, that the offer chip stays pressed while a form it can decline waits and
declines it, that the forms a person declined fold into one line that opens to them, and that a card
the checks list asks to focus is brought into view and highlighted, again on a second request, while
the log follows the end again once the person scrolls or sends, or a line of theirs arrives, as an
answer on the card does. `serverSamples.test.ts` proves which wordings count as the market-data
sample and as the offer chip's sentence.

**Question bubble.** `QuestionBubble.test.tsx` proves each control and the line it sends: a money
answer saved and sent, a loan amount sent without a save, a goal typed in a box held to its length,
free questions with and without choices, the skip line, and the ceiling question's "תכנון ההחזר".
The term card opens on the maximum payment at the check's ceiling with no term box and no "תכנון
ההחזר", turns to the term on a confirm with the box empty, waits for three digits once an amount is
typed, asks for a card from a new payment, confirms its term when the check's ceiling is left as it
is, shows the term box at the card's term once the term is chosen, confirms a typed term, refuses
one outside 6 to 120 months, and sends its own line when skipped. Its title leads with the payment,
is titled "הנחת עבודה ראשונית" only on the basis of the assumed payment, and "אפשר לקצר" with what
it saves on a suggested shorter term, and its excess when a near miss, whose card opens on that
payment and confirms its term with it as the new ceiling; a card stored without a basis shows its
term line alone. The terms card lists each term with its payment today and in the worst window,
marks a payment above the ceiling while keeping its term a choice, confirms a chosen term as the
term card does, and keeps its table without buttons once answered. It also proves that a refused
save or a non-number keeps the question open with its reason, and that a closed bubble shows only
the question.

**Check page.** `CheckPage.test.tsx` replays a recorded conversation into all three panes and proves
sending, the cap notice with the local time on a 429, the silent 409, the clone offer's two choices
with updating the check first and primary, and when the checks list changes: once when a turn this
page started ends, and not for replayed turns. For questions it proves that a finances answer is
saved to the check and then sent as a line, that a refused save sends nothing, that a capped send
after a saved answer keeps the bubble, that a skip sends its line without a save and a failed skip
keeps the bubble, and that a typed message closes the live question. For the term card it proves
that the confirm button and the card's number typed in the chat both save the term before sending
"אישור: 60 חודשים", that a new ceiling alone is one request with its line, that another term typed
on the card is saved alone before its line, and that another number typed in the chat goes to the
model as text. For the figures panel it proves that it stays hidden until the person asks for it and
the check has figures, that an edited figure is saved and followed by its update line, and that a
running turn or an archived check offers no edit.

The page's routing is proved there too. A new check shows only the opening card, with no input and
no chips; the card sends the goal and the amount to its route once, a refused opening shows the
card's own Hebrew line, another failure the page's notice, and the conversation and its input take
the card's place once the check has events, or when it has stored messages and no loan. A confirmed
term is saved and then sent to the term-confirmation route, never as a plain message; the ceiling
question's skip, the term card's skip and the offer form's cancel and no-offer buttons go to the
route that stores a line with no reply, and the term card's skip sweeps the chip that sets a maximum
payment, while the form's offer goes on the message route as fields with its line; a link of the
checks list brings its card into view; and an awaiting offer added or settled that the list does not
show refreshes the list once.

**Schedule table.** `ScheduleTable.test.tsx` proves a row per month to the agora and the totals the
option holds, the linked track's interest heading, the one-time fee's row and the monthly fee's note
only when there is one, the scrolling region a keyboard can reach, and a real offer's lender chip
opening its card. `events.test.ts` proves that a schedule becomes an entry once per stored event,
and that a table stays current until its option is priced again, whatever the order of its fields.
`RecommendationCard.test.tsx` and `CheckPage.test.tsx` prove that each option's total asks for its
schedule and shows the conversation, that a second click on a total whose table is current shows
that table and sends nothing, and that the totals take no click while a turn runs or the check is
archived, and that the link about the repayment methods sends its question to its own route, as
the question typed as given does, while a question the conversation already answers scrolls to
that answer and sends nothing. `money.test.ts` covers the agorot format.

**Opening card.** `OpeningCard.test.tsx` proves the title, the three goals and the one
amount box; that only the account's first check explains the card under its title; that a goal and
an amount are sent once, the amount as a decimal string, and a mortgage's amount makes a folder;
that a missing goal or amount, or an amount outside 10,000 to 10,000,000 ₪, is marked and sends
nothing; that a refused loan shows the card's own line and keeps the card; that a sent card stays
disabled; that an amount is grouped by thousands as it is typed and sent as plain digits, with
the caret kept after a digit typed in its middle; and that a regular loan or a rolling plan above
250,000 ₪ is warned of and sent only once its box is ticked, a tick that another amount clears.

**Rolling check.** `OpeningCard.test.tsx` proves the rolling type's four boxes, its limits, the
preview of the two loans and that the plan is sent once; `events.test.ts` the plan and the
recommendation held from their events, and a recommendation withdrawn by a removal, of offers or
of none;
`part.test.ts` that only a balloon on the whole loan is the balloon part. `card.test.ts` and
`RecommendationCard.test.tsx` prove the plan's sentence, the two payments summed and tested against
the ceiling, the options under a heading per part, the next step while only examples stand and the
fold's row of the two preferred offers; `OfferForm.test.tsx` the amount that follows the method; and
`CheckPage.test.tsx` the plan sent to its route, the chips, an awaiting card per part, and a card
that stands after its recommended offer is replaced.

**Readings card and offer replies.** `ReadingsCard.test.tsx` proves the card's parts and its likely
reading chosen; that with no likely reading none is chosen and אישור asks for one; that אישור
confirms the chosen reading, and a refused confirmation shows its reason and keeps the card, while
one that went through keeps it locked until the offer settles; the copy button and the WhatsApp link
with the question typed; the question's fold, which still opens, like the copy button, while a turn
runs; that the card offers its answer alone, leaving what comes next to the chat; a settled card
showing the confirmed reading and no buttons; that an offer emitted again, or with its readings
narrowed, starts its choice from its new likely reading; the questions and answers on the loan
amount for an offer quoted for less, on the term for one quoted for another, and on both; and a rate
above the bank average flagged once, in the colour of its level, with how many times the average it
is from twice. They also prove that in a rolling check the card names the offer's part, and that a
balloon's shows its repayment and, when no payment was typed, what each reading pays.
`copy.test.ts` proves the wording: the identified reply with the prime, its date, the
total and the payment, and the line for an offer quoted on another amount; each reading by its kind;
the question for the lender; what "קבוע" and "צמוד" suggest; and the equivalent rate.
`Chat.test.tsx` proves that a readings card stays answerable after later messages, the identified
reply and the unrecognized one, and `CheckPage.test.tsx` that a confirmed reading is saved before
its line, a refused one sends no line, and continuing asks for the offer form.

**Offer form.** `OfferForm.test.tsx` proves the message the form words from a lender, its tracks and
the longest period; that an empty box, a percentage above 30, a lender of spaces or a period that is
no whole number of months in range is marked and nothing is sent; that a comma or a percent sign in
a percentage is read as the number; that the boxes start with what the assistant passed, a margin
under prime as "פריים מינוס"; that rows are added up to the limit and removed; that the form has no
skip and its link above the boxes starts an offer in words; that "אין לי עדיין הצעה" points to the
examples and sends nothing, and, with no examples chip to point to, a cancel button sends its line
instead; and that the form reports what it holds as an offer in words, with the repayment method
only once the person picked another. `ChoiceBox.test.tsx` proves the drop-down the page draws for
the repayment method: a tap lists the choices and a tap on one reports it, Escape and a tap outside
close the list, and the arrow keys move the choice. `CheckPage.test.tsx` covers that a form the
person left for another message leaves the conversation, and that the notice then says the form
closed, with what it held when it held anything, while the form's cancel shows no notice.

**Shell and sign-in.** `Shell.test.tsx` proves the header and sign-out, that a person with no check
gets one created and opened, and that a failed creation offers its button again, the list's titles,
terms and markers (the ready chip only for a recommendation that compares options, "הצעה נבדקה" for
one offer alone, the example chip for examples), the archived checks counted in their own folded
group and fetched once when it first unfolds, never on a load that opens a live check (the group is
unfolded on load when every check is archived), the order by latest message, the dates line of a
check with messages (the day of the first and the day and minute of the latest), cloning from the
list, the archive icon of a live check, the absence of both the duplicate and archive icons on a
check not yet started, that no check has a delete icon, the cancel icon that deletes a check not yet
started (absent on a person's only check), the chevron that folds the live checks down to the pinned
ones, that the new-check button opens a check not yet started rather than creating another, that
a second click while a check is created adds no other, that a new check is listed before the list's
next load and a cancelled one leaves it before the server answers (and is listed again when the
server refuses), that
archiving the open check opens the newest live one or a new check, the restore icon of an archived
one, the side tab named "בדיקות", selection by hash and the fallback to the newest live check, the
tab bar, the swipe between panes with the moves it leaves to scrolling, and that a late list answer
does not overwrite a newer one. For awaiting offers it proves the bubble's count with its singular
and plural tooltip, no bubble without one or on an archived check, the list of links the bubble
opens and closes, and that a link opens its check on the conversation and names the card to focus,
on every tap; `shell/AwaitingCount.test.tsx` proves that the count flashes anew on each change, the
first offer included, and not on the count a page loads with. `check/spokenLine.test.ts` proves that
each form's line, written by its own composer, shows as its agreed sentence, that an answer to the
agent's own question shows as the answer alone, that a term confirmed on a card shown with no
ceiling says the maximum payment comes later, and that typed text shows as typed;
`check/Chat.test.tsx` proves the chat draws the person's bubbles that way.
`auth/SignInButton.test.tsx` proves that the sign-in explanation stays closed until asked for, opens
with its points and its new-tab link to Google, closes from its toggle or its ✕, which returns focus
to the toggle, frames the sign-in area only while open, and keeps a refused sign-in right under the
button. `App.test.tsx` proves the Hebrew right-to-left document, the sign-in screen, entering the
app and the fall back to sign-in on a 401. `money.test.ts` and `client.test.ts` cover the amount
formatting and arithmetic on decimal strings, the API client's errors, and that each call of the
offers flow reaches its route with its body. `demo/backend.test.tsx` proves that the demo replays
its recording into the page, lists the check with the loan and term the replay has set so far, as
started once the person has written, whether its recommendation compares options, lists a recorded
clone's source once the replay passes the clone and streams its whole history, lists the offers
still awaiting their lender, answers the opening, term confirmation, skip and reading routes,
refuses a source that ends at an event the recording lacks, refuses a read the page is not known to
make, reports every action of the visitor as unavailable, leaves an action it has no answer for
unsettled, reports the replay's end, and that its total is its length at 1× and half that at 2×,
that an event the conversation does not show waits only the short pause, that each message is typed
key by key into its box before it is sent and a tap types nothing, that the opening card is filled
in before its loan while its line is typed into no box, that a waiting offer's card is opened from
the checks list and its reading ticked on it while a tap waits a moment, that an answer to the
update-or-clone question other than its buttons is typed in the chat box, that a replay started
midway has played what was due and fills a form from its first field, and that the replay ends by
opening the recommended offer from its reply, even when started past its end.
`demo/fillBox.test.tsx` proves that a typed value reaches a box by its label and empties again, that
the opening card takes its goal and amount, that the offer form takes its lender, a second track's
kind, rate and linkage, and its months, that a toggle is opened only when closed, and that the sign
of a tap to come shows over its control and presses nothing. `demo/clock.test.ts` proves that a wait
ends after its demo time at either speed, that a speed change mid-wait applies to the time left,
that a pause holds waits and demo time until resumed, and that a clock started at a demo time counts
on from it; `demo/DemoControls.test.tsx` proves the bar sits under the header, pauses and resumes,
names in a tooltip the other ways to pause, restarts from the beginning at any point, jumps ten
seconds back or ahead within the replay, sets and marks the speed, and shows the time until the end,
when pause and the jump ahead are disabled; that a tap on the conversation or the space bar pauses
and resumes with a sign, while a tap on a control, outside the conversation or after the end, and a
space typed in a box, change nothing. `demo/DemoBanner.test.tsx` proves the notice and its link,
that the link closes the demo's tab only when the tab it was opened from still shows the analyzer,
that the new-check button is held until the replay ends, and that the end brings a panel with
the same link, which closes to leave the last screen; `demo/holdButtons.test.tsx` covers the
hold itself, and `demo/length.test.ts` holds the seconds the landing page's demo link promises to
the recording's replay length at 1×. `demo/fills.mortgage.test.ts` and
`demo/backend.mortgage.test.tsx` prove the mortgage recording's replay: the folder made from the
opening card and planned on its form, the tracks listed under the folder once loaded, a track's
stream as its whole history, the two steps and their gestures ending on the plan's send,
and the end panel's figures held to the recording. `backend/tests/scripts/test_turn_timing.py`
proves the scenario that records it: the offer at each average plus 0.3, and that a track not
above its average is reported. It also proves that `turn-timing.sh` takes every scenario, the
requests of the `rolling` one, whose two regular offers change places once its ceiling is set, and
that a run holds that scenario to the pair rule: a plan changed, an option of another amount or
term, or a recommendation against the rule is reported.

**Smaller modules.** `check/emphasis.test.tsx` proves a reply's marks: bold spans, a marked line as
a heading, amounts, percentages and months marked as values, and a phrase given as a link linked
where it first appears. `check/declinedForms.test.ts` proves which declined offer forms fold into
one row and which stay. `check/MarketChart.test.tsx` proves the charts' labelled grid lines and
printed values, `check/CardResizer.test.tsx` the card's width, its limits and that the browser keeps
it for the next visit, and `check/rateLevel.test.ts` the level of a rate against the average.
`shell/useMessageStatusRefresh.test.ts` proves when the message status is asked for again,
`latest.test.ts` that an answer older than one already applied is refused, and `firstVisit.test.ts`
that a browser's first visit is told from its later ones, once per page load.

**By hand.** jsdom has no layout, so the three columns and the tabs are checked in a browser after
`./scripts/deploy.sh`, at laptop and at phone width.

**Not covered here.** A Hebrew conversation against a real model needs `LLM_MODEL`, `LLM_API_KEY`
and `GOOGLE_CLIENT_ID`; it is run by hand after `./scripts/deploy.sh`.