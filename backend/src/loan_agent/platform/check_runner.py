"""Runs conversation turns on checks and reports every step of a turn as a check event.

Core building blocks:
- CheckRunner.create: a new, empty check for the signed-in person
- CheckRunner.send: records the person's message and runs the turn as a background task; an
  admin's turns run on AdminRoute's graph, an admin's retry phrase reruns their last other
  message on RetryRoute's stronger model, and the page's sample mortgage sent as given in a
  mortgage folder loads its tracks with no model call
- CheckRunner.send_term_ceiling: records the payment ceiling the person typed on the term card,
  saves it, shows the term card for it and saves its term, then shows the offer form with no
  model call, or, on a check with options, runs a model turn as a confirmed term does
- CheckRunner.send_offer_sample: records the page's offer chip sentence and answers it with the
  offer form, with no model call
- CheckRunner.send_market_sample: records the page's market-data sample and answers it from the
  engine's data with no model call, as a turn the conversation keeps
- CheckRunner.send_methods_question: records the page's question on how the two repayment methods
  differ and answers it with one fixed text, with no model call, as a turn the conversation keeps
- CheckRunner.send_schedule: records the line of a click on an option's total and answers it with
  the option's repayment schedule as a table, with no model call
- CheckRunner.send_prime_average: records through the engine the average margin on mortgage prime
  tracks that an admin entered on its form, and answers with the margin recorded and the one it
  replaces, with no model call
- CheckRunner.send_opening: saves the opening card's goal and amount as the check's loan, records
  the card's line and shows the term card, with no model call; a mortgage folder refuses it
- CheckRunner.send_rolling: saves the opening card's four amounts as a rolling check's plan, with
  an example for each of its two loans, records the card's line and answers it with a fixed reply,
  with no model call; a check that is no longer new refuses it
- CheckRunner.send_rolling_chat: starts building a rolling check's plan in a new check's chat:
  records the opening card's line and asks for the first figure with a fixed reply, with no model
  call; the check's later turns collect the figures until the plan opens, or until the opening
  card makes the check another type
- CheckRunner.make_folder: makes a check with no loan and no message of the person's, but for those
  that built a rolling plan in the chat, a mortgage folder, which never holds a loan
- CheckRunner.send_offer: saves the offer the page's form sent as fields, records the form's line
  and the save, as a save_offer call of the model's with its result, and runs the turn, whose
  first model call presents the recommendation
- CheckRunner.send_term_confirmation: records the line of a term the person confirmed; a check
  with no option and no awaiting offer gets the offer form with no model call, after the card of
  a term the person typed, any other a model turn
- CheckRunner.send_unanswered: stores a line nothing answers (a skip of the ceiling question or
  of the term card, the offer form's no-offer choice) as the person's message, with no model
  call and no reply
- CheckRunner.message_status: how many counted messages the person has left, and when the next
  one frees
- CheckRunner.delete: removes an idle check, its conversation and all it produced
- CheckRunner.clone: copies an idle check, its conversation and all it produced into a new check,
  and leaves the source a check.cloned event naming the copy
- CheckRunner.archive and restore: the person closes an idle check, or reopens an archived one
- CheckRunner.save_finances: saves the figures the person types on a check's panel, refused while
  the check runs a turn
- CheckRunner.save_term: saves the term the person confirms on the term card, with a ceiling
  typed beside it, before the line that tells the model, refused while the check runs a turn
- CheckRunner.confirm_reading: saves the reading the person confirms on an awaiting offer's card
  as their offer, before the line that tells the model, refused while the check runs a turn
- CheckRunner.answer_amount: the lender's answer to an offer whose quote does not cover the
  check's loan amount and term, given on its card: saves the offer at them or drops it, before
  the line that tells the model, refused while the check runs a turn
- CheckRunner.fail_interrupted: at startup, ends the turns a stopped process left running
- CheckRunner.drain and aclose: wait for or cancel the turns in flight

A check has at most one turn in flight; turns on different checks run concurrently. A message the
model answers costs model calls, so a person may send at most turn_limit of those, or their
override's number, across all their checks, in any rolling window of the configured length, and
deleting a check gives none of them back. A send code answers is not counted. Turns live in this
process's memory, so the agent runs as one replica.

A model turn that recommended an option whose term may move ends with the term card for the
shortest term at which it still fits the ceiling, when that is shorter and no card showed it yet. A
model turn that showed a scenario table ends with the form of the movement not yet simulated on
the check's offers. The runner offers both rather than leaving them to the model. A model turn
that leaves the check with a recommendation and no payment ceiling ends with the ceiling question,
asked once per check by the runner rather than left to the model, so the person meets it after the
first recommendation. The person's own change to the loan amount or term of a recommendation that
leaves the new one above the ceiling ends the turn with the ceiling question too, its box filled
with the new highest payment, once per change. A model turn that recommended an offer above the
ceiling, which fits it at a longer term its lender allows, ends with the terms card that prices
the offer at the longer terms, once per offer and term. A turn that ends on a question of the
model's or on an offer's reading leaves these to a later turn, since the person answers that
first. A rolling check's turn ends with the scenario form or the first ceiling question alone, and
always with a recommendation that describes its offers. The turn whose tool opened a rolling plan
ends with the fixed reply the opening card's plan gets.

A model turn that loaded tracks of the person's existing mortgage starts the conversation of each
check it created with the track's line and its save, recorded as the model's own save_offer call,
so that check's first turn reads it as saved, and ends with no question of the runner's after the
tracks' line. The message that loaded them counts once. A check holding an existing loan is not
asked for a ceiling unprompted, since its payment is already set; a ceiling the person states
there is asked again when their change passes it, as in any check.

A turn streams the model's text to open pages as live message.delta events, each carrying the
whole text of its message so far, so a page that joins mid-reply catches up from the next one.
A reply that shows an English word the person did not write is withdrawn with a live
message.retracted at that word, since the graph has it rewritten before it is stored.
A turn stores each complete model message with text as message.assistant under the same message
id, so a page that replays the log sees complete messages only. A turn ends with turn.status
idle, preceded by turn.failed when it raised or was cut short by a restart; the error itself goes
to the log, never to the page. A cut-short turn leaves the thread at its last checkpoint, and the
next turn continues from there.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Coroutine, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from typing import cast

import structlog
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import MessagesState

from loan_agent.application.agent_graph import (
    MODEL_NODE,
    SAVE_OFFER,
    AgentGraph,
    check_config,
    code_call,
    copy_conversation,
    delete_conversation,
    people_said,
    record_exchange,
)
from loan_agent.application.check_tools import (
    CheckTools,
    OfferTools,
    ToolDeps,
    ToolError,
    english_words,
    holds_option,
    holds_recommendation,
    scenario_offer_next,
)
from loan_agent.application.event_sink import HeldEventSink
from loan_agent.application.finances_saving import save_finances
from loan_agent.application.market_answer import PRIME_MONTHS, market_answer
from loan_agent.application.methods_answer import METHODS_ANSWER
from loan_agent.application.mortgage_plan import (
    PLAN_LENDER,
    PlanOffer,
    ceiling_missed,
    offer_record,
    plan_figures,
)
from loan_agent.application.mortgage_text import described_tracks, mortgage_text
from loan_agent.application.prime_average import margin_text
from loan_agent.application.rolling_tools import RollingTools, collecting_plan
from loan_agent.application.statement import (
    CorrectedTrack,
    StatementReadingError,
    payment_checks,
    recorded_figures,
    revised_record,
    shown_track,
    statement_figures,
    statement_from,
    statement_record,
)
from loan_agent.application.statement_sample import is_sample_statement, sample_reading
from loan_agent.domain.errors import (
    CheckArchivedError,
    CheckNotFreshError,
    CheckNotRestorableError,
    FolderHoldsNoLoanError,
    NotAdminError,
    NotOnRollingCheckError,
    PlanNeedsEmptyFolderError,
    StatementNeedsEmptyCheckError,
    StatementNotReadError,
    TrackChangesInFolderError,
    TurnConflictError,
    TurnLimitError,
)
from loan_agent.domain.models import (
    HELD_TERMS,
    Check,
    LoanCheck,
    MessageStatus,
    MortgageFolder,
    NewCheck,
    OfferRates,
    PlanTerms,
    ReadingKind,
    RollingCheck,
    TakenLoan,
    TrackCheck,
    User,
    shekels,
)
from loan_agent.ports.engine import PrimeMargin
from loan_agent.ports.events import (
    CEILING_SET,
    CHART_SHOWN,
    CHECK_ARCHIVED,
    CHECK_CLONED,
    CHECK_RESTORED,
    LOAN_SET,
    MESSAGE_ASSISTANT,
    MESSAGE_COUNTED,
    MESSAGE_DELTA,
    MESSAGE_RETRACTED,
    MESSAGE_USER,
    MORTGAGE_FOLDER,
    MORTGAGE_PLANNED,
    MORTGAGE_TRACKS_ADDED,
    OFFER_AWAITING,
    OFFER_UNRECOGNIZED,
    OPTIONS_REMOVED,
    QUESTION_ASKED,
    RECOMMENDATION_PRESENTED,
    ROLLING_COLLECTING,
    ROLLING_SET,
    SCENARIO_SHOWN,
    SCHEDULE_SHOWN,
    STATEMENT_READ,
    TAKEN_CONFIRMED,
    TAKEN_PROPOSED,
    TAKEN_WITHDRAWN,
    TERM_SET,
    TURN_FAILED,
    TURN_STATUS,
    EventSink,
)
from loan_agent.ports.reading import TextReader
from loan_agent.ports.repositories import CheckEventStore, CheckRepository, StoredEvent

log = structlog.get_logger(__name__)

RUNNING = {"status": "running"}
IDLE = {"status": "idle"}
# The last events of a turn that leave the person something to answer or read first: a question,
# an offer's readings card, or the request for an unrecognized offer's details.
_ANSWERED_ON_SCREEN = frozenset({QUESTION_ASKED, OFFER_AWAITING, OFFER_UNRECOGNIZED})

FAILURE_MESSAGE = "לא הצלחתי להשלים את התשובה. אפשר לנסות שוב."
CEILING_FIELD = "payment_ceiling"
CEILING_ASKED = {"field": CEILING_FIELD, "offer_clone": False, "text": None, "choices": None}
CEILING_QUESTION = {"question": CEILING_ASKED, "lead_in": None}
# What the model's conversation records of a ceiling typed on the term card of a check with no
# option yet.
TERM_CONFIRMED_FOR_CEILING = (
    "The screen saved that payment ceiling as stated, showed the term card for it and saved its "
    "{term_months} months as the check's term: the shortest term at which both unlinked example "
    "tracks' highest payments today fit the ceiling, or the loan's longest term when none does. "
    "Then it showed the offer form with nothing filled in. The person's answer arrives as the "
    "next message: a complete offer in words that names its repayment method."
)
# What the model's conversation records of the offer chip.
OFFER_FORM_SHOWN = (
    "The screen showed the offer form with nothing filled in. The person's answer arrives as "
    "the next message: a complete offer in words that names its repayment method."
)
# What the model's conversation records of a term the person typed on the term card of a check
# with no option yet.
TYPED_TERM_SHOWN = (
    "The screen showed the card of the {term_months} months the person typed, with its first "
    "payment{no_ceiling}. " + OFFER_FORM_SHOWN
)
TYPED_TERM_NO_CEILING = " and a line saying the check has no payment ceiling"
# What the model's conversation records of an option's repayment schedule; the rows stay out of it.
SCHEDULE_SHOWN_NOTE = (
    "The screen showed the month-by-month repayment schedule of option {option_id} on today's "
    "assumptions as a table: each month's payment, its interest (with the CPI's rise, for a "
    "linked track), its principal and the balance, and totals equal to the option's total_paid. "
    "The rows are not in this conversation: quote no month's figure."
)
# What the model's conversation records of the opening card.
OPENING_CARD_ANSWERED = (
    "The screen's opening card saved the loan, its amount and any goal, and showed the term "
    "card. The person's answer to that card arrives as the next message."
)
# What the person reads once they confirm the loan they took, with the verb of a loan that
# started and of one signed before it starts, and the sentence that follows it when the check
# holds other offers.
TAKEN_RECORDED = (
    "רשמתי: ההלוואה מ{lender} {starts} ב-{day}, בהחזר ראשון של {payment:,} ₪. נותרו {months_left} "
    "חודשים והיתרה {balance:,} ₪, בתנאי היום."
)
TAKEN_STARTED, TAKEN_STARTS = "התחילה", "תתחיל"
TAKEN_OTHERS_STAY = " ההצעות האחרות נשארות בכרטיס כפי שהיו, להשוואה."
# What the person reads once a rolling check's plan is saved, from the opening card or the chat.
ROLLING_PLAN_BUILT = (
    "בניתי תכנית של שתי הלוואות ל-{months} חודשים, רגילה ובלון, שבסופה נשארים בידך "
    "{own_capital:,} ₪, בדיוק ההון העצמי איתו התחלת. בכרטיס מופיע מה לבקש מהגורמים המממנים."
)
# What the model's conversation records of the card's plan, before that reply.
ROLLING_CARD_ANSWERED = (
    "The screen's opening card saved the plan of a rolling check: the purchase price, the own "
    "capital, the years, the expected sale price and any goal. The screen shows the plan's two "
    "loans, each with an example at the market's average, and the reply below."
)
# What the person reads once they ask to build the plan in the chat: its first question, in the
# words of the opening card's box.
ROLLING_CHAT_STARTED = "נבנה את התכנית יחד, שאלה אחת בכל פעם. כמה עולה הרכב המתוכנן לרכישה?"
# What the model's conversation records of the runner's shorter-term card, by its term.
SHORTER_TERM_OFFERED = (
    "The screen showed a term card for {term_months} months, the shortest term at which the "
    "recommended option still fits the payment ceiling, with its highest payment today and what it "
    "saves; the person's answer to that card arrives as the next message."
)
# What the model's conversation records of the runner's terms card for an offer above the ceiling.
LONGER_TERMS_OFFERED = (
    "The screen showed a card that prices the recommended offer, whose payment passes the "
    "payment ceiling, at the longer terms its lender allows; the person's choice there arrives "
    "as the next message."
)
# What the model's conversation records of the runner's scenario form, by the movement it offers.
SCENARIO_OFFERED = (
    "The screen offered the person a form to simulate {movement} rising each year, with a skip; "
    "their answer arrives as the next message, starting 'סימולציה:'."
)
# What a check created for a track of the person's existing mortgage starts its conversation
# with: the person's line naming the track, by its name or else its place in their text, then
# the save as the model's own save_offer call with this result, then a closing line.
LOADED_TRACK_LINE = "{track} מהמשכנתא הקיימת שלי: {amount} ₪ ל-{term_months} חודשים."
LOADED_TRACK_UNNAMED = "מסלול {position}"
LOADED_TRACK_SAVED = (
    "The person's existing mortgage track was loaded as this check's loan, its months left as "
    "the check's confirmed term, and the track as the offer of their bank, marked as their "
    "existing loan, with code's evaluation. It is saved: do not save it again."
)
LOADED_TRACK_SHOWN = (
    "The screen showed the loaded track with its evaluation; the person's next message asks "
    "about it."
)
# What a mortgage folder's conversation records of a mortgage planned from the folder's form and
# loaded by code.
PLAN_TRACKS_LOADED = (
    "The person asked the screen's form to plan a new mortgage, and the planned tracks loaded as "
    "checks of their own; the screen lists them, so say nothing more of them unless asked. They "
    "are a first plan at the market's averages, not a bank's offer."
)
# The same for a mortgage planned from a bank's offer, whose tracks are priced at its rates.
OFFER_TRACKS_LOADED = (
    "The person entered on the screen's form the mortgage a bank offered, {lender}, and its "
    "tracks loaded at the bank's rates as checks of their own; the screen lists them, so say "
    "nothing more of them unless asked. They are that bank's offer, not yet taken, and not a "
    "mortgage the person holds. A table comparing each track with the market's average is "
    "already on the person's screen."
)
# The person's message that an uploaded statement is stored as.
STATEMENT_SENT = "העליתי דוח יתרות לסילוק."
NOT_A_STATEMENT = "לא מצאתי בקובץ פרטים של משכנתא. אפשר להעלות דוח יתרות לסילוק מהבנק."
STATEMENT_UNREADABLE = "לא הצלחתי לקרוא את כל נתוני הדוח. אפשר לנסות להעלות אותו שוב."
# What a mortgage folder's conversation records of a statement read and shown for confirmation.
STATEMENT_SHOWN = (
    "The person uploaded their bank's payoff statement, and the tracks read from it are on "
    "their screen with a button that confirms them; nothing is loaded until they confirm."
)
# The same once the person confirmed and the tracks loaded.
STATEMENT_TRACKS_LOADED = (
    "The person confirmed the tracks read from their bank's payoff statement, and they loaded "
    "as checks of their own; the screen lists them, so say nothing more of them unless asked. "
    "They are the mortgage the person holds."
)
# A turn this long or longer is logged with its time and model calls.
SLOW_TURN = timedelta(seconds=15)
RETRY_PHRASE = "נסה שוב אח שלי"
"""Compared with commas, periods, exclamation and question marks dropped and spaces collapsed."""

# What an admin reads after the prime average form recorded their figure.
PRIME_AVERAGE_RECORDED = "הממוצע נשמר: {margin}. {previous}"
PRIME_AVERAGE_PREVIOUS = "הערך הקודם היה {margin}."
PRIME_AVERAGE_FIRST = "לא היה ערך קודם."

# The model reads this as the result of each unanswered tool call. The tool node runs one model
# message's calls concurrently, so another call from that message may have saved before one failed.
TOOL_CALL_OUTCOME_UNKNOWN = (
    "The outcome of this tool call is unknown: the previous turn ended with an error before its "
    "results were recorded, and the call may have completed. Before repeating a call that saves "
    "something (finances, a loan, an option), ask the person whether it already appears on "
    "their page."
)


# Runs a check's turn, given the person's id, the check's id and the message's text.
_Answer = Callable[[str, str, str], Coroutine[None, None, None]]


@dataclass
class _Draft:
    """What one turn has streamed of the model's replies."""

    # The person's own messages in the check, whose English words a reply may repeat.
    people: list[str]
    # Key: model message id; value: the text its chunks have streamed so far.
    streamed: dict[str, str] = field(default_factory=dict)
    # Ids of replies withdrawn from the page for an English word.
    retracted: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class RetryRoute:
    """A graph on a stronger model over the same conversations and the provider:model name of
    that model. An admin's retry phrase reruns their previous message on it; the old reply stays
    and the rerun answers below it."""

    graph: AgentGraph
    model: str


