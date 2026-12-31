"""The agent loop: a language model leads the Hebrew conversation and calls the engine's tools and
the check tools until it has a reply for the person, has asked them a question through ask,
ask_term, ask_offer, compare_terms or an admin's ask_prime_average, or read_offer has put an
offer's readings, show_status the check's status or open_rolling_plan a plan on their screen; each
check's conversation is one checkpoint thread.

- build_agent_graph: the model node and the tool node over the thread's messages, as an
  AgentGraph; a reply's tool calls skip the tool node and are refused when an argument holds a
  NUL character, and a prompt the provider's usage filter flags is sent once more; before a model
  call made while the card no longer describes the check, code recommends and records it as a
  recommend call, and the model reads the conversation without the recommend calls recorded
  before the person's latest message, or in a mortgage folder, only the current turn after a
  note of the earlier messages and the latest reply; every call but a turn's first runs on the
  follow-up model,
  which thinks less, and every call publishes a live turn.step event when it starts and when it
  chooses tools; a reply that states a recommendation the check lacks, promises results later,
  holds a NUL character or has English words the person did not write is discarded and asked for
  once more, and a model that asks for the same tool calls more than SAME_CALLS_LIMIT times in a
  row fails the turn with RepeatedToolCallsError; a graph built for the admins also offers
  ask_prime_average, the form that takes the average margin on mortgage prime tracks
- the tool node runs the calls of one reply together, and those of a rolling check's reply, or of
  one that collects a rolling plan, one after another in the reply's order
- code_call: a call code made, with its result, recorded in the conversation as if the model had
  made it, so the model reads it as its own
- check_config: the run configuration naming the person and the check, with the turn's step
  limit
- delete_conversation, copy_conversation: remove a check's saved conversation, or start
  another check's with its messages
- record_exchange: append messages answered outside the model to a check's conversation
- people_said: the texts of the person's own messages, whose English words a reply may repeat
- SYSTEM_PROMPTS: the Hebrew instructions of each kind of turn (TurnKind), a mortgage folder's,
  a track's, a rolling check's, one that collects a rolling plan's figures or a loan's, cut by
  prompt_for from the one file SYSTEM_PROMPT;
  build_agent_graph takes them as the messages its caller made of them, sends a turn's kind's
  ahead of the messages on every model call, and offers that call the kind's tools alone
  (tools_for), followed by one message: today's date, then the turn_state block of the check's
  stored loan or plan, ceiling, finances, options and awaiting offers; a collecting turn, with
  none stored, reads the date alone
- The check tools' argument schemas, with money as decimal strings like the engine's own schema

The person and the check come from the run configuration, never from the model's arguments. No
tool touches an existing check other than the current one.
"""

import json
import logging
import re
import uuid
from collections.abc import Mapping, Sequence
from importlib.resources import files
from typing import Annotated, Any, Final, Literal, Self, cast, get_args

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolCall,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, StructuredTool, ToolException
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import InjectedState, ToolNode
from pydantic import BaseModel, ConfigDict, Field, model_validator

from loan_agent.application.check_tools import (
    READING_ON_SCREEN,
    STATUS_ON_SCREEN,
    TAKEN_ON_SCREEN,
    TERM_STEP,
    ChartSeries,
    CheckTools,
    Comparison,
    TermDirection,
    ToolDeps,
    ToolError,
    TrackCondition,
    TrackFigure,
    english_words,
    holds_recommendation,
    track_statements,
)
from loan_agent.application.rolling_tools import PLAN_OPENED, RollingTools, collecting_plan
from loan_agent.application.turn_state import turn_state
from loan_agent.domain.models import (
    PURPOSE_MAX_LENGTH,
    Check,
    MortgageFolder,
    Part,
    ReadingKind,
    RollingCheck,
    TrackCheck,
    TypeWord,
)
from loan_agent.ports.events import TURN_STEP, EventSink
from loan_agent.ports.model_calls import RUN_CHECK_ID, RUN_USER_ID

log = logging.getLogger(__name__)

# The graph node that calls the chat model; each of its updates in a turn is one model call.
MODEL_NODE: Final = "model"
RECOMMEND: Final = "recommend"
SAVE_OFFER: Final = "save_offer"
_READ_OFFER: Final = "read_offer"
# The id prefix of a call code made in the model's place; such a call is no model call.
_CODE_CALL: Final = "code-"

# What a check is to the model: a mortgage folder, a track of one, a rolling check, a new check
# whose person builds a rolling plan in the chat, or a check of one loan (a consumer loan, or any
# other check that holds no loan yet).
TurnKind = Literal["loan", "track", "folder", "rolling", "collecting"]
TURN_KINDS: Final[tuple[TurnKind, ...]] = get_args(TurnKind)
# The whole instructions file. A line "<!-- loan -->", "<!-- track -->", "<!-- folder -->",
# "<!-- rolling -->", "<!-- collecting -->" or "<!-- manner -->" opens a part and the same mark
# with a slash closes it. A folder's part is for a folder's turns alone, a rolling check's for a
# rolling check's and a track's for a track's; a loan's part is for a loan's turns and a track's,
# since a track is read as a loan and only changed elsewhere. The text outside the marks is for
# every kind but a collecting turn, which reads its own part and the manner of writing alone.
SYSTEM_PROMPT = (files(__package__) / "prompts" / "system_he.md").read_text(encoding="utf-8")
_PART_MARK = re.compile(r"<!-- (/?)(loan|track|folder|rolling|collecting|manner) -->")
_UNMARKED: Final = None
# Key: the kind of turn. Value: the parts of the instructions its turns read, _UNMARKED standing
# for the text outside every mark.
_PARTS_READ: Final[Mapping[TurnKind, frozenset[str | None]]] = {
    "loan": frozenset({_UNMARKED, "manner", "loan"}),
    "track": frozenset({_UNMARKED, "manner", "loan", "track"}),
    "folder": frozenset({_UNMARKED, "manner", "folder"}),
    "rolling": frozenset({_UNMARKED, "manner", "rolling"}),
    "collecting": frozenset({"manner", "collecting"}),
}


def prompt_for(kind: TurnKind, text: str) -> str:
    """text's instructions for a turn of kind: the parts _PARTS_READ gives it, with no marker
    line."""
    kept: list[str] = []
    part: str | None = _UNMARKED
    for line in text.splitlines(keepends=True):
        mark = _PART_MARK.fullmatch(line.strip())
        if mark is None:
            if part in _PARTS_READ[kind]:
                kept.append(line)
            continue
        closes, named = bool(mark[1]), mark[2]
        assert (part == named) if closes else (part is None), f"unbalanced part mark: {line!r}"
        part = None if closes else named
    assert part is None, f"the {part} part is never closed"
    return "".join(kept)


# Key: the kind of turn. Value: the instructions its model calls open with.
SYSTEM_PROMPTS: Final[Mapping[TurnKind, str]] = {
    kind: prompt_for(kind, SYSTEM_PROMPT) for kind in TURN_KINDS
}
# The check tools each kind of turn is offered; a tool in no kind's set is offered to every kind
# but a collecting turn, as the engine's and an admin's tools are.
FOLDER_TOOLS: Final = frozenset(
    {
        "sum_tracks",
        "refinance_at_average",
        "track_statement",
        "set_mortgage_ceiling",
        "set_track_terms",
    }
)
LOAN_TOOLS: Final = frozenset(
    {
        "set_loan",
        "ask_term",
        "compare_terms",
        "ask_offer",
        "set_term",
        "set_ceiling",
        "update_finances",
        "save_examples",
        "save_offer",
        "read_offer",
        "answer_offer_amount",
        "choose_option",
        "report_taken",
        "taken_paid",
        "if_prime_moves",
        "if_repaid_early",
        "show_scenario",
        "show_status",
    }
)


# The loan tools a track's turn is offered: those that show the track and change nothing. A
# mortgage's tracks change in its folder alone, where each change is held against the mortgage's
# ceiling.
TRACK_TOOLS: Final = frozenset({"show_scenario", "show_status"})
# The loan tools that work on a rolling check too, each under the loan's name, and its own. A call
# of one a loan has goes to RollingTools or to the whole check (_tools_of_kind).
ROLLING_TOOLS: Final = frozenset(
    {
        "save_offer",
        "read_offer",
        "answer_offer_amount",
        "choose_option",
        "set_ceiling",
        "update_finances",
        "set_rolling_plan",
        "show_status",
        "show_scenario",
    }
)
# The tools of a turn that collects a rolling plan's figures: the plan, or a regular loan in its
# place, after which the turn goes on as a loan's. Its questions are plain text, since the chat box
# takes their answers as the box of ask would.
COLLECTING_TOOLS: Final = frozenset({"open_rolling_plan", "set_loan"})
_KIND_TOOLS: Final[Mapping[TurnKind, frozenset[str]]] = {
    "loan": LOAN_TOOLS,
    "track": TRACK_TOOLS,
    "folder": FOLDER_TOOLS,
    "rolling": ROLLING_TOOLS,
    "collecting": COLLECTING_TOOLS,
}
# The kinds whose replies' tool calls run one after another in the reply's order. A rolling
# check's plan change prices the offers saved before it and measures the later ones, so another
# order leaves other offers, and two saves at once would lock the check's rows in different
# orders. A plan opened twice at once would leave two examples a part.
_CALLS_IN_ORDER: Final[frozenset[TurnKind]] = frozenset({"rolling", "collecting"})


