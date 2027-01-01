# The agent

This document details the agent that [Architecture](../architecture.md#the-agent) summarizes:
how the loan agent runs a conversation, and why. It is the `loan_agent` package in `backend/`; its
layers are in [Design patterns](../design-patterns.md#layers-whose-imports-point-inwards), its
tables in [Data model](../data-model.md) and the sign-in in [sign-in.md](../sign-in.md). The page
that renders the conversation is described in [page.md](page.md).

**Contents:** [The loop](#the-loop) · [Tools](#tools) · [The admins](#the-admins) ·
[The recommendation](#the-recommendation) ·
[Turns and the turn cap](#turns-and-the-turn-cap) · [Events](#events) ·
[Failure and restart](#failure-and-restart) ·
[An assistant, not an agent](#an-assistant-not-an-agent)

```mermaid
flowchart LR
  P[Page] -->|"POST message"| API[HTTP API]
  API --> R[Check runner]
  R --> G["Agent graph:<br/>model node and tool node"]
  G --> M[(Chat model)]
  G -->|check tools| T["Loan, term, ceiling, options,<br/>offers, recommendation"]
  G -->|"MCP, bearer token"| E[Loan engine]
  T --> DB[(Postgres)]
  R --> DB
  R -->|"events (SSE)"| P
```

## The loop

The agent is built here rather than as a hosted assistant (a custom GPT, a Claude project)
because a person saves several options, compares them, and pauses a check to collect offers and
resumes it days later: state the app must own. LangGraph gives the loop that state: the
conversation is a graph whose state is checkpointed to Postgres after every step, so a check
resumes after a restart and a failed turn leaves the conversation where it was.

A check is one conversation, and the conversation is one LangGraph thread, the unit of state the
graph checkpoints and resumes, named by the check's id. The graph loops between two nodes. The model
node sends the Hebrew system prompt (`application/prompts/system_he.md`) and the thread's messages
to the chat model, which either answers or asks for tool calls; the tool node runs the calls and
appends their results; the loop repeats until the model answers without a tool call, puts a question
on the person's screen with `ask`, `ask_term`, `ask_offer` or `compare_terms`, or has `read_offer`
put an offer's readings, or the line that its type was not recognized, or `show_status` the
check's status, on the screen as every result of its calls.
A refused question goes back to the model like any other tool error, and so does an identified
offer, which the model compares and recommends on. A reply whose tool calls hold a NUL character in
an argument never reaches the tool node: every call of it is answered with a refusal and the model
sends them again, because Postgres stores no NUL and a tool that saved one would end the turn. A
reply with a NUL in its text is discarded and written again once, for the same reason. A prompt the
provider's usage filter flags, which it does to ordinary loan conversations now and then, is sent
once more before the turn fails. The system prompt fixes the agent's manner (Hebrew only, plain
terms, a calm tone, every question through `ask`, `ask_term`, `ask_offer` or `compare_terms`) and
the arc of the conversation, which starts from the loan and goes to the offers:

1. The opening card on the page gives the loan's purpose and amount. The check runner
   (`CheckRunner` in `platform/check_runner.py`, which runs each turn) saves them as the loan and
   shows the term card, with no model call. A loan the person writes in the chat, as an amount
   or as a price and the own capital put in, the model saves itself; the loan is the price less
   the own capital, and neither is stored.
2. The term card shows a first calculation of a term with its first payment and the payment it
   assumed, and asks for one of two figures: a maximum payment, which decides the term with no
   second confirmation (the card worked out from it is shown and its term saved), or a term,
   which confirms that term. A check with no option, example or offer, and no awaiting offer
   answers the confirmed term with the offer form, with no model call. Any other check gets a
   model turn: one that holds only examples has them made again at the term; one with offers
   recommends on the saved ones, since the open ones were priced again at the term, or says in
   one line that the recommendation waits for the lender when every offer awaits.
3. Offers, entered in the form or described in words. A complete offer in words is saved with
   `save_offer`, one that lacks a detail opens the form filled in with what was said, and one that
   quotes a monthly payment or leaves its type open goes to `read_offer` (below). An offer with a
   balloon or a grace period always goes to `save_offer`, since the readings assume equal payments
   from the first month. The model asks whether its interest is paid every month when the words
   leave that open, asks for the rate when only a payment is given, and, for one quoted for another
   amount or term, asks whether the lender gives it at the check's, saving it only on a yes. When
   the interest accrues instead of being paid, the model says the structure cannot be priced and
   saves nothing. The form's "אין לי עדיין הצעה" button is stored with no reply and points to the
   "דוגמאות" and "קיבלתי הצעה" chips.
4. A recommendation over the saved offers. The three example tracks (fixed and prime on the
   published average rate, and a pension fund's fixed track linked to the CPI; for a mortgage,
   two fixed tracks at the published mortgage averages) and a
   recommendation on them are made only when the person asks for them while the check has no
   offer; a request once an offer is saved or awaiting gets one line saying the check compares
   real offers, and one before the term is confirmed gets the term card first.
5. Only when the check has no payment ceiling yet, one question: the highest monthly payment that
   suits the person. The runner, not the model, asks it, at the end of the first turn that leaves
   the check with a recommendation and no ceiling, once per check (a clone keeps its source's
   asking), but never unprompted in a check that holds the person's existing loan, whose payment is
   already theirs, nor in the turn that loaded tracks, and records it in the conversation so the
   model reads the reply as the answer. They give a number, skip, or choose "don't know", which
   opens a help path: net fixed income and fixed expenses, from which the engine derives the
   ceiling. The ceiling is optional: a skip of either figure ends the path, and the recommendation
   stands without a ceiling until the person comes back to it. Saying in the chat, on the term card,
   that they don't know what they can pay opens the same path. When an earlier check of the person
   holds both figures, the model first offers to reuse them.
6. A pause for the person to collect more offers, and a comparison once they are in.

A monthly payment the person volunteers at any step becomes the ceiling, and the ceiling question
is not asked; a monthly payment inside a lender's offer is the offer's own figure and goes to
`read_offer`, never to the ceiling. The model never asks a financial figure before the person
has seen their loan simulated, unless they ask for help. It is guidance for the model, not a
script.

Every model call also carries a second system message. It opens with today's date (`today`, the
agent's clock in UTC), by which the model counts the months to a date the person names, and goes
on with a block built from the stores at that moment (`application/turn_state.py`): the loan or
"none yet", the confirmed term, the payment ceiling and
its source (`stated` or `finances`), for a derived ceiling the engine's two caps it is the lower of
(`ceiling_basis`), the person's two figures or "not told" with the ones still missing, how many real
offers and examples the check holds (`option_counts`), the saved options (`offers`: each with its
source, lender, track, term, first payment, the highest payment on today's assumptions when the
payment grows, the highest payment in the worst historical window, total, the range of its total
across the historical windows for a payment that moves, marked when every window costs more or less
than the total, and price), the offers awaiting their lender (`awaiting_offers`: each with its id,
lender, monthly payment, the kinds of its readings and the likely one, its balloon or grace period
when it has one, and, for one whose quote does not cover the check's loan amount and term, that it
awaits the lender's answer on lending them), whether the recommendation is `none`, `unchecked` or
`checked`, marked "of one option alone" when its card holds a single option, and the scenario tables
shown since the latest saved option (`scenarios_shown`: each scenario's yearly figures, with the
option it found cheapest and whether its lead is slight or clear, but no amount), so the model
answers a scenario it already showed instead of offering to price it again, and what a steady
payment's certainty costs (`certainty_price`: for each option whose payment never moves, how far its
total stands from the total of each moving option of its term, on today's assumptions and in that
option's costliest historical window), so the model quotes the gap instead of subtracting. The
prompt mentions examples, and how many, only from `option_counts`, so a reply never counts examples
a check does not hold. The awaiting offer's id is what lets a later message about it ("קבוע") reach
that offer rather than describe a new one. The model therefore sees what the person saved on the
page without a tool call, and the block never enters the checkpoint.

A turn is of one of five kinds, a mortgage folder's, a mortgage track's, a rolling check's, one that
collects a rolling plan's figures, or a loan's (`TurnKind` of `application/agent_graph.py`), and its
model calls get that kind's instructions and tools alone. The instructions are one file,
`application/prompts/system_he.md`, in which a line such as `<!-- folder -->` opens a part and the
same mark with a slash closes it; `prompt_for` cuts each kind's text when the module loads, by the
parts `_PARTS_READ` gives the kind. A folder's turn reads the shared parts with the folder's
section, about a third of the file, and is offered `sum_tracks`, `refinance_at_average`,
`track_statement`, `set_mortgage_ceiling` and `set_track_terms` (`FOLDER_TOOLS`) with the shared
`ask`, `show_chart` and the engine's tools; a loan's turn reads the rest and is offered the loan's
tools (`LOAN_TOOLS`). A tool of another kind is therefore never offered, rather than refused when
called.

A rolling check is one purchase financed by a regular loan and a balloon for the same months. Its
turn reads the shared parts with a short part of its own, and is offered `set_rolling_plan`, which
changes the plan's amounts, with the loan tools that work on such a check too (`ROLLING_TOOLS`).
Those keep the loan's names, and the call is handed to `RollingTools`
(`application/rolling_tools.py`), which tells the part a saved offer is for by its repayment method.
An offer in words names no method, so `read_offer` takes the part from the model in one more
argument, `part`, and reads a balloon as paying the interest alone each month. What
a loan's check and a part do alike with offers and examples (pricing them, saving them, reading
those described in words, settling those that wait on their lenders) is one class, `OfferTools` of
`application/check_tools.py`. `CheckTools` extends it for a loan's check, adding what belongs to the
check as a whole: the amount, the term, the ceiling, the recommendation and the scenarios.
`PartTools` extends it for a part, limited to the part's amount and offers, so a part has no method
that sets the check's terms.

The calls of one reply run together in every other kind of turn; on a rolling check the tool node
runs them one after another in the reply's order, since a plan change prices the offers saved before
it and measures the later ones. Of the engine's tools the turn is offered `market_series` alone,
since code prices its offers at the plan's amounts and months. When the person's words do not tell
which part an offer is for, the model asks. The state message gives the plan, each part's offers,
and the stored recommendation in full. The turn ends with the scenario form or the first ceiling
question as a loan's does, and with none of the runner's cards about the term, which the plan's
years give.

A person who does not know what to type in the opening card's four boxes builds the plan in the chat
instead. `POST /api/checks/{check_id}/rolling-chat` stores `rolling.collecting` on the new check and
asks for the first figure with a fixed reply. From then on, while the check is still new, its turns
are of the collecting kind (`collecting_plan` of `application/rolling_tools.py`), which has one
goal: the price, the own capital, the years and the expected sale price. Such a turn reads a short
part of its own (`<!-- collecting -->`) and, of the shared text, only the basic rules of writing
Hebrew (`<!-- manner -->`), since the rest is about offers and market data. Its second system
message holds today's date alone, because nothing of the check is stored yet, and it is offered
`open_rolling_plan` and `set_loan` alone (`COLLECTING_TOOLS`). It asks in plain text, one question
at a time in the words of
the card's boxes. It explains a figure or one of the two loans in one sentence when the person asks,
then asks again. The person alone gives a figure: about the sale price the model may only ask what a
similar car of that age sells for today, and whether that is the person's estimate.

When the person has no own capital, the sale price leaves no balloon, or the person asks for a
regular loan, the model offers one in a question that states its amount, the car's price less the
own capital, or asks for the amount while either is unknown. Only after the person agrees, or gives
another amount, does it call `set_loan`, the tool a new check's chat opens its loan with. The check
is then a loan's, so the turn's next model call reads a loan's instructions, tools and state, and
shows the term card as it does there. An amount the engine refuses leaves the check collecting, and
the model asks for another. A mortgage is only pointed to on the card, whose button opens a folder.

`open_rolling_plan` saves the plan through `RollingTools.set_plan`, as the card's route does, and
the runner ends the turn with the reply the card's plan gets, so a plan opened either way leaves the
same check, events and refusals. The opening card stays usable meanwhile, and whatever the check
becomes, a rolling check, a loan's or a mortgage folder, ends the collecting.

A mortgage changes in its folder alone, where every change is held against the one ceiling the
whole mortgage has. A track's turn therefore reads a loan's parts with a short part of its own,
which says that changes are made in the folder, and is offered only the loan tools that show
and change nothing, `show_scenario` and `show_status` (`TRACK_TOOLS`). The page's own saves of a
term, a ceiling or an offer are refused for a track with `409` (`TrackChangesInFolderError`), and
finances saved from a track's page derive no ceiling for it.

The instructions also say where a person gets their mortgage's payoff statement, in general
terms: the two names banks give it, and that it is ordered in the mortgage area of the bank's site
or app, or from the bank's mortgage call centre. They hold no bank's address or phone number, and
tell the model to write none, since such a list would go stale unnoticed.

The model chooses what to ask and which tool to call. It never produces a figure: the prompt
tells it that every amount, rate or payment it says comes from a tool result of that
conversation, and the page shows figures from stored tool results. The prompt likewise limits
what the model offers the person to what one of its tools does: it does not offer to approach a
lender, to produce a file or to send anything, and it asks a yes or no question with the two
answers as `choices`, since the page draws a free question without choices as a text box.

Of the inner layers, only `application/agent_graph.py` imports `langgraph` and `langchain_core`.
The chat model is built from `LLM_MODEL` (`provider:model`, anthropic, openai or xai) and
`LLM_API_KEY`. The graph runs on a Postgres checkpointer, so a conversation resumes from its last
checkpoint after a restart. The person and the check come from the run configuration, never from
the model's arguments, and no tool of the model touches a check other than the current one. Code
alone creates checks: the runner loads a mortgage's tracks, each as a check of that person's,
through `CheckTools.add_mortgage_tracks`
([ADR 0020](../adr/0020-the-model-loads-no-mortgage.md)).

Every model call of a turn, and every turn of a check, repeats the tools, the system prompt and
the conversation so far. Anthropic requests mark them for the provider's prompt cache
(`adapters/chat_model.py`), so each call pays for the new messages only. OpenAI caches a request
up to its latest message unasked, and reuses that entry only for a request that begins with all
of it. The block of the check's state, which follows the instructions, changes whenever a tool
changes the check, so the instructions carry a mark that gives them a cache entry of their own
(`instructions_message`), and a call after such a change still reads them from the cache. xAI
caches the start of a request that repeats an earlier one's, unasked, with no mark to set.

## Tools

The model sees two sets of tools. An agent tool's result is a compact `key: value` summary.

| Source | Tool | Does |
|---|---|---|
| Engine | `simulate_loan` | Cost and worst-case figures of a loan. |
| Engine | `market_series` | Today's prime and the latest months of the prime and of the CPI's monthly change, the Bank of Israel's latest average rates, and the average margin on mortgage prime tracks an admin entered. |
| Agent | `set_loan` | Saves the loan: its amount and an optional purpose, and a payment ceiling the person named in the same message, saved as stated before the term card proposes a term. Refuses an empty purpose, a ceiling of 0 or less, an amount of 0 or less, and an amount outside the principal limits the engine prices, naming them. A new amount withdraws a recommendation of another amount and removes every option of another amount: the examples, which the result tells the model to save again; a real offer of a smaller amount, which awaits its lender's answer on the new amount under the same id; and a real offer of a larger amount, saved again at the new amount at the same terms, a balloon on the whole loan following the amount and a partial one keeping its sum. The person's existing loan is saved again at any new amount, under the same id, since no lender is asked. Code then recommends on the options of the new amount. |
| Agent | `ask_term` | Puts the term card on the person's screen. Without a term it proposes one (below); with a number of months, it shows that term's first payment, and marks the card as the recommendation's suggested shorter term when the number is that term, as the person's typed term otherwise. Refuses a term outside 6 to 84 months, a check with no loan, and the term the last card already showed, which the person's answer confirms, so the model calls `set_term` instead of showing the same card again. |
| Agent | `compare_terms` | Puts the terms card on the person's screen when they ask for a shorter or longer term without a number: the recommended option priced at its own term and at the next two terms 6 months apart in that direction, each with its payment today, its worst-case payment and its total. A shorter term whose payment passes the ceiling by more than 1% of it is left out, a longer one stops at the longest term the option's lender allows, and a term at or below the option's grace period is not priced. For a balloon on the whole loan the card has a row per whole year instead, from 12 months to the longest term the lender allows, or the check's longest when the lender named none, and one for the current term, the same in either direction and with no ceiling cut-off; each row adds the interest over the term and the sum due at its end. Refuses a check with no loan, no confirmed term or no recommendation, an offer whose lender fixed its term unless it is such a balloon, a direction with no term left to price, and a shorter direction whose nearest term already passes the ceiling by more than that. |
| Agent | `ask_offer` | Puts the offer form on the person's screen, with the lender, tracks and longest term the person already said filled in, when a message about a real offer lacks one of them. Refuses a check with no loan, and an offer that lacks none of them, which `save_offer` saves: the form would ask the person again for what they said. The refusal names the longest term for `save_offer` to carry, so the saved offer keeps its term open. |
| Agent | `read_offer` | Reads an offer described in words that has no balloon and no grace period and that quotes a monthly payment or leaves its type open, from only what the person said: the lender, the amount and months the lender quoted, the number stated, the payment and the type words (פריים, קבוע, צמוד). The engine's `offer_readings` prices each loan the words may mean on the quoted amount and term, and `application/offer_reading.py` decides (below): an identified reading is saved as a real offer on the check's loan amount and goes back to the model to recommend on, unless the quote does not cover the check (an amount below its loan, a term that is not its term), when it is stored as awaiting the lender's answer on lending the loan amount for the check's term; an offer left open is stored as awaiting its lender, with the readings its card shows, which removes the check's examples; an unrecognized one saves nothing. With an awaiting offer's id it adds the new detail to that offer and decides again, and it refuses describing an awaiting offer anew, naming its id. An awaiting offer with a balloon or a grace period is refused, since every reading is of equal payments: the person answers its card first, then a saved one is corrected through `save_offer` with `replaces`, and one that left the check is described again. It also refuses a check with no loan, a missing lender, an unknown term, and an offer with neither a number nor a payment, which goes to the form instead. In a rolling check it also takes `part`, the loan a new offer is for: a balloon is read as a balloon on the whole loan, an awaiting one is read again with a later detail, only a grace period keeps an offer from being read again, and a call that names no part, or another part than the awaiting offer's, is refused. |
| Agent | (runner) | `POST /api/checks/{check_id}/opening`, from the opening card, saves its purpose and amount as the loan through `set_loan` before the line is stored, so a refused loan answers 422 with its reason and records nothing, then shows the term card through `ask_term` with no model call. A check that already holds a loan is refused. |
| Agent | (runner) | `POST /api/checks/{check_id}/rolling`, from the opening card's rolling type, makes a new check a rolling one through `RollingTools.set_plan`: both parts' examples are priced first, then the plan and the examples are saved together, so an engine failure or a refused plan records nothing. A fixed reply answers the line with no model call. |
| Agent | (runner) | `POST /api/checks/{check_id}/messages` with `offer`, from the offer form, saves the offer's tracks through `save_form_offer`, which puts the form's fields as the arguments of `save_offer` and calls it, so the offer is saved as the same one typed in words: same term, price, events and refusals (each track at the check's loan amount, its term open up to the longest one the form states, repaid by the method the form asked for: equal payments, equal principal, or a balloon on the whole loan amount; with the form's `grace_months` of interest alone at the start, when above 0) before the line is stored, so the model never reads the offer back from the line. A grace period that reaches the term, or one on a balloon, is refused with the engine's reason. The model's conversation records the save right after the line, as a `save_offer` call of the model's own with the tool's result: an offer in words with no save beside it would leave the model to work out whether it still has to save it. Code recommends before the turn's first call. Refuses a check with no loan, recording nothing. |
| Agent | (runner) | `POST /api/checks/{check_id}/term-confirmation`, the line of a term the page saved through `PUT /api/checks/{check_id}/term`: a check with no option, example or offer, and no awaiting offer gets the empty offer form through `ask_offer` with no model call, after the term card of a term the last term card did not show (basis `typed`), so the person sees its first payment; any other check gets a model turn, which makes the examples again at the term when the check holds only examples, or recommends on its offers. |
| Agent | `answer_offer_amount` | The lender's answer, told in the chat, on an awaiting offer whose quote does not cover the check's loan amount and term, which settles the other awaiting tracks of the same lender's offer the same way: with `covers` it saves the offer's reading (the one it holds, or the one named) on the check's loan amount at the check's term and goes back to the model to recommend; without it the offer leaves the check with an `offer.dropped` and the model says in one line what comes next. Refuses an unknown id, an offer whose quote covers the check, and a yes on an offer whose type is still open between several readings without naming one. |
| Agent | (runner) | `PUT /api/checks/{check_id}/awaiting-offers/{awaiting_id}/amount`, the lender's answer on the card of an offer whose quote does not cover the check (`covers`, and the chosen `reading`): saves the offer on the loan amount at the check's term or drops it, with every other awaiting track of the same lender's offer, before the page sends "אישור: <asked> באותם תנאים אצל <lender>, <reading>" or "לא: אין הצעה של <lender> על <asked>", the line the model answers, where <asked> is the loan amount, the term or both, whichever the quote lacks. It answers 404, 409 and 422 as the reading confirmation does, and 422 for an offer with no amount question. |
| Agent | (runner) | `PUT /api/checks/{check_id}/awaiting-offers/{awaiting_id}`, the reading the person confirms on an awaiting offer's card, saves that reading as a real offer and removes the awaiting offer, before the page sends the line "אישור: <reading>" that the model recommends on. It answers 404 for an offer the check does not hold, 409 while a turn runs or on an archived check, and 422 for a reading the offer lacks or an offer quoted for less than the check's loan, which is answered through its amount question. |
| Agent | (runner) | `POST /api/checks/{check_id}/offer-sample`, where the page sends the offer chip's sentence, tapped or typed, once the check has a loan, shows the empty offer form through `ask_offer` with no model call, and records in the conversation that the form is on the screen. |
| Agent | (runner) | `POST /api/checks/{check_id}/schedule`, a click on an option's total in the card's comparison table, with its `option_id`: `CheckTools.schedule_table` builds the option's repayment schedule (`application/schedule_table.py`) from the simulation of its latest `option.saved` event, the one its total was computed from, rather than pricing it again, since a prime option's total moves with a later Bank of Israel rate. The runner emits it with no model call and records in the conversation that the schedule is on the screen, without its rows. An option the check does not hold answers 422 and records nothing. |
| Agent | (runner) | `POST /api/checks/{check_id}/taken`, the confirmation on the reported loan's card, with the day of the loan's first payment and optionally the day the money was received: `CheckTools.confirm_taken` makes the report the check's taken loan, priced again by the engine with its first period counted in days when both days are given, and emits `taken.confirmed`, and the runner answers with one fixed line of the first payment, the months left and the balance, with no model call. `DELETE` on the same path takes the report back (`taken.withdrawn`), confirmed or not, and starts no turn. |
| Agent | (runner) | `POST /api/checks/{check_id}/term-ceiling`, from the term card's ceiling box, saves the ceiling as stated through `set_ceiling`, which on a check with no option shows the card the ceiling decides and saves its term (`confirm_term_for_ceiling`); the runner then shows the offer form with no model call and records it all in the conversation. On a check with options it saves the ceiling and the term the same way, then runs a model turn that recommends at that term. |
| Agent | (runner) | `POST /api/checks/{check_id}/unanswered`, a line nothing answers (a skip of the ceiling question or of the term card, the offer form's "אין לי עדיין הצעה" or "ביטול"), stored as the person's message with no model call and no reply, so the person goes on in the chat as they choose; the model's conversation, which must end on a model message, never holds it. |
| Agent | `set_term` | Saves a term the person typed in the conversation with no card open. When it replaces a confirmed term on a check with no option yet, it first shows that term's card, already answered, with its first payment, and tells the model to show the offer form again. A term confirmed on the card is saved by the page through `PUT /api/checks/{check_id}/term`, which runs the same tool code, before the line "אישור: N חודשים" reaches the model. Either way it prices again at the new term every offer whose lender allows it, before saving anything, and moves every other offer (a fixed term, a maximum below the new term) out of the options to await its lender's answer on the term. An offer whose grace period is at least the new term, saved or awaiting its lender, leaves the check with an `offer.dropped`. The result names the three groups, with the reason an offer left, which the model says in one sentence. The person's existing loan is priced again at any term, since no lender is asked, and the engine refuses one its grace period reaches; a mortgage check takes a term from 1 month, a consumer loan's from 6. |
| Agent | `set_ceiling` | Saves the monthly payment the person stated as the ceiling, replacing any ceiling the check held. Refuses 0 or less. When the check holds a recommendation, its result tells the model that code's recommendation against the new ceiling follows; or, when the check holds no option yet and its term is confirmed or its term card is the open question, it shows the card the ceiling decides, saves its term, and tells the model to show the offer form. |
| Agent | `update_finances` | Saves the person's net fixed income or fixed expenses, which all their checks share; once both are known, the engine's `assess_affordability` derives this check's ceiling, which replaces any ceiling the check held. Called with no field, it derives the ceiling from figures told in another check. |
| Agent | `ask` | Puts one question on the person's screen: a loan, ceiling or finances field, the offer to clone the check, or free text with two or more optional choices, under an optional Hebrew lead-in. Refuses a field the check already holds, the clone offer while the check has no recommendation, an English word in the text the person would see, and every question of a model message that asks more than one. |
| Agent | `save_examples` | Saves the example tracks for the check's loan amount and term in one call: it asks the engine's `suggest_tracks` for them (a fixed and a prime track priced from the published average rate, and a pension fund's fixed track linked to the CPI), simulates each and saves all of them as options, or none. The model takes no part in choosing them, so the check never holds some of the examples. An example already saved with the same figures is kept in place of saving it again. Refuses a check with no confirmed term, and any example once the check holds a real offer of its loan amount or an offer awaiting its lender. Its result names each example's track and compares it with each saved option of the same term, classing each gap: a first-payment gap under 2% of the larger is "זניח" and not mentioned; a total-cost gap under 3% is "במקצת" and worded so, since the total still decides; anything larger is "ברור". The classes are Hebrew because the model quotes them. |
| Agent | `save_offer` | Saves a real offer with every track it names in one call, refusing a track listed twice. A lender's tracks are alternatives for the whole loan amount, so each is simulated and saved as an option of its own; every track is priced before any is saved, so a refusal of one, which names the track, saves none. It refuses a track whose principal is not the check's loan amount, and an offer already saved with the same lender, date, maximum and figures, naming it. On a check with no term it refuses tracks of different fixed terms, since the first offer sets the check's one term, and the model asks the person which to compare. With `max_term_months` it decides the term itself, and refuses a track that names another term than the decided one or the maximum: the refusal says to pass the maximum, and, on a check with no term and for a term below the maximum, to leave `max_term_months` out when the person chose that term. The term is the check's confirmed term, or the maximum when that is shorter; before a term is confirmed, the longest the engine's offer search gives any of the tracks (below), which becomes the check's; a balloon on the whole loan follows the term of the tracks beside it. A track of a fixed term other than the check's is refused and sent to `read_offer`, or, with a structure `read_offer` does not read (a grace period, and in a loan's check a balloon), to a question whether the lender gives it at the check's term; one whose grace period is at least the check's term is refused with that reason and no question, since no answer would let it be compared. An offer whose maximum is below the check's term is saved and at once moved to await its lender's answer on the term. The maximum is stored with each option, so a later term change can price it again. With `replaces`, the ids of saved offers the person corrects, those offers leave the check, with a recommendation that names one, once every track is priced; an id that is not a saved offer is refused. A track saved in place of the person's existing loan is marked `existing` too, and takes the replaced track's `rate_changes_after_months` when it leaves them out. Its result gives each track's option and comparisons as `save_examples` does, and tells the model that code's recommendation follows. A prime track the lender stated as its whole rate today (`prime_rate_today`) is saved at the margin over today's prime that makes that rate, so the model never asks for a margin or computes one. |
| Agent | `show_chart` | Fetches the prime or the CPI's monthly change for the latest months from the engine and puts it in the conversation as a chart. |
| Agent | `show_status` | Stores a `status.shown`, at which the page shows where the check stands, and the turn ends with no reply: the page composes and words the status and its next step, so the same check always reads the same. The prompt has the model call it for "מה עכשיו?" and its like, and write nothing beside it. Refuses a check with no loan. |
| Agent | `show_scenario` | Prices every option of the check's term (a real offer always, an example only at that term, so an example of a term the check has left is not priced) on the scenario the person named (`cpi_per_year`, `prime_per_year`, or for a movement "as in the last N years" `cpi_like_last_years` / `prime_like_last_years`, which the engine averages; each passed only when named, and the model asks "3 שנים / 5 שנים / 10 שנים" when the person gave no number of years) with the engine's `simulate_scenario`, and once more on the default scenario, and puts them in the conversation as one table. When the latest table of that scenario since the latest saved option holds the same rows, it stores a `scenario.recalled` in place of a second table, and the page links to the one in the conversation. The model gets only the cheapest option on the scenario, its track, whether its lead over the next option is slight or clear (the 3% share that classes a gap between saved options), and how the scenario moves that option's total against today's calculation and why (the CPI moves a linked track, prime a prime track, each set against the figure today's calculation assumes), not the figures the table shows. It is told to reply with one sentence naming the option as preferred, slightly when the lead is slight, with that reason and no other, and to call it an example, not an offer, when the rows are examples. When that option is the one the check's recommendation prefers, the result has the model write "עדיין מועדפת". Refuses a check with no such option. After the turn, the runner itself puts up the form for the movement, prime first, that no table since the latest saved option named (`scenario_offer_next`): "סימולציה למקרה שהפריים יעלה", one box for the yearly rise, sent as "סימולציה: הפריים יעלה X% בשנה". The code, not the model, decides, so a simulation is never offered twice on the same offers. |
| Agent | `choose_option` | Recommends the saved option the person said they want, with their words, while it fits the ceiling (below). |
| Agent | `report_taken` | Shows the person the loan they report taking on a saved real offer, to confirm: the offer's track with any term its lender approved otherwise (`annual_rate`, `prime_spread`, `term_months`), priced by the engine as an offer is, or the offer as saved when nothing differs, and the day it started when the person stated one. It stores the report and a `taken.proposed`, and the turn ends with no reply. Nothing counts as taken until the person confirms. The prompt has the model report the offer as saved when the message states no other terms, taking none from earlier messages. Refuses an example, the person's existing loan, a rate of the other kind of track, and a check whose taken loan is confirmed. |
| Agent | `taken_paid` | Answers what the person paid on the loan they confirmed taking by a day (`as_of`, today when omitted; a day before today is refused): the payments that fall due by it, the principal and the interest paid in them, the interest of the payments after it and the balance, to the shekel ([domain rules](../domain-rules.md#a-taken-loan)). It reads the offer's saved simulation, with no engine call; for a loan approved on other terms it asks the engine for their simulation, and refuses when its balances are no longer the stored ones. Refuses a check with no confirmed taken loan. |
| Agent | `if_prime_moves` | Prices a loan on prime moving as the person describes: the loan they confirmed taking, or with `option_id` an option of one track they have not taken, as if first paid a month from today, which the result has the model say (`steps`, each a `from_month` as YYYY-MM and the `points` prime moves then; the prompt has the model pass one item per move, so a quarter of a percent every half year for two years is four) with the engine's `simulate_prime_steps` ([domain rules](../domain-rules.md#a-taken-loan)). Returns the payment from each move's month with the loan's annual rate then, and the loan's whole interest and total paid, each amount beside the figure on today's terms (the prompt has the model set every shekel amount in bold and close with the total paid), and with `as_of` the balance on that day. Refuses a loan at a fixed rate, an option of several tracks, a month whose payment already fell due or that is past the loan's end, a rate that moved since the report or since the option was saved, and with no `option_id` a check with no confirmed taken loan. In a regular loan's turn, the prompt sends a question about one option and prime moving in a named month, or more often than yearly, here and not to `show_scenario`. |
| Agent | `if_repaid_early` | Prices a sum the person can repay early (`amount`): on the loan they confirmed taking, right after the payments that fell due by today; while none is taken, on the check's one offer, or with `option_id` on an option of one track, before its first payment, which the result has the model say, with the engine's `simulate_early_repayment` ([domain rules](../domain-rules.md#a-taken-loan)). Returns the balance before and after the sum, and the payments still ahead as they are, at a lower monthly payment over the same months, and over fewer months at a payment no higher than today's, each with the interest still ahead and the interest saved, before any early repayment fee (the prompt has the model give the two ways a line each, and for an offer end by saying that reporting the loan as taken makes the figures those of the real loan). Refuses an option of several tracks, a balloon track, a sum that leaves no balance, a loan whose payments all fell due, a rate that moved since the report or since the option was saved, and with no `option_id` a check with no taken loan and no offer; with several offers it tells the model to ask which, with a choice per offer. |
| Agent | `set_rolling_plan` | In a rolling check, changes any of the plan's four figures the person asked to change, and brings each part's offers and example to the new plan ([domain rules](../domain-rules.md#a-rolling-check)). Everything is priced before the one save that writes it. Returns the plan with the offers priced again, those that wait on their lenders and those that left. Refuses figures that make no plan, naming the one at fault. |
| Agent | (runner) | `POST /api/checks/{check_id}/rolling-chat`, from the opening card's rolling type, marks a new check with no message as collecting a rolling plan's figures and asks for the first one in a fixed reply, with no model call. |
| Agent | `open_rolling_plan` | In a check that collects a rolling plan's figures, opens the plan from the four the person gave and an optional goal, through the `RollingTools.set_plan` of the opening card's route. The turn then ends with the card's fixed reply and no further model call. Refuses figures that make no plan, naming the one at fault, and an example the engine cannot price; nothing is saved then. |
| Agent | `sum_tracks` | In a mortgage folder, totals the balance, first payment and total paid of the open tracks the model names, and of the folder's other open tracks, each total the exact amounts added and then rounded to the shekel (`plan_totals` of `domain/models.py`), as the checks list adds them. The model may pass limits on a track's balance, months left, first payment or total paid (`where`), and code keeps the named tracks that pass them all, so the model reads the question and code compares and adds. The state message's `tracks_total` holds the same totals for every open track; the prompt has the model call this tool for every other total of more than one track and for every limit on a figure, never add or compare figures itself, never answer that a total is not computed, and answer which tracks to repay to reach a payment or a balance by calling it on several sets of tracks in one turn. Refuses a check that is not a mortgage folder, and a name that is not exactly one open track's, listing the open tracks. |
| Agent | `refinance_at_average` | In a mortgage folder, prices each open track the model names whose rate is above the average bank rate on new tracks of its kind at that average, over its months left, and returns the difference in the total paid per track and in all; a prime track is priced at the entered average margin, a linked track whose rate changes is compared over the months up to the change, and a prime track with no margin entered and an unlinked track whose rate changes are named as not compared ([domain rules](../domain-rules.md#a-mortgage-folder)). Without `table` it returns the figures and tells the model to answer in a few sentences and offer the table; with `table` it stores `refinance.shown`, or `refinance.recalled` when the latest table holds the same rows and totals, and returns none of the figures, so the model writes a sentence or two beside the table instead of reciting it. In a folder planned from a bank's offer (a plan whose state is `offered`) the same figures weigh that offer: the basis speaks of the offered rates, not of refinancing, the answer ends with what to ask that bank for, and the table carries `offer: true`. |
| Agent | `track_statement` | In a mortgage folder, returns the stored lines of the statement or the plan about the open tracks the model names, for a detail the state block's tracks line does not hold. |
| Agent | `set_mortgage_ceiling` | In a mortgage folder, saves the payment the person stated as the mortgage's ceiling on the folder's plan, in place of any it held, and emits `ceiling.set` on the folder. The ceiling is the most the first payments of all the tracks together may be; no track holds one. Returns the ceiling beside those payments today and whether they are within it. Refuses a check that is not a mortgage folder, and a folder before its tracks are loaded, which has no plan to hold the ceiling. |
| Agent | `set_track_terms` | In a mortgage folder, changes the terms of the open tracks the model names, every change of one message in one call and one transaction. Each changed track's check saves the term and prices its loan again at it, as a term saved on a loan does, and gets its recommendation again. The change is kept only while the tracks' first payments together stay within the mortgage's ceiling, or come down when they were already above it; otherwise nothing is saved and the refusal gives the model the payments and the ceiling. A mortgage with no ceiling keeps any change. Emits `mortgage.terms_changed` on the folder and returns each changed track's first payment with the payments together before and after. Refuses a name that is not exactly one open track's or is given twice, and a term outside the mortgage terms the analyzer prices. |

The model gets only two of the engine's tools, `simulate_loan` and `market_series`
(`MODEL_ENGINE_TOOLS` in `adapters/engine_mcp.py`). The example tracks, the scenario pricing, the
term searches, the largest loan, the ceiling formula and the readings of an offer are engine
tools too, but only the check tools call them, so the rule behind a proposed term, a derived
ceiling, an offer's reading or a remedy is fixed in code rather than left to the model's choice
of tool:

- **The proposed term.** Any purpose gets `shortest_comfortable_term`: the shortest term at which
  both unlinked example tracks fit the ceiling, else 120 months, since a limit
  the person knows decides the term. Without a ceiling, the assumed 1,000 ₪ is searched the same
  way, so typing it as the ceiling confirms the same term. The card's question carries this basis
  (the rule, its amount and whether the term fits it), so the card states the assumption. The
  pension fund example is left out of both searches: few lenders offer a linked loan.
- **An offer that leaves the term open** ("up to 84 months") is priced at the check's confirmed
  term, since a lender's term is a limit, not a fixed number; one whose maximum is below that
  term awaits its lender's answer on the term instead, so every option compared runs for the
  check's term. When the term changes, in the check or in its clone, `set_term` prices again
  every offer whose lender allows the new term, and holds the others for their lenders. An offer
  saved before any term is confirmed takes the shortest term its own track allows (the longest of
  these for an offer of several tracks), by the same two rules:
  `propose_offer_term` without a ceiling, `shortest_comfortable_offer_term` with one, else the
  offer's longest term. A balloon on the whole loan is not searched: it follows the term of the
  tracks beside it in the offer, and takes the longest term when it has none beside it.
- **The derived ceiling.** `update_finances`, and `PUT /api/checks/{check_id}/finances` from the
  page's figures panel, save through one function (`application/finances_saving.py`), which calls
  `assess_affordability` before it stores anything. The figures are the person's and the ceiling
  the check's: a save derives the ceiling of the check it was made in, and the person's other
  checks keep theirs. The ceiling given last, stated or derived, wins.
- **The reading of an offer in words.** The model only extracts figures; the readings, their
  first payments and the choice between them come from code. When the offer states a number and
  quotes a payment, a reading fits when its first payment is within 1% of the quoted payment;
  exactly one fit identifies the offer, whatever its type words say, several fits go to the
  person's card, and no fit means the type was not recognized. An offer with only a number or
  only a payment always goes to the card. On a card, "פריים" keeps only the prime readings when it
  has some, and "צמוד", else "קבוע", marks the linked, else the unlinked fixed reading as likely.
  In a rolling check the same holds for each part, a balloon's readings being balloons.
  The readings and the fit rule are in [domain-rules.md](../domain-rules.md#reading-an-offer). An
  awaiting offer is left out of every recommendation until the person confirms one of its
  readings, because a reading that is a guess must not be compared as if certain. An offer whose
  quote does not cover the check (less than its loan, a fixed term other than its term, a
  longest term below it) awaits even when identified, until the lender says whether it lends the
  loan amount for the check's term on the same terms, because the check compares single loans of
  its amount over its term, and a lender who quoted otherwise may not lend so.

A change of the ceiling or of the figures, while the check holds a recommendation, makes code
recommend again before the model's next call, so the card is checked against the new ceiling,
and the change's `next_step` tells the model that the result follows. The page sends a line in the
person's name for a figure saved on the panel, so the model explains the new ceiling in the chat.

The engine's tools are listed from the running engine at startup, so the agent follows the
engine's schemas. An engine tool returns its result twice: as text, which is all the model's
context receives, and as structured content, kept as the tool message's artifact, which goes to
the page in the `option.saved` event and never reaches the model. For `simulate_loan` the text is
a short summary and the structured content also holds the month-by-month schedule; for the other
tools the text is the result as JSON. Money is a decimal string in both directions.

A tool that refuses (a missing field, an unknown option id, an option above the ceiling) raises an
error whose message tells the model what is wrong and what to do next, and the model reads it as
the tool's result and corrects the call.

## The admins

An admin is a person whose Google address `ADMIN_EMAILS` lists. An admin may use the retry phrase
([Turns and the turn cap](#turns-and-the-turn-cap)) and may enter the average margin on mortgage
prime tracks, which the engine cannot fetch
([Market data](../market-data.md#the-entered-prime-margin)).

An admin's turns run on a graph of their own (`AdminRoute`), built like everyone's over the same
conversations with one more tool, `ask_prime_average`. The system prompt is the same for every
person and names nothing of it: what the model knows of the tool is its description, which only
an admin's turn carries, so for anyone else the form does not exist and "קבע מרווח ממוצע
למשכנתאות פריים" is an ordinary message. An admin asks for the form in words of that kind, a wish
to set or update the figure; a question about the average is answered as anyone's. The runner
notes an admin's id at each of their sends, so every later turn of theirs reads a conversation
that may hold a call of that tool with the tool present.

The tool takes only the margin the admin wrote, when they wrote one. It puts the form of kind
`prime_average` on the screen, starting at that margin, else the stored one, and at the stored
month, with the latest month the engine records a margin for, and ends the turn. Nothing is
recorded until the admin saves the form, so the model's reading of the message is only a
starting value they see first. The form posts to
`POST /api/checks/{check_id}/prime-average`, which refuses anyone but an admin (403), has the
engine record the margin before the line is stored, and answers with a fixed reply naming the
margin recorded and the one it replaces, with no model call. Each record logs the warning "prime
average recorded" with the admin's id, the margin and the month. Production's agent emails the
admins a reminder of it ([Workers](../workers.md#remind_admins)).

## The recommendation

Code makes the recommendation; the model only explains it
([ADR 0016](../adr/0016-code-chooses-the-recommendation.md)). Before each model call the model
node asks `recommendation_due` of the check's tools whether the card still describes the check.
It does not when the check holds options of its loan amount and term and the recommendation is
missing, of another amount or ceiling, names an option no longer among them, or is older than one
of them: an offer just saved, by a tool or by the page, a term or an amount changed, a ceiling
set. Then `recommend` runs, with no model call, and the conversation records it as a `recommend`
call with its result, made in the model's place (`code_call`), so the model writes its reply from
that result. A later turn reads the conversation without the recommendations recorded before the
person's latest message: each describes the check as it was, and with them in view the model
reasons at length before a call as plain as saving a new ceiling. `recommend` reads the loan and
the ceiling from the stored check, and the amount the person asked for is the amount recommended:
nothing sizes it. Its rule:

- only options of the check's loan amount and term count. Offers count at any term, since saving
  the term prices an open offer at it, and saving a real offer removes the examples;
- the preferred option is the cheapest in total paid among those whose highest recurring
  payment in today's calculation fits the ceiling, or among all of them without a ceiling.
  Fits means at or below the full ceiling in whole shekels, with no safety margin, and each
  option is judged on its own. A balloon is paid once at the end, so it is not a recurring payment;
- the alternative is the next cheapest by the same rule, when there is one;
- when the person chose an option, `choose_option` recommends it with their words, and the rule
  keeps it while it stays among those options and fits the ceiling.

The card's sentence of why is Hebrew text code picks by the case of the rule (cheapest, the only
one that fits, none fits, the only offer, the person's choice), never the model's. `choose_option`
refuses an option of another amount or term, an unknown id, naming the options it can choose, and
an option above the ceiling, telling the model what to say.

A choice is a preference; a loan the person took is a fact the check then holds. `report_taken`
shows the loan to confirm, on the terms its lender approved, and the person's confirmation with the
day of its first payment makes it the check's taken loan
([domain rules](../domain-rules.md#a-taken-loan)). From then the state message carries a
`taken_loan` line with the lender, the payment, the months left and the balance today, from which
the model answers, `taken_paid` splits what is paid by today, or by a day ahead, into principal and
interest, `if_prime_moves` prices the loan on moves of prime the person describes, as it prices
an option not taken when the model names one, and `if_repaid_early` prices a sum repaid early on
it, or while no loan is taken on the check's one offer; `set_loan`, `set_term`, `save_offer`,
`save_examples`, `read_offer` and `choose_option` refuse, telling the model to say that the report
can be taken back on the loan's card or a new check opened; and code recommends no more. The offers
stay as they were, so the page shows them beside the loan.

When no option fits, the term is the person's to keep, so the lowest payment today is recommended
and the card marks it above the ceiling. An option whose worst historical window alone passes the
ceiling fits it: the card shows that payment, and the recommendation's message says nothing of it.
Its result names the remedy the model offers the person once: the shortest term up to 120 months at
which an unlinked example track fits, with the tracks that do and their payments; else the largest
loan that fits at the confirmed term (`largest_comfortable_loan`, at 120 months while no term is
confirmed), with the question whether to borrow less or put in more own capital; else that no loan
the analyzer prices fits. A check with real offers is measured by its offers alone, and no term is
named for a balloon on the whole loan, whose payment a longer term does not lower. The result tells
the model to change neither the amount nor the term until the person chooses, and that a kept term
leaves the recommendation standing.

The result gives the preferred and the alternative option's term and figures as they stand,
`preferred_figures` and `alternative_figures`, and the reply quotes only those, so it never repeats
figures from before a term change. An option whose payment never changes has no worst period in
history: its figures say `payment_changes never` in place of the three historical figures, so the
model has no period to describe. A grace option's payment does change, at the end of its grace
period, so its figures never say that: they mark the first payment as interest alone for the grace
months and give `payment_after_grace`, and the message's first line states both payments. When the
preferred option fits a ceiling, it also gives `preferred_ceiling_margin` and
`alternative_ceiling_margin`: how far each option's highest payment today is below the ceiling, in
shekels and as a share of it, so the reply states the distance beside that payment, in numbers the
model did not compute. When the preferred option's term may move (an example, or an offer that
leaves its term open), the engine's offer search finds the shortest term at which its track still
fits. When none shorter fits, the nearest term 6 months below still counts if its payment today
passes the ceiling by 1% of it or less (`CEILING_NEAR_MISS`), since a ceiling the person names is a
round figure. Such a term comes back as a `next_step` with its payment today, any excess over the
ceiling and the total it saves, telling the model that the term card for it follows the reply, where
the person confirms it or keeps their term. The runner, not the model, shows that card after the
turn, once per term: a turn that ends on another question leaves it to a later recommendation, and a
term a card already showed is not offered again. The card states those figures, not the reply, since
the person decides on the card. It is priced on the recommended option, so unlike a card priced on
the lender examples it names no market rate. A term confirmed before the ceiling was known is
otherwise never revisited.

The result also gives each named option's price, `preferred_price` and `alternative_price`, as
[domain rules](../domain-rules.md#the-price-of-an-offer) defines it: its interest cost over the
principal and its rate today against the average bank rate on consumer loans, or on top of the
CPI for a linked loan; a mortgage's fixed track is set against the average of mortgage tracks of
its kind. `save_offer` gives the same price with each saved track. The prompt has
the reply state the interest cost wherever it states a real offer's payment, except in the
message that presents a recommendation, and never call a payment low or good only because it is
under the ceiling: the ceiling says the person can carry it, not that the loan is a good one.

The message that presents a recommendation is as short as the decision allows, since the card
beside the conversation holds every figure. Its first line opens with **ההמלצה שלי:** and names
the preferred track with its payment today. Its second line gives the reason in words, with no
figure, naming the alternative: "היא הזולה בסך הכול מבין ההצעות שבתקרה שלך, ואחריה קרן פנסיה
הראל." The page turns the heading, each lender's name and the words "בסך הכול" into links to the
preferred track, that lender's offer and the comparison table, so the reader reaches the figures
from the words rather than reading them twice. A sentence follows only for what the card does
not say: why the recommendation was replaced, that it is above the ceiling, or, for a single
offer, the suggestion to bring another. When a change such as a new ceiling keeps the preferred
track the card already showed, `recommend` adds `preferred_unchanged`, and the reply is one
sentence on what is new ("ההמלצה שלי נשארת, והיא עומדת בתקרה שלך.") in place of the message.

When the recommendation's card holds one option alone, nothing is ranked, so the result adds
`only_option`: the model presents it as the only offer so far, never as preferred or recommended, in
a message that opens with **ההצעה שבדקתי:** in place of **ההמלצה שלי:** and only suggests
getting another offer to compare. "One option alone" is `compares_options` in
`domain/models.py`: the options the card shows, those the recommendation names and every other one
for the check's term, number one. The checks list's chip and the page's card labels follow the same
rule.

A rolling check gets a recommendation of its own, one offer for each of its two parts, by the pair
rule of [domain rules](../domain-rules.md#a-rolling-check). It is made at the same points, and also
at the end of a turn whose last tool changed the offers with no model call after it. The person's
picks are read from the latest `rolling.recommended` event, since a saved offer withdraws the
stored recommendation and must not lose them.

A recommendation is stored with the loan amount and the ceiling it was checked against, or none,
so it reads as checked or unchecked, and with the person's words when they chose it; the
`recommendation.presented` event says which. An error from the engine itself during this step ends
the turn as a failure, since after the agent's own validation it means a broken invariant.

The model can write a recommendation on a check that has none, since it holds no option of its loan
amount and term. So the model node reads each reply before it enters the conversation: a reply with
a line that opens with either of the two headings is discarded, and the model is told once to write
it without a recommendation. The second reply stands. A discarded reply is only ever streamed live,
never stored.

Only a turn's first call reads what the person wrote; every later call acts on tool results already
in the conversation. Those calls run on a model instance of their own, built with
`LLM_FOLLOW_UP_EFFORT` of `params.sh` (`none` for an OpenAI model): an OpenAI reasoning model thinks
that long before it answers, while a turn's first call keeps the provider's default. An xAI model
always thinks, so `none` is refused for one at startup and `params.sh` sets `low` or more. A
recommendation code made is no model call, so a turn that opens with one still reads the person on
its first call.

The agent speaks only in answer to a message, so a reply that promises results later ("אעדכן",
"אחזור אליך", "אחזור ו...", "רוצה שאחשב", "זה לוקח כמה שניות", "אני הולך ל...") leaves the person
with no answer. A reply without tool calls that holds one of those phrases is discarded the same
way, with a warning naming the check, and the model is told once to make the calls now or say what
no tool calculates.

The person reads Hebrew only, while the prompt and the tools' results name tools and fields in
English; the words a reply may quote, such as a gap's class, are Hebrew in the results. One
pattern, two Latin letters in a row, guards every text the person sees. A reply with a match
the person did not write themselves, such as a lender's name, is discarded and rewritten once in
the same way, and the words are logged as a warning with the check's id. The runner stops
streaming such a reply at the word and sends `message.retracted`, so the page drops it. `ask`
refuses a question, a choice or a lead-in with a match, so the model calls again in Hebrew.

## Turns and the turn cap

A person's message, sent to `POST /api/checks/{check_id}/messages`, starts a turn that runs as a
background task ([Workers' responsibilities and flows](../workers.md#checkrunner-turns)).

Every model call sends the whole conversation as is, tool calls and results included; nothing
trims or summarizes it, and provider caching keeps the repeated part cheap. A mortgage folder is
the exception: its answers are computed from the tracks as they are now, and a model that reads
an earlier reply as its own turn repeats it, even one that says a total is not computed. So in a
folder the model reads only the current turn as messages, after a note that lists the person's
earlier messages and quotes the latest of them with its reply, so a follow-up on that reply
still has it in view. The note leaves out the lines each track was loaded from, which the track's
check stores as its opening message: the state block gives each track as it is now, and
`track_statement` returns a track's lines when a question needs a detail only they hold.

An [admin](#the-admins) who sends "נסה שוב, אח שלי" (commas, periods, exclamation and question
marks ignored) has their last message that is not that phrase sent again, answered
on `LLM_RETRY_MODEL` over the same whole conversation. A summary would save little: the system
prompt and the state block, which no summary shortens, make up most of each prompt, and writing
one costs a model call before the retry starts. The phrase is stored as the person typed it, the
old reply stays, the retry's reply and tool calls join the conversation, and later turns see all
of it. For anyone else, or in a check with no earlier message, the phrase is an ordinary message.
Each retry logs a warning, "retrying the previous message on the stronger model", with the
check's id and the model, so the shipped log level shows every retry. A turn of 15 seconds or
more (`SLOW_TURN`) logs the warning "slow turn" with the check's id, its seconds and its model
calls, which tells a long chain of tool calls from one slow model call.

The page's market-data sample ("פריים ומדדים") goes to `POST /api/checks/{check_id}/market-sample`
instead, when the person sends it as given, apart from spacing and a closing period, question mark
or exclamation mark. Its turn makes no model call: `application/market_answer.py` reads 60 months of
the prime and 12 of the CPI's monthly change from the engine and writes one line on each (the prime
as of the data's date, its range and how many times it changed between months; the CPI's total
change and its monthly range), followed by the two charts. The data changes only when the Bank of
Israel moves its rate or a month's CPI is published, so a model would only reword the same figures.
The exchange is appended to the check's conversation, so a follow-up question reaches the model with
it. It passes the same guards as a message, the cap aside, as do the runner's other replies written
without the model: the opening card, a confirmed term that brings the offer form, the offer chip, a
ceiling typed on the term card, and a line nothing answers (a skip of the ceiling question or of
the term card, the offer form's "אין לי עדיין הצעה" or "ביטול"), which gets no reply at all.

A mortgage planned from an empty folder's form goes to `POST /api/checks/{check_id}/mortgage-plan`
and loads the same way. The runner asks the engine's `plan_mortgage` for the tracks,
`application/mortgage_plan.py` turns them into figures, and the renderer writes them as the person's
message, under the lender "תכנון", and as the tracks `CheckTools.add_mortgage_tracks` takes. The
folder then holds the planned tracks as it holds a bank's: each is a check of its own, marked as the
existing loan. The conversation records that they are a first plan at the market's averages, not a
bank's offer. A plan with a bank's offer asks the engine for the tracks at the offer's rates; the
text names that bank, states each track's amount and term ("סכום", "ל-240 חודשים") rather than what
is owed, and the conversation records the offer, not yet taken.

A mortgage the person holds also loads from their bank's payoff statement, a PDF sent to
`POST /api/checks/{check_id}/statement`. `adapters/pdf_text.py` rebuilds the file's text from
where each character sits on its page, since a PDF stores Hebrew in the order it was drawn:
characters at one height make a line, a line's words read right to left, and a Hebrew word's
letters are put back in order. It knows no bank's labels or layout. The text is then read by a
model call apart from any turn (`adapters/structured_reader.py`): the short instruction of
`application/prompts/mortgage_reading.md`, the text as the only message, no tools and no history,
answered in the JSON of `READING_SCHEMA`, and recorded in `model_calls` under the kind
`statement`. `application/statement.py` takes each figure as printed, names the totals the
statement prints that its tracks do not add up to, and turns the tracks into the figures
`mortgage_text.py` writes, and prices each through the engine, so a track whose computed first
payment is far from the statement's points the person at a figure read wrong. The runner stores
them as `statement.read`, which the page shows for the person's confirmation. A figure the
person corrects there goes to `PUT /api/checks/{check_id}/statement`, which prices the tracks
again and stores them as a `statement.read` that takes the card's place, with no model call.
`POST /api/checks/{check_id}/statement-confirmation` then loads the tracks last stored as a
planned mortgage's tracks load, with no model call. The file itself is never stored.

The page offers a sample statement to download, `frontend/public/sample-payoff-statement.pdf`: a
made-up bank's statement of six tracks. Uploaded byte for byte, it makes no model call and is not
counted: `application/statement_sample.py` recognises the file by its SHA-256 and holds its
reading, with each track's dates counted in months from today, so the sample is the same mortgage
on any day. The reading then takes the path of any other, through the card and the confirmation.

`CheckTools.add_mortgage_tracks` loads from 1 to 12 tracks, each as its figures and the lines that
describe it. `application/loaded_tracks.py` computes each track ([domain
rules](../domain-rules.md#loading-an-existing-mortgage-track)) and the engine prices every track
once, before any check is created; a track missing a figure, ended, out of the engine's ranges or
refused by it creates no check. Each created check opens with the track's lines as the person's
message, uncounted, and gets the loan, the months left as its confirmed term, the track as its
lender's offer marked `existing` at that price, and code's recommendation, with no model call. A
check the engine or a tool refuses while it is built is deleted, its track is named `failed`, and
the remaining tracks are still loaded; any other error fails the load. The runner then starts each
created check's conversation with the track's lines, a line naming the track, the save recorded as a
`save_offer` call with the result `LOADED_TRACK_SAVED`, and a closing line, so that check's first
turn reads the track as saved.

A load is one save. `CheckTools.add_mortgage_tracks` writes the tracks' checks with their events,
the folder's lender, the plan's rows and the folder's `mortgage_tracks.added` inside the tool
dependencies' `transaction`, and the runner widens it over a plan's `mortgage.planned`, its
comparison table and its notice. The transaction is the event sink's `saved_together`
(`application/event_sink.py`): it opens the storage's transaction, in which every repository call of
the task shares one database session (`adapters/postgres/sessions.py`), and publishes the events
emitted inside it only once the database has kept them. A failure rolls all of it back and publishes
nothing, so a folder never holds part of a mortgage. The conversation each track's check opens with
is written after the save, since LangGraph's checkpointer has a connection of its own.

Every load records its tracks in the folder's plan (`mortgage_plans` and `mortgage_tracks`,
[Data model](../data-model.md#postgres)) before it stores `mortgage_tracks.added`: the plan form
passes what it planned with, and a confirmed statement makes a held one. The tools read
a folder's tracks, their order and its offer from the plan; the events tell the page and the
conversation what happened.

The question on how שפיצר and קרן שווה differ, which an option's card offers as a link, goes to
`POST /api/checks/{check_id}/methods-question`, as does the same question typed as given, apart
from spacing and a closing punctuation mark. Its turn makes no model call either: the answer is
one fixed text, `METHODS_ANSWER` of `application/methods_answer.py`, since the difference is the
same for every loan. The exchange is appended to the check's conversation as the market sample's
is, so a follow-up question reaches the model with it. The page sends the question only while the
conversation holds no answer to it: a repeat scrolls to the answer already there and outlines it,
with no request.

A message the model answers costs model calls, so a person may send at most `AGENT_TURN_LIMIT` of
those (20), across all their checks, in any rolling window of `AGENT_TURN_WINDOW_HOURS` (24).
`AGENT_TURN_LIMIT_OVERRIDES` replaces that limit for the people it names, by lowercase email. A send
code answers is not counted and is never refused by the cap. The window has no reset: each counted
message leaves it one window after it was sent, so messages free one at a time. Over the cap the API
answers 429 with the time of the next allowed message in the body and in `Retry-After`. The runner
stores a `message.counted` event beside the `message.user` of each send that reaches the model, and
the count is read from those events and from `deleted_event_times`, so it survives restarts and
deleting a check gives no messages back; the copies a clone takes of its source's events are not
counted again, and the message that loads mortgage tracks counts once however many checks it
creates, since the runner starts their conversations with no message of the person's. `GET
/api/auth/me` reports the same count as the person's message status: the limit, the messages left
and, once one is used, the time the next one frees.

`DELETE /api/checks/{check_id}` removes a check's saved conversation, then, in one transaction, the
check, its options, its awaiting offers, its recommendation and its events. The conversation goes
first and lives in the checkpoint tables, so a failure between the two leaves a check that can be
deleted again. The person's finances stay, since they belong to no check. While the check runs a
turn the route answers 409. Only the times of messages still inside the cap's window stay, with no
text, in `deleted_event_times`; the next delete of any check removes those that have left the
window.

The cap counts messages, not model calls, so one turn is also bounded: it may take at most
`TURN_STEP_LIMIT` (40) graph steps (`application/agent_graph.py`), where a model call is one step
and the tool calls it asks for, run together, are one more. A first recommendation takes about 13.
A model that keeps calling tools past the limit ends the turn with `turn.failed`, like any other
failed turn. A model that asks for the same tool calls with the same arguments a third time in a
row (`SAME_CALLS_LIMIT` is 2) ends it the same way at once: a repeated call's result cannot differ,
so the model is stuck, and the turn does not pay for the same call up to the step limit.

## Events

Each check has an append-only event log in Postgres; the stream
`GET /api/checks/{check_id}/events` replays it and then follows live events as server-sent events.
It subscribes before it reads the log and skips duplicates by sequence number, so nothing between
the two is lost, and a reconnecting browser sends `Last-Event-ID` and gets only what follows. A
keepalive comment goes out every 15 seconds. The stream stays open when a turn ends, since the
person may send another message.

| Event | Meaning |
|---|---|
| `message.user` | The person's message. |
| `message.counted` | Stored right after the `message.user` of a send that reaches the model; the message cap counts these. It carries nothing, and the page does not listen for it. |
| `message.delta` | The reply's whole text so far while the model writes it. Live only, never stored. |
| `message.retracted` | A reply being written that showed an English word, which the page drops while the model rewrites it. Live only, never stored. |
| `message.assistant` | A complete model message with text, under the message id its fragments carry. |
| `loan.set`, `term.set` | A tool saved the loan or the confirmed term. |
| `rolling.collecting` | The person asked to build a rolling plan in the chat: the check's turns collect the plan's four figures until it becomes a rolling check, a loan's or a mortgage folder. No data. |
| `rolling.set` | A rolling check's plan was saved or changed: the price, the own capital, the sale price, the months, the goal, and the amounts of the two loans (`regular`, `balloon`). |
| `ceiling.set` | The person stated a ceiling; carries it with the source `stated`. |
| `finances.updated` | A figure was saved; carries both figures, the ones missing, the check's ceiling and its source after the save, and, when this save derived the ceiling, the engine's two caps with their shares. |
| `question.asked` | The runner put up the scenario form after a scenario table (kind `scenario`, with the movement it simulates), the term card of the shorter term a recommendation suggested, the terms card of longer terms for a recommended offer above the ceiling that fits at one of them, or the ceiling question (with `above`, the ceiling and the new highest payment, when the person's change to the loan passed it), or the model asked one question, or put up the term card (kind `term`, with the term, its first payment and `basis`: how the term was chosen, `first_payment_target` or `ceiling` with the amount and whether the term fits it, `shorter` for the shorter term a recommendation suggested, with the ceiling, the term it shortens, the highest payment today, its excess over the ceiling when a near miss, and the saving, or `typed` with `ceiling_set`, whether the check held a ceiling then; and, on every basis but `shorter`, `market`: the published average rate the card was priced at, with its month), the terms card (kind `terms`, with the direction, the recommended option's lender and source, the ceiling and a row per term; for a balloon on the whole loan also `balloon`, with its `current_term_months` and `payment_changes`, true when the track is at prime or linked to the CPI, or its fixed rate changes on a set date, and in each row `interest`, the total paid minus the loan amount and the fees, and `balloon_due`, the sum due at the end of that term) or the offer form (kind `offer`, with what the person already said); the page renders it with a control. |
| `chart.shown` | A market series for the page to draw: which series, its date and its monthly values. |
| `status.shown` | The person asked what to do now; the page shows the check's status as its events up to this one give it. No data. |
| `scenario.shown` | Every saved option priced on a scenario: the scenario with its defaults filled in, the values the person named, and per option the fields its card names it by, its payment today, highest payment and total on the scenario, and its highest payment and total in today's calculation. |
| `schedule.shown` | An option's month-by-month repayment schedule on today's assumptions: the fields its card names it by and its figures, a row per month (payment, interest, principal, balance), its one-time and monthly fees, and the totals: the option's total paid, its principal, and the interest that remains of the total. A snapshot, so a later reprice or removal of the option leaves the table as shown. |
| `taken.proposed` | The loan the person reports taking, to confirm: the offer as its lender quoted it and the loan as approved, each in an option's shape, whether they differ, and the day the person stated, if any. |
| `taken.confirmed` | The person confirmed the loan they took: the offer's id, the loan as approved in an option's shape, whether it differs from the offer, the day of its first payment, and the balance left after each monthly payment. A loan confirmed with the day the money was received also holds that day (`paid_out_on`) and the engine's simulation of it (`result`), which its schedule is drawn from. |
| `taken.withdrawn` | The report of a taken loan was taken back, so the check compares its offers again. No data. A clone copies none of the three. |
| `scenario.recalled` | A scenario asked for again while its latest table holds the same rows: the scenario and the values the person named, by which the page finds that table. |
| `refinance.shown` | A mortgage folder's named tracks against the bank average of their kind: per track its rate, the average with its month and the verdict, its first payment today and, above the average, at it with the difference in its total paid (for a track whose rate changes, up to the change, with `rate_changes_month`), or why it is not compared; and the first payment of all the folder's open tracks today and at the average, with the sum of the differences. |
| `refinance.recalled` | The same comparison asked for again while the latest `refinance.shown` holds it; the page links to that table. No data. |
| `check.archived`, `check.restored` | The person archived the check, with the time, or restored it; the page closes the conversation with a note on the first and removes the note on the second. |
| `check.cloned` | Left on the source check after a clone, naming the copy; the page adds a handoff note to the source's conversation, with a button to the copy, and the source stays open. A clone does not copy it. |
| `mortgage_tracks.added` | Stored on the folder a mortgage's tracks were loaded into: the checks created, in order (`check_id`, `position`, `name`, `amount`, `term_months`), and the tracks skipped (`position`, `name`, `reason`: `missing`, `ended`, `amount`, `rate`, `term`, `change`, or `failed` for a check refused while it was built and deleted before this event, and the `missing` figures). |
| `mortgage.folder` | The person made a new check, with no loan and no message of theirs but those that built a rolling plan in the chat, a mortgage folder: it holds no loan, and the tracks loaded into it open as checks of their own. No data. |
| `mortgage.planned` | A mortgage folder's plan form loaded its tracks: the amount, the term the plan ran at, `payment_ceiling`, the ceiling asked for or null when a term was given, `first_payment`, the tracks' first payments together, and `offer` (`lender`, `fixed_rate`, `prime_margin`, `linked_rate`) when the plan was a bank's offer, absent otherwise. |
| `mortgage.terms_changed` | A mortgage folder's chat changed the terms of tracks: `changed`, each track's `check_id`, `name`, `term_months` and `first_payment` at the new term; `first_payment`, the first payments of all the tracks together after the change; and `payment_ceiling`, the mortgage's ceiling they were held against, null with none. |
| `statement.read` | A statement the person uploaded was read: the bank, the statement's date and totals, the totals its tracks miss (`missed`), and each track's figures, waiting for the person's confirmation. Each track carries the first payment the engine prices it at (`computed_payment`), whether the statement's payment is a different one, by the statement rule of [domain rules](../domain-rules.md) (`differs`), and why it cannot load, if so (`problem`). `revised` is true on the record of the person's corrections, which takes the earlier card's place; a track they changed has `edited`. |
| `track.loaded` | The first event of a check created for a track of an existing mortgage: its name, amount, months left, rate kind (`fixed`, `prime` or `changing`), rate today, CPI linkage, change month, lender, `payment`, the bank's next payment beside code's first payment when the two differ by more than 1%, or null, and `source_check_id`, the check whose chat the track was described in. |
| `option.saved` | An option was saved; carries its loan, source, lender, offer date, longest term, figures and `existing`, whether it is the person's existing loan, with the engine's full result. In a rolling check, `quoted_amount` is the amount the lender quoted, present only where the option borrows another; it is the record a later change of the plan reads the quote from. |
| `examples.removed` | A real offer saved or awaiting removed the check's examples; carries their ids and whether the recommendation, which named one, was removed with them. |
| `options.removed` | A new loan amount or term withdrew what no longer holds: the options of another amount and the recommendation of another amount or term; or a corrected offer replaced a saved one; or saved offers whose lender does not allow the check's term moved out to await their lenders; or saved offers whose grace period reaches the new term left the check; or, with no ids, an offer or an example saved in a rolling check withdrew its recommendation. Carries the removed options' ids and whether the recommendation was removed. |
| `offer.identified` | `read_offer` identified an offer and saved it: the option's id, the lender, the reading, today's prime and its date, the quoted payment, and the quoted and the check's loan amounts; the page shows the short reply that names the loan. |
| `offer.awaiting` | An offer awaits its lender's answer: its id, lender, quoted amount, term and payment, the rate the payment amounts to, the type words, the readings, the likely one, whether its one reading is identified, by the quoted payment or as the reading a saved offer had before the check's loan grew past its amount (only an offer whose quote does not cover the check awaits so), the longest term of an open-term quote, and today's prime with its date; the page shows it as a readings card. Emitted again under the same id when a later message changes the offer. |
| `offer.unrecognized` | No reading fit the offer, so nothing was saved; carries the lender, and the page asks the person to get more details from the lender. |
| `offer.settled` | An awaiting offer became a saved offer: its id, the reading's kind and the reading it was saved by. Emitted both when the person confirms a reading on the card and when a later detail identifies the awaiting offer, whose reading the card may not hold; the page shows the saved reading on the settled card. |
| `offer.dropped` | An offer left the check: an awaiting one whose lender does not lend the loan amount for the check's term on the same terms, or one, saved or awaiting, whose grace period is at least the check's new term. Carries its id, the lender, the quoted and the check's loan amounts, the quoted term, its maximum and the check's term, and `grace_months` only when the grace period is the reason; the page shows a card with the reason. |
| `recommendation.presented` | Code made a recommendation; carries the loan amount, the ceiling and its source or none, whether it was checked, both options and the reasoning, which for a preferred option with a balloon also names the sum due at the end. |
| `rolling.recommended` | Code made a rolling check's recommendation: under `regular` and `balloon` the preferred option, the alternative and the person's own pick, then the ceiling and its source or none, the two payments together, the parts whose payment there is an example's, and the reasoning. |
| `turn.status` | `running` when a turn starts, `idle` when it ends. |
| `turn.step` | Live only, never stored: a model call of the running turn started (its number within the turn, no tools) or chose the tools it runs next (their names); the page's thinking bubble names what each tool does. |
| `turn.failed` | A Hebrew message the page shows as is, sent before `idle` when a turn failed. |

Fragments are never stored and go out without an event id, so a page that reconnects or opens a
check later replays complete messages only, and the browser's `Last-Event-ID` always names a
stored event. A fragment queued while the stream read the log is dropped when the replay already
sent its message complete, so a fragment never follows its complete message on the stream.

## Failure and restart

- A turn that raises is logged with its cause, never shown to the page: the log ends with
  `turn.failed` and `turn.status idle`, and the person may try again. The thread stays at its
  last checkpoint. If the failed turn ended inside the tool node, the next turn first answers the
  unfinished tool calls with a note that their outcome is unknown, since a model provider refuses
  a conversation with an unanswered tool call, and the model asks the person before repeating a
  call that saves something.
- At startup the runner ends every turn whose log stops at `running` and that no turn of this
  process runs: a stopped process left it, and nothing else would end it. It emits `turn.failed`
  and `idle` for each.
- Startup fails fast. The agent lists the engine's tools before it opens any database connection;
  an unreachable engine, or a missing or blank required setting, stops the process naming the
  cause. `/health` answers while the process runs; `/ready` also needs the database to answer.
- On SIGTERM open event streams end at once, so the server can stop within its short graceful
  timeout; turns in flight are cancelled and their threads stay at the last checkpoint.
- The agent logs structured lines to stderr at `AGENT_LOG_LEVEL` (WARNING as shipped). Access
  lines for `/health` and `/ready` answered below 400 go out at DEBUG, so an orchestrator's
  probes do not fill the log.

## An assistant, not an agent

The code calls this component "the agent", in the sense LangGraph uses: a model that chooses, in a
loop, which tool to call next. The product is described as a Hebrew AI chat assistant instead,
and the page calls it "העוזר", because "AI agent" tells a reader something the app does not do:
take a goal and work toward it on its own.

What the model decides is narrow. Each turn answers one message from the person, and the turn ends
with a reply, a question on the screen or a card. The system prompt lays out the conversation's
course, the model never produces a figure, and code, not the model, chooses the recommendation.
The model's freedom is which question to ask next and which calculation to call. Nothing runs
between the person's messages, and no tool the model calls changes anything beyond the check's own
records.