@dataclass(frozen=True)
class AdminRoute:
    """The lowercase emails of the admins, and the graph their turns run on: the people's graph
    over the same conversations, which also offers the tools of an admin alone."""

    graph: AgentGraph
    emails: frozenset[str]


def _prime_average_reply(entered: PrimeMargin, previous: PrimeMargin | None) -> str:
    was = (
        PRIME_AVERAGE_FIRST
        if previous is None
        else PRIME_AVERAGE_PREVIOUS.format(margin=margin_text(previous))
    )
    return PRIME_AVERAGE_RECORDED.format(margin=margin_text(entered), previous=was)


_RETRY_PUNCTUATION = str.maketrans(",.!?", "    ")


def _is_retry_phrase(text: str) -> bool:
    return " ".join(text.translate(_RETRY_PUNCTUATION).split()) == RETRY_PHRASE


def _term_card_terms(events: Sequence[StoredEvent]) -> set[int]:
    questions = [
        cast(Mapping[str, object], event.data["question"])
        for event in events
        if event.type == QUESTION_ASKED
    ]
    return {cast(int, q["term_months"]) for q in questions if q.get("kind") == "term"}


def _longer_terms_cards(events: Sequence[StoredEvent]) -> set[tuple[str | None, int]]:
    """The lender and current term of each terms card the check showed in the longer direction.
    The card of a balloon on the whole loan is left out: its first row is its shortest year, not
    its current term."""
    questions = [
        cast(Mapping[str, object], event.data["question"])
        for event in events
        if event.type == QUESTION_ASKED
    ]
    return {
        (
            cast("str | None", q["lender"]),
            cast(int, cast(Sequence[Mapping[str, object]], q["rows"])[0]["term_months"]),
        )
        for q in questions
        if q.get("kind") == "terms" and q["direction"] == "longer" and "balloon" not in q
    }