async def turn_kind(check: Check, sink: EventSink) -> TurnKind:
    """A mortgage folder's turn, a rolling check's, a collecting turn's while the person builds a
    rolling plan in the chat, a track's, or a loan's for every other check."""
    if isinstance(check, MortgageFolder):
        return "folder"
    if isinstance(check, RollingCheck):
        return "rolling"
    if await collecting_plan(check, sink):
        return "collecting"
    return "track" if isinstance(check, TrackCheck) else "loan"


# The engine's tool a rolling turn is kept from: it prices any loan, while a rolling check's offers
# are priced by code at the plan's amounts and months.
_SIMULATE_LOAN: Final = "simulate_loan"


def tools_for(kind: TurnKind, tools: Sequence[BaseTool]) -> list[BaseTool]:
    """The tools a turn of kind is offered, a rolling turn's as _of_a_rolling_turn gives them. A
    collecting turn is offered its own tools alone, not those every other kind shares."""
    if kind == "collecting":
        return [tool for tool in tools if tool.name in COLLECTING_TOOLS]
    kept_out = frozenset().union(*_KIND_TOOLS.values()) - _KIND_TOOLS[kind]
    if kind == "rolling":
        kept_out |= {_SIMULATE_LOAN}
    offered = [tool for tool in tools if tool.name not in kept_out]
    return _of_a_rolling_turn(offered) if kind == "rolling" else offered


def _of_a_rolling_turn(tools: Sequence[BaseTool]) -> list[BaseTool]:
    """The tools with save_offer and read_offer in words of a rolling check's parts, under the
    loan's names; read_offer also takes the part a new offer is for."""
    # Key: tool name. Value: its description and arguments for a rolling turn.
    reworded: Mapping[str, tuple[str, type[_Args]]] = {
        SAVE_OFFER: (
            _SAVE_OFFER_DESCRIPTION.format(priced_for=_PRICED_FOR_PART),
            RollingSaveOfferArgs,
        ),
        _READ_OFFER: (_READ_OFFER_DESCRIPTION.format(**_READ_FOR_PART), RollingReadOfferArgs),
    }
    shown: list[BaseTool] = []
    for tool in tools:
        if tool.name not in reworded:
            shown.append(tool)
            continue
        assert isinstance(tool, StructuredTool), f"{tool.name} is a tool of this module"
        description, args_schema = reworded[tool.name]
        shown.append(
            StructuredTool.from_function(
                coroutine=tool.coroutine,
                name=tool.name,
                description=description,
                args_schema=args_schema,
            )
        )
    return shown


# The graph steps one turn may take before it fails; a model call is one step, and the tool calls
# it asks for, run together, are one more. A first recommendation takes about 13 steps, so the
# limit stops a model that keeps calling tools after about 20 model calls; the per-person message
# cap (Settings.agent_turn_limit) bounds messages, not the model calls inside one.
TURN_STEP_LIMIT = 40

# How many model replies in a row may ask for the same tool calls with the same arguments. The
# results of a repeated call cannot differ, so a model that repeats it is stuck, and the turn fails
# there rather than paying for the same call up to TURN_STEP_LIMIT.
SAME_CALLS_LIMIT = 2


class RepeatedToolCallsError(Exception):
    """The model asked for the same tool calls more than SAME_CALLS_LIMIT times in a row."""


RECOMMENDATION_HEADING = "ההמלצה שלי"
"""The words that open a reply's recommendation, as the system prompt writes them. The card holds
code's recommendation, so a reply that opens one on a check with none made it up."""
EVALUATION_HEADING = "ההצעה שבדקתי"
"""The words that open a reply's evaluation of the check's only option, in place of a
recommendation."""
# A line that opens with one of the headings, followed by its colon, its emphasis or nothing.
_RECOMMENDATION_SECTION = re.compile(
    rf"^\W*(?:{RECOMMENDATION_HEADING}|{EVALUATION_HEADING})(?:\s*[:*]|\W*$)", re.MULTILINE
)
_NO_RECOMMENDATION = (
    "Your reply was discarded and the person did not see it: it states a recommendation, but "
    "the check has no recommendation, since it holds no option of its loan amount and term. Write "
    "the reply without one."
)

_REWRITE_IN_HEBREW = (
    "Your reply was discarded and the person did not see it: it has English words, and the "
    "person reads Hebrew only. Write the same reply again entirely in Hebrew, with the exact "
    "wording the instructions give; keep only a name the person wrote in English as they wrote it."
)

# Phrases that put the reply's substance after the turn: an update to come, a wait, work about
# to start or offered for later. The agent speaks only in answer to a message, so such a promise
# is never kept.
_LATER_RESULTS = re.compile(
    r"\bאעדכן\b|\bאחזור אליך\b|\bאחזור ו|\bרוצה שאחשב\b|\bזה לוקח כמה (?:שניות|דקות)\b"
    r"|\bאני (?:הולך|הולכת) ל"
)
_ANSWER_NOW = (
    "Your reply was discarded and the person did not see it: it promises results or an update "
    "later, but the person sees nothing after this reply until they write again. Make the calls "
    "the answer needs now and write it from their results; when no tool calculates what they "
    "asked for, say so and give what the tools do have."
)

_REWRITE_WITHOUT_NUL = (
    "Your reply was discarded and the person did not see it: its text holds a NUL character "
    "(\\u0000), which cannot be stored. Write the same reply again without that character."
)

_USER_ID = "user_id"
# The checkpoint thread of a check is named by the check's id.
_CHECK_ID = "thread_id"

_DECIMAL = r"^\d+(\.\d+)?$"
_SIGNED_DECIMAL = r"^-?\d+(\.\d+)?$"


def _money(description: str) -> Any:
    return Field(pattern=_DECIMAL, description=f"{description}, as a decimal string like '1550'")


def _optional_money(description: str) -> Any:
    return Field(
        default=None,
        pattern=_DECIMAL,
        description=f"{description}, as a decimal string like '1550'; omit when not told",
    )


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SetLoanArgs(_Args):
    purpose: str | None = Field(
        default=None,
        description="What the loan is for, in one or two Hebrew words of the person's, at most "
        f"{PURPOSE_MAX_LENGTH} characters; it only names the check in the page's list. Omit when "
        "the person named none",
    )
    amount: str = _money(
        "The loan the person needs, ₪: the amount they stated, or the price less their own capital"
    )
    payment_ceiling: str | None = _optional_money(
        "The highest monthly payment the person said suits them, ₪, when the message that states "
        'the loan names one ("עד 1,000 בחודש", "אוכל להחזיר עד 1,000"); omit when it names none'
    )


class OfferTrackArgs(_Args):
    rate_kind: Literal["fixed", "prime"] = Field(description="'fixed' or 'prime'")
    rate: str | None = Field(
        default=None,
        pattern=_SIGNED_DECIMAL,
        description="Annual percent of a fixed track ('3.5'), or the margin over prime of a prime "
        "track ('0.5', '-0.25' under prime), as a decimal string; omit when the person did not "
        "say it",
    )
    cpi_linked: bool = Field(
        default=False,
        description="true when the person said a fixed track is linked to the index; a prime "
        "track is never linked",
    )


class AskOfferArgs(_Args):
    lender: str | None = Field(default=None, description="Who made the offer, when said")
    tracks: list[OfferTrackArgs] = Field(
        default_factory=list, description="The tracks the person mentioned, when any"
    )
    max_term_months: int | None = Field(
        default=None, description="The longest term the offer allows, months, when said"
    )
    # Filled by the tool node from the graph state and hidden from the model's schema.
    state: Annotated[MessagesState, InjectedState]


class AskTermArgs(_Args):
    term_months: int | None = Field(
        default=None,
        description="The number of months the person typed, for a card with that term's first "
        "payment; omit for the card's proposed term",
    )
    # Filled by the tool node from the graph state and hidden from the model's schema.
    state: Annotated[MessagesState, InjectedState]


class AskPrimeAverageArgs(_Args):
    margin: str | None = Field(
        default=None,
        pattern=_SIGNED_DECIMAL,
        description="The margin the admin wrote, in percentage points over prime ('-0.59' means "
        "prime minus 0.59), as a decimal string; omit when they wrote none",
    )
    # Filled by the tool node from the graph state and hidden from the model's schema.
    state: Annotated[MessagesState, InjectedState]


class CompareTermsArgs(_Args):
    direction: TermDirection = Field(
        description="shorter when the person asks for fewer payments or a shorter term, longer "
        "when they ask for more payments, a longer term or a lower monthly payment"
    )
    # Filled by the tool node from the graph state and hidden from the model's schema.
    state: Annotated[MessagesState, InjectedState]


class SetTermArgs(_Args):
    term_months: int = Field(description="The term the person confirmed on the term card, months")


class SetCeilingArgs(_Args):
    payment_ceiling: str = _money("The highest monthly payment the person said suits them, ₪")


class UpdateFinancesArgs(_Args):
    net_fixed_income: str | None = _optional_money(
        "Fixed income after tax, from the payslip, with the variable income that arrives even in "
        "a weak month, ₪ per month"
    )
    fixed_expenses: str | None = _optional_money(
        "Rent, bills, shopping, leisure and the payments on existing loans, ₪ per month"
    )


class TrackArgs(_Args):
    principal: str = _money("Amount borrowed on this track, ₪")
    term_months: int = Field(description="Term, months")
    rate_kind: Literal["fixed", "prime"] = Field(
        description="'fixed' with annual_rate, or 'prime' with prime_spread or prime_rate_today"
    )
    annual_rate: str | None = Field(
        default=None,
        pattern=_DECIMAL,
        description="Annual percent ('7.9' means 7.9%), as a decimal string; fixed tracks only",
    )
    prime_spread: str | None = Field(
        default=None,
        pattern=_SIGNED_DECIMAL,
        description="Annual percent over prime ('1.5' means prime + 1.5%; '-0.25' means prime "
        "minus 0.25%), as a decimal string; prime tracks only",
    )
    prime_rate_today: str | None = Field(
        default=None,
        pattern=_DECIMAL,
        description="The whole annual percent a prime track charges today ('6' means 6% today), "
        "when the lender stated that and not the margin; in place of prime_spread, which the "
        "save derives from it; prime tracks only",
    )
    cpi_linked: bool = Field(description="true when the balance is linked to the consumer index")
    method: Literal["spitzer", "equal_principal", "balloon"] = Field(
        description="'spitzer' (equal payments), 'equal_principal', or 'balloon' with "
        "balloon_amount; after a grace period, how the loan is repaid from its end on"
    )
    balloon_amount: str | None = _optional_money(
        "Repaid in one sum in the last month, ₪: part of the principal, or the whole principal "
        "when each month pays the interest alone"
    )
    grace_months: int | None = Field(
        default=None,
        description="Months at the start in which only the interest is paid, counted within "
        "term_months and fewer than it; omit when there are none, and always with 'balloon'",
    )
    one_time_fee: str | None = _optional_money("Fee paid once when the loan is taken, ₪")
    monthly_fee: str | None = _optional_money("Fee added to every payment, ₪ per month")


class SetRollingPlanArgs(_Args):
    price: str | None = _optional_money("The purchase price the person named")
    own_capital: str | None = _optional_money("The own capital the person starts with")
    years: int | None = Field(
        default=None,
        description="For how many whole years both loans run, 1 to 7; omit when not told",
    )
    sale_price: str | None = _optional_money(
        "What the person expects to sell the purchase for at the end"
    )


class OpenRollingPlanArgs(_Args):
    price: str = _money("The car's price the person named, ₪")
    own_capital: str = _money(
        "The money the person puts in, what they get for the car they have now included, ₪"
    )
    years: int = Field(description="In how many whole years the person sells the car, 1 to 7")
    sale_price: str = _money("The person's own estimate of what the car sells for then, ₪")
    purpose: str | None = Field(
        default=None,
        description="A short name for the purchase in one or two Hebrew words of the person's, at "
        f"most {PURPOSE_MAX_LENGTH} characters; omit when they named none, and never ask for it",
    )


class SaveExamplesArgs(_Args):
    """save_examples takes no argument: the check holds the loan amount and the term."""


class SaveOfferArgs(_Args):
    tracks: list[TrackArgs] = Field(
        min_length=1,
        description="Every track the offer names, each for the whole loan amount: a lender's "
        "tracks are alternatives, and each is saved as an option of its own",
    )
    lender: str | None = Field(default=None, description="Who made the offer")
    offer_date: str | None = Field(
        default=None, description="Date of the offer, ISO like 2026-10-20"
    )
    max_term_months: int | None = Field(
        default=None,
        description="The longest term of an offer that leaves the term open ('up to 60 months'), "
        "repeated as each track's term_months: the save decides the term itself; omit when the "
        "offer fixes the term, or when the check has no confirmed term and the person chose one "
        "below this maximum",
    )
    replaces: list[str] = Field(
        default=[],
        description="When the person corrects a saved offer (its rate, margin, linkage or "
        "lender): the option_id of each offer the tracks correct, from offers in the state "
        "message. Those offers leave the check as the tracks are saved; omit for a new offer, "
        "and for the same lender's offer with another repayment method, which is a track of its "
        "own",
    )


class RollingSaveOfferArgs(SaveOfferArgs):
    """SaveOfferArgs as a rolling turn reads them."""

    tracks: list[TrackArgs] = Field(
        min_length=1,
        description="Every track the offer names, all for one part, each with the amount the "
        "lender quoted as its principal, or the part's amount when none was quoted: a lender's "
        "tracks are alternatives, and each is saved as an option of its own",
    )


# save_offer's description; priced_for is the amount its tracks are priced at.
_SAVE_OFFER_DESCRIPTION: Final = (
    "Save a real offer the person received, with every track it names in "
    "one call: each track is priced for {priced_for} and kept as an option "
    "of its own, and when one is refused none is saved. Returns each track's option_id "
    "and figures. With max_term_months the offer is saved at the check's confirmed term, or its "
    "own maximum when shorter; before a term is confirmed, at the one the engine's search gives, "
    "which becomes the check's. Saving an offer removes the check's "
    "examples, and a recommendation that names one. To correct a saved offer, pass the "
    "corrected track with replaces: without it the mistaken offer stays in the "
    "comparison."
)
_PRICED_FOR_LOAN: Final = "the check's loan amount"
_PRICED_FOR_PART: Final = (
    "its part's amount when the principal, the amount the lender quoted, covers it, while a "
    "smaller quote waits for the lender's answer,"
)


class ReadOfferArgs(_Args):
    lender: str | None = Field(default=None, description="Who made the offer, when said")
    amount: str | None = _optional_money("The amount the lender quoted")
    term_months: int | None = Field(
        default=None, description="The months the lender quoted, when said"
    )
    stated_rate: str | None = Field(
        default=None,
        pattern=_SIGNED_DECIMAL,
        description="The number stated with the offer, as the person wrote it ('6', '6.45'), as "
        "a decimal string; omit when the offer states none",
    )
    monthly_payment: str | None = _optional_money("The monthly payment the lender quoted")
    type_words: list[TypeWord] = Field(
        default=[],
        description="The type words the person used: 'prime' for פריים, 'fixed' for קבוע, "
        "'linked' for צמוד",
    )
    awaiting_id: str | None = Field(
        default=None,
        description="The id from awaiting_offers when the message adds to or corrects that "
        "offer; omit for a new offer",
    )


class RollingReadOfferArgs(ReadOfferArgs):
    """ReadOfferArgs as a rolling turn reads them."""

    part: Part | None = Field(
        default=None,
        description="Which of the two loans a new offer is for: 'balloon', whose months pay the "
        "interest alone and whose whole principal is repaid at the end, or 'regular', repaid in "
        "monthly payments. When the person's words do not tell, ask them first; omit only with "
        "awaiting_id",
    )


# read_offer's description; kept_out names the offers no reading fits, and first what a call
# passes before the person's words.
_READ_OFFER_DESCRIPTION: Final = (
    "Call this for an offer the person describes in words when the "
    "description holds a monthly payment, or leaves the loan's type open: a bare number "
    "that may be a margin over prime or the whole rate, or no rate at all. {kept_out}. "
    "Pass only what "
    "the person said: {first}the lender, the amount and months the lender quoted, the number "
    "stated with the offer, the monthly payment, and the type words used. The screen "
    "shows the result. To add a detail to an offer that awaits its lender, pass its "
    "awaiting_id from the state message with the new detail alone."
)
_READ_FOR_LOAN: Final[Mapping[str, str]] = {
    "kept_out": "Never for an offer with a balloon or a grace period, which goes to save_offer: "
    "the readings assume equal payments from the first month",
    "first": "",
}
_READ_FOR_PART: Final[Mapping[str, str]] = {
    "kept_out": "A balloon is read as paying the interest alone each month. Never for an offer "
    "with a grace period, or for a balloon smaller than its loan, which go to save_offer",
    "first": "the part the offer is for, ",
}


class AnswerOfferAmountArgs(_Args):
    awaiting_id: str = Field(
        description="The id from awaiting_offers of the offer whose quote does not cover the check"
    )
    covers: bool = Field(
        description="True when the lender lends the check's loan amount for the check's term "
        "on the same terms"
    )
    reading: ReadingKind | None = Field(
        default=None,
        description="With covers, the reading from the offer's readings that the lender meant; "
        "omit when the offer holds one reading",
    )


class ChooseOptionArgs(_Args):
    option_id: str = Field(description="option_id of the option the person chose, from offers")
    person_words: str = Field(description="What the person said when choosing it, in their words")


class ReportTakenArgs(_Args):
    option_id: str = Field(
        description="option_id of the offer the person says they took, from offers"
    )
    annual_rate: str | None = Field(
        default=None,
        pattern=_DECIMAL,
        description="The annual percent the lender approved for a fixed offer, when the person "
        "says it differs from the offer's; omit otherwise",
    )
    prime_spread: str | None = Field(
        default=None,
        pattern=_SIGNED_DECIMAL,
        description="The annual percent over prime the lender approved for a prime offer ('1.5' "
        "means prime + 1.5%), when the person says it differs from the offer's; omit otherwise",
    )
    term_months: int | None = Field(
        default=None,
        description="The term the lender approved, months, when the person says it differs from "
        "the offer's; omit otherwise",
    )
    started_on: str | None = Field(
        default=None,
        description="The day the loan started or will start, YYYY-MM-DD, only when the person "
        "stated it in this message; otherwise omit it and the card asks",
    )


QuestionField = Literal[
    "purpose", "amount", "own_capital", "net_fixed_income", "fixed_expenses", "payment_ceiling"
]