class CheckRunner:
    """Starts each check's turn as a background task of this process and keeps it until it ends.
    Every send and every save passes the same guards under one lock: the check is the person's,
    open and without a turn in flight, and a message the model answers has one left under the
    person's cap."""

    def __init__(
        self,
        graph: AgentGraph,
        checks: CheckRepository,
        events: CheckEventStore,
        sink: EventSink,
        tool_deps: ToolDeps,
        turn_limit: int,
        turn_limit_overrides: Mapping[str, int],
        window: timedelta,
        clock: Callable[[], datetime],
        retry: RetryRoute | None,
        admins: AdminRoute | None,
        statement_reader: TextReader,
        pdf_text: Callable[[bytes], str],
    ) -> None:
        """pdf_text gives an uploaded PDF's text, or raises UnreadablePdfError."""
        self._statement_reader = statement_reader
        self._pdf_text = pdf_text
        self._graph = graph
        self._retry_route = retry
        self._admin_route = admins
        # The ids of the admins who sent anything since the process started. A turn is handed
        # its person's id alone, and every turn starts from a send that sees the person.
        self._admin_ids: set[str] = set()
        self._checks = checks
        self._events = events
        self._sink = sink
        self._tool_deps = tool_deps
        self._turn_limit = turn_limit
        self._turn_limit_overrides = turn_limit_overrides
        self._window = window
        self._clock = clock
        # Key: check id. Value: its turn in flight; the strong reference keeps the task from being
        # garbage-collected.
        self._turns: dict[str, asyncio.Task[None]] = {}
        # Serializes a send's guards with the turn it starts, so a check never runs two turns and
        # concurrent sends cannot exceed the person's message cap.
        self._send_lock = asyncio.Lock()

    async def create(self, user: User) -> Check:
        check = NewCheck(id=str(uuid.uuid4()), user_id=user.id, created_at=self._clock())
        await self._checks.add(check)
        return check

    async def send(self, user: User, check_id: str, text: str) -> None:
        """Raises CheckNotFoundError for an unknown check or another person's, CheckArchivedError
        for an archived one, TurnConflictError while the check runs a turn, and TurnLimitError
        when the person's messages are used up. It reaches the model, so it is counted."""
        answer = self._retry if self._may_retry(user, text) else self._run
        await self._start(user, check_id, text, answer, reaches_model=True)

    def _may_retry(self, user: User, text: str) -> bool:
        return self._retry_route is not None and self._is_admin(user) and _is_retry_phrase(text)

    def _is_admin(self, user: User) -> bool:
        return (
            self._admin_route is not None
            and user.email is not None
            and user.email.lower() in self._admin_route.emails
        )

    async def send_prime_average(
        self, user: User, check_id: str, text: str, entered: PrimeMargin
    ) -> None:
        """The average margin on mortgage prime tracks an admin entered on its form: the engine
        records it before the line is stored, and a fixed reply names it and the one it replaces,
        with no model call. It raises as send does, the cap aside, NotAdminError for anyone but
        an admin, and EngineError for a margin or a month the engine refuses; nothing is
        recorded then."""
        if not self._is_admin(user):
            raise NotAdminError
        replaced: list[PrimeMargin | None] = []

        async def record() -> None:
            replaced.append(await self._tool_deps.engine.set_mortgage_prime_margin(entered))
            # A warning, so the shipped log level shows it: every person's answers read it.
            log.warning(
                "prime average recorded",
                user_id=user.id,
                margin=str(entered.margin),
                month=entered.month.isoformat(),
            )

        async def answer(user_id: str, check_id: str, text: str) -> None:
            async def reply(tools: CheckTools) -> AIMessage:
                return await self._say(check_id, _prime_average_reply(entered, replaced[0]))

            await self._answer_without_model(user_id, check_id, text, "prime average", reply)

        await self._start(user, check_id, text, answer, reaches_model=False, before=record)

    async def send_mortgage_plan(
        self,
        user: User,
        check_id: str,
        principal: Decimal,
        prime_share: Decimal,
        *,
        term_months: int | None,
        payment_ceiling: Decimal | None,
        offer: PlanOffer | None = None,
    ) -> None:
        """The folder's plan form: the engine plans a mortgage of principal with prime_share
        percent of it at prime, over term_months or the shortest term payment_ceiling allows, and
        when no term does, over the longest, with a line telling the person so; with offer, at
        the bank's rates and under its name, the text and the record saying it is that bank's
        offer, and its comparison with the market's averages shown as a table, otherwise at the
        market's averages under PLAN_LENDER. The plan is
        stored as the person's message, a line of figures per track, and its tracks load
        with no model call. It raises as send does, the cap aside,
        PlanNeedsEmptyFolderError for a check that is no folder or a folder that holds a track,
        and EngineError for a plan the engine refuses; nothing is recorded then."""

        async def refuse_unless_empty() -> None:
            check = await self._checks.get(user.id, check_id)
            if not isinstance(check, MortgageFolder) or await self._tracks_of(check):
                raise PlanNeedsEmptyFolderError(check_id)

        await refuse_unless_empty()
        plan = await self._tool_deps.engine.plan_mortgage(
            principal,
            prime_share,
            term_months=term_months,
            payment_ceiling=payment_ceiling,
            rates=None if offer is None else offer.rates,
        )
        figures = plan_figures(plan)
        lender = PLAN_LENDER if offer is None else offer.lender
        tracks = described_tracks(lender, figures, offer=offer is not None)
        notice = ceiling_missed(plan, payment_ceiling)
        planned: dict[str, object] = {
            "amount": str(principal),
            "term_months": plan.term_months,
            "payment_ceiling": None if payment_ceiling is None else str(payment_ceiling),
            "first_payment": str(plan.first_payment),
        }
        loaded = PLAN_TRACKS_LOADED
        rates = None
        if offer is not None:
            planned["offer"] = offer_record(offer)
            loaded = OFFER_TRACKS_LOADED.format(lender=offer.lender)
            rates = OfferRates(
                offer.rates.fixed_rate, offer.rates.prime_margin, offer.rates.linked_rate
            )
        terms = PlanTerms(
            "planned" if rates is None else "offered",
            principal,
            payment_ceiling,
            plan.term_months,
            rates,
        )

        async def answer(user_id: str, check_id: str, text: str) -> None:
            await self._answer_loaded_mortgage(
                user_id,
                check_id,
                text,
                tracks,
                loaded,
                "mortgage plan",
                notice,
                planned,
                terms,
            )

        # The folder is asked again once no other send can start a turn in it: one that ended
        # while the engine planned may have loaded tracks.
        await self._start(
            user,
            check_id,
            mortgage_text(lender, figures, offer=offer is not None),
            answer,
            reaches_model=False,
            before=refuse_unless_empty,
        )

    async def send_statement(self, user: User, check_id: str, data: bytes) -> None:
        """A PDF of the person's payoff statement, uploaded where a mortgage can start: an empty
        mortgage folder, or a check with no loan and no message but those that built a rolling
        plan in the chat, which becomes a folder. The file's text is read by the statement reader
        as the check's turn, counted as a message, and the tracks read are shown for the person's
        confirmation; nothing loads before it, and the file is not kept. The page's sample
        statement is shown from its stored reading, with no model call, and is not counted. It
        raises as send does, UnreadablePdfError for a file with no text to read and
        StatementNeedsEmptyCheckError for any other check; nothing is recorded then."""
        sample = is_sample_statement(data)
        if sample:

            async def read() -> Mapping[str, object]:
                return sample_reading(self._clock().date())

        else:
            text = await asyncio.to_thread(self._pdf_text, data)

            async def read() -> Mapping[str, object]:
                return await self._statement_reader.read(text, check_id=check_id, user_id=user.id)

        async def start_mortgage() -> None:
            check = await self._checks.get(user.id, check_id)
            await self._refuse_unless_mortgage_can_start(check)
            if not isinstance(check, MortgageFolder):
                await self._checks.set_folder(check_id)
                await self._sink.emit(check_id, MORTGAGE_FOLDER, {})

        async def answer(user_id: str, check_id: str, sent: str) -> None:
            await self._answer_statement(user_id, check_id, sent, read)

        await self._start(
            user, check_id, STATEMENT_SENT, answer, reaches_model=not sample, before=start_mortgage
        )

    async def _refuse_unless_mortgage_can_start(self, check: Check) -> None:
        """Raises StatementNeedsEmptyCheckError unless check is a folder with no track, or may
        become one."""
        if isinstance(check, MortgageFolder):
            empty = not await self._tracks_of(check)
        else:
            empty = await self._may_become_folder(check)
        if not empty:
            raise StatementNeedsEmptyCheckError(check.id)

    async def _answer_statement(
        self,
        user_id: str,
        check_id: str,
        sent: str,
        read: Callable[[], Awaitable[Mapping[str, object]]],
    ) -> None:

        async def reply(tools: CheckTools) -> AIMessage:
            reading = await read()
            try:
                statement = statement_from(reading)
                if statement is None:
                    return await self._say(check_id, NOT_A_STATEMENT)
                today = self._clock().date()
                prime = await self._prime()
                figures = statement_figures(statement, today, prime)
            except StatementReadingError as error:
                # A warning, so the shipped log level shows a reading code could not use.
                log.warning("statement reading refused", check_id=check_id, reason=str(error))
                return await self._say(check_id, STATEMENT_UNREADABLE)
            checks = await payment_checks(
                figures, statement.bank, self._tool_deps.engine, today, prime, statement.issued
            )
            record = statement_record(statement, figures, checks, today)
            await self._sink.emit(check_id, STATEMENT_READ, record)
            return AIMessage(STATEMENT_SHOWN)

        await self._answer_without_model(user_id, check_id, sent, "statement reading", reply)

    async def _prime(self) -> Decimal:
        """Today's prime, in annual percent."""
        return (await self._tool_deps.engine.market_series(1)).prime[-1].value

    async def correct_statement(
        self, user: User, check_id: str, tracks: Sequence[CorrectedTrack]
    ) -> None:
        """The tracks of the statement last read, as the person corrected them on its card:
        recorded as a statement.read that takes that card's place, each track's payment checked
        again. No turn runs and no message is counted. It raises StatementNotReadError for a
        check with no read statement, and StatementNeedsEmptyCheckError for a folder that holds
        a track; nothing is recorded then."""
        check = await self._checks.get(user.id, check_id)
        read = await self._sink.latest(check_id, STATEMENT_READ)
        if read is None:
            raise StatementNotReadError(check_id)
        await self._refuse_unless_mortgage_can_start(check)
        today = self._clock().date()
        figures = [shown_track(track, today).figures for track in tracks]
        checks = await payment_checks(
            figures,
            cast(str | None, read["bank"]),
            self._tool_deps.engine,
            today,
            await self._prime(),
            None if read["issued"] is None else date.fromisoformat(cast(str, read["issued"])),
        )
        await self._sink.emit(check_id, STATEMENT_READ, revised_record(read, tracks, checks, today))

    async def confirm_statement(self, user: User, check_id: str) -> None:
        """The person's confirmation of the tracks last read from their statement: they load
        into the folder with no model call, as a planned mortgage's do, under the bank the
        statement names. It raises as send does, the cap aside, StatementNotReadError for a
        check with no read statement, and StatementNeedsEmptyCheckError for a folder that holds
        a track; nothing is recorded then."""
        await self._checks.get(user.id, check_id)
        read = await self._sink.latest(check_id, STATEMENT_READ)
        if read is None:
            raise StatementNotReadError(check_id)
        figures = recorded_figures(read)
        lender = cast(str | None, read["bank"])
        tracks = described_tracks(lender, figures)

        async def refuse_unless_empty() -> None:
            check = await self._checks.get(user.id, check_id)
            await self._refuse_unless_mortgage_can_start(check)

        async def answer(user_id: str, check_id: str, text: str) -> None:
            await self._answer_loaded_mortgage(
                user_id, check_id, text, tracks, STATEMENT_TRACKS_LOADED, "statement load"
            )

        await self._start(
            user,
            check_id,
            mortgage_text(lender, figures),
            answer,
            reaches_model=False,
            before=refuse_unless_empty,
        )

    async def send_term_ceiling(
        self, user: User, check_id: str, text: str, payment_ceiling: Decimal
    ) -> None:
        """The term card's own ceiling, which decides the term: the ceiling is saved and the
        term card for it shown and its term saved. A check with no option, example or offer, and
        no awaiting offer goes on to the offer form with no model call; any other runs a model
        turn, as a confirmed term does. It raises as send does, and NotOnRollingCheckError for a
        rolling check, and counts toward the cap only as a model turn."""

        async def without_model(user_id: str, check_id: str, text: str) -> None:
            await self._answer_term_ceiling(user_id, check_id, text, payment_ceiling)

        answer: _Answer = without_model

        async def with_model(user_id: str, check_id: str, text: str) -> None:
            tools = CheckTools(user_id, check_id, self._tool_deps)
            try:
                await tools.set_ceiling(str(payment_ceiling))
                await tools.confirm_term_for_ceiling()
            except Exception:
                log.exception("term ceiling failed", check_id=check_id)
                await self._report_failure(check_id)
                return
            await self._run(user_id, check_id, text)

        async def reaches_model() -> bool:
            nonlocal answer
            if not await holds_option(self._tool_deps, check_id):
                return False
            answer = with_model
            return True

        async def respond(user_id: str, check_id: str, text: str) -> None:
            await answer(user_id, check_id, text)

        async def refuse_a_term_set_elsewhere() -> None:
            _require_own_term(await self._checks.get(user.id, check_id))

        await self._start(
            user,
            check_id,
            text,
            respond,
            reaches_model=reaches_model,
            before=refuse_a_term_set_elsewhere,
        )

    async def send_market_sample(self, user: User, check_id: str, text: str) -> None:
        """The page sends the market-data sample here, the person's own wording of it included;
        it raises as send does, the cap aside."""
        await self._start(user, check_id, text, self._answer_market, reaches_model=False)

    async def send_methods_question(self, user: User, check_id: str, text: str) -> None:
        """The page sends the question on how the two repayment methods differ here, from the
        link an option's card offers or typed as given; it raises as send does, the cap aside."""
        await self._start(user, check_id, text, self._answer_methods, reaches_model=False)

    async def send_schedule(self, user: User, check_id: str, text: str, option_id: str) -> None:
        """The line of a click on an option's total, answered with the option's schedule table
        and no model call. It raises as send does, the cap aside, and ToolError for an option the
        check does not hold; nothing is recorded then."""
        tools = CheckTools(user.id, check_id, self._tool_deps)
        table: dict[str, object] = {}

        async def build() -> None:
            table.update(await tools.schedule_table(option_id))

        async def answer(user_id: str, check_id: str, text: str) -> None:
            async def reply(tools: CheckTools) -> AIMessage:
                await self._sink.emit(check_id, SCHEDULE_SHOWN, table)
                return AIMessage(SCHEDULE_SHOWN_NOTE.format(option_id=option_id))

            await self._answer_without_model(user_id, check_id, text, "schedule", reply)

        await self._start(user, check_id, text, answer, reaches_model=False, before=build)

    async def send_taken(
        self, user: User, check_id: str, text: str, started_on: date, paid_out_on: date | None
    ) -> None:
        """The person's confirmation of the loan they reported taking, with the day of its first
        payment and, when they gave it, the day it was paid out, answered with the line that
        records it and no model call. The loan is priced and saved before the person's line is
        stored, and its event follows the line. It raises as send does, the cap aside,
        NoTakenLoanError when no report awaits confirmation, and EngineError for a first period
        the engine refuses; nothing is recorded then."""
        held = HeldEventSink(self._tool_deps.sink)
        tools = CheckTools(user.id, check_id, replace(self._tool_deps, sink=held))
        confirmed: list[TakenLoan] = []

        async def confirm() -> None:
            confirmed.append(await tools.confirm_taken(started_on, paid_out_on))

        async def answer(user_id: str, check_id: str, text: str) -> None:
            async def reply(_: CheckTools) -> AIMessage:
                (taken,) = confirmed
                today = self._clock().date()
                standing = taken.standing(today)
                others = len(await self._tool_deps.options.list(check_id)) > 1
                return await self._say(
                    check_id,
                    (TAKEN_RECORDED + (TAKEN_OTHERS_STAY if others else "")).format(
                        lender=taken.lender,
                        starts=TAKEN_STARTED if started_on <= today else TAKEN_STARTS,
                        day=f"{started_on:%d.%m.%Y}",
                        payment=shekels(taken.summary.first_payment),
                        months_left=standing.months_left,
                        balance=shekels(standing.balance),
                    ),
                )

            await self._answer_without_model(user_id, check_id, text, "taken loan", reply)

        await self._start(
            user, check_id, text, answer, reaches_model=False, before=confirm, held=held
        )

    async def withdraw_taken(self, user: User, check_id: str) -> None:
        """Takes back the check's report of a taken loan. Raises as save_finances does for an
        unknown, archived or busy check, NoTakenLoanError for a check that holds none, and
        TakenLoanEndedError for a loan whose every payment fell due."""
        async with self._send_lock:
            await self._idle_open_check(user, check_id)
            await CheckTools(user.id, check_id, self._tool_deps).withdraw_taken()

    async def send_offer_sample(self, user: User, check_id: str, text: str) -> None:
        """The page sends the offer chip's sentence here; the offer form answers it with no model
        call. It raises as send does, the cap aside."""
        await self._start(user, check_id, text, self._answer_offer_sample, reaches_model=False)

    async def send_opening(
        self,
        user: User,
        check_id: str,
        text: str,
        purpose: str | None,
        amount: Decimal,
        *,
        mortgage: bool,
    ) -> None:
        """The opening card's amount, loan kind and goal, None when the person typed none: the
        loan is saved before the message is stored, and the term card answers it with no model
        call. It raises as send does, the cap aside, FolderHoldsNoLoanError for a mortgage
        folder, CheckNotFreshError for a rolling check, and ToolError for a check that already
        holds a loan or a loan set_loan refuses; nothing is recorded then."""
        tools = CheckTools(user.id, check_id, self._tool_deps)

        async def save_loan() -> None:
            check = await self._checks.get(user.id, check_id)
            if isinstance(check, MortgageFolder):
                raise FolderHoldsNoLoanError(check_id)
            if isinstance(check, RollingCheck):
                raise CheckNotFreshError(check_id)
            if isinstance(check, LoanCheck):
                raise ToolError("the check already holds a loan")
            await tools.set_loan(purpose, str(amount), mortgage=mortgage)

        await self._start(
            user, check_id, text, self._answer_opening, reaches_model=False, before=save_loan
        )

    async def send_rolling(
        self,
        user: User,
        check_id: str,
        text: str,
        price: Decimal,
        own_capital: Decimal,
        years: int,
        sale_price: Decimal,
        purpose: str | None,
    ) -> None:
        """The opening card's four amounts of a rolling check and its goal, None when the person
        typed none: the plan and an example for each of its two loans are saved before the message
        is stored, and a fixed reply answers it with no model call. It raises as send does, the
        cap aside, CheckNotFreshError for a check that already holds a loan, a folder or a plan,
        RollingPlanError for amounts that make no plan, and ToolError for examples the engine
        refuses; nothing is recorded then."""
        tools = RollingTools(user.id, check_id, self._tool_deps)

        async def save_plan() -> None:
            if not isinstance(await self._checks.get(user.id, check_id), NewCheck):
                raise CheckNotFreshError(check_id)
            await tools.set_plan(price, own_capital, years, sale_price, purpose)

        async def answer(user_id: str, check_id: str, text: str) -> None:
            async def reply(_: CheckTools) -> AIMessage:
                said = await self._say_plan_built(user_id, check_id)
                return AIMessage(f"{ROLLING_CARD_ANSWERED}\n\n{said.text}", id=said.id)

            await self._answer_without_model(user_id, check_id, text, "rolling plan", reply)

        await self._start(user, check_id, text, answer, reaches_model=False, before=save_plan)

    async def _say_plan_built(self, user_id: str, check_id: str) -> AIMessage:
        check = await self._checks.get(user_id, check_id)
        assert isinstance(check, RollingCheck), f"check {check_id} holds no plan"
        plan = check.plan
        return await self._say(
            check_id,
            ROLLING_PLAN_BUILT.format(months=plan.months, own_capital=shekels(plan.own_capital)),
        )

    async def send_rolling_chat(self, user: User, check_id: str, text: str) -> None:
        """The opening card's line that asks to build a rolling plan in the chat: the check is
        marked as collecting the plan's figures, and a fixed reply asks for the first one with no
        model call. It raises as send does, the cap aside, and CheckNotFreshError for a check that
        is not new or holds a message of the person's; nothing is recorded then."""

        async def start_collecting() -> None:
            check = await self._checks.get(user.id, check_id)
            if not isinstance(check, NewCheck) or await self._holds_message(check_id):
                raise CheckNotFreshError(check_id)
            await self._sink.emit(check_id, ROLLING_COLLECTING, {})

        async def answer(user_id: str, check_id: str, text: str) -> None:
            async def reply(_: CheckTools) -> AIMessage:
                return await self._say(check_id, ROLLING_CHAT_STARTED)

            await self._answer_without_model(user_id, check_id, text, "rolling chat", reply)

        await self._start(
            user, check_id, text, answer, reaches_model=False, before=start_collecting
        )

    async def _holds_message(self, check_id: str) -> bool:
        return await self._sink.latest(check_id, MESSAGE_USER) is not None

    async def _may_become_folder(self, check: Check) -> bool:
        """Whether check is new and holds no message of the person's but those that built a
        rolling plan in the chat, whose opening card still offers a mortgage."""
        if not isinstance(check, NewCheck):
            return False
        return await collecting_plan(check, self._sink) or not await self._holds_message(check.id)

    async def send_offer(
        self,
        user: User,
        check_id: str,
        text: str,
        lender: str,
        tracks: Sequence[Mapping[str, object]],
        max_term_months: int,
        method: str,
        grace_months: int,
    ) -> None:
        """An offer the page's form sent as fields beside its line: the offer is saved before the
        line is stored, so the model never reads it back from the line, and code recommends before
        the turn's first call. The events of the save are held and stored after the line, so the
        card of an offer that waits for its lender follows the person's message in the
        conversation. The model's conversation records the save as the model's own
        save_offer call with its result, so the model sees the offer saved as when it saves a
        typed one. It reaches the model, so it is counted. It raises as send does, and ToolError
        for an offer save_offer refuses; nothing is recorded then."""
        held = HeldEventSink(self._tool_deps.sink)
        deps = replace(self._tool_deps, sink=held)
        recorded: list[AIMessage | ToolMessage] = []

        async def save() -> None:
            check = await self._checks.get(user.id, check_id)
            _require_no_track(check)
            tools = (RollingTools if isinstance(check, RollingCheck) else CheckTools)(
                user.id, check_id, deps
            )
            arguments, result = await tools.save_form_offer(
                lender, tracks, max_term_months, method, grace_months
            )
            recorded.extend(code_call(SAVE_OFFER, arguments, result))

        async def answer(user_id: str, check_id: str, text: str) -> None:
            await self._run_on(self._graph_of(user_id), user_id, check_id, text, recorded)

        await self._start(user, check_id, text, answer, reaches_model=True, before=save, held=held)

    async def send_term_confirmation(self, user: User, check_id: str, text: str) -> None:
        """The line of a term PUT /term saved. A check with no option, example or offer, and no
        awaiting offer is answered with the offer form and no model call, after the card of the
        term when the person typed one the term card did not show; any other runs a model
        turn, since its options were priced again at the term and its recommendation is of the
        previous one. It raises as send does, and NotOnRollingCheckError for a rolling check, and
        counts toward the cap only as a model turn."""
        answer: _Answer = self._run

        async def reaches_model() -> bool:
            nonlocal answer
            if await holds_option(self._tool_deps, check_id):
                return True
            answer = self._answer_confirmed_term
            return False

        async def respond(user_id: str, check_id: str, text: str) -> None:
            await answer(user_id, check_id, text)

        async def refuse_a_rolling_check() -> None:
            _require_not_rolling(await self._checks.get(user.id, check_id))

        await self._start(
            user,
            check_id,
            text,
            respond,
            reaches_model=reaches_model,
            before=refuse_a_rolling_check,
        )

    async def send_unanswered(self, user: User, check_id: str, text: str) -> None:
        """A line nothing answers, such as a skip of the ceiling question or of the term card, or
        the offer form's no-offer choice: stored as the person's message, so the page shows it and
        closes its question, and the person goes on as they choose. The model's conversation,
        which must end on a model message, never holds it: the model reads the person's next
        message on its own. It raises as send does, the cap aside."""

        async def answer(user_id: str, check_id: str, text: str) -> None:
            await self._sink.emit(check_id, TURN_STATUS, IDLE)

        await self._start(user, check_id, text, answer, reaches_model=False)

    async def clone(self, user: User, check_id: str) -> Check:
        """Raises CheckNotFoundError for an unknown check or another person's,
        NotOnRollingCheckError for a rolling check, and TurnConflictError while the check runs a
        turn. The clone is open even when its source is archived."""
        async with self._send_lock:
            source = await self._checks.get(user.id, check_id)
            _require_not_rolling(source)
            if check_id in self._turns:
                raise TurnConflictError(check_id)
            clone = source.copied(str(uuid.uuid4()), self._clock())
            # A clone compares the offers again, so it starts with no report of a taken loan.
            left_out = (
                CHECK_ARCHIVED,
                CHECK_RESTORED,
                CHECK_CLONED,
                TAKEN_PROPOSED,
                TAKEN_CONFIRMED,
                TAKEN_WITHDRAWN,
            )
            await self._checks.clone(source.id, clone, left_out)
            await copy_conversation(self._graph, source.id, clone.id)
            await self._sink.emit(source.id, CHECK_CLONED, {"clone_id": clone.id})
            return clone

    async def delete(self, user: User, check_id: str) -> None:
        """Raises CheckNotFoundError for an unknown check or another person's, and
        TurnConflictError while the check runs a turn. The conversation goes first and is in
        another store, so a failure between the two leaves a check that can be deleted again,
        never a conversation that no check reaches."""
        async with self._send_lock:
            await self._checks.get(user.id, check_id)
            if check_id in self._turns:
                raise TurnConflictError(check_id)
            await delete_conversation(self._graph, check_id)
            await self._checks.delete(check_id, MESSAGE_COUNTED, self._clock() - self._window)

    async def fail_interrupted(self) -> None:
        """Ends every turn whose latest turn.status is running while no turn of this process runs
        on the check: its process stopped mid-turn, and nothing else would end it. The turn may
        have stored other events after it started."""
        async with self._send_lock:
            for check_id in await self._events.checks_whose_latest(TURN_STATUS, RUNNING):
                if check_id not in self._turns:
                    log.warning("ending a turn interrupted by a restart", check_id=check_id)
                    await self._report_failure(check_id)

    async def drain(self) -> None:
        """Wait until no turn is in flight, including turns started while waiting."""
        while self._turns:
            await asyncio.wait(set(self._turns.values()))

    async def aclose(self) -> None:
        """Cancel the turns in flight; their threads stay at their last checkpoint."""
        turns = list(self._turns.values())
        for turn in turns:
            turn.cancel()
        await asyncio.gather(*turns, return_exceptions=True)

    def _limit_of(self, user: User) -> int:
        if user.email is None:
            return self._turn_limit
        return self._turn_limit_overrides.get(user.email.lower(), self._turn_limit)

    async def message_status(self, user: User) -> MessageStatus:
        """The count the cap refuses on, so what the page shows and what a send meets agree."""
        now = self._clock()
        count, times = await self._events.count_since(user.id, MESSAGE_COUNTED, now - self._window)
        limit = self._limit_of(user)
        if count == 0:
            return MessageStatus(limit, limit, None)
        # A message stops counting once it is a full window old. With messages left, the oldest
        # counted one frees the next; with none, the one whose expiry leaves limit - 1 in the
        # window does.
        freeing = times[max(count - limit, 0)]
        return MessageStatus(limit, max(limit - count, 0), freeing + self._window)

    async def _require_message_left(self, user: User) -> None:
        status = await self.message_status(user)
        if status.left == 0:
            assert status.next_free is not None, "a used-up limit has a counted message"
            raise TurnLimitError(status.limit, status.next_free)

    async def save_finances(self, user: User, check_id: str, update: Mapping[str, object]) -> Check:
        """Raises CheckNotFoundError for an unknown check or another person's, CheckArchivedError
        for an archived one, TurnConflictError while the check runs a turn, and FinancesError or
        EngineError when the figures cannot be saved; nothing is saved then."""
        async with self._send_lock:
            await self._idle_open_check(user, check_id)
            saved, _ = await save_finances(check_id, user.id, update, self._tool_deps)
            return saved

    async def save_term(
        self, user: User, check_id: str, term_months: int, payment_ceiling: Decimal | None
    ) -> None:
        """Saves the term, and the ceiling as stated when one is given. Raises as save_finances
        does for an unknown, archived or busy check, NotOnRollingCheckError for a rolling check,
        and EngineError when an offer cannot be priced at the term; nothing is saved then, since
        the term's save is the one that can fail and it runs first."""
        async with self._send_lock:
            _require_own_term(await self._idle_open_check(user, check_id))
            tools = CheckTools(user.id, check_id, self._tool_deps)
            await tools.save_term(term_months)
            if payment_ceiling is not None:
                await tools.set_ceiling(str(payment_ceiling))

    async def confirm_reading(
        self, user: User, check_id: str, awaiting_id: str, kind: ReadingKind
    ) -> None:
        """Saves the reading as the offer and settles the awaiting offer. Raises as save_term does
        for an unknown, archived or busy check, AwaitingOfferNotFoundError for an offer the check
        does not hold, and ToolError when the offer has no such reading or cannot be saved."""
        async with self._send_lock:
            check = await self._idle_open_check(user, check_id)
            _require_no_track(check)
            tools = await self._tools_of_awaiting(check, awaiting_id)
            await tools.confirm_reading(awaiting_id, kind)

    async def answer_amount(
        self,
        user: User,
        check_id: str,
        awaiting_id: str,
        covers: bool,
        kind: ReadingKind | None,
    ) -> None:
        """Saves the offer at the check's loan amount when the lender covers it, and drops it
        otherwise, with the other tracks of its lender's offer awaiting the same answer. Raises as
        confirm_reading does, and ToolError for an offer with no amount question or a reading it
        lacks."""
        async with self._send_lock:
            check = await self._idle_open_check(user, check_id)
            _require_no_track(check)
            tools = await self._tools_of_awaiting(check, awaiting_id)
            await tools.answer_amount(awaiting_id, covers, kind)

    async def _tools_of_awaiting(self, check: Check, awaiting_id: str) -> OfferTools:
        """The tools that settle an awaiting offer of the check: of a rolling check, those of the
        part the offer is for. AwaitingOfferNotFoundError for an offer such a check does not
        hold."""
        if isinstance(check, RollingCheck):
            tools = RollingTools(check.user_id, check.id, self._tool_deps)
            return await tools.part_of_awaiting(awaiting_id)
        return CheckTools(check.user_id, check.id, self._tool_deps)

    async def _idle_open_check(self, user: User, check_id: str) -> Check:
        check = await self._checks.get(user.id, check_id)
        if check.archived_at is not None:
            raise CheckArchivedError(check_id)
        if check_id in self._turns:
            raise TurnConflictError(check_id)
        return check

    async def archive(self, user: User, check_id: str) -> None:
        """A mortgage folder is archived with the open checks of its tracks, all at one time,
        which restore tells them by. Raises CheckNotFoundError for an unknown check or another
        person's, CheckArchivedError for an archived one, and TurnConflictError while the check,
        or a track of the folder, runs a turn; nothing is archived then."""
        async with self._send_lock:
            check = await self._idle_open_check(user, check_id)
            tracks = [track for track in await self._tracks_of(check) if track.archived_at is None]
            for track in tracks:
                if track.id in self._turns:
                    raise TurnConflictError(track.id)
            now = self._clock()
            for each in (check, *tracks):
                await self._checks.archive(each.id, now)
                await self._sink.emit(each.id, CHECK_ARCHIVED, {"archived_at": now.isoformat()})

    async def _tracks_of(self, check: Check) -> list[Check]:
        """The checks of the tracks loaded in check, a mortgage folder; none for any other."""
        if not isinstance(check, MortgageFolder):
            return []
        return [
            each
            for each in await self._checks.list(check.user_id)
            if isinstance(each, TrackCheck) and each.folder_id == check.id
        ]

    async def make_folder(self, user: User, check_id: str) -> None:
        """Raises as archive does, and CheckNotFreshError for a folder, or a check that holds a
        loan or a message of the person's other than those that built a rolling plan in the chat;
        nothing is recorded then. Finances typed on the panel leave a check fresh."""
        async with self._send_lock:
            check = await self._idle_open_check(user, check_id)
            if not await self._may_become_folder(check):
                raise CheckNotFreshError(check_id)
            await self._checks.set_folder(check_id)
            await self._sink.emit(check_id, MORTGAGE_FOLDER, {})

    async def restore(self, user: User, check_id: str) -> None:
        """A mortgage folder is restored with the tracks archived with it; a track the person
        archived on its own stays archived. Raises CheckNotFoundError for an unknown check or
        another person's, and CheckNotRestorableError for a check that is not archived."""
        async with self._send_lock:
            check = await self._checks.get(user.id, check_id)
            if check.archived_at is None:
                raise CheckNotRestorableError(check_id)
            tracks = [
                track
                for track in await self._tracks_of(check)
                if track.archived_at == check.archived_at
            ]
            for each in (check, *tracks):
                await self._checks.restore(each.id)
                await self._sink.emit(each.id, CHECK_RESTORED, {})

    async def _start(
        self,
        user: User,
        check_id: str,
        text: str,
        answer: _Answer,
        *,
        reaches_model: bool | Callable[[], Awaitable[bool]],
        before: Callable[[], Awaitable[None]] | None = None,
        held: HeldEventSink | None = None,
    ) -> None:
        """Records the message and runs answer as the check's turn in the background. A message
        that reaches the model, as given or as the check's state decides when asked, needs one
        left under the cap and is counted. before runs once the guards pass and before the
        message is stored, so a refusal of its records nothing; the events it emitted through
        held are stored right after the message."""
        async with self._send_lock:
            await self._idle_open_check(user, check_id)
            if self._is_admin(user):
                self._admin_ids.add(user.id)
            counted = reaches_model if isinstance(reaches_model, bool) else await reaches_model()
            if counted:
                await self._require_message_left(user)
            if before is not None:
                await before()
            await self._sink.emit(check_id, MESSAGE_USER, {"text": text})
            if held is not None:
                await held.release()
            if counted:
                await self._sink.emit(check_id, MESSAGE_COUNTED, {})
            await self._sink.emit(check_id, TURN_STATUS, RUNNING)
            turn = asyncio.create_task(answer(user.id, check_id, text))
            self._turns[check_id] = turn
            turn.add_done_callback(lambda done: self._forget(check_id, done))

    async def _run(self, user_id: str, check_id: str, text: str) -> None:
        await self._run_on(self._graph_of(user_id), user_id, check_id, text)

    def _graph_of(self, user_id: str) -> AgentGraph:
        """The graph the person's turns run on: the admins' for an admin, so that a conversation
        that holds a call of an admin's tool is never read with that tool missing."""
        if user_id in self._admin_ids:
            assert self._admin_route is not None, "an admin id is noted only with an admin route"
            return self._admin_route.graph
        return self._graph

    async def _retry(self, user_id: str, check_id: str, text: str) -> None:
        """Sends the person's last message that is not itself the retry phrase again, on the retry
        route's graph; with no such message the phrase is an ordinary one."""
        assert self._retry_route is not None
        config = check_config(user_id, check_id)
        messages = (await self._graph.aget_state(config)).values.get("messages", [])
        said = [line for line in people_said(messages) if not _is_retry_phrase(line)]
        if not said:
            await self._run(user_id, check_id, text)
            return
        # A warning, so the shipped log level shows it: a retry means the person rejected a reply.
        log.warning(
            "retrying the previous message on the stronger model",
            check_id=check_id,
            model=self._retry_route.model,
        )
        await self._run_on(self._retry_route.graph, user_id, check_id, said[-1])

    async def _run_on(
        self,
        graph: AgentGraph,
        user_id: str,
        check_id: str,
        text: str,
        after_text: Sequence[AIMessage | ToolMessage] = (),
    ) -> None:
        """after_text: what the conversation records right after the person's text and before
        the model's first call, such as a save the runner made for the model."""
        config = check_config(user_id, check_id)
        started = self._clock()
        model_calls = 0
        try:
            unfinished = await self._close_unfinished_tool_calls(config)
            turn_input = MessagesState(messages=[*unfinished, HumanMessage(text), *after_text])
            earlier = (await graph.aget_state(config)).values.get("messages", [])
            draft = _Draft(people=[*people_said(earlier), text])
            async for part in graph.astream(
                turn_input, config, stream_mode=["messages", "updates"], version="v2"
            ):
                if part["type"] == "messages":
                    message, _metadata = part["data"]
                    await self._publish_text_so_far(check_id, message, draft)
                elif part["type"] == "updates":
                    model_calls += MODEL_NODE in part["data"]
                    await self._store_replies(check_id, part["data"])
                else:
                    raise AssertionError(f"unrequested stream part {part['type']!r}")
            await self._tell_plan_opened_when_due(user_id, check_id, config)
            await self._start_loaded_track_conversations(user_id, check_id)
            await self._offer_shorter_term_when_due(user_id, check_id, config)
            await self._offer_scenario_when_due(check_id, config)
            await self._ask_ceiling_when_due(user_id, check_id)
            await self._offer_longer_terms_when_due(user_id, check_id, config)
            await self._recommend_rolling_when_due(user_id, check_id)
        except Exception:
            log.exception("turn failed", check_id=check_id)
            await self._report_failure(check_id)
            return
        finally:
            self._log_if_slow(check_id, started, model_calls)
        await self._sink.emit(check_id, TURN_STATUS, IDLE)

    def _log_if_slow(self, check_id: str, started: datetime, model_calls: int) -> None:
        """A warning, so the shipped log level shows it: a slow turn keeps the person waiting,
        and its model calls tell a long tool chain from one slow call."""
        elapsed = self._clock() - started
        if elapsed >= SLOW_TURN:
            log.warning(
                "slow turn",
                check_id=check_id,
                seconds=round(elapsed.total_seconds()),
                model_calls=model_calls,
            )

    async def _start_loaded_track_conversations(self, user_id: str, check_id: str) -> None:
        """Starts the conversation of each check this turn created for a track of the person's
        existing mortgage, so its first model turn reads the track as saved and runs from a
        conversation that ends on a model message, as a provider requires."""
        events = await self._events.list(check_id, 0)
        start = max(i for i, event in enumerate(events) if event.type == MESSAGE_USER)
        for event in events[start:]:
            if event.type == MORTGAGE_TRACKS_ADDED:
                for created in cast(Sequence[Mapping[str, object]], event.data["created"]):
                    await self._start_loaded_track_conversation(user_id, created)

    async def _start_loaded_track_conversation(
        self, user_id: str, created: Mapping[str, object]
    ) -> None:
        """created: one entry of mortgage_tracks.added's created list. The opening message is the
        track's own lines of the person's message, which the loaded check stores first, then the
        line naming its track, so the model reads the statement's figures of that track alone and
        knows which track the check holds."""
        loaded_id = cast(str, created["check_id"])
        (option,) = await self._tool_deps.options.list(loaded_id)
        (excerpt, *_) = await self._sink.all_of(loaded_id, MESSAGE_USER)
        name = created["name"]
        track = LOADED_TRACK_UNNAMED.format(position=created["position"]) if name is None else name
        line = LOADED_TRACK_LINE.format(
            track=track,
            amount=f"{Decimal(cast(str, created['amount'])):,}",
            term_months=created["term_months"],
        )
        saved = {"tracks": option.loan["tracks"], "lender": option.lender}
        await record_exchange(
            self._graph,
            check_config(user_id, loaded_id),
            [
                HumanMessage(f"{excerpt['text']}\n\n{line}"),
                *code_call(SAVE_OFFER, saved, LOADED_TRACK_SAVED),
                AIMessage(LOADED_TRACK_SHOWN),
            ],
        )

    async def _tell_plan_opened_when_due(
        self, user_id: str, check_id: str, config: RunnableConfig
    ) -> None:
        """Ends the turn that opened a rolling plan with the reply the opening card's plan gets.
        The check's first plan came in this turn; a plan the card saved came before its message,
        and a changed one is never the first."""
        events = await self._events.list(check_id, 0)
        start = max(i for i, event in enumerate(events) if event.type == MESSAGE_USER)
        plans = [i for i, event in enumerate(events) if event.type == ROLLING_SET]
        if plans and plans[0] > start:
            said = await self._say_plan_built(user_id, check_id)
            await record_exchange(self._graph, config, [said])

    async def _offer_shorter_term_when_due(
        self, user_id: str, check_id: str, config: RunnableConfig
    ) -> None:
        """After a turn that recommended, shows the term card for the shorter term at which the
        recommended option still fits the ceiling, unless the turn already ends with a question
        the person answers first or a card already showed that term, whatever the person
        answered there. The code, not the model, shows it, so the person always sees it."""
        events = await self._events.list(check_id, 0)
        start = max(i for i, event in enumerate(events) if event.type == MESSAGE_USER)
        if RECOMMENDATION_PRESENTED not in {event.type for event in events[start:]}:
            return
        if events[-1].type in _ANSWERED_ON_SCREEN:
            return
        tools = CheckTools(user_id, check_id, self._tool_deps)
        term_months = await tools.suggested_shorter_term()
        if term_months is None or term_months in _term_card_terms(events):
            return
        await tools.ask_term(term_months)
        await record_exchange(
            self._graph, config, [AIMessage(SHORTER_TERM_OFFERED.format(term_months=term_months))]
        )

    async def _offer_longer_terms_when_due(
        self, user_id: str, check_id: str, config: RunnableConfig
    ) -> None:
        """After a turn that recommended an offer above the ceiling whose lender allows a longer
        term, shows the terms card that prices it at the longer terms, so the reply never leaves
        the person above their ceiling with no next step. Skipped when the turn already ends
        with a question the person answers first, the new ceiling asked after their own change
        to the loan included, or when a card already priced this lender's offer from this
        term."""
        events = await self._events.list(check_id, 0)
        start = max(i for i, event in enumerate(events) if event.type == MESSAGE_USER)
        if RECOMMENDATION_PRESENTED not in {event.type for event in events[start:]}:
            return
        if events[-1].type in _ANSWERED_ON_SCREEN:
            return
        tools = CheckTools(user_id, check_id, self._tool_deps)
        due = await tools.longer_terms_due()
        if due is None or due in _longer_terms_cards(events):
            return
        await tools.compare_terms("longer")
        await record_exchange(self._graph, config, [AIMessage(LONGER_TERMS_OFFERED)])

    async def _offer_scenario_when_due(self, check_id: str, config: RunnableConfig) -> None:
        """After a turn that showed a scenario table, offers the form of the movement no table on
        the current offers simulated yet, unless the turn already ends with a question the person
        answers first. The code, not the model, decides, so a simulation is never offered twice
        on the same offers."""
        events = await self._events.list(check_id, 0)
        start = max(i for i, event in enumerate(events) if event.type == MESSAGE_USER)
        if SCENARIO_SHOWN not in {event.type for event in events[start:]}:
            return
        if events[-1].type in _ANSWERED_ON_SCREEN:
            return
        movement = await scenario_offer_next(self._sink, check_id)
        if movement is None:
            return
        question = {"kind": "scenario", "movement": movement}
        await self._sink.emit(check_id, QUESTION_ASKED, {"question": question, "lead_in": None})
        await record_exchange(
            self._graph, config, [AIMessage(SCENARIO_OFFERED.format(movement=movement))]
        )

    async def _ask_ceiling_when_due(self, user_id: str, check_id: str) -> None:
        """Asks for the payment ceiling once a check has a recommendation and no ceiling, unless
        the check was asked before (a clone keeps its source's asking), the check holds the
        person's existing loan, whose payment is already theirs and so counts as asked, or the
        turn already ends with a question of the model's or an offer's reading the person reads
        first. Asks for a new one when the person's change to the loan
        left the recommendation above the ceiling they stated, the existing loan's too; a rolling
        check, whose plan change is no such event, is asked for its first ceiling alone.
        The page words the question and sends it back with the answer, so the model reads both
        in the person's next message."""
        check = await self._checks.get(user_id, check_id)
        if not await holds_recommendation(self._tool_deps, check):
            return
        assert isinstance(check, LoanCheck | RollingCheck), "only these hold a recommendation"
        events = await self._events.list(check_id, 0)
        if events[-1].type in _ANSWERED_ON_SCREEN:
            return
        if check.payment_ceiling is not None:
            above = _ceiling_passed_by_change(events)
            if above is not None:
                question = {**CEILING_ASKED, "above": above}
                await self._sink.emit(
                    check_id, QUESTION_ASKED, {"question": question, "lead_in": None}
                )
            return
        if any(_is_ceiling_question(event) for event in events):
            return
        if any(option.existing for option in await self._tool_deps.options.list(check_id)):
            return
        await self._sink.emit(check_id, QUESTION_ASKED, CEILING_QUESTION)

    async def _recommend_rolling_when_due(self, user_id: str, check_id: str) -> None:
        """Recommends on a rolling check whose turn ended right after a tool changed its offers,
        such as one that holds an offer for its lender: the change withdrew the recommendation
        the person's card shows, and no model call followed it to recommend before."""
        if isinstance(await self._checks.get(user_id, check_id), RollingCheck):
            await RollingTools(user_id, check_id, self._tool_deps).recommend_when_due()

    async def _answer_term_ceiling(
        self, user_id: str, check_id: str, text: str, payment_ceiling: Decimal
    ) -> None:
        async def reply(tools: CheckTools) -> AIMessage:
            # With no option yet, set_ceiling shows and saves the term the ceiling decides.
            await tools.set_ceiling(str(payment_ceiling))
            term_months = _loan_check(await self._checks.get(user_id, check_id)).term_months
            await tools.ask_offer(None, [], None)
            return AIMessage(TERM_CONFIRMED_FOR_CEILING.format(term_months=term_months))

        await self._answer_without_model(user_id, check_id, text, "term ceiling", reply)

    async def _answer_opening(self, user_id: str, check_id: str, text: str) -> None:
        async def reply(tools: CheckTools) -> AIMessage:
            await tools.ask_term(None)
            return AIMessage(OPENING_CARD_ANSWERED)

        await self._answer_without_model(user_id, check_id, text, "opening", reply)

    async def _answer_offer_sample(self, user_id: str, check_id: str, text: str) -> None:
        async def reply(tools: CheckTools) -> AIMessage:
            await tools.ask_offer(None, [], None)
            return AIMessage(OFFER_FORM_SHOWN)

        await self._answer_without_model(user_id, check_id, text, "offer sample", reply)

    async def _answer_confirmed_term(self, user_id: str, check_id: str, text: str) -> None:
        async def reply(tools: CheckTools) -> AIMessage:
            typed = await tools.show_typed_term()
            await tools.ask_offer(None, [], None)
            if not typed:
                return AIMessage(OFFER_FORM_SHOWN)
            check = _loan_check(await self._checks.get(user_id, check_id))
            no_ceiling = TYPED_TERM_NO_CEILING if check.payment_ceiling is None else ""
            return AIMessage(
                TYPED_TERM_SHOWN.format(term_months=check.term_months, no_ceiling=no_ceiling)
            )

        await self._answer_without_model(user_id, check_id, text, "confirmed term", reply)

    async def _answer_market(self, user_id: str, check_id: str, text: str) -> None:
        async def reply(tools: CheckTools) -> AIMessage:
            answer, charts = market_answer(await self._tool_deps.engine.market_series(PRIME_MONTHS))
            said = await self._say(check_id, answer)
            for chart in charts:
                await self._sink.emit(check_id, CHART_SHOWN, chart)
            return said

        await self._answer_without_model(user_id, check_id, text, "market answer", reply)

    async def _answer_loaded_mortgage(
        self,
        user_id: str,
        check_id: str,
        text: str,
        tracks: Sequence[Mapping[str, object]],
        note: str,
        what: str,
        notice: str | None = None,
        planned: Mapping[str, object] | None = None,
        terms: PlanTerms = HELD_TERMS,
    ) -> None:
        """Loads tracks, whose excerpts are lines of text, into the folder with no model call,
        and records note as what the conversation says of the load, and terms as what the
        folder's plan was made with. A planned mortgage's
        request is stored after the load, a bank's offer among it is then compared with the
        market's averages as a table, and a notice is shown to the person after it and recorded
        after note. The tracks, the request, the comparison and the notice are one save, so a
        failure among them leaves the folder as it was; the conversation each track's check
        opens with is recorded after that save, in LangGraph's own storage."""

        async def reply(tools: CheckTools) -> AIMessage:
            said = None
            async with self._tool_deps.transaction():
                await tools.add_mortgage_tracks(tracks, text, terms)
                if planned is not None:
                    await self._sink.emit(check_id, MORTGAGE_PLANNED, planned)
                    if "offer" in planned:
                        await tools.show_offer_comparison()
                if notice is not None:
                    said = await self._say(check_id, notice)
            await self._start_loaded_track_conversations(user_id, check_id)
            if said is None:
                return AIMessage(note)
            return AIMessage(f"{note}\n\n{notice}", id=said.id)

        await self._answer_without_model(user_id, check_id, text, what, reply)

    async def _answer_methods(self, user_id: str, check_id: str, text: str) -> None:
        async def reply(tools: CheckTools) -> AIMessage:
            return await self._say(check_id, METHODS_ANSWER)

        await self._answer_without_model(user_id, check_id, text, "methods answer", reply)

    async def _answer_without_model(
        self,
        user_id: str,
        check_id: str,
        text: str,
        what: str,
        reply: Callable[[CheckTools], Awaitable[AIMessage]],
    ) -> None:
        """Runs reply as the check's turn, then records the person's text and the message reply
        returns in the conversation, so the model's next turn reads them."""
        config = check_config(user_id, check_id)
        try:
            unfinished = await self._close_unfinished_tool_calls(config)
            said = await reply(CheckTools(user_id, check_id, self._tool_deps))
            await record_exchange(self._graph, config, [*unfinished, HumanMessage(text), said])
        except Exception:
            log.exception(f"{what} failed", check_id=check_id)
            await self._report_failure(check_id)
            return
        await self._sink.emit(check_id, TURN_STATUS, IDLE)

    async def _say(self, check_id: str, text: str) -> AIMessage:
        """Shows the page a reply written without the model; the returned message is the one
        the conversation keeps, under the same message id."""
        message_id = str(uuid.uuid4())
        await self._sink.emit(check_id, MESSAGE_ASSISTANT, {"message_id": message_id, "text": text})
        return AIMessage(text, id=message_id)

    async def _report_failure(self, check_id: str) -> None:
        await self._sink.emit(check_id, TURN_FAILED, {"message": FAILURE_MESSAGE})
        await self._sink.emit(check_id, TURN_STATUS, IDLE)

    async def _close_unfinished_tool_calls(self, config: RunnableConfig) -> list[ToolMessage]:
        """Answers the tool calls of a turn that ended inside the tool node, since a model
        provider refuses a conversation whose tool call has no result. The node records no result
        when one call raises, though its other calls may have completed and saved."""
        snapshot = await self._graph.aget_state(config)
        if not snapshot.values:
            return []
        last = snapshot.values["messages"][-1]
        if not isinstance(last, AIMessage):
            return []
        closing = []
        for call in last.tool_calls:
            assert call["id"] is not None, "a tool call the model made always carries its id"
            closing.append(
                ToolMessage(TOOL_CALL_OUTCOME_UNKNOWN, tool_call_id=call["id"], status="error")
            )
        return closing

    async def _publish_text_so_far(self, check_id: str, chunk: BaseMessage, draft: _Draft) -> None:
        """Publishes a reply's text so far, until an English word the person did not write
        appears in it: the graph will have the reply rewritten, so the page drops it then and
        is sent none of the rest."""
        said = _model_text(chunk)
        if said is None or said["message_id"] in draft.retracted:
            return
        message_id = said["message_id"]
        text = draft.streamed.get(message_id, "") + said["text"]
        draft.streamed[message_id] = text
        if english_words(text, draft.people):
            draft.retracted.add(message_id)
            await self._sink.publish_live(check_id, MESSAGE_RETRACTED, {"message_id": message_id})
            return
        await self._sink.publish_live(
            check_id, MESSAGE_DELTA, {"message_id": message_id, "text": text}
        )

    async def _store_replies(self, check_id: str, update: Mapping[str, MessagesState]) -> None:
        for node_update in update.values():
            for message in node_update["messages"]:
                said = _model_text(message)
                if said is not None:
                    await self._sink.emit(check_id, MESSAGE_ASSISTANT, said)

    def _forget(self, check_id: str, turn: asyncio.Task[None]) -> None:
        """A turn that raised while reporting its own outcome is logged, never dropped silently."""
        assert self._turns[check_id] is turn, "a check's turns never overlap"
        del self._turns[check_id]
        if not turn.cancelled() and turn.exception() is not None:
            log.error("turn crashed while reporting its outcome", exc_info=turn.exception())