class AskQuestion(_Args):
    field: QuestionField | None = Field(
        default=None,
        description="The loan, finances or ceiling field asked for; the page shows its own "
        "control. Omit when asking a free question with text",
    )
    offer_clone: bool = Field(
        default=False,
        description="True to ask whether to clone the check before changing its "
        "recommendation; the page shows its own question and choices, so give no field, text "
        "or choices",
    )
    text: str | None = Field(
        default=None,
        min_length=1,
        description="A free question in Hebrew; omit when asking for a field",
    )
    choices: list[str] | None = Field(
        default=None,
        min_length=2,
        description="The answers the person taps, in Hebrew; free questions only. Always given "
        "for a question answered by yes or no or by one of a few answers; omitted only "
        "when the person answers in their own words or with a number",
    )

    @model_validator(mode="after")
    def _one_of_field_and_text(self) -> Self:
        if self.offer_clone:
            if (self.field, self.text, self.choices) != (None, None, None):
                raise ValueError("a clone offer takes no field, text or choices")
            return self
        if (self.field is None) == (self.text is None):
            raise ValueError("give exactly one of field and text")
        if self.choices is not None and self.text is None:
            raise ValueError("choices go with a free question in text, not with a field")
        return self


class ShowChartArgs(_Args):
    series: ChartSeries = Field(
        description="'prime' for the prime rate by month, 'cpi' for the consumer price index's "
        "monthly change"
    )
    months: int = Field(description="How many latest months to draw, at most 120")


class TrackConditionArgs(_Args):
    field: TrackFigure = Field(description="The track's figure, as the tracks line names it")
    op: Comparison = Field(description="How the figure stands against value")
    value: str = _money("The amount the person names, or the number of months for months_left")


class SumTracksArgs(_Args):
    names: list[str] = Field(
        min_length=1,
        description="The tracks to total, each name exactly as the tracks line writes it: the "
        "tracks that fit the words of the question (a rate kind, linked or not, track numbers), "
        "or every open track when the question sets only limits on figures",
    )
    where: list[TrackConditionArgs] = Field(
        default_factory=list,
        description="Every limit the question sets on a track's figure, such as a payment above "
        "1000 or less than 120 months left; code keeps the named tracks that pass them all",
    )


class RefinanceAtAverageArgs(_Args):
    names: list[str] = Field(
        min_length=1,
        description="The tracks the question is about, each name exactly as the tracks line "
        "writes it; every open track when the question names none",
    )
    table: bool = Field(
        description="true to show the comparison on the screen as a table: when the person "
        "says yes to seeing the table, or asks for a table; false to answer in words",
    )


class TrackStatementArgs(_Args):
    names: list[str] = Field(
        min_length=1,
        description="The tracks to read, each name exactly as the tracks line writes it",
    )


class SetMortgageCeilingArgs(_Args):
    payment_ceiling: str = _money(
        "The highest monthly payment the person said suits them for the whole mortgage, all its "
        "tracks together, ₪"
    )


class TrackTermArgs(_Args):
    name: str = Field(description="The track, its name exactly as the tracks line writes it")
    term_months: int = Field(description="The term the person asked for this track, months")


class SetTrackTermsArgs(_Args):
    changes: list[TrackTermArgs] = Field(
        min_length=1,
        description="Every track the person asked to change in this message, each once, with "
        "its new term",
    )


class TakenPaidArgs(_Args):
    as_of: str | None = Field(
        default=None,
        description="The day the person asks about, YYYY-MM-DD, today or ahead ('the end of "
        "2027' is 2027-12-31); omit it when they ask about what was paid until today",
    )


class PrimeMoveArgs(_Args):
    from_month: str = Field(
        pattern=r"^\d{4}-\d{2}$",
        description="The month prime moves in, YYYY-MM, as the person said it ('the middle of "
        "2027' is 2027-07); the loan's payment of that month is the first at the moved rate",
    )
    points: str = Field(
        pattern=_SIGNED_DECIMAL,
        description="How far prime moves that month, in percentage points: '-0.25' for a drop "
        "of a quarter of a percent, '0.5' for a rise of half a percent",
    )


class IfPrimeMovesArgs(_Args):
    steps: list[PrimeMoveArgs] = Field(
        min_length=1,
        description="Every move of prime the person describes, one item each: 'a quarter of a "
        "percent down every half year for two years' is four items, half a year apart. Each "
        "move holds to the loan's end and the moves add up",
    )
    option_id: str | None = Field(
        default=None,
        description="The option the person asks about ('if I take the bank's offer'), by its "
        "id; omit it for the loan they already took",
    )
    as_of: str | None = Field(
        default=None,
        description="A day the person asks the balance on, YYYY-MM-DD, today or ahead; omit it "
        "when they name none",
    )


class IfRepaidEarlyArgs(_Args):
    amount: str = _money("The sum the person can repay early, in shekels")
    option_id: str | None = Field(
        default=None,
        description="The option the person asks about, by its id; omit it for the loan they "
        "already took, and while no loan is taken and the check holds one offer",
    )


class ShowStatusArgs(_Args):
    """show_status takes no argument: the status is of the check as it stands."""


class ShowScenarioArgs(_Args):
    cpi_per_year: str | None = Field(
        default=None,
        pattern=_SIGNED_DECIMAL,
        description="How much the CPI rises each year, in percent, as the person said it, e.g. "
        "'5' for 5% a year; omit it when they did not name the CPI",
    )
    prime_per_year: str | None = Field(
        default=None,
        pattern=_SIGNED_DECIMAL,
        description="How much prime rises each year, in percentage points, as the person said "
        "it, e.g. '1' for a point a year, '-0.5' for a fall; omit it when they did not name "
        "prime",
    )
    cpi_like_last_years: int | None = Field(
        default=None,
        ge=1,
        le=10,
        description="In place of cpi_per_year: the CPI rises as it did on average over the last "
        "this many years, which the engine computes; only a number of years the person gave",
    )
    prime_like_last_years: int | None = Field(
        default=None,
        ge=1,
        le=10,
        description="In place of prime_per_year: prime moves as it did on average over the last "
        "this many years, which the engine computes; only a number of years the person gave",
    )


class AskArgs(_Args):
    question: AskQuestion
    lead_in: str | None = Field(
        default=None,
        description=(
            "Usually left out: the page shows the field's own label and hint. Only a short "
            "Hebrew condition the label does not state, never why the figure is needed; or, "
            "when the calculation cannot go on, the reason with its amounts"
        ),
    )
    # Filled by the tool node from the graph state and hidden from the model's schema.
    state: Annotated[MessagesState, InjectedState]


AgentGraph = CompiledStateGraph[MessagesState, None, MessagesState, MessagesState]


def check_config(user_id: str, check_id: str) -> RunnableConfig:
    """The metadata repeats the ids because LangGraph hands a model's callbacks the run's metadata
    but not its configurable values, and each model call is recorded with its check and person."""
    return {
        "configurable": {_USER_ID: user_id, _CHECK_ID: check_id},
        "metadata": {RUN_USER_ID: user_id, RUN_CHECK_ID: check_id},
        "recursion_limit": TURN_STEP_LIMIT,
    }


async def delete_conversation(graph: AgentGraph, check_id: str) -> None:
    assert isinstance(graph.checkpointer, BaseCheckpointSaver)
    await graph.checkpointer.adelete_thread(check_id)


async def copy_conversation(graph: AgentGraph, source_id: str, target_id: str) -> None:
    """Starts the target's thread with one checkpoint holding the source's messages; the next
    turn on the target runs from them as if they had been said there."""
    source = await graph.aget_state({"configurable": {_CHECK_ID: source_id}})
    if source.values:
        target: RunnableConfig = {"configurable": {_CHECK_ID: target_id}}
        await graph.aupdate_state(target, source.values, as_node=MODEL_NODE)


async def record_exchange(
    graph: AgentGraph, config: RunnableConfig, messages: list[BaseMessage]
) -> None:
    """Appends messages answered outside the model to the check's conversation, as if a turn had
    said them, so the model's next turn reads them."""
    await graph.aupdate_state(config, {"messages": messages}, as_node=MODEL_NODE)


def _tools_for(config: RunnableConfig, deps: ToolDeps) -> CheckTools:
    configurable = config["configurable"]
    return CheckTools(configurable[_USER_ID], configurable[_CHECK_ID], deps)


def _rolling_tools_for(config: RunnableConfig, deps: ToolDeps) -> RollingTools:
    configurable = config["configurable"]
    return RollingTools(configurable[_USER_ID], configurable[_CHECK_ID], deps)


async def _is_rolling(config: RunnableConfig, deps: ToolDeps) -> bool:
    configurable = config["configurable"]
    check = await deps.checks.get(configurable[_USER_ID], configurable[_CHECK_ID])
    return isinstance(check, RollingCheck)


async def _tools_of_kind(config: RunnableConfig, deps: ToolDeps) -> CheckTools | RollingTools:
    """The tools a call of a tool shared by a loan and a rolling check goes to."""
    if await _is_rolling(config, deps):
        return _rolling_tools_for(config, deps)
    return _tools_for(config, deps)


async def _recommend_when_due(user_id: str, check: Check, deps: ToolDeps) -> str | None:
    """Brings the check's recommendation up to date and returns its result; None when the card
    already describes the check."""
    if isinstance(check, RollingCheck):
        return await RollingTools(user_id, check.id, deps).recommend_when_due()
    tools = CheckTools(user_id, check.id, deps)
    return await tools.recommend() if await tools.recommendation_due() else None


ASK_PRIME_AVERAGE = "ask_prime_average"