def _model_text(message: BaseMessage) -> dict[str, str] | None:
    """The message id and text of a model message or chunk that has text; None for tool results
    and for chunks that carry only tool calls."""
    if not isinstance(message, AIMessage) or not message.text:
        return None
    assert message.id is not None, "the chat model stamps every message and chunk with an id"
    return {"message_id": message.id, "text": message.text}


def _is_ceiling_question(event: StoredEvent) -> bool:
    return (
        event.type == QUESTION_ASKED
        and cast(Mapping[str, object], event.data["question"]).get("field") == CEILING_FIELD
    )


def _ceiling_passed_by_change(events: Sequence[StoredEvent]) -> dict[str, str] | None:
    """The ceiling and the highest payment, rounded up to the shekel, of a recommendation above
    the ceiling made after the person changed the amount or term of an earlier one, while no
    ceiling was set or asked for since that change; None otherwise. Such a change withdraws the
    recommendation: set_loan and save_term store options.removed with recommendation_removed
    before any other recommendation. A recommendation that passes the ceiling for another reason,
    such as a lender's fixed term, gets the remedy the model offers instead."""
    change = None
    for index, event in enumerate(events):
        if event.type in (LOAN_SET, TERM_SET):
            change = index
        elif event.type == RECOMMENDATION_PRESENTED and change is not None:
            withdrawn = any(
                earlier.type == OPTIONS_REMOVED and earlier.data["recommendation_removed"]
                for earlier in events[change:index]
            )
            if not withdrawn:
                change = None
    if change is None:
        return None
    since = events[change:]
    if any(event.type == CEILING_SET or _is_ceiling_question(event) for event in since):
        return None
    presented = [event.data for event in since if event.type == RECOMMENDATION_PRESENTED]
    if not presented:
        return None
    ceiling = presented[-1]["payment_ceiling"]
    preferred = cast(Mapping[str, object], presented[-1]["preferred"])
    figures = cast(Mapping[str, object], preferred["figures"])
    peak = Decimal(str(figures["peak_payment"])).quantize(Decimal(1), ROUND_CEILING)
    if ceiling is None or peak <= Decimal(str(ceiling)):
        return None
    return {"ceiling": str(ceiling), "peak_payment": str(peak)}


def _loan_check(check: Check) -> LoanCheck:
    """check, which the step that reads it has already given a loan."""
    assert isinstance(check, LoanCheck), f"check {check.id} holds no loan"
    return check


def _require_no_track(check: Check) -> None:
    """Raises TrackChangesInFolderError for a track of a mortgage, which the page's own saves of
    a term, a ceiling or an offer never change."""
    if isinstance(check, TrackCheck):
        raise TrackChangesInFolderError(check.id)


def _require_own_term(check: Check) -> None:
    """Refuses a check whose term is set elsewhere: a track's in its folder, a rolling check's by
    its plan."""
    _require_no_track(check)
    _require_not_rolling(check)


def _require_not_rolling(check: Check) -> None:
    if isinstance(check, RollingCheck):
        raise NotOnRollingCheckError(check.id)