def _admin_model_tools(deps: ToolDeps) -> list[BaseTool]:
    """The tools of an admin's turns alone. Everything the model knows of them is in their
    descriptions, since the instructions are the same for every person."""

    async def ask_prime_average(
        config: RunnableConfig,
        state: Annotated[MessagesState, InjectedState],
        margin: str | None = None,
    ) -> str:
        _require_one_question(state)
        return await _tools_for(config, deps).ask_prime_average(margin)

    return [
        StructuredTool.from_function(
            coroutine=ask_prime_average,
            name=ASK_PRIME_AVERAGE,
            description="This person is an admin of the app. Call this when they ask to set, "
            "enter, update or correct the average margin on mortgage prime tracks that the Bank "
            'of Israel publishes each month ("קבע מרווח ממוצע למשכנתאות פריים", "עדכן את ממוצע '
            'הפריים"). It shows a form with the margin and its month, starting at the margin '
            "they wrote, else the stored one, and the turn ends; only the form records what "
            "they save, so never state a figure as recorded. A question about the average, "
            "with no wish to change it, is answered as any other.",
            args_schema=AskPrimeAverageArgs,
        )
    ]


def _check_model_tools(deps: ToolDeps) -> list[BaseTool]:
    async def set_loan(
        amount: str,
        config: RunnableConfig,
        purpose: str | None = None,
        payment_ceiling: str | None = None,
    ) -> str:
        return await _tools_for(config, deps).set_loan(purpose, amount, payment_ceiling)

    async def ask_term(
        config: RunnableConfig,
        state: Annotated[MessagesState, InjectedState],
        term_months: int | None = None,
    ) -> str:
        _require_one_question(state)
        return await _tools_for(config, deps).ask_term(term_months)

    async def compare_terms(
        direction: TermDirection,
        config: RunnableConfig,
        state: Annotated[MessagesState, InjectedState],
    ) -> str:
        _require_one_question(state)
        return await _tools_for(config, deps).compare_terms(direction)

    async def ask_offer(
        config: RunnableConfig,
        state: Annotated[MessagesState, InjectedState],
        lender: str | None = None,
        tracks: list[OfferTrackArgs] | None = None,
        max_term_months: int | None = None,
    ) -> str:
        _require_one_question(state)
        said = [] if tracks is None else [track.model_dump() for track in tracks]
        return await _tools_for(config, deps).ask_offer(lender, said, max_term_months)

    async def set_term(term_months: int, config: RunnableConfig) -> str:
        return await _tools_for(config, deps).set_term(term_months)

    async def set_ceiling(payment_ceiling: str, config: RunnableConfig) -> str:
        tools = await _tools_of_kind(config, deps)
        return await tools.set_ceiling(payment_ceiling)

    async def update_finances(config: RunnableConfig, **fields: object) -> str:
        told = {name: value for name, value in fields.items() if value is not None}
        tools = await _tools_of_kind(config, deps)
        return await tools.update_finances(**told)

    async def save_examples(config: RunnableConfig) -> str:
        return await _tools_for(config, deps).save_examples()

    async def save_offer(
        tracks: list[TrackArgs],
        config: RunnableConfig,
        lender: str | None = None,
        offer_date: str | None = None,
        max_term_months: int | None = None,
        replaces: Sequence[str] = (),
    ) -> str:
        offered = [track.model_dump(exclude_none=True) for track in tracks]
        tools = await _tools_of_kind(config, deps)
        return await tools.save_offer(offered, lender, offer_date, max_term_months, replaces)

    async def read_offer(
        config: RunnableConfig,
        lender: str | None = None,
        amount: str | None = None,
        term_months: int | None = None,
        stated_rate: str | None = None,
        monthly_payment: str | None = None,
        type_words: Sequence[TypeWord] = (),
        awaiting_id: str | None = None,
        part: Part | None = None,
    ) -> str:
        said = (lender, amount, term_months, stated_rate, monthly_payment, type_words, awaiting_id)
        if await _is_rolling(config, deps):
            return await _rolling_tools_for(config, deps).read_offer(*said, part=part)
        assert part is None, "a loan's read_offer takes no part"
        return await _tools_for(config, deps).read_offer(*said)

    async def answer_offer_amount(
        awaiting_id: str,
        covers: bool,
        config: RunnableConfig,
        reading: ReadingKind | None = None,
    ) -> str:
        tools = await _tools_of_kind(config, deps)
        return await tools.answer_offer_amount(awaiting_id, covers, reading)

    async def choose_option(option_id: str, person_words: str, config: RunnableConfig) -> str:
        tools = await _tools_of_kind(config, deps)
        return await tools.choose_option(option_id, person_words)

    async def report_taken(
        option_id: str,
        config: RunnableConfig,
        annual_rate: str | None = None,
        prime_spread: str | None = None,
        term_months: int | None = None,
        started_on: str | None = None,
    ) -> str:
        stated = {"annual_rate": annual_rate, "prime_spread": prime_spread}
        approved: dict[str, object] = {
            name: value for name, value in stated.items() if value is not None
        }
        if term_months is not None:
            approved["term_months"] = term_months
        return await _tools_for(config, deps).report_taken(option_id, approved, started_on)

    async def taken_paid(config: RunnableConfig, as_of: str | None = None) -> str:
        return await _tools_for(config, deps).taken_paid(as_of)

    async def if_prime_moves(
        steps: list[PrimeMoveArgs],
        config: RunnableConfig,
        option_id: str | None = None,
        as_of: str | None = None,
    ) -> str:
        moves = [{"from_month": step.from_month, "points": step.points} for step in steps]
        return await _tools_for(config, deps).if_prime_moves(moves, option_id, as_of)

    async def if_repaid_early(
        amount: str, config: RunnableConfig, option_id: str | None = None
    ) -> str:
        return await _tools_for(config, deps).if_repaid_early(amount, option_id)

    async def set_rolling_plan(
        config: RunnableConfig,
        price: str | None = None,
        own_capital: str | None = None,
        years: int | None = None,
        sale_price: str | None = None,
    ) -> str:
        tools = _rolling_tools_for(config, deps)
        return await tools.change_plan(
            price=price, own_capital=own_capital, years=years, sale_price=sale_price
        )

    async def open_rolling_plan(
        price: str,
        own_capital: str,
        years: int,
        sale_price: str,
        config: RunnableConfig,
        purpose: str | None = None,
    ) -> str:
        tools = _rolling_tools_for(config, deps)
        return await tools.open_plan(price, own_capital, years, sale_price, purpose)

    async def show_chart(series: str, months: int, config: RunnableConfig) -> str:
        return await _tools_for(config, deps).show_chart(series, months)

    async def show_status(config: RunnableConfig) -> str:
        return await _tools_for(config, deps).show_status()

    async def sum_tracks(
        names: list[str], where: list[TrackConditionArgs], config: RunnableConfig
    ) -> str:
        conditions = [TrackCondition(each.field, each.op, each.value) for each in where]
        return await _tools_for(config, deps).sum_tracks(names, conditions)

    async def refinance_at_average(names: list[str], table: bool, config: RunnableConfig) -> str:
        return await _tools_for(config, deps).refinance_at_average(names, table)

    async def track_statement(names: list[str], config: RunnableConfig) -> str:
        return await _tools_for(config, deps).track_statement(names)

    async def set_mortgage_ceiling(payment_ceiling: str, config: RunnableConfig) -> str:
        return await _tools_for(config, deps).set_mortgage_ceiling(payment_ceiling)

    async def set_track_terms(changes: list[TrackTermArgs], config: RunnableConfig) -> str:
        return await _tools_for(config, deps).set_track_terms(
            [(each.name, each.term_months) for each in changes]
        )

    async def show_scenario(
        config: RunnableConfig,
        cpi_per_year: str | None = None,
        prime_per_year: str | None = None,
        cpi_like_last_years: int | None = None,
        prime_like_last_years: int | None = None,
    ) -> str:
        tools = await _tools_of_kind(config, deps)
        return await tools.show_scenario(
            cpi_per_year, prime_per_year, cpi_like_last_years, prime_like_last_years
        )

    async def ask(
        question: AskQuestion,
        config: RunnableConfig,
        state: Annotated[MessagesState, InjectedState],
        lead_in: str | None = None,
    ) -> str:
        _require_one_question(state)
        return await _tools_for(config, deps).ask(question.model_dump(), lead_in)

    return [
        StructuredTool.from_function(
            coroutine=set_loan,
            name="set_loan",
            description="Save the loan the person needs: its amount and, when they named them, its "
            "purpose and their monthly payment ceiling. The amount is the one simulated and "
            "recommended; nothing sizes it. Refused with the engine's limit when the amount is "
            "outside what the analyzer prices.",
            args_schema=SetLoanArgs,
        ),
        StructuredTool.from_function(
            coroutine=ask_term,
            name="ask_term",
            description="Show the term card: a first calculation of a term with its first "
            "payment, and a form with the term and the payment ceiling under one confirm button, "
            "and the turn ends; the answer arrives as the person's next message. Without "
            "term_months the card proposes the term from the check's ceiling or, with none, from "
            "an assumed first payment, and states which.",
            args_schema=AskTermArgs,
        ),
        StructuredTool.from_function(
            coroutine=compare_terms,
            name="compare_terms",
            description="Show the terms card: the recommended option priced at its term and at "
            f"the next terms {TERM_STEP} months apart in the direction the person asked, each with "
            "its payment today and in the worst historical period against the ceiling, with a "
            "button to choose each; for a balloon on the whole loan, one row per year up to the "
            "longest term, whatever the direction. The turn ends, and a chosen term arrives as the "
            "person's next message. Call it when the person asks for a shorter or longer term "
            "without naming a number. Refused, with what to tell the person, when no term in that "
            "direction is possible.",
            args_schema=CompareTermsArgs,
        ),
        StructuredTool.from_function(
            coroutine=ask_offer,
            name="ask_offer",
            description="Call this when the person says they received a real offer and the "
            "message holds no monthly payment and lacks the lender, a track's interest or the "
            "number of months; an offer with a balloon or a grace period goes to save_offer, and "
            "any other that states a monthly payment to read_offer, which derives the interest "
            "from it. "
            "Opens a form on the person's screen with what they said filled in, and the turn "
            "ends; the answer arrives as the person's next message. Do not call it for an offer "
            "that mentions a balloon, a grace period, a fee, a fixed number of months or an "
            "amount cap: ask for a missing detail with ask. Save no balloon or grace offer whose "
            "interest accrues instead of being paid every month.",
            args_schema=AskOfferArgs,
        ),
        StructuredTool.from_function(
            coroutine=set_term,
            name="set_term",
            description="Save the term the person confirmed on the term card, or a term they "
            "name in the chat.",
            args_schema=SetTermArgs,
        ),
        StructuredTool.from_function(
            coroutine=set_ceiling,
            name="set_ceiling",
            description="Save the monthly payment the person said is the most that suits them as "
            "the check's payment ceiling, replacing any ceiling the check held.",
            args_schema=SetCeilingArgs,
        ),
        StructuredTool.from_function(
            coroutine=update_finances,
            name="update_finances",
            description="Save the person's net fixed income or fixed expenses on this check. Send "
            "only the figures they told or corrected; every amount is net, in ₪. Once both are "
            "known the check's payment ceiling is derived from them. Returns the figures, what "
            "is still missing and the ceiling.",
            args_schema=UpdateFinancesArgs,
        ),
        StructuredTool.from_function(
            coroutine=save_examples,
            name="save_examples",
            description="Save the example tracks for the check's loan amount and "
            "confirmed term in one call: a fixed and a prime track, both unlinked, at the Bank "
            "of Israel's published average rate, and a fixed track linked to the CPI on the "
            "terms a pension fund publishes; for a mortgage, a fixed unlinked track and a fixed "
            "track linked to the CPI, each at the published average of mortgage tracks of its "
            "kind. The engine prices each and all are kept as "
            "options of this check, or none; an example already saved is kept. Returns each "
            "example's track, option_id and figures. A real offer is saved with save_offer. "
            "Refused before the term is confirmed, and once the check holds a real offer of its "
            "loan amount or an offer awaiting its lender's answer.",
            args_schema=SaveExamplesArgs,
        ),
        StructuredTool.from_function(
            coroutine=save_offer,
            name=SAVE_OFFER,
            description=_SAVE_OFFER_DESCRIPTION.format(priced_for=_PRICED_FOR_LOAN),
            args_schema=SaveOfferArgs,
        ),
        StructuredTool.from_function(
            coroutine=read_offer,
            name=_READ_OFFER,
            description=_READ_OFFER_DESCRIPTION.format(**_READ_FOR_LOAN),
            args_schema=ReadOfferArgs,
        ),
        StructuredTool.from_function(
            coroutine=answer_offer_amount,
            name="answer_offer_amount",
            description="Call this when the person tells the lender's answer about an awaiting "
            "offer whose quote does not cover the check (less than its loan, or a term that is "
            "not the check's): whether the lender lends the loan amount for the check's term on "
            "the same terms. With covers the offer is saved at them; "
            "without it the offer leaves the check and the screen says it does not enter the "
            "comparison.",
            args_schema=AnswerOfferAmountArgs,
        ),
        StructuredTool.from_function(
            coroutine=choose_option,
            name="choose_option",
            description="Call this only when the person says which saved option they want, "
            "although the card recommends another: the card then recommends theirs, quoting "
            "their words, while it fits the ceiling. Refused, with what to tell them, for an "
            "option above the ceiling.",
            args_schema=ChooseOptionArgs,
        ),
        StructuredTool.from_function(
            coroutine=report_taken,
            name="report_taken",
            description="Call this when the person says they took one of the saved offers. The "
            "screen then shows the loan beside the offer for them to confirm with the day of its "
            "first payment and the day it was paid out, and the turn ends; write nothing beside "
            "the call. When they say the lender "
            "approved a rate or a term other than the offer's, pass that approved figure; the "
            "offer itself stays as it was quoted. Refused for an example, and once the check "
            "holds a confirmed taken loan.",
            args_schema=ReportTakenArgs,
        ),
        StructuredTool.from_function(
            coroutine=taken_paid,
            name="taken_paid",
            description="Call this when the person asks what they paid so far on the loan they "
            "took, how much of it was interest, how much interest is still ahead, or where the "
            "loan will stand on a day ahead. Returns the payments that fall due by that day, "
            "the principal and the interest paid in them, the interest of the payments after it "
            "and the balance, to the shekel. Refused for a day before today, and while the "
            "check holds no confirmed taken loan.",
            args_schema=TakenPaidArgs,
        ),
        StructuredTool.from_function(
            coroutine=if_prime_moves,
            name="if_prime_moves",
            description="Call this when the person asks what happens to a loan if prime moves: "
            "once, or in several moves they describe. The loan is the one they took, or with "
            "option_id an offer or example of the check they have not taken, priced as if its "
            "first payment fell a month from today. Returns the monthly payment from each "
            "move's month with the loan's own annual rate then, and the loan's whole interest "
            "and total paid, each amount beside the figure on today's terms, and the balance on "
            "a day when they name one. Refused for a loan at a fixed rate or of several tracks, "
            "for a month whose payment already fell due or that is past the loan's end, and "
            "with no option_id while the check holds no confirmed taken loan.",
            args_schema=IfPrimeMovesArgs,
        ),
        StructuredTool.from_function(
            coroutine=if_repaid_early,
            name="if_repaid_early",
            description="Call this when the person names a sum they can repay early, or asks "
            "what repaying a sum early would do. The loan is the one they took, priced from its "
            "balance today; while none is taken, the check's one offer, or with option_id the "
            "offer or example they mean, priced as repaid before its first payment. Returns "
            "the balance before and after the sum, and the payments still ahead as they are, "
            "at a lower monthly payment over the same months, and over fewer months at a "
            "payment no higher than today's, each with the interest still ahead and the "
            "interest saved, before any early repayment fee. Refused for a loan of several "
            "tracks or with a balloon, for a sum that leaves no balance, and with no option_id "
            "while no loan is taken and the check holds several offers or none.",
            args_schema=IfRepaidEarlyArgs,
        ),
        StructuredTool.from_function(
            coroutine=set_rolling_plan,
            name="set_rolling_plan",
            description="In a rolling check, change the plan: any of the purchase price, the own "
            "capital, the years and the expected sale price. Send only the figures the person "
            "asked to change; the others stay. Code derives the two loans from the four and "
            "prices the offers again on them; one whose lender stated a shorter longest term waits "
            "on its lender. Never call it for a question of what would happen, "
            "nor to end with less than the own capital the person starts with. Refused, with the "
            "figure that does not fit, when the four make no plan.",
            args_schema=SetRollingPlanArgs,
        ),
        StructuredTool.from_function(
            coroutine=open_rolling_plan,
            name="open_rolling_plan",
            description="Open the rolling plan once the person gave all four figures, each as they "
            "said it. Code derives the two loans and the screen shows them with a reply of its "
            "own, and the turn ends; write nothing beside the call. Refused, with the figure that "
            "does not fit, when the four make no plan.",
            args_schema=OpenRollingPlanArgs,
        ),
        StructuredTool.from_function(
            coroutine=ask,
            name="ask",
            description="Ask the person one question. The page shows it with the right control "
            "and a skip, and the turn ends; the answer arrives as their next message. A field "
            "the check already holds is refused.",
            args_schema=AskArgs,
        ),
        StructuredTool.from_function(
            coroutine=show_chart,
            name="show_chart",
            description="Draw a chart of the prime or of the CPI's monthly change for the latest "
            "months in the conversation, from the market data the loans are priced with. Use it "
            "when the person asks to see how the prime or prices moved.",
            args_schema=ShowChartArgs,
        ),
        StructuredTool.from_function(
            coroutine=show_scenario,
            name="show_scenario",
            description="Show, as a table in the conversation, every option of the check's term "
            "priced on a future the person names: the CPI rising a given percent a year and/or "
            "prime rising a given number of points a year, for the whole loan, beside each "
            "option's total in today's calculation. Use it whenever the person asks what happens "
            "if the CPI or prime moves; pass only what they named.",
            args_schema=ShowScenarioArgs,
        ),
        StructuredTool.from_function(
            coroutine=show_status,
            name="show_status",
            description="Call this when the person asks where things stand or what to do now. "
            "Shows on their screen what the check holds, what it recommends once it holds a "
            "real offer, and the next step, and the turn ends; write nothing beside it.",
            args_schema=ShowStatusArgs,
        ),
        StructuredTool.from_function(
            coroutine=sum_tracks,
            name="sum_tracks",
            description="In a mortgage folder, totals the balance, first payment and total paid "
            "of the open tracks named that pass every limit of where, and of the other open "
            "tracks. Call it for every total of more than one track and for every limit on a "
            "track's figure, and for several sets at once to find which tracks to repay to reach "
            "a payment or a balance. Never add the tracks' figures or compare one with an amount "
            "yourself, and never answer that a total is not computed: this tool computes it.",
            args_schema=SumTracksArgs,
        ),
        StructuredTool.from_function(
            coroutine=refinance_at_average,
            name="refinance_at_average",
            description="In a mortgage folder, prices each open track named whose rate is above "
            "the average bank rate on new tracks of its kind at that average, over its months "
            "left, and returns the difference in the total paid per track and in all, with the "
            "mortgage's first payment today and after, or with table true shows them on the "
            "screen as a table. Call it "
            "for every question about what refinancing to the market's average would change, and "
            "in a folder planned from a bank's offer for every question whether that offer is "
            "good. State each difference as the result's basis says: in a refinancing it may be "
            "called a saving only together with the words that it is before the early repayment "
            "fee, and in a bank's offer never. Never compute a total at another rate yourself.",
            args_schema=RefinanceAtAverageArgs,
        ),
        StructuredTool.from_function(
            coroutine=track_statement,
            name="track_statement",
            description="In a mortgage folder, returns the stored lines about the open tracks "
            "named, as the lender's statement or the plan gave them on its date. Call it for a "
            "detail of a track the tracks line does not hold, such as its start date, its "
            "adjusted rate or a fee. A track's balance, payment and months left come from the "
            "tracks line, never from this text.",
            args_schema=TrackStatementArgs,
        ),
        StructuredTool.from_function(
            coroutine=set_mortgage_ceiling,
            name="set_mortgage_ceiling",
            description="In a mortgage folder, saves the monthly payment the person said is the "
            "most that suits them as the mortgage's payment ceiling, replacing any it held: the "
            "most the first payments of all its tracks together may be. Returns the ceiling "
            "beside those payments today. Refused in a folder that holds no track yet.",
            args_schema=SetMortgageCeilingArgs,
        ),
        StructuredTool.from_function(
            coroutine=set_track_terms,
            name="set_track_terms",
            description="In a mortgage folder, changes the terms of the open tracks named, all "
            "the changes of one message in one call. Code prices each changed track again and "
            "saves the change only while the first payments of all the tracks together stay "
            "within the mortgage's payment ceiling, or come down when they were already above "
            "it; otherwise nothing is saved and the refusal gives the figures to tell the "
            "person. Returns each changed track's first payment and the payments together "
            "before and after. Never state a payment at a new term from your own calculation.",
            args_schema=SetTrackTermsArgs,
        ),
    ]


# The tools that put a question on the person's screen and end the turn.
_QUESTION_TOOLS = frozenset({"ask", "ask_term", "ask_offer", "compare_terms", ASK_PRIME_AVERAGE})


def _require_one_question(state: MessagesState) -> None:
    if _question_call_count(state) > 1:
        raise ToolException(
            "one question per turn: call ask, ask_term, ask_offer or compare_terms once, with the "
            "one question to ask now"
        )


def _last_ai_message(state: MessagesState) -> AIMessage:
    return next(m for m in reversed(state["messages"]) if isinstance(m, AIMessage))


def _question_call_ids(state: MessagesState) -> set[str | None]:
    calls = _last_ai_message(state).tool_calls
    return {call["id"] for call in calls if call["name"] in _QUESTION_TOOLS}


def _question_call_count(state: MessagesState) -> int:
    return sum(call["name"] in _QUESTION_TOOLS for call in _last_ai_message(state).tool_calls)


def _by_code(message: BaseMessage) -> bool:
    """Whether the message is a call code made in the model's place, recorded by code_call."""
    return (
        isinstance(message, AIMessage)
        and bool(message.tool_calls)
        and all(str(call["id"]).startswith(_CODE_CALL) for call in message.tool_calls)
    )


def code_call(name: str, args: dict[str, Any], result: str) -> list[AIMessage | ToolMessage]:
    """A call code made in the model's place, with its result, as the conversation records it."""
    call_id = f"{_CODE_CALL}{name}-{uuid.uuid4().hex}"
    call: ToolCall = {"name": name, "args": args, "id": call_id, "type": "tool_call"}
    return [AIMessage("", tool_calls=[call]), ToolMessage(result, name=name, tool_call_id=call_id)]


def _without_earlier_recommendations(messages: Sequence[BaseMessage]) -> list[BaseMessage]:
    """The conversation as the model reads it: without the recommendations code recorded before
    the person's latest message. Such a result describes the check as it was, and with it in
    view the model reasons at length before a call as plain as saving a new ceiling. The turn's
    own recommendation stays, since the reply is written from it."""
    turn_start = max(
        index for index, message in enumerate(messages) if isinstance(message, HumanMessage)
    )
    earlier = {
        call["id"]
        for message in messages[:turn_start]
        if _by_code(message)
        for call in cast(AIMessage, message).tool_calls
        if call["name"] == RECOMMEND
    }
    return [
        message
        for message in messages
        if not (
            (_by_code(message) and cast(AIMessage, message).tool_calls[0]["id"] in earlier)
            or (isinstance(message, ToolMessage) and message.tool_call_id in earlier)
        )
    ]


_EARLIER_QUESTIONS = "שאלות קודמות בשיחה זאת:"
_PREVIOUS_QUESTION = "השאלה הקודמת היתה: {question}"
_PREVIOUS_ANSWER = "והתשובה היתה: {answer}"
_TRACKS_LEFT_OUT = "[פירוט המסלולים שנטענו לתיק הושמט מכאן; track_statement קורא אותו]"


def _folder_conversation(
    messages: Sequence[BaseMessage], statements: Sequence[str]
) -> list[BaseMessage]:
    """A mortgage folder's conversation as the model reads it: the current turn, after a note
    of what came before it: the person's earlier messages, then the latest of them with the
    reply it got, when the turn ended in one. An answer in a folder is computed from the tracks
    as they are now, so an earlier reply is an old result; sent as the model's own turn, the
    model repeats it, whatever the instructions and the tools say since. Quoted in a note, it
    stays in view for a follow-up without being repeated.

    statements: the lines of the person's messages that the folder's tracks were loaded from.
    The note leaves them out, since the state message gives each track as it is now and
    track_statement returns its lines."""
    turn_start = max(
        index for index, message in enumerate(messages) if isinstance(message, HumanMessage)
    )
    earlier, turn = messages[:turn_start], list(messages[turn_start:])
    asked = [
        _without_statements(message.text, statements)
        for message in earlier
        if isinstance(message, HumanMessage)
    ]
    if not asked:
        return turn
    *older, previous = asked
    lines = []
    if older:
        lines = [_EARLIER_QUESTIONS, *(f"- {question}" for question in older), ""]
    lines.append(_PREVIOUS_QUESTION.format(question=previous))
    last_turn = earlier[max(i for i, m in enumerate(earlier) if isinstance(m, HumanMessage)) :]
    replies = [
        message.text
        for message in last_turn
        if isinstance(message, AIMessage) and not message.tool_calls and message.text
    ]
    if replies:
        lines.append(_PREVIOUS_ANSWER.format(answer=replies[-1]))
    return [SystemMessage("\n".join(lines)), *turn]


def _without_statements(text: str, statements: Sequence[str]) -> str:
    """text without the tracks' lines it holds, and a line in their place when it held any."""
    kept = text
    for statement in statements:
        kept = kept.replace(statement, "")
    if kept == text:
        return text
    kept = re.sub(r"\n\s*\n+", "\n", kept).strip()
    return f"{kept}\n{_TRACKS_LEFT_OUT}" if kept else _TRACKS_LEFT_OUT


def _model_calls_this_turn(messages: Sequence[BaseMessage]) -> int:
    """How many replies the model gave since the person's message that started the turn."""
    count = 0
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return count
        if isinstance(message, AIMessage) and not _by_code(message):
            count += 1
    raise AssertionError("a turn starts with the person's message")


def _calls_of(reply: AIMessage) -> list[tuple[str, str]]:
    return sorted(
        (call["name"], json.dumps(call["args"], sort_keys=True)) for call in reply.tool_calls
    )


def _require_new_calls(reply: AIMessage, messages: Sequence[BaseMessage]) -> None:
    """Raises RepeatedToolCallsError when the reply asks for the tool calls the turn's last
    SAME_CALLS_LIMIT replies already asked for."""
    if not reply.tool_calls:
        return
    earlier: list[AIMessage] = []
    for message in reversed(messages):
        if isinstance(message, HumanMessage) or len(earlier) == SAME_CALLS_LIMIT:
            break
        if isinstance(message, AIMessage) and not _by_code(message):
            earlier.append(message)
    if len(earlier) == SAME_CALLS_LIMIT and all(
        _calls_of(reply) == _calls_of(message) for message in earlier
    ):
        names = ", ".join(sorted({call["name"] for call in reply.tool_calls}))
        raise RepeatedToolCallsError(f"the model repeated the same calls: {names}")


def people_said(messages: Sequence[BaseMessage]) -> list[str]:
    """The texts of the person's own messages in a conversation."""
    return [message.text for message in messages if isinstance(message, HumanMessage)]


def _correction_for(
    reply: AIMessage, messages: Sequence[BaseMessage], check_id: str, recommended: bool
) -> str | None:
    """What the model must redo before its reply reaches the conversation: a recommendation
    section on a check that has no recommendation, a promise of results later in place of the
    answer, a NUL character in its text, which Postgres cannot store in the reply's event, or
    English words the person did not write themselves, which are logged as a warning so their
    source can be found. A reply is redone once, whatever the second one says, so a turn never
    loops on a correction."""
    if (
        not recommended
        and not reply.tool_calls
        and _RECOMMENDATION_SECTION.search(reply.text) is not None
    ):
        return _NO_RECOMMENDATION
    if not reply.tool_calls and _LATER_RESULTS.search(reply.text):
        log.warning("reply rejected for promising later results in check %s", check_id)
        return _ANSWER_NOW
    if "\x00" in reply.text:
        return _REWRITE_WITHOUT_NUL
    english = english_words(reply.text, people_said(messages))
    if english:
        log.warning("reply rejected for English words %s in check %s", ", ".join(english), check_id)
        return _REWRITE_IN_HEBREW
    return None


# The results of a tool whose showing on the screen is the whole answer.
_SHOWN_WITH_NO_REPLY = frozenset({READING_ON_SCREEN, STATUS_ON_SCREEN, TAKEN_ON_SCREEN})


def _after_tools(state: MessagesState) -> Literal["model", "__end__"]:
    """Ends the turn once a tool of _QUESTION_TOOLS put a question on the person's screen, or when
    every result of the reply's calls is a reading on the screen, which the person answers there, or
    the check's status, which needs no words beside it. An opened rolling plan ends it whatever ran
    beside it, since the runner's fixed reply follows. A refused question, an identified offer, a
    refusal and any other tool's result go back to the model."""
    asked = _question_call_ids(state)
    results: list[ToolMessage] = []
    for message in reversed(state["messages"]):
        if isinstance(message, AIMessage):
            break
        if isinstance(message, ToolMessage):
            results.append(message)
    if any(result.tool_call_id in asked and result.status != "error" for result in results):
        return "__end__"
    if any(result.content == PLAN_OPENED for result in results):
        return "__end__"
    if results and all(_shown_with_no_reply(result) for result in results):
        return "__end__"
    return MODEL_NODE


def _shown_with_no_reply(result: ToolMessage) -> bool:
    """Whether the result is one of _SHOWN_WITH_NO_REPLY. Only this module's tools give them, as
    a string; an engine tool answers through MCP with a list of content blocks, which is never
    one."""
    return (
        result.status != "error"
        and isinstance(result.content, str)
        and result.content in _SHOWN_WITH_NO_REPLY
    )


def _tool_error_text(error: ToolError | ToolException) -> str:
    """The refusal or the engine's error, returned to the model as the tool's result so it can
    correct the call; ToolNode lets every other exception end the turn."""
    return str(error)


_NUL_REFUSED = (
    "no call of this reply ran: its arguments hold a NUL character (\\u0000), which cannot be "
    "stored; send the calls again with the same arguments and without that character"
)


def _holds_nul(value: Any) -> bool:
    """Whether a tool call's argument, or any text nested in it, holds a NUL character."""
    if isinstance(value, str):
        return "\x00" in value
    if isinstance(value, dict):
        return any(_holds_nul(item) for item in value.values())
    if isinstance(value, list):
        return any(_holds_nul(item) for item in value)
    return False


def _after_model(state: MessagesState) -> Literal["tools", "refuse_nul", "__end__"]:
    """Sends a reply's tool calls to the tools, unless an argument holds a NUL character.
    Postgres stores no NUL in text or JSON, so a tool that saved such an argument would end the
    turn after other calls of the same reply had written their records."""
    reply = _last_ai_message(state)
    if not reply.tool_calls:
        return "__end__"
    if any(_holds_nul(call["args"]) for call in reply.tool_calls):
        return "refuse_nul"
    return "tools"


def _refuse_nul(state: MessagesState) -> MessagesState:
    """Answers every tool call of the last reply with _NUL_REFUSED, so the model sends them
    again."""
    return {
        "messages": [
            ToolMessage(_NUL_REFUSED, name=call["name"], tool_call_id=call["id"], status="error")
            for call in _last_ai_message(state).tool_calls
        ]
    }


# The line that opens the second system message of every model call: the clock's date, by which
# the model counts the months to a date the person names. The prompt calls it by this name.
_TODAY = "today: {date}"

# The words by which OpenAI refuses a prompt its usage filter flags; the error is a plain
# APIError, told apart from the provider's other failures only by its message. The filter
# misfires on ordinary loan conversations, and the same prompt usually passes when sent again.
_PROMPT_FLAGGED = "flagged as potentially violating"


async def _reply_of(
    bound: Any, conversation: Sequence[BaseMessage], config: RunnableConfig
) -> AIMessage:
    """The model's reply to the conversation, asked once more when the provider flags the
    prompt; a second refusal, like every other failure, fails the turn."""
    try:
        reply = await bound.ainvoke(conversation, config)
    except Exception as error:
        if _PROMPT_FLAGGED not in str(error):
            raise
        log.warning("the provider flagged the prompt; sending it once more")
        reply = await bound.ainvoke(conversation, config)
    assert isinstance(reply, AIMessage), "a chat model answers with an AI message"
    return reply


def build_agent_graph(
    model: BaseChatModel,
    *,
    follow_up_model: BaseChatModel,
    instructions: Mapping[TurnKind, SystemMessage],
    engine_tools: Sequence[BaseTool],
    tool_deps: ToolDeps,
    checkpointer: BaseCheckpointSaver[Any],
    admin: bool = False,
) -> AgentGraph:
    """instructions holds each kind of turn's instructions, and a turn's model calls are offered
    its kind's tools alone; admin: whether the graph runs an admin's turns, and so offers the
    admin's tools too."""
    tools = [*engine_tools, *_check_model_tools(tool_deps)]
    if admin:
        tools += _admin_model_tools(tool_deps)
    # Only a turn's first call reads what the person wrote, which may be anything. Every other
    # call acts on tool results and refusals already in the conversation, so it runs on
    # follow_up_model, built to think less.
    reading = {kind: model.bind_tools(tools_for(kind, tools)) for kind in TURN_KINDS}
    following = {kind: follow_up_model.bind_tools(tools_for(kind, tools)) for kind in TURN_KINDS}

    async def call_model(state: MessagesState, config: RunnableConfig) -> MessagesState:
        configurable = config["configurable"]
        user_id, check_id = configurable[_USER_ID], configurable[_CHECK_ID]
        check = await tool_deps.checks.get(user_id, check_id)
        # The card is code's to keep up to date, so the model's call reads the recommendation that
        # the tools' changes call for as a result of its own.
        recommended = await _recommend_when_due(user_id, check, tool_deps)
        recorded: list[AIMessage | ToolMessage] = (
            [] if recommended is None else code_call(RECOMMEND, {}, recommended)
        )
        messages = [*state["messages"], *recorded]
        kind = await turn_kind(check, tool_deps.sink)
        state_lines = [_TODAY.format(date=tool_deps.clock().date().isoformat())]
        # Nothing of a collecting check is stored, so its state would only distract the model.
        if kind != "collecting":
            state_lines.append(await turn_state(user_id, check_id, tool_deps))
        state_block = SystemMessage("\n".join(state_lines))
        if isinstance(check, MortgageFolder):
            statements = await track_statements(check, tool_deps, archived=True)
            read = _folder_conversation(messages, [text for _, text in statements])
        else:
            read = _without_earlier_recommendations(messages)
        conversation = [instructions[kind], state_block, *read]
        step = _model_calls_this_turn(messages) + 1
        chosen = (reading if step == 1 else following)[kind]
        await tool_deps.sink.publish_live(check_id, TURN_STEP, {"step": step, "tools": []})
        reply = await _reply_of(chosen, conversation, config)
        correction = _correction_for(
            reply, messages, check_id, await holds_recommendation(tool_deps, check)
        )
        if correction is not None:
            reply = await _reply_of(
                chosen, [*conversation, reply, HumanMessage(correction)], config
            )
        _require_new_calls(reply, messages)
        if reply.tool_calls:
            names = list(dict.fromkeys(call["name"] for call in reply.tool_calls))
            await tool_deps.sink.publish_live(check_id, TURN_STEP, {"step": step, "tools": names})
        return {"messages": [*recorded, reply]}

    tool_node = ToolNode(tools, handle_tool_errors=_tool_error_text)
    rolling_tool_node = ToolNode(_of_a_rolling_turn(tools), handle_tool_errors=_tool_error_text)

    async def run_tools(state: MessagesState, config: RunnableConfig) -> MessagesState:
        """Runs a reply's tool calls together, or one after another for the kinds of
        _CALLS_IN_ORDER."""
        configurable = config["configurable"]
        check = await tool_deps.checks.get(configurable[_USER_ID], configurable[_CHECK_ID])
        kind = await turn_kind(check, tool_deps.sink)
        if kind not in _CALLS_IN_ORDER:
            return cast(MessagesState, await tool_node.ainvoke(state, config))
        node = rolling_tool_node if kind == "rolling" else tool_node
        results: list[AnyMessage] = []
        for call in _last_ai_message(state).tool_calls:
            # Given a list of calls, the tool node reads the graph's state by itself.
            ran = await node.ainvoke([{**call, "type": "tool_call"}], config)
            results += ran["messages"]
        return {"messages": results}

    builder = StateGraph(MessagesState)
    builder.add_node(MODEL_NODE, call_model)
    builder.add_node("tools", run_tools)
    builder.add_node("refuse_nul", _refuse_nul)
    builder.add_edge(START, MODEL_NODE)
    builder.add_conditional_edges(MODEL_NODE, _after_model, ["tools", "refuse_nul", END])
    builder.add_edge("refuse_nul", MODEL_NODE)
    builder.add_conditional_edges("tools", _after_tools, [MODEL_NODE, END])
    return builder.compile(checkpointer=checkpointer)
