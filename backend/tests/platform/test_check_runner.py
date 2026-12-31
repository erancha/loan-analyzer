"""The runner runs one turn per check at a time within the person's message cap, streams the
reply's text live, stores the complete reply, and reports a failed turn without losing the check.
It answers the opening card, a rolling check's plan, a ceiling typed on the term card, a confirmed
term with no option, the offer and market samples, the repayment methods question and a request
for an option's schedule without calling the model, stores a skipped question with no reply, saves
a confirmed reading or an amount answer before any message, and saves an offer from the form
before its turn. It ends a model turn with the shorter-term card, the next scenario form or the
ceiling question when one is due, reruns the previous message on the stronger model when a listed
person sends the retry phrase, makes a new check a mortgage folder that takes no loan, and clones,
archives, restores and deletes a check."""

import asyncio
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any, cast

import pytest
import structlog.testing
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.checkpoint.memory import InMemorySaver

from fakes import (
    MORTGAGE_FIXED_SIMULATION,
    NOW,
    PRIME_SIMULATION,
    PRIME_TRACK,
    SAMPLE_SIMULATIONS,
    Clock,
    FakeLoanEngine,
    FakeTextReader,
    Ids,
    InMemoryAwaitingOfferRepository,
    InMemoryCheckEventStore,
    InMemoryCheckRepository,
    InMemoryFinancesRepository,
    InMemoryMortgagePlanRepository,
    InMemoryOptionRepository,
    InMemoryRecommendationRepository,
    InMemoryRollingRecommendationRepository,
    InMemoryTakenLoanRepository,
    ScriptedChatModel,
    SnapshotTransaction,
    awaiting_offer,
    folder_of,
    is_folder,
    lender_of,
    loan_of,
    new_check,
    reading,
    readings_of,
    track_seed,
)
from loan_agent.adapters.memory_bus import InMemoryEventBus
from loan_agent.application.agent_graph import (
    RECOMMEND,
    SAME_CALLS_LIMIT,
    SYSTEM_PROMPTS,
    TURN_STEP_LIMIT,
    build_agent_graph,
    check_config,
)
from loan_agent.application.check_tools import CheckTools, ToolDeps, ToolError
from loan_agent.application.event_sink import CheckEventSink, check_channel
from loan_agent.application.methods_answer import METHODS_ANSWER
from loan_agent.application.mortgage_plan import PlanOffer
from loan_agent.application.rolling_tools import RollingTools
from loan_agent.application.statement import CorrectedTrack
from loan_agent.domain.errors import (
    CheckArchivedError,
    CheckNotFoundError,
    CheckNotFreshError,
    CheckNotRestorableError,
    FolderHoldsNoLoanError,
    NotAdminError,
    PlanNeedsEmptyFolderError,
    StatementNeedsEmptyCheckError,
    StatementNotReadError,
    TrackChangesInFolderError,
    TurnConflictError,
    TurnLimitError,
    UnreadablePdfError,
)
from loan_agent.domain.models import (
    HELD_TERMS,
    Check,
    Finances,
    LoanRequest,
    MessageStatus,
    NewCheck,
    OfferRates,
    Option,
    PlanTerms,
    Recommendation,
    RollingCheck,
    RollingPlan,
    TrackCheck,
    User,
    part_of,
)
from loan_agent.platform.check_runner import (
    FAILURE_MESSAGE,
    LOADED_TRACK_SAVED,
    LONGER_TERMS_OFFERED,
    NOT_A_STATEMENT,
    OFFER_FORM_SHOWN,
    OPENING_CARD_ANSWERED,
    ROLLING_CARD_ANSWERED,
    ROLLING_CHAT_STARTED,
    SCHEDULE_SHOWN_NOTE,
    SHORTER_TERM_OFFERED,
    STATEMENT_SENT,
    STATEMENT_UNREADABLE,
    TERM_CONFIRMED_FOR_CEILING,
    TOOL_CALL_OUTCOME_UNKNOWN,
    TYPED_TERM_NO_CEILING,
    TYPED_TERM_SHOWN,
    AdminRoute,
    CheckRunner,
    RetryRoute,
)
from loan_agent.platform.checkpointer import checkpoint_serde
from loan_agent.ports.engine import (
    EngineError,
    EnginePlan,
    OfferTerm,
    PlanRates,
    PrimeMargin,
    ScenarioFigures,
    Simulation,
)

PERSON = User("1001", "dana@example.com", "Dana")
INSTRUCTIONS = {kind: SystemMessage(text) for kind, text in SYSTEM_PROMPTS.items()}
OTHER_PERSON = User("2002", "omer@example.com", "Omer")
TURN_LIMIT = 2
WINDOW = timedelta(hours=24)
RETRY_MODEL = "openai:stronger"
REPLY = "שלום, נתחיל בהכנסה החודשית שלך"
LOAN = LoanRequest("רכב", Decimal(55000))
FINANCES = Finances(Decimal(8000), Decimal(6000))


@dataclass
class World:
    clock: Clock
    checks: InMemoryCheckRepository
    store: InMemoryCheckEventStore
    bus: InMemoryEventBus
    engine: FakeLoanEngine
    options: InMemoryOptionRepository
    deps: ToolDeps
    plans: InMemoryMortgagePlanRepository
    reader: FakeTextReader


@pytest.fixture
def world() -> World:
    clock = Clock()
    checks = InMemoryCheckRepository()
    store = InMemoryCheckEventStore(checks, clock)
    bus = InMemoryEventBus()
    engine = FakeLoanEngine()
    options = InMemoryOptionRepository()
    awaiting = InMemoryAwaitingOfferRepository()
    recommendations = InMemoryRecommendationRepository()
    rolling_recommendations = InMemoryRollingRecommendationRepository()
    checks.option_store, checks.awaiting_store = options, awaiting
    checks.recommendation_store = recommendations
    plans = InMemoryMortgagePlanRepository(checks)
    sink = CheckEventSink(
        store,
        bus,
        SnapshotTransaction(
            checks, store, options, awaiting, recommendations, rolling_recommendations, plans
        ),
    )
    deps = ToolDeps(
        checks=checks,
        finances=InMemoryFinancesRepository(),
        options=options,
        awaiting=awaiting,
        recommendations=recommendations,
        rolling_recommendations=rolling_recommendations,
        taken=InMemoryTakenLoanRepository(),
        plans=plans,
        engine=engine,
        sink=sink,
        transaction=sink.saved_together,
        clock=clock,
        new_id=Ids("option"),
    )
    return World(clock, checks, store, bus, engine, options, deps, plans, FakeTextReader())


def runner(
    world: World,
    model: ScriptedChatModel,
    engine_tools: list[BaseTool] | None = None,
    turn_limit_overrides: Mapping[str, int] | None = None,
    retry_model: ScriptedChatModel | None = None,
    admin: bool = False,
) -> CheckRunner:
    """PERSON is an admin with a retry model or with admin; OTHER_PERSON never is."""
    checkpointer = InMemorySaver(serde=checkpoint_serde())

    graph = build_agent_graph(
        model,
        follow_up_model=model,
        instructions=INSTRUCTIONS,
        engine_tools=[] if engine_tools is None else engine_tools,
        tool_deps=world.deps,
        checkpointer=checkpointer,
    )
    retry = (
        None
        if retry_model is None
        else RetryRoute(
            build_agent_graph(
                retry_model,
                follow_up_model=retry_model,
                instructions=INSTRUCTIONS,
                engine_tools=[] if engine_tools is None else engine_tools,
                tool_deps=world.deps,
                checkpointer=checkpointer,
            ),
            RETRY_MODEL,
        )
    )
    admins = (
        AdminRoute(
            build_agent_graph(
                model,
                follow_up_model=model,
                instructions=INSTRUCTIONS,
                engine_tools=[] if engine_tools is None else engine_tools,
                tool_deps=world.deps,
                checkpointer=checkpointer,
                admin=True,
            ),
            frozenset({PERSON.email}),
        )
        if admin or retry_model is not None
        else None
    )
    return CheckRunner(
        graph,
        world.checks,
        world.store,
        world.deps.sink,
        world.deps,
        turn_limit=TURN_LIMIT,
        turn_limit_overrides={} if turn_limit_overrides is None else turn_limit_overrides,
        window=WINDOW,
        clock=world.clock,
        retry=retry,
        admins=admins,
        statement_reader=world.reader,
        pdf_text=fake_pdf_text,
    )


SAMPLE_STATEMENT_FILE = (
    Path(__file__).parents[3] / "frontend" / "public" / "sample-payoff-statement.pdf"
)


def fake_pdf_text(data: bytes) -> str:
    """Stands for the PDF adapter: the file's bytes are its text, and b"scan" is a PDF with none."""
    if data == b"scan":
        raise UnreadablePdfError("no_text")
    return data.decode()


def engine_tool(run: Any) -> BaseTool:
    async def size_loan(goal_price: str) -> str:
        result: str = await run()
        return result

    return StructuredTool.from_function(
        coroutine=size_loan, name="size_loan", description="Size the loan"
    )


def calls_size_loan(text: str = "", call_id: str = "call-size", goal_price: str = "1") -> AIMessage:
    call = {"name": "size_loan", "args": {"goal_price": goal_price}, "id": call_id}
    return AIMessage(content=text, tool_calls=[{**call, "type": "tool_call"}])


async def stored(world: World, check_id: str) -> list[tuple[str, dict[str, Any]]]:
    return [(event.type, dict(event.data)) for event in await world.store.list(check_id, 0)]


def published(queue: asyncio.Queue[dict[str, Any]]) -> list[dict[str, Any]]:
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    return events


async def test_send_emits_user_message_and_runs_turn(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)

    check = await checks.create(PERSON)
    await checks.send(PERSON, check.id, "אני רוצה לקנות רכב")
    await checks.drain()

    assert check == new_check(check.id, PERSON.id, NOW)
    assert await world.checks.get(PERSON.id, check.id) == check
    events = await stored(world, check.id)
    assert [type for type, _ in events] == [
        "message.user",
        "message.counted",
        "turn.status",
        "message.assistant",
        "turn.status",
    ]
    assert events[0][1] == {"text": "אני רוצה לקנות רכב"}
    assert events[1][1] == {}
    assert events[2][1] == {"status": "running"}
    assert events[3][1]["text"] == REPLY
    assert events[4][1] == {"status": "idle"}
    assert model.received[0][-1] == HumanMessage("אני רוצה לקנות רכב", id=model.received[0][-1].id)


async def test_reply_streams_the_text_so_far_then_stores_the_complete_message(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY)]))
    check = await checks.create(PERSON)

    async with world.bus.subscribe(check_channel(check.id)) as queue:
        await checks.send(PERSON, check.id, "שלום")
        await checks.drain()
        live = published(queue)

    deltas = [event for event in live if event["type"] == "message.delta"]
    (assistant,) = [event for event in live if event["type"] == "message.assistant"]
    assert len(deltas) > 1
    assert all("seq" not in delta for delta in deltas)
    assert {delta["data"]["message_id"] for delta in deltas} == {assistant["data"]["message_id"]}
    texts = [delta["data"]["text"] for delta in deltas]
    assert all(later.startswith(earlier) for earlier, later in pairwise(texts))
    assert texts[-1] == assistant["data"]["text"] == REPLY
    assert live.index(deltas[-1]) < live.index(assistant)
    assert "message.delta" not in [type for type, _ in await stored(world, check.id)]


async def test_a_draft_with_english_words_is_retracted_from_the_page(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage("ההפרש slight בסך הכול"), AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)

    async with world.bus.subscribe(check_channel(check.id)) as queue:
        await checks.send(PERSON, check.id, "שלום")
        await checks.drain()
        live = published(queue)

    (retracted,) = [event["data"] for event in live if event["type"] == "message.retracted"]
    deltas = [event["data"] for event in live if event["type"] == "message.delta"]
    drafts = [delta["text"] for delta in deltas if delta["message_id"] == retracted["message_id"]]
    assert all("slight" not in text for text in drafts)
    assistant = [event["data"]["text"] for event in live if event["type"] == "message.assistant"]
    assert assistant == [REPLY]


async def test_tool_call_chunks_are_not_published(world: World) -> None:
    async def sized() -> str:
        return "loan_amount: 80000"

    model = ScriptedChatModel(replies=[calls_size_loan("רגע, אני בודק"), AIMessage(REPLY)])
    checks = runner(world, model, [engine_tool(sized)])
    check = await checks.create(PERSON)

    async with world.bus.subscribe(check_channel(check.id)) as queue:
        await checks.send(PERSON, check.id, "כמה ללוות?")
        await checks.drain()
        live = published(queue)

    deltas = [event["data"] for event in live if event["type"] == "message.delta"]
    assert all(set(delta) == {"message_id", "text"} and delta["text"] for delta in deltas)
    last_text = {delta["message_id"]: delta["text"] for delta in deltas}
    assert list(last_text.values()) == ["רגע, אני בודק", REPLY]
    assistant = [event["data"]["text"] for event in live if event["type"] == "message.assistant"]
    assert assistant == ["רגע, אני בודק", REPLY]


@pytest.mark.parametrize(
    "phrase",
    [
        "נסה שוב, אח שלי",
        "נסה שוב אח שלי.",
        " נסה  שוב, אח שלי ",
        "נסה שוב, אח שלי!",
        "נסה שוב, אח שלי?!",
    ],
)
async def test_the_retry_phrase_reruns_the_previous_message_on_the_whole_conversation(
    world: World, phrase: str
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    strong = ScriptedChatModel(replies=[AIMessage("תשובה מלאה")])
    checks = runner(world, model, retry_model=strong)
    check = await checks.create(PERSON)
    await checks.send(PERSON, check.id, "תשווה את ההצעות")
    await checks.drain()

    await checks.send(PERSON, check.id, phrase)
    await checks.drain()

    assert len(model.received) == 1
    (conversation,) = strong.received
    assert [m.content for m in conversation if not isinstance(m, SystemMessage)] == [
        "תשווה את ההצעות",
        REPLY,
        "תשווה את ההצעות",
    ]
    events = await stored(world, check.id)
    assert ("message.user", {"text": phrase}) in events
    assert events[-2][1]["text"] == "תשובה מלאה"


async def test_a_retry_is_logged_as_a_warning_naming_its_check_and_model(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    strong = ScriptedChatModel(replies=[AIMessage("תשובה מלאה")])
    checks = runner(world, model, retry_model=strong)
    check = await checks.create(PERSON)
    await checks.send(PERSON, check.id, "תשווה את ההצעות")
    await checks.drain()

    with structlog.testing.capture_logs() as logs:
        await checks.send(PERSON, check.id, "נסה שוב, אח שלי")
        await checks.drain()

    assert {
        "event": "retrying the previous message on the stronger model",
        "check_id": check.id,
        "model": RETRY_MODEL,
        "log_level": "warning",
    } in logs


async def test_a_turn_after_a_retry_sees_the_whole_conversation(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY), AIMessage("המשך")])
    strong = ScriptedChatModel(replies=[AIMessage("תשובה מלאה")])
    checks = runner(world, model, turn_limit_overrides={PERSON.email: 3}, retry_model=strong)
    check = await checks.create(PERSON)
    for text in ("תשווה את ההצעות", "נסה שוב, אח שלי", "תודה"):
        await checks.send(PERSON, check.id, text)
        await checks.drain()

    contents = [m.content for m in model.received[1]]
    assert REPLY in contents and "תשובה מלאה" in contents


async def test_the_retry_phrase_of_an_unlisted_person_is_an_ordinary_message(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    strong = ScriptedChatModel(replies=[])
    checks = runner(world, model, retry_model=strong)
    check = await checks.create(OTHER_PERSON)

    await checks.send(OTHER_PERSON, check.id, "נסה שוב, אח שלי")
    await checks.drain()

    assert strong.received == []
    assert model.received[0][-1].content == "נסה שוב, אח שלי"


ENTERED = PrimeMargin(Decimal("-0.59"), date(2026, 9, 1))


async def test_an_admin_s_request_shows_the_prime_average_form_starting_at_the_stored_margin(
    world: World,
) -> None:
    world.engine.prime_margin = PrimeMargin(Decimal("-0.61"), date(2026, 8, 1))
    asks = AIMessage("", tool_calls=[{"name": "ask_prime_average", "args": {}, "id": "call-1"}])
    checks = runner(world, ScriptedChatModel(replies=[asks]), admin=True)
    check = await checks.create(PERSON)

    await checks.send(PERSON, check.id, "קבע מרווח ממוצע למשכנתאות פריים")
    await checks.drain()

    asked = [data for kind, data in await stored(world, check.id) if kind == "question.asked"]
    assert asked == [
        {
            "question": {
                "kind": "prime_average",
                "margin": "-0.61",
                "month": "2026-08-01",
                "latest_month": "2026-10-01",
            },
            "lead_in": None,
        }
    ]


async def test_the_prime_average_form_starts_at_the_margin_the_admin_wrote(
    world: World,
) -> None:
    world.engine.prime_margin = PrimeMargin(Decimal("-0.61"), date(2026, 8, 1))
    asks = AIMessage(
        "", tool_calls=[{"name": "ask_prime_average", "args": {"margin": "-0.8"}, "id": "call-1"}]
    )
    checks = runner(world, ScriptedChatModel(replies=[asks]), admin=True)
    check = await checks.create(PERSON)

    await checks.send(PERSON, check.id, "קבע מרווח ריבית פריים במסלולי פריים -0.8%")
    await checks.drain()

    asked = [data for kind, data in await stored(world, check.id) if kind == "question.asked"]
    assert [data["question"] for data in asked] == [
        {
            "kind": "prime_average",
            "margin": "-0.8",
            "month": "2026-08-01",
            "latest_month": "2026-10-01",
        }
    ]
    assert world.engine.prime_margin == PrimeMargin(Decimal("-0.61"), date(2026, 8, 1))


async def test_the_prime_average_form_is_no_tool_of_a_person_who_is_not_an_admin(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(OTHER_PERSON)

    await checks.send(OTHER_PERSON, check.id, "קבע מרווח ממוצע למשכנתאות פריים")
    await checks.drain()

    assert "ask_prime_average" not in {tool.name for tool in model.tools}


async def test_an_admin_s_prime_average_is_recorded_and_answered_with_no_model_call(
    world: World,
) -> None:
    world.engine.prime_margin = PrimeMargin(Decimal("-0.61"), date(2026, 8, 1))
    model = ScriptedChatModel(replies=[])
    checks = runner(world, model, admin=True)
    check = await checks.create(PERSON)

    await checks.send_prime_average(PERSON, check.id, "ממוצע פריים", ENTERED)
    await checks.drain()

    assert world.engine.prime_margin == ENTERED
    assert model.received == []
    events = await stored(world, check.id)
    assert events[0] == ("message.user", {"text": "ממוצע פריים"})
    assert events[-2][1]["text"] == (
        "הממוצע נשמר: פריים -0.59% לחודש 09/2026. הערך הקודם היה פריים -0.61% לחודש 08/2026."
    )


async def test_a_prime_average_from_a_person_who_is_not_an_admin_is_refused_and_records_nothing(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]), admin=True)
    check = await checks.create(OTHER_PERSON)

    with pytest.raises(NotAdminError):
        await checks.send_prime_average(OTHER_PERSON, check.id, "ממוצע פריים", ENTERED)

    assert world.engine.prime_margin is None
    assert await stored(world, check.id) == []


async def test_a_prime_average_the_engine_refuses_records_nothing(world: World) -> None:
    world.engine.prime_margin_error = EngineError("month 2027-01 is after 2026-10")
    checks = runner(world, ScriptedChatModel(replies=[]), admin=True)
    check = await checks.create(PERSON)

    with pytest.raises(EngineError, match="2027-01"):
        await checks.send_prime_average(PERSON, check.id, "ממוצע פריים", ENTERED)

    assert await stored(world, check.id) == []


async def test_the_retry_phrase_with_no_earlier_message_is_an_ordinary_message(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    strong = ScriptedChatModel(replies=[])
    checks = runner(world, model, retry_model=strong)
    check = await checks.create(PERSON)

    await checks.send(PERSON, check.id, "נסה שוב, אח שלי")
    await checks.drain()

    assert strong.received == []
    assert model.received[0][-1].content == "נסה שוב, אח שלי"


async def test_second_message_while_running_is_conflict(world: World) -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    async def blocked() -> str:
        started.set()
        await release.wait()
        return "loan_amount: 80000"

    model = ScriptedChatModel(replies=[calls_size_loan(), AIMessage(REPLY), AIMessage(REPLY)])
    checks = runner(world, model, [engine_tool(blocked)])
    busy = await checks.create(PERSON)
    other = await checks.create(PERSON)

    await checks.send(PERSON, busy.id, "כמה ללוות?")
    await started.wait()
    with pytest.raises(TurnConflictError):
        await checks.send(PERSON, busy.id, "עוד שאלה")
    await checks.send(PERSON, other.id, "בדיקה נוספת")
    release.set()
    await checks.drain()

    user_messages = [data for type, data in await stored(world, busy.id) if type == "message.user"]
    assert user_messages == [{"text": "כמה ללוות?"}]
    assert [type for type, _ in await stored(world, other.id)] == [
        "message.user",
        "message.counted",
        "turn.status",
        "message.assistant",
        "turn.status",
    ]


async def test_an_override_sets_one_persons_limit_and_leaves_the_rest_on_the_default(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY) for _ in range(5)])
    checks = runner(world, model, turn_limit_overrides={PERSON.email: TURN_LIMIT + 1})
    raised = await checks.create(PERSON)
    default = await checks.create(OTHER_PERSON)

    for _ in range(TURN_LIMIT + 1):
        await checks.send(PERSON, raised.id, "שלום")
        await checks.drain()
    for _ in range(TURN_LIMIT):
        await checks.send(OTHER_PERSON, default.id, "שלום")
        await checks.drain()

    with pytest.raises(TurnLimitError) as refused:
        await checks.send(PERSON, raised.id, "שלום")
    assert refused.value.limit == TURN_LIMIT + 1
    with pytest.raises(TurnLimitError) as refused:
        await checks.send(OTHER_PERSON, default.id, "שלום")
    assert refused.value.limit == TURN_LIMIT


@pytest.mark.parametrize(
    ("email", "sends"), [("Dana@Example.com", TURN_LIMIT + 1), (None, TURN_LIMIT)]
)
async def test_an_override_ignores_the_emails_case_and_a_person_without_one_has_the_default(
    world: World, email: str | None, sends: int
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY) for _ in range(sends)])
    checks = runner(world, model, turn_limit_overrides={"dana@example.com": TURN_LIMIT + 1})
    person = User(PERSON.id, email, PERSON.name)
    check = await checks.create(person)

    for _ in range(sends):
        await checks.send(person, check.id, "שלום")
        await checks.drain()

    with pytest.raises(TurnLimitError):
        await checks.send(person, check.id, "שלום")


async def test_delete_removes_the_check_and_its_events(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY)]))
    check = await checks.create(PERSON)
    await checks.send(PERSON, check.id, "שלום")
    await checks.drain()

    await checks.delete(PERSON, check.id)

    with pytest.raises(CheckNotFoundError):
        await world.checks.get(PERSON, check.id)
    assert await stored(world, check.id) == []


async def test_delete_refuses_another_persons_check(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(OTHER_PERSON)

    with pytest.raises(CheckNotFoundError):
        await checks.delete(PERSON, check.id)

    assert await world.checks.get(OTHER_PERSON.id, check.id) == check


async def test_delete_gives_back_none_of_the_messages_sent_on_the_check(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY) for _ in range(TURN_LIMIT)])
    checks = runner(world, model)
    deleted = await checks.create(PERSON)
    for _ in range(TURN_LIMIT):
        await checks.send(PERSON, deleted.id, "שלום")
        await checks.drain()
    await checks.delete(PERSON, deleted.id)
    next_check = await checks.create(PERSON)

    with pytest.raises(TurnLimitError) as refused:
        await checks.send(PERSON, next_check.id, "שלום")

    assert refused.value.next_allowed == NOW + WINDOW


async def test_turn_limit_counts_messages_across_checks_and_reports_next_time(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY) for _ in range(4)])
    checks = runner(world, model)
    first = await checks.create(PERSON)
    second = await checks.create(PERSON)
    others = await checks.create(OTHER_PERSON)
    await checks.send(OTHER_PERSON, others.id, "שלום")
    await checks.drain()

    await checks.send(PERSON, first.id, "שלום")
    await checks.drain()
    world.clock.value = NOW + timedelta(hours=1)
    await checks.send(PERSON, second.id, "שלום")
    await checks.drain()
    world.clock.value = NOW + timedelta(hours=2)
    with pytest.raises(TurnLimitError) as refused:
        await checks.send(PERSON, first.id, "עוד שאלה")

    assert refused.value.limit == TURN_LIMIT
    assert refused.value.next_allowed == NOW + WINDOW
    assert [type for type, _ in await stored(world, first.id)].count("message.user") == 1

    world.clock.value = refused.value.next_allowed
    await checks.send(PERSON, first.id, "עוד שאלה")
    await checks.drain()

    assert [type for type, _ in await stored(world, first.id)][-3:] == [
        "turn.status",
        "message.assistant",
        "turn.status",
    ]


async def test_engine_failure_mid_turn_emits_turn_failed_and_check_stays_usable(
    world: World,
) -> None:
    async def unreachable() -> str:
        raise EngineError("engine unreachable at http://engine:8100")

    model = ScriptedChatModel(replies=[calls_size_loan(), AIMessage(REPLY)])
    checks = runner(world, model, [engine_tool(unreachable)])
    check = await checks.create(PERSON)

    async with world.bus.subscribe(check_channel(check.id)) as queue:
        await checks.send(PERSON, check.id, "כמה ללוות?")
        await checks.drain()
        live = published(queue)

    assert (await stored(world, check.id))[-2:] == [
        ("turn.failed", {"message": FAILURE_MESSAGE}),
        ("turn.status", {"status": "idle"}),
    ]
    assert not any("unreachable" in str(event) for event in live)

    await checks.send(PERSON, check.id, "ננסה שוב")
    await checks.drain()

    (reply_type, reply), last = (await stored(world, check.id))[-2:]
    assert (reply_type, reply["text"]) == ("message.assistant", REPLY)
    assert last == ("turn.status", {"status": "idle"})


async def test_model_that_repeats_the_same_call_fails_the_turn_at_the_third(world: World) -> None:
    ran = 0

    async def sized() -> str:
        nonlocal ran
        ran += 1
        return "loan_amount: 80000"

    repeated = [calls_size_loan(call_id=f"call-{index}") for index in range(6)]
    model = ScriptedChatModel(replies=repeated)
    checks = runner(world, model, [engine_tool(sized)])
    check = await checks.create(PERSON)

    await checks.send(PERSON, check.id, "כמה ללוות?")
    await checks.drain()

    assert (len(model.received), ran) == (SAME_CALLS_LIMIT + 1, SAME_CALLS_LIMIT)
    assert (await stored(world, check.id))[-2:] == [
        ("turn.failed", {"message": FAILURE_MESSAGE}),
        ("turn.status", {"status": "idle"}),
    ]


async def test_model_that_never_stops_calling_tools_fails_the_turn_at_the_step_limit(
    world: World,
) -> None:
    async def sized() -> str:
        return "loan_amount: 80000"

    endless = [
        calls_size_loan(call_id=f"call-{index}", goal_price=str(index))
        for index in range(TURN_STEP_LIMIT)
    ]
    model = ScriptedChatModel(replies=endless)
    checks = runner(world, model, [engine_tool(sized)])
    check = await checks.create(PERSON)

    await checks.send(PERSON, check.id, "כמה ללוות?")
    await checks.drain()

    assert model.replies, "the turn ended before the model ran out of tool calls"
    assert len(model.received) <= TURN_STEP_LIMIT // 2
    assert (await stored(world, check.id))[-2:] == [
        ("turn.failed", {"message": FAILURE_MESSAGE}),
        ("turn.status", {"status": "idle"}),
    ]


class FailsFirstCall(ScriptedChatModel):
    """Raises on its first call, as an unreachable provider does, then answers its replies."""

    failed: bool = False

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        if not self.failed:
            self.failed = True
            raise ConnectionError("provider unreachable")
        async for chunk in super()._astream(messages, stop, run_manager, **kwargs):
            yield chunk


async def test_turn_after_a_model_failure_sends_both_messages_of_the_person(world: World) -> None:
    model = FailsFirstCall(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    await checks.send(PERSON, check.id, "כמה ללוות?")
    await checks.drain()
    assert (await stored(world, check.id))[-2][0] == "turn.failed"

    await checks.send(PERSON, check.id, "ננסה שוב")
    await checks.drain()

    (seen,) = model.received
    assert [type(message) for message in seen[2:]] == [HumanMessage, HumanMessage]
    assert [message.content for message in seen[2:]] == ["כמה ללוות?", "ננסה שוב"]
    (reply_type, reply), last = (await stored(world, check.id))[-2:]
    assert (reply_type, reply["text"]) == ("message.assistant", REPLY)
    assert last == ("turn.status", {"status": "idle"})


async def test_turn_after_failure_answers_the_unfinished_tool_calls(world: World) -> None:
    async def unreachable() -> str:
        raise EngineError("engine unreachable")

    model = ScriptedChatModel(replies=[calls_size_loan(call_id="call-lost"), AIMessage(REPLY)])
    checks = runner(world, model, [engine_tool(unreachable)])
    check = await checks.create(PERSON)
    await checks.send(PERSON, check.id, "כמה ללוות?")
    await checks.drain()

    await checks.send(PERSON, check.id, "ננסה שוב")
    await checks.drain()

    *_, call, answer, retry = model.received[1]
    assert isinstance(call, AIMessage) and call.tool_calls[0]["id"] == "call-lost"
    assert isinstance(answer, ToolMessage) and answer.tool_call_id == "call-lost"
    assert (answer.status, answer.content) == ("error", TOOL_CALL_OUTCOME_UNKNOWN)
    assert retry.content == "ננסה שוב"


async def test_saved_sibling_of_a_failed_call_is_reported_as_possibly_done(world: World) -> None:
    world.engine.simulations.append(PRIME_SIMULATION)
    check_ids: list[str] = []

    async def fails_after_the_save() -> str:
        while not await world.options.list(check_ids[0]):
            await asyncio.sleep(0)
        raise EngineError("engine unreachable")

    save = {"tracks": [PRIME_TRACK], "lender": "Bank", "offer_date": "2026-10-20"}
    parallel = AIMessage(
        content="",
        tool_calls=[
            {"name": "save_offer", "args": save, "id": "call-save", "type": "tool_call"},
            {
                "name": "size_loan",
                "args": {"goal_price": "1"},
                "id": "call-size",
                "type": "tool_call",
            },
        ],
    )
    model = ScriptedChatModel(replies=[parallel, AIMessage(REPLY)])
    checks = runner(world, model, [engine_tool(fails_after_the_save)])
    check = await checks.create(PERSON)
    check_ids.append(check.id)
    await world.checks.set_loan(check.id, LoanRequest(None, Decimal(80000)))
    await checks.send(PERSON, check.id, "תשמור את המסלול")
    await checks.drain()

    await checks.send(PERSON, check.id, "ננסה שוב")
    await checks.drain()

    answers = [
        message
        for message in model.received[1]
        if isinstance(message, ToolMessage) and message.name != RECOMMEND
    ]
    assert {(answer.tool_call_id, answer.content) for answer in answers} == {
        ("call-save", TOOL_CALL_OUTCOME_UNKNOWN),
        ("call-size", TOOL_CALL_OUTCOME_UNKNOWN),
    }
    assert len(await world.options.list(check.id)) == 1
    assert [type for type, _ in await stored(world, check.id)].count("option.saved") == 1


async def test_fail_interrupted_ends_turns_a_stopped_process_left_running(world: World) -> None:
    started = asyncio.Event()

    async def hangs() -> str:
        started.set()
        await asyncio.Event().wait()
        return "never"

    stopped = runner(world, ScriptedChatModel(replies=[calls_size_loan()]), [engine_tool(hangs)])
    interrupted = await stopped.create(PERSON)
    finished = await stopped.create(PERSON)
    await world.store.append(finished.id, "turn.status", {"status": "idle"})
    await stopped.send(PERSON, interrupted.id, "כמה ללוות?")
    await started.wait()
    # The turn stored an event after it started, as a saved loan mid-turn does.
    await world.store.append(interrupted.id, "loan.set", {})
    await stopped.aclose()

    restarted = runner(world, ScriptedChatModel(replies=[]))
    await restarted.fail_interrupted()

    assert (await stored(world, interrupted.id))[-2:] == [
        ("turn.failed", {"message": FAILURE_MESSAGE}),
        ("turn.status", {"status": "idle"}),
    ]
    assert await stored(world, finished.id) == [("turn.status", {"status": "idle"})]


async def test_fail_interrupted_leaves_this_processs_running_turns_alone(world: World) -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    async def blocked() -> str:
        started.set()
        await release.wait()
        return "loan_amount: 80000"

    model = ScriptedChatModel(replies=[calls_size_loan(), AIMessage(REPLY)])
    checks = runner(world, model, [engine_tool(blocked)])
    check = await checks.create(PERSON)
    await checks.send(PERSON, check.id, "כמה ללוות?")
    await started.wait()

    await checks.fail_interrupted()
    release.set()
    await checks.drain()

    assert "turn.failed" not in [type for type, _ in await stored(world, check.id)]


async def test_other_persons_check_is_not_found(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    theirs = await checks.create(OTHER_PERSON)

    with pytest.raises(CheckNotFoundError):
        await checks.send(PERSON, theirs.id, "שלום")
    with pytest.raises(CheckNotFoundError):
        await checks.send(PERSON, "no-such-check", "שלום")

    assert await stored(world, theirs.id) == []


async def test_aclose_cancels_running_turns(world: World) -> None:
    started = asyncio.Event()

    async def hangs() -> str:
        started.set()
        await asyncio.Event().wait()
        return "never"

    checks = runner(world, ScriptedChatModel(replies=[calls_size_loan()]), [engine_tool(hangs)])
    check = await checks.create(PERSON)
    await checks.send(PERSON, check.id, "כמה ללוות?")
    await started.wait()

    await checks.aclose()
    await checks.drain()

    assert [type for type, _ in await stored(world, check.id)] == [
        "message.user",
        "message.counted",
        "turn.status",
    ]


async def recommended_check(world: World, checks: CheckRunner) -> Check:
    """A check with a loan, a term, a derived ceiling, finances and one saved option: an offer
    that leaves its term open, so a new term prices it again."""
    check = await checks.create(PERSON)
    await world.checks.set_loan(check.id, LOAN)
    await world.checks.set_term(check.id, 48)
    await world.deps.finances.set(PERSON.id, FINANCES)
    await world.checks.set_ceiling(check.id, Decimal("4700.00"), "finances")
    await world.options.add(
        Option(
            "option-1",
            check.id,
            {"tracks": [PRIME_TRACK]},
            "offer",
            "מקס",
            None,
            84,
            PRIME_SIMULATION.figures,
            NOW,
        )
    )
    return await world.checks.get(PERSON.id, check.id)


def shows_scenario(**named: str) -> AIMessage:
    call = {"name": "show_scenario", "args": named, "id": "call-scenario", "type": "tool_call"}
    return AIMessage(content="", tool_calls=[call])


def on_scenario(cpi: str, prime: str) -> list[ScenarioFigures]:
    """The engine's answers to one table of one option: the scenario, then today's."""
    figures = {"first_payment": Decimal(1), "max_payment": Decimal(2), "total_paid": Decimal(3)}
    return [
        ScenarioFigures(
            cpi_per_year=Decimal(cpi),
            prime_per_year=Decimal(prime),
            cpi_like_last_years=None,
            prime_like_last_years=None,
            **figures,
        ),
        ScenarioFigures(
            cpi_per_year=Decimal(2),
            prime_per_year=Decimal(0),
            cpi_like_last_years=None,
            prime_like_last_years=None,
            **figures,
        ),
    ]


async def test_a_turn_that_showed_a_scenario_ends_with_the_form_of_the_next_movement(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[shows_scenario(cpi_per_year="5"), AIMessage("סיכום")])
    checks = runner(world, model)
    check = await recommended_check(world, checks)
    world.engine.scenarios = on_scenario("5", "0")

    await checks.send(PERSON, check.id, "ואם המדד יעלה 5% בשנה?")
    await checks.drain()

    *_, reply, asked, idle = await stored(world, check.id)
    assert reply == ("message.assistant", {"text": "סיכום", "message_id": reply[1]["message_id"]})
    assert asked == (
        "question.asked",
        {"question": {"kind": "scenario", "movement": "prime"}, "lead_in": None},
    )
    assert idle == ("turn.status", {"status": "idle"})


async def test_no_form_follows_once_both_movements_were_simulated(world: World) -> None:
    model = ScriptedChatModel(
        replies=[shows_scenario(cpi_per_year="5", prime_per_year="1"), AIMessage("סיכום")]
    )
    checks = runner(world, model)
    check = await recommended_check(world, checks)
    world.engine.scenarios = on_scenario("5", "1")

    await checks.send(PERSON, check.id, "ואם שניהם יעלו?")
    await checks.drain()

    assert "question.asked" not in [type for type, _ in await stored(world, check.id)]


async def test_clone_copies_the_check_its_log_and_its_conversation(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY), AIMessage("בבדיקה המשוכפלת")])
    checks = runner(world, model)
    source = await recommended_check(world, checks)
    await checks.send(PERSON, source.id, "שלום")
    await checks.drain()
    world.clock.value = NOW + timedelta(minutes=1)

    clone = await checks.clone(PERSON, source.id)

    assert clone.id != source.id
    assert (clone.loan, clone.term_months, clone.payment_ceiling, clone.ceiling_source) == (
        LOAN,
        48,
        Decimal("4700.00"),
        "finances",
    )
    assert clone.archived_at is None
    assert clone.created_at == NOW + timedelta(minutes=1)
    assert [o.id for o in await world.options.list(clone.id)] == ["option-1"]
    assert await stored(world, source.id) == [
        *await stored(world, clone.id),
        ("check.cloned", {"clone_id": clone.id}),
    ]
    await checks.send(PERSON, clone.id, "ממשיכים")
    await checks.drain()
    texts = [m.text for m in model.received[1] if isinstance(m, HumanMessage | AIMessage)]
    assert texts == ["שלום", REPLY, "ממשיכים"]


async def test_a_clone_of_a_clones_source_does_not_copy_the_earlier_handoff(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    source = await recommended_check(world, checks)
    await checks.clone(PERSON, source.id)

    second = await checks.clone(PERSON, source.id)

    assert "check.cloned" not in [type for type, _ in await stored(world, second.id)]


async def test_a_clones_copied_messages_use_none_of_the_persons_cap(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY), AIMessage(REPLY)]))
    source = await checks.create(PERSON)
    await checks.send(PERSON, source.id, "שלום")
    await checks.drain()

    clone = await checks.clone(PERSON, source.id)

    await checks.send(PERSON, clone.id, "שלום")
    await checks.drain()


async def test_a_message_to_an_archived_check_is_refused(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)
    await world.checks.archive(check.id, NOW)

    with pytest.raises(CheckArchivedError):
        await checks.send(PERSON, check.id, "שלום")


async def test_the_person_archives_a_check_and_restores_it(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY)]))
    check = await recommended_check(world, checks)
    world.clock.value = NOW + timedelta(minutes=1)

    await checks.archive(PERSON, check.id)

    assert (await world.checks.get(PERSON.id, check.id)).archived_at == world.clock.value
    assert await stored(world, check.id) == [
        (
            "check.archived",
            {"archived_at": world.clock.value.isoformat()},
        )
    ]
    with pytest.raises(CheckArchivedError):
        await checks.archive(PERSON, check.id)

    await checks.restore(PERSON, check.id)

    assert (await world.checks.get(PERSON.id, check.id)).archived_at is None
    assert (await stored(world, check.id))[-1] == ("check.restored", {})
    await checks.send(PERSON, check.id, "שלום")
    await checks.drain()


async def _folder_with_tracks(
    world: World, checks: CheckRunner, count: int
) -> tuple[str, list[str]]:
    folder = await checks.create(PERSON)
    await checks.make_folder(PERSON, folder.id)
    tracks = [f"track-{n}" for n in range(count)]
    for track in tracks:
        await world.checks.add(track_seed(track, PERSON.id, NOW))
    await world.plans.load(folder.id, "plan", HELD_TERMS, NOW, [(track, None) for track in tracks])
    return folder.id, tracks


async def test_a_track_s_term_ceiling_and_offer_are_refused_outside_its_folder(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    _, (track,) = await _folder_with_tracks(world, checks, 1)
    before = await stored(world, track)

    with pytest.raises(TrackChangesInFolderError):
        await checks.save_term(PERSON, track, 120, None)
    with pytest.raises(TrackChangesInFolderError):
        await checks.send_term_ceiling(PERSON, track, "עד 3,000", Decimal(3000))
    with pytest.raises(TrackChangesInFolderError):
        await checks.send_offer(PERSON, track, "הצעה", "בנק א'", [], 120, "spitzer", 0)

    held = await world.checks.get(PERSON.id, track)
    assert isinstance(held, TrackCheck)
    assert (held.term_months, held.payment_ceiling) == (None, None)
    assert await stored(world, track) == before


async def test_a_folder_is_archived_and_restored_with_its_tracks(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder, (kept, alone) = await _folder_with_tracks(world, checks, 2)
    await checks.archive(PERSON, alone)
    world.clock.value = NOW + timedelta(minutes=1)

    await checks.archive(PERSON, folder)

    assert (await world.checks.get(PERSON.id, kept)).archived_at == world.clock.value
    assert (await world.checks.get(PERSON.id, alone)).archived_at == NOW
    assert await stored(world, kept) == [
        ("check.archived", {"archived_at": world.clock.value.isoformat()})
    ]

    await checks.restore(PERSON, folder)

    assert (await world.checks.get(PERSON.id, folder)).archived_at is None
    assert (await world.checks.get(PERSON.id, kept)).archived_at is None
    assert (await stored(world, kept))[-1] == ("check.restored", {})
    assert (await world.checks.get(PERSON.id, alone)).archived_at == NOW


async def test_archiving_a_track_leaves_its_folder_and_the_other_tracks_open(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder, (first, second) = await _folder_with_tracks(world, checks, 2)

    await checks.archive(PERSON, first)

    assert (await world.checks.get(PERSON.id, folder)).archived_at is None
    assert (await world.checks.get(PERSON.id, second)).archived_at is None


async def test_a_check_that_is_not_archived_is_not_restored(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    open_check = await checks.create(PERSON)

    with pytest.raises(CheckNotRestorableError):
        await checks.restore(PERSON, open_check.id)


async def test_save_finances_stores_the_figures_and_the_derived_ceiling(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)

    saved = await checks.save_finances(PERSON, check.id, {"net_fixed_income": "8000"})
    assert isinstance(saved, NewCheck) and saved.payment_ceiling is None
    assert await world.deps.finances.get(PERSON.id) == Finances(Decimal(8000), None)
    saved = await checks.save_finances(PERSON, check.id, {"fixed_expenses": "6000"})

    assert isinstance(saved, NewCheck)
    assert (saved.payment_ceiling, saved.ceiling_source) == (Decimal("4700.00"), "finances")
    assert await world.deps.finances.get(PERSON.id) == FINANCES
    assert [type for type, _ in await stored(world, check.id)] == [
        "finances.updated",
        "finances.updated",
    ]


async def test_saves_from_the_page_are_refused_for_an_archived_or_busy_check(world: World) -> None:
    started = asyncio.Event()

    async def hangs() -> str:
        started.set()
        await asyncio.Event().wait()
        return "never"

    checks = runner(world, ScriptedChatModel(replies=[calls_size_loan()]), [engine_tool(hangs)])
    archived = await checks.create(PERSON)
    await world.checks.archive(archived.id, NOW)
    busy = await checks.create(PERSON)
    await checks.send(PERSON, busy.id, "כמה ללוות?")
    await started.wait()

    with pytest.raises(CheckArchivedError):
        await checks.save_finances(PERSON, archived.id, {"fixed_expenses": "1"})
    with pytest.raises(TurnConflictError):
        await checks.save_finances(PERSON, busy.id, {"fixed_expenses": "1"})
    with pytest.raises(CheckNotFoundError):
        await checks.save_finances(OTHER_PERSON, busy.id, {"fixed_expenses": "1"})
    with pytest.raises(CheckArchivedError):
        await checks.save_term(PERSON, archived.id, 60, None)
    with pytest.raises(TurnConflictError):
        await checks.save_term(PERSON, busy.id, 60, None)
    await checks.aclose()


async def test_confirming_a_reading_saves_the_offer_before_any_message(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    await world.checks.set_loan(check.id, LOAN)
    await world.checks.set_term(check.id, 60)
    await world.deps.awaiting.save(
        awaiting_offer(check.id, "awaiting-1", "אוויס", None, LOAN.amount)
    )
    world.engine.simulations = [PRIME_SIMULATION]

    await checks.confirm_reading(PERSON, check.id, "awaiting-1", "fixed_unlinked")
    await checks.drain()

    types = [type for type, _ in await stored(world, check.id)]
    assert types[-2:] == ["option.saved", "offer.settled"]
    assert "message.user" not in types
    assert model.received == []
    assert await world.deps.awaiting.list(check.id) == []


async def test_a_reading_is_not_confirmed_on_a_busy_or_archived_check(world: World) -> None:
    started = asyncio.Event()

    async def hangs() -> str:
        started.set()
        await asyncio.Event().wait()
        return "never"

    checks = runner(world, ScriptedChatModel(replies=[calls_size_loan()]), [engine_tool(hangs)])
    archived = await checks.create(PERSON)
    await world.checks.archive(archived.id, NOW)
    busy = await checks.create(PERSON)
    await checks.send(PERSON, busy.id, "כמה ללוות?")
    await started.wait()

    with pytest.raises(CheckArchivedError):
        await checks.confirm_reading(PERSON, archived.id, "awaiting-1", "fixed_unlinked")
    with pytest.raises(TurnConflictError):
        await checks.confirm_reading(PERSON, busy.id, "awaiting-1", "fixed_unlinked")
    with pytest.raises(CheckArchivedError):
        await checks.answer_amount(PERSON, archived.id, "awaiting-1", False, None)
    with pytest.raises(TurnConflictError):
        await checks.answer_amount(PERSON, busy.id, "awaiting-1", False, None)
    await checks.aclose()


async def test_answering_the_amount_question_saves_or_drops_before_any_message(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    await world.checks.set_loan(check.id, LOAN)
    await world.checks.set_term(check.id, 60)
    # Two lenders' offers, so each answer settles its own.
    for awaiting_id, lender in (("awaiting-1", "אוויס"), ("awaiting-2", "מקס")):
        await world.deps.awaiting.save(awaiting_offer(check.id, awaiting_id, lender, None))
    world.engine.simulations = [PRIME_SIMULATION]

    await checks.answer_amount(PERSON, check.id, "awaiting-1", True, "fixed_unlinked")
    await checks.answer_amount(PERSON, check.id, "awaiting-2", False, None)
    await checks.drain()

    types = [type for type, _ in await stored(world, check.id)]
    assert types[-3:] == ["option.saved", "offer.settled", "offer.dropped"]
    assert "message.user" not in types
    assert model.received == []
    assert await world.deps.awaiting.list(check.id) == []


MARKET_SAMPLE = "מהי ריבית הפריים הנוכחית"


async def test_the_market_sample_is_answered_from_the_data_with_no_model_call(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)

    await checks.send_market_sample(PERSON, check.id, MARKET_SAMPLE)
    await checks.drain()

    events = await stored(world, check.id)
    assert [type for type, _ in events] == [
        "message.user",
        "turn.status",
        "message.assistant",
        "chart.shown",
        "chart.shown",
        "turn.status",
    ]
    assert events[2][1]["text"].startswith("ריבית הפריים נכון ל-")
    assert [data["series"] for type, data in events if type == "chart.shown"] == ["prime", "cpi"]
    assert world.engine.calls == [("market_series", {"months": 60})]
    assert model.received == []


OFFER_SAMPLE = "קיבלתי הצעה להלוואה מגורם מממן"


async def test_offer_sample_shows_the_form_without_a_model_call(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    await world.checks.set_loan(check.id, LoanRequest("רכב", Decimal(60000)))

    await checks.send_offer_sample(PERSON, check.id, OFFER_SAMPLE)
    await checks.drain()

    events = await stored(world, check.id)
    assert [type for type, _ in events] == [
        "message.user",
        "turn.status",
        "question.asked",
        "turn.status",
    ]
    assert events[2][1] == {
        "question": {"kind": "offer", "lender": None, "tracks": [], "max_term_months": None},
        "lead_in": None,
    }
    assert model.received == []


async def test_the_next_turn_reads_that_the_offer_form_was_shown(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    await world.checks.set_loan(check.id, LoanRequest("רכב", Decimal(60000)))
    await checks.send_offer_sample(PERSON, check.id, OFFER_SAMPLE)
    await checks.drain()

    await checks.send(PERSON, check.id, "קיבלתי הצעה מגורם מממן, הבנק: (1) פריים + 1%")
    await checks.drain()

    said = [message for message in model.received[0] if not isinstance(message, SystemMessage)]
    assert [type(message) for message in said] == [HumanMessage, AIMessage, HumanMessage]
    assert (said[0].content, said[1].content) == (OFFER_SAMPLE, OFFER_FORM_SHOWN)


async def test_an_offer_sample_on_a_check_with_no_loan_reports_a_failed_turn(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)

    await checks.send_offer_sample(PERSON, check.id, OFFER_SAMPLE)
    await checks.drain()

    types = [type for type, _ in await stored(world, check.id)]
    assert types == ["message.user", "turn.status", "turn.failed", "turn.status"]


async def test_the_next_turn_reads_the_market_answer(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    await checks.send_market_sample(PERSON, check.id, MARKET_SAMPLE)
    await checks.drain()

    await checks.send(PERSON, check.id, "ומה היה ב-2022?")
    await checks.drain()

    said = [message for message in model.received[0] if not isinstance(message, SystemMessage)]
    assert [type(message) for message in said] == [HumanMessage, AIMessage, HumanMessage]
    assert said[0].content == MARKET_SAMPLE
    assert str(said[1].content).startswith("ריבית הפריים נכון ל-")


async def test_the_market_sample_costs_no_message_and_keeps_the_send_guards(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)
    for _ in range(TURN_LIMIT + 1):
        await checks.send_market_sample(PERSON, check.id, MARKET_SAMPLE)
        await checks.drain()

    assert (await checks.message_status(PERSON)).left == TURN_LIMIT
    await world.checks.archive(check.id, NOW)
    with pytest.raises(CheckArchivedError):
        await checks.send_market_sample(PERSON, check.id, MARKET_SAMPLE)


METHODS_QUESTION = "הסבר את ההבדל בין שפיצר לבין קרן שווה"


async def test_the_methods_question_gets_the_fixed_answer_with_no_model_call(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)

    await checks.send_methods_question(PERSON, check.id, METHODS_QUESTION)
    await checks.drain()

    events = await stored(world, check.id)
    assert [type for type, _ in events] == [
        "message.user",
        "turn.status",
        "message.assistant",
        "turn.status",
    ]
    assert events[2][1]["text"] == METHODS_ANSWER
    assert world.engine.calls == []
    assert model.received == []
    assert (await checks.message_status(PERSON)).left == TURN_LIMIT

    await checks.send(PERSON, check.id, "ומה עדיף לי?")
    await checks.drain()
    said = [message for message in model.received[0] if not isinstance(message, SystemMessage)]
    assert [message.content for message in said[:2]] == [METHODS_QUESTION, METHODS_ANSWER]


async def test_an_engine_failure_fails_the_market_answer(world: World) -> None:
    world.engine.market_error = EngineError("engine unreachable")
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)

    await checks.send_market_sample(PERSON, check.id, MARKET_SAMPLE)
    await checks.drain()

    assert (await stored(world, check.id))[-2:] == [
        ("turn.failed", {"message": FAILURE_MESSAGE}),
        ("turn.status", {"status": "idle"}),
    ]


SCHEDULE_REQUEST = "אפשר לראות את לוח הסילוקין של בנק (פריים)?"


async def check_with_offer(world: World, checks: CheckRunner) -> Check:
    """A check of 80,000 at 48 months with one prime offer, option-1, and its events cleared."""
    check = await checks.create(PERSON)
    tools = CheckTools(PERSON.id, check.id, world.deps)
    await tools.set_loan(None, "80000")
    world.engine.simulations = [PRIME_SIMULATION]
    await tools.save_offer([PRIME_TRACK], "בנק")
    world.engine.calls.clear()
    return check


async def test_a_schedule_is_shown_from_the_saved_simulation_with_no_model_or_engine_call(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[])
    checks = runner(world, model)
    check = await check_with_offer(world, checks)
    before = len(await stored(world, check.id))

    await checks.send_schedule(PERSON, check.id, SCHEDULE_REQUEST, "option-1")
    await checks.drain()

    events = (await stored(world, check.id))[before:]
    assert [type for type, _ in events] == [
        "message.user",
        "turn.status",
        "schedule.shown",
        "turn.status",
    ]
    shown = events[2][1]
    assert (shown["option_id"], shown["lender"], len(shown["rows"])) == ("option-1", "בנק", 48)
    assert shown["totals"]["payment"] == "90623.31"
    assert model.received == []
    assert world.engine.calls == []
    assert (await checks.message_status(PERSON)).left == TURN_LIMIT


async def test_the_next_turn_reads_that_the_schedule_was_shown(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await check_with_offer(world, checks)
    await checks.send_schedule(PERSON, check.id, SCHEDULE_REQUEST, "option-1")
    await checks.drain()

    await checks.send(PERSON, check.id, "למה התשלום קבוע?")
    await checks.drain()

    said = [message for message in model.received[0] if not isinstance(message, SystemMessage)]
    assert (said[0].content, said[1].content) == (
        SCHEDULE_REQUEST,
        SCHEDULE_SHOWN_NOTE.format(option_id="option-1"),
    )


async def test_a_schedule_of_an_option_the_check_does_not_hold_records_nothing(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await check_with_offer(world, checks)
    before = await stored(world, check.id)

    with pytest.raises(ToolError):
        await checks.send_schedule(PERSON, check.id, SCHEDULE_REQUEST, "option-9")

    assert await stored(world, check.id) == before


async def test_a_schedule_keeps_the_send_guards(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await check_with_offer(world, checks)
    await world.checks.archive(check.id, NOW)

    with pytest.raises(CheckArchivedError):
        await checks.send_schedule(PERSON, check.id, SCHEDULE_REQUEST, "option-1")


CEILING_QUESTION_DATA = {
    "question": {
        "field": "payment_ceiling",
        "offer_clone": False,
        "text": None,
        "choices": None,
    },
    "lead_in": None,
}


async def unchecked_check(world: World, checks: CheckRunner) -> Check:
    """A check with a loan and a recommendation made without a ceiling."""
    check = await checks.create(PERSON)
    await world.checks.set_loan(check.id, LOAN)
    await world.deps.recommendations.save(
        Recommendation(check.id, "option-1", None, "זול יותר", LOAN.amount, None, NOW)
    )
    return check


async def test_a_turn_leaving_a_recommendation_without_a_ceiling_ends_with_its_question(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY), AIMessage(REPLY)])
    checks = runner(world, model)
    check = await unchecked_check(world, checks)

    await checks.send(PERSON, check.id, "שלום")
    await checks.drain()

    events = await stored(world, check.id)
    assert events[-2:] == [
        ("question.asked", CEILING_QUESTION_DATA),
        ("turn.status", {"status": "idle"}),
    ]
    await checks.send(PERSON, check.id, "2,000")
    await checks.drain()
    said = [m for m in model.received[1] if isinstance(m, AIMessage)]
    assert said[-1].content == REPLY
    asked = [e for e in await stored(world, check.id) if e[0] == "question.asked"]
    assert len(asked) == 1


async def test_no_ceiling_question_with_a_ceiling_or_without_a_recommendation(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY), AIMessage(REPLY)]))
    with_ceiling = await unchecked_check(world, checks)
    await world.checks.set_ceiling(with_ceiling.id, Decimal(2000), "stated")
    unrecommended = await checks.create(PERSON)

    for check in (with_ceiling, unrecommended):
        await checks.send(PERSON, check.id, "שלום")
        await checks.drain()
        assert "question.asked" not in [type for type, _ in await stored(world, check.id)]


async def loaded_track_check(
    world: World, checks: CheckRunner, bank_number: str | None = "9"
) -> str:
    """Uploads and confirms, in a new mortgage folder, a statement of one track, which
    MORTGAGE_FIXED_SIMULATION prices; returns the id of the check created for it."""
    track = read_track(
        bank_number=bank_number,
        cpi_linked=True,
        principal_balance="141780.15",
        rate="4.27",
        end_date="2038-10-01",
        monthly_payment=None,
    )
    world.reader.readings.append(read_statement(tracks=[track]))
    world.engine.simulations = [MORTGAGE_FIXED_SIMULATION] * 2
    source = await a_folder(checks)
    await checks.send_statement(PERSON, source.id, b"text")
    await checks.drain()
    await checks.confirm_statement(PERSON, source.id)
    await checks.drain()
    events = await stored(world, source.id)
    (added,) = [data for type, data in events if type == "mortgage_tracks.added"]
    (created,) = added["created"]
    return cast(str, created["check_id"])


async def test_a_loaded_tracks_check_starts_its_conversation_with_the_track_saved(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    loaded = await loaded_track_check(world, checks)

    await checks.send(PERSON, loaded, "כמה נשאר לי לשלם?")
    await checks.drain()

    (option,) = await world.options.list(loaded)
    said = [message for message in model.received[0] if not isinstance(message, SystemMessage)]
    opening, call, result, closing, asked = said
    assert isinstance(opening, HumanMessage)
    assert isinstance(call, AIMessage)
    assert [(c["name"], c["args"]) for c in call.tool_calls] == [
        ("save_offer", {"tracks": option.loan["tracks"], "lender": option.lender})
    ]
    assert isinstance(result, ToolMessage)
    assert result.content == LOADED_TRACK_SAVED
    assert isinstance(closing, AIMessage)
    assert closing.tool_calls == []
    assert asked.content == "כמה נשאר לי לשלם?"


@pytest.mark.parametrize(("bank_number", "name"), [("9", "מסלול 9"), (None, "מסלול 1")])
async def test_a_loaded_tracks_check_opens_with_its_lines_and_a_line_naming_the_track(
    world: World, bank_number: str | None, name: str
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    loaded = await loaded_track_check(world, checks, bank_number)

    await checks.send(PERSON, loaded, "כמה נשאר לי לשלם?")
    await checks.drain()

    said = [message for message in model.received[0] if not isinstance(message, SystemMessage)]
    assert isinstance(said[0], HumanMessage)
    assert said[0].content == (
        f"{name}: ריבית קבועה, צמוד למדד. הריבית 4.27%. יתרת הקרן 141,780.15 ₪. נותרו 144 "
        f"חודשים.\n\n{name} מהמשכנתא הקיימת שלי: 141,780.15 ₪ ל-144 חודשים."
    )


async def test_a_loaded_tracks_check_is_not_asked_for_a_ceiling(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    loaded = await loaded_track_check(world, checks)

    await checks.send(PERSON, loaded, "כמה נשאר לי לשלם?")
    await checks.drain()

    assert (await world.checks.get(PERSON.id, loaded)).payment_ceiling is None
    assert await world.deps.recommendations.latest(loaded) is not None
    assert "question.asked" not in [type for type, _ in await stored(world, loaded)]


async def test_a_loaded_tracks_change_past_its_stated_ceiling_asks_the_ceiling_again(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    loaded = await loaded_track_check(world, checks)
    await world.checks.set_ceiling(loaded, Decimal(1000), "stated")
    await world.store.append(loaded, "ceiling.set", {"payment_ceiling": "1000"})
    await world.store.append(loaded, "term.set", {"term_months": 120})
    await world.store.append(
        loaded, "options.removed", {"option_ids": [], "recommendation_removed": True}
    )

    # The turn recommends the track again, its highest payment above the ceiling of 1,000.
    await checks.send(PERSON, loaded, "מה עכשיו?")
    await checks.drain()

    asked = [data for type, data in await stored(world, loaded) if type == "question.asked"]
    (question,) = [data["question"] for data in asked]
    assert question["field"] == "payment_ceiling"
    assert question["above"]["ceiling"] == "1000"
    assert Decimal(question["above"]["peak_payment"]) > 1000


async def a_folder(checks: CheckRunner) -> Check:
    folder = await checks.create(PERSON)
    await checks.make_folder(PERSON, folder.id)
    return folder


async def recommended_above_the_ceiling(
    world: World, checks: CheckRunner, *, changed: bool
) -> Check:
    """A check whose ceiling of 3,500 its recommendation passes, at a highest payment of 6,636.40;
    changed: the person changed the loan amount of an earlier recommendation first."""
    check = await unchecked_check(world, checks)
    await world.checks.set_ceiling(check.id, Decimal(3500), "stated")
    await world.store.append(check.id, "ceiling.set", {"payment_ceiling": "3500"})
    if changed:
        await world.store.append(check.id, "loan.set", {"amount": "75000"})
        await world.store.append(
            check.id, "options.removed", {"option_ids": [], "recommendation_removed": True}
        )
    preferred = {"figures": {"peak_payment": "6636.40"}}
    await world.store.append(
        check.id,
        "recommendation.presented",
        {"payment_ceiling": "3500", "preferred": preferred},
    )
    return check


async def test_a_loan_change_that_passes_the_ceiling_ends_with_the_ceiling_question_once(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY), AIMessage(REPLY)]))
    check = await recommended_above_the_ceiling(world, checks, changed=True)

    await checks.send(PERSON, check.id, "מה עכשיו?")
    await checks.drain()
    await checks.send(PERSON, check.id, "ומה עוד?")
    await checks.drain()

    asked = [data for type, data in await stored(world, check.id) if type == "question.asked"]
    above = {"ceiling": "3500", "peak_payment": "6637"}
    assert asked == [
        {"question": {**CEILING_QUESTION_DATA["question"], "above": above}, "lead_in": None}
    ]


async def test_a_recommendation_above_the_ceiling_without_a_loan_change_asks_nothing(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY)]))
    check = await recommended_above_the_ceiling(world, checks, changed=False)

    await checks.send(PERSON, check.id, "מה עכשיו?")
    await checks.drain()

    assert "question.asked" not in [type for type, _ in await stored(world, check.id)]


async def open_offer_under_the_ceiling(world: World, checks: CheckRunner) -> Check:
    """A check of 80,000 at 48 months with a ceiling of 3,000 and one offer that leaves its term
    open up to 84 months; the engine's search finds it fits the ceiling at 24 months too."""
    check = await checks.create(PERSON)
    tools = CheckTools(PERSON.id, check.id, world.deps)
    await tools.set_loan(None, "80000")
    await tools.set_ceiling("3000")
    await tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION]
    await tools.save_offer([PRIME_TRACK], "בנק", max_term_months=84)
    # The recommendation's shorter term, the runner's, and the card's examples and shorter term.
    world.engine.simulations = [PRIME_SIMULATION] * 5
    return check


def term_cards(events: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    return [
        data["question"]
        for type, data in events
        if type == "question.asked" and data["question"].get("kind") == "term"
    ]


async def test_a_recommendation_with_room_under_the_ceiling_ends_with_the_shorter_term_card(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY), AIMessage(REPLY)])
    checks = runner(world, model)
    check = await open_offer_under_the_ceiling(world, checks)

    await checks.send(PERSON, check.id, "מה כדאי?")
    await checks.drain()

    events = await stored(world, check.id)
    types = [type for type, _ in events[-3:]]
    assert types == ["message.assistant", "question.asked", "turn.status"]
    (card,) = term_cards(events)
    assert (card["term_months"], card["basis"]["kind"]) == (24, "shorter")
    await checks.send(PERSON, check.id, "אישור: 24 חודשים")
    await checks.drain()
    said = [m for m in model.received[-1] if isinstance(m, AIMessage)]
    assert said[-1].content == SHORTER_TERM_OFFERED.format(term_months=24)


async def test_a_recommended_offer_above_the_ceiling_ends_with_its_longer_terms_card_once(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY), AIMessage(REPLY)])
    checks = runner(world, model)
    check = await open_offer_under_the_ceiling(world, checks)
    # The ceiling drops below the offer's payment of 1,887.99, and the offer fits it from 54
    # months, one of the two terms the card prices beyond the check's 48.
    await CheckTools(PERSON.id, check.id, world.deps).set_ceiling("1500")
    world.engine.offer_terms = OfferTerm(term_months=54, comfortable=True)

    await checks.send(PERSON, check.id, "מה כדאי?")
    await checks.drain()
    await checks.send(PERSON, check.id, "ומה עוד?")
    await checks.drain()

    asked = [
        data["question"] for type, data in await stored(world, check.id) if type == "question.asked"
    ]
    (card,) = [question for question in asked if question.get("kind") == "terms"]
    assert (card["direction"], card["lender"]) == ("longer", "בנק")
    assert [row["term_months"] for row in card["rows"]] == [48, 54, 60]
    said = [m for m in model.received[-1] if isinstance(m, AIMessage)]
    assert LONGER_TERMS_OFFERED in [m.content for m in said]


async def test_a_whole_balloons_terms_card_leaves_the_longer_terms_of_another_offer_due(
    world: World,
) -> None:
    """Its first row is its shortest year, so it says nothing of an offer at that term."""
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY)]))
    check = await open_offer_under_the_ceiling(world, checks)
    await CheckTools(PERSON.id, check.id, world.deps).set_ceiling("1500")
    world.engine.offer_terms = OfferTerm(term_months=54, comfortable=True)
    balloon_card = {
        "kind": "terms",
        "direction": "longer",
        "lender": "בנק",
        "balloon": {"current_term_months": 60},
        "rows": [{"term_months": 48}, {"term_months": 60}],
    }
    await world.store.append(
        check.id, "question.asked", {"question": balloon_card, "lead_in": None}
    )

    await checks.send(PERSON, check.id, "מה כדאי?")
    await checks.drain()

    (*_, last) = [
        data["question"] for type, data in await stored(world, check.id) if type == "question.asked"
    ]
    assert [row["term_months"] for row in last["rows"]] == [48, 54, 60]


async def test_a_term_a_card_already_offered_is_not_offered_again(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY), AIMessage(REPLY)])
    checks = runner(world, model)
    check = await open_offer_under_the_ceiling(world, checks)
    await checks.send(PERSON, check.id, "מה כדאי?")
    await checks.drain()
    world.engine.simulations = [PRIME_SIMULATION] * 2
    # Withdrawn, so the next turn recommends again and the card's term comes up again.
    await world.deps.recommendations.remove(check.id)

    await checks.send(PERSON, check.id, "נשאר עם 48 חודשים")
    await checks.drain()

    events = await stored(world, check.id)
    assert len(term_cards(events)) == 1
    assert events[-2][0] == "message.assistant"


def read_avis_offer() -> AIMessage:
    """The model's call reading Avis's 969 a month, which states no rate and no type."""
    args = {"lender": "אוויס", "amount": "45000", "term_months": 60, "monthly_payment": "969"}
    return AIMessage(
        content="",
        tool_calls=[{"name": "read_offer", "args": args, "id": "call-read", "type": "tool_call"}],
    )


@pytest.mark.parametrize("unrecognized", [False, True])
async def test_a_turn_ending_on_an_offers_reading_asks_no_ceiling(
    world: World, unrecognized: bool
) -> None:
    if unrecognized:
        world.engine.readings = readings_of(payment_rate="10.58")
    checks = runner(world, ScriptedChatModel(replies=[read_avis_offer(), AIMessage("never")]))
    check = await unchecked_check(world, checks)

    await checks.send(PERSON, check.id, "אוויס: 45,000 ₪ ל-60 חודשים, 969 ₪ בחודש")
    await checks.drain()

    types = [type for type, _ in await stored(world, check.id)]
    reading = "offer.unrecognized" if unrecognized else "offer.awaiting"
    assert types[-2:] == [reading, "turn.status"]
    assert "question.asked" not in types


async def test_a_turn_ending_with_the_models_question_is_left_alone(world: World) -> None:
    asks = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "ask",
                "args": {"question": {"field": "net_fixed_income"}, "lead_in": None},
                "id": "call-ask",
                "type": "tool_call",
            }
        ],
    )
    checks = runner(world, ScriptedChatModel(replies=[asks]))
    check = await unchecked_check(world, checks)

    await checks.send(PERSON, check.id, "שלום")
    await checks.drain()

    asked = [data for type, data in await stored(world, check.id) if type == "question.asked"]
    assert [question["question"]["field"] for question in asked] == ["net_fixed_income"]


OPENING = "רכב: הלוואה בסך 45,000 ₪"


async def test_a_ceiling_on_the_term_card_settles_the_term_and_shows_the_offer_form(
    world: World,
) -> None:
    """The ceiling decides the term with no second confirmation: the card for it is shown and its
    term saved, then the offer form follows, as after any confirmed term, with no model call."""
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    await checks.send_opening(PERSON, check.id, OPENING, "רכב", Decimal(60000), mortgage=False)
    await checks.drain()
    opened = len(await stored(world, check.id))
    world.engine.comfortable_terms = 72
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]

    await checks.send_term_ceiling(PERSON, check.id, "החזר חודשי מרבי: 1,000 ₪", Decimal(1000))
    await checks.drain()

    saved = await world.checks.get(PERSON.id, check.id)
    assert (saved.payment_ceiling, saved.ceiling_source) == (Decimal(1000), "stated")
    assert saved.term_months == 72
    events = (await stored(world, check.id))[opened:]
    assert [type for type, _ in events] == [
        "message.user",
        "turn.status",
        "ceiling.set",
        "question.asked",
        "term.set",
        "question.asked",
        "turn.status",
    ]
    card = events[3][1]["question"]
    assert (card["kind"], card["term_months"], card["basis"]["kind"]) == ("term", 72, "ceiling")
    assert events[5][1]["question"]["kind"] == "offer"
    assert model.received == []

    await checks.send(PERSON, check.id, "מקס, פריים פלוס 1.5")
    await checks.drain()
    said = [m for m in model.received[0] if isinstance(m, HumanMessage | AIMessage)]
    assert [str(m.content) for m in said][-3:-1] == [
        "החזר חודשי מרבי: 1,000 ₪",
        TERM_CONFIRMED_FOR_CEILING.format(term_months=72),
    ]


async def test_a_ceiling_on_the_term_card_of_a_check_with_options_runs_a_model_turn(
    world: World,
) -> None:
    """The options are priced again at the term the ceiling decides, so the model recommends on
    them, as after a confirmed term."""
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await recommended_check(world, checks)
    world.engine.comfortable_terms = 72
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION, PRIME_SIMULATION]

    await checks.send_term_ceiling(PERSON, check.id, "החזר חודשי מרבי: 2,000 ₪", Decimal(2000))
    await checks.drain()

    saved = await world.checks.get(PERSON.id, check.id)
    assert (saved.payment_ceiling, saved.term_months) == (Decimal(2000), 72)
    said = [m for m in model.received[0] if isinstance(m, HumanMessage)]
    assert str(said[-1].content) == "החזר חודשי מרבי: 2,000 ₪"


async def test_a_ceiling_on_the_term_card_that_drops_the_last_offer_runs_a_model_turn(
    world: World,
) -> None:
    """The offer is held as the ceiling is sent, and its grace period reaches the ceiling's term."""
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    world.engine.pricing = lambda loan: PRIME_SIMULATION
    tools = CheckTools(PERSON.id, check.id, world.deps)
    await tools.set_loan("רכב", "80000")
    await tools.set_term(48)
    await tools.save_offer([{**PRIME_TRACK, "grace_months": 12}], "Bank", max_term_months=60)
    world.engine.comfortable_terms = 12

    await checks.send_term_ceiling(PERSON, check.id, "החזר חודשי מרבי: 9,000 ₪", Decimal(9000))
    await checks.drain()

    (dropped,) = [data for type, data in await stored(world, check.id) if type == "offer.dropped"]
    assert (dropped["lender"], dropped["grace_months"], dropped["term_months"]) == ("Bank", 12, 12)
    state = "\n".join(str(m.content) for m in model.received[0] if isinstance(m, SystemMessage))
    assert "\noffers: none\n" in state
    assert "\nawaiting_offers: none\n" in state


async def test_the_opening_card_saves_the_loan_and_shows_the_term_card_with_no_model_call(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]

    await checks.send_opening(PERSON, check.id, OPENING, "רכב", Decimal(45000), mortgage=False)
    await checks.drain()

    saved = await world.checks.get(PERSON.id, check.id)
    assert loan_of(saved) == LoanRequest("רכב", Decimal(45000))
    events = await stored(world, check.id)
    assert [type for type, _ in events] == [
        "loan.set",
        "message.user",
        "turn.status",
        "question.asked",
        "turn.status",
    ]
    assert events[0][1] == {"purpose": "רכב", "amount": "45000", "mortgage": False}
    assert events[1][1] == {"text": OPENING}
    assert (events[2][1], events[4][1]) == ({"status": "running"}, {"status": "idle"})
    assert events[3][1]["question"]["kind"] == "term"
    assert events[3][1]["question"]["basis"]["kind"] == "first_payment_target"
    assert model.received == []

    await checks.send(PERSON, check.id, "אישור: 60 חודשים")
    await checks.drain()
    said = [message for message in model.received[0] if not isinstance(message, SystemMessage)]
    assert [type(message) for message in said] == [HumanMessage, AIMessage, HumanMessage]
    assert (said[0].content, said[1].content) == (OPENING, OPENING_CARD_ANSWERED)


async def test_a_refused_opening_records_nothing(world: World) -> None:
    world.engine.suggest_error = EngineError("principal below 10000")
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)

    with pytest.raises(ToolError, match="principal below 10000"):
        await checks.send_opening(PERSON, check.id, OPENING, "רכב", Decimal(500), mortgage=False)
    await checks.drain()

    assert loan_of(await world.checks.get(PERSON.id, check.id)) is None
    assert await stored(world, check.id) == []


async def test_an_opening_on_a_check_that_has_a_loan_is_refused(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)
    await world.checks.set_loan(check.id, LOAN)

    with pytest.raises(ToolError, match="already"):
        await checks.send_opening(PERSON, check.id, OPENING, "רכב", Decimal(45000), mortgage=False)

    assert loan_of(await world.checks.get(PERSON.id, check.id)) == LOAN
    assert await stored(world, check.id) == []


ROLLING_LINE = (
    "אני רוצה הלוואה מתגלגלת: רכב ב-150,000 ₪, הון עצמי 50,000 ₪, ל-4 שנים, שווי במכירה 90,000 ₪."
)
ROLLING_REPLY = (
    "בניתי תכנית של שתי הלוואות ל-48 חודשים, רגילה ובלון, שבסופה נשארים בידך 50,000 ₪, "
    "בדיוק ההון העצמי איתו התחלת. בכרטיס מופיע מה לבקש מהגורמים המממנים."
)
ROLLING_AMOUNTS = (Decimal(150000), Decimal("50000.00"), 4, Decimal(90000))


async def test_a_rolling_plan_is_answered_with_two_examples_and_a_fixed_reply(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]

    await checks.send_rolling(PERSON, check.id, ROLLING_LINE, *ROLLING_AMOUNTS, "רכב")
    await checks.drain()

    saved = await world.checks.get(PERSON.id, check.id)
    assert isinstance(saved, RollingCheck)
    assert saved.plan == RollingPlan(Decimal(150000), Decimal(50000), Decimal(90000), 48)
    assert saved.purpose == "רכב"
    events = await stored(world, check.id)
    assert [type for type, _ in events] == [
        "rolling.set",
        "option.saved",
        "option.saved",
        "message.user",
        "turn.status",
        "message.assistant",
        "turn.status",
    ]
    assert events[3][1] == {"text": ROLLING_LINE}
    assert [data["source"] for _, data in events[1:3]] == ["example", "example"]
    assert events[5][1]["text"] == ROLLING_REPLY
    assert events[6][1] == {"status": "idle"}
    assert model.received == []
    state = await checks._graph.aget_state(check_config(PERSON.id, check.id))
    said = state.values["messages"]
    assert [type(message) for message in said] == [HumanMessage, AIMessage]
    assert said[1].content == f"{ROLLING_CARD_ANSWERED}\n\n{ROLLING_REPLY}"
    assert said[1].id == events[5][1]["message_id"]


def priced_for_a_part(loan: Mapping[str, object]) -> Simulation:
    """The captured price, with the sum due at the end of a balloon."""
    (track,) = cast(list[Mapping[str, object]], loan["tracks"])
    due = Decimal(str(track["balloon_amount"])) if track["method"] == "balloon" else None
    return replace(PRIME_SIMULATION, figures=replace(PRIME_SIMULATION.figures, balloon_due=due))


ROLLING_TRACK = {"rate_kind": "fixed", "rate": "5.0", "cpi_linked": False}


async def rolling_check(world: World, checks: CheckRunner, purpose: str | None = None) -> Check:
    check = await checks.create(PERSON)
    world.engine.pricing = priced_for_a_part
    await checks.send_rolling(PERSON, check.id, ROLLING_LINE, *ROLLING_AMOUNTS, purpose)
    await checks.drain()
    return check


async def types_after(world: World, check: Check, start: int) -> list[str]:
    return [type for type, _ in (await stored(world, check.id))[start:]]


async def test_a_rolling_form_offer_is_recommended_then_the_ceiling_is_asked_once(
    world: World,
) -> None:
    model = ScriptedChatModel(
        replies=[AIMessage("ההמלצה שלי: בנק עבור החלק הרגיל"), AIMessage(REPLY)]
    )
    checks = runner(world, model)
    check = await rolling_check(world, checks)
    start = len(await stored(world, check.id))

    await checks.send_offer(PERSON, check.id, OFFER_LINE, "בנק", [ROLLING_TRACK], 48, "spitzer", 0)
    await checks.drain()

    assert await types_after(world, check, start) == [
        "message.user",
        "option.saved",
        "examples.removed",
        "message.counted",
        "turn.status",
        "rolling.recommended",
        "message.assistant",
        "question.asked",
        "turn.status",
    ]
    assert (await stored(world, check.id))[-2][1] == CEILING_QUESTION_DATA
    assert [call["name"] for call in model.received[0][-2].tool_calls] == [RECOMMEND]

    start = len(await stored(world, check.id))
    await checks.send_offer(PERSON, check.id, OFFER_LINE, "גוף", [ROLLING_TRACK], 48, "balloon", 0)
    await checks.drain()

    types = await types_after(world, check, start)
    assert "rolling.recommended" in types
    assert "question.asked" not in types


async def test_a_typed_balloon_is_saved_only_once_the_person_confirms_its_card(
    world: World,
) -> None:
    world.engine.readings = readings_of(
        reading("fixed_unlinked", "6", "200.00", "6", "40000", 48, interest_only=True),
        reading("prime_margin", "1.25", "200.00", "6", "40000", 48, interest_only=True),
        payment_rate="6",
    )
    typed = {"part": "balloon", "lender": "גוף", "monthly_payment": "200"}
    call = {"name": "read_offer", "args": typed, "id": "call-read", "type": "tool_call"}
    checks = runner(world, ScriptedChatModel(replies=[AIMessage("", tool_calls=[call])]))
    check = await rolling_check(world, checks)

    await checks.send(PERSON, check.id, "גוף מציע בלון בהחזר של 200 בחודש")
    await checks.drain()

    (offer,) = await world.deps.awaiting.list(check.id)
    assert not any(o.source == "offer" for o in await world.deps.options.list(check.id))

    await checks.confirm_reading(PERSON, check.id, offer.id, "fixed_unlinked")

    (saved,) = [o for o in await world.deps.options.list(check.id) if o.source == "offer"]
    assert (saved.id, part_of(saved), saved.lender) == (offer.id, "balloon", "גוף")
    assert await world.deps.awaiting.list(check.id) == []


async def test_a_rolling_offer_that_waits_is_recommended_beside_and_so_is_its_lenders_answer(
    world: World,
) -> None:
    checks = runner(
        world,
        ScriptedChatModel(replies=[AIMessage(REPLY)] * 3),
        turn_limit_overrides={PERSON.email: 3},
    )
    check = await rolling_check(world, checks)
    await checks.send_offer(PERSON, check.id, OFFER_LINE, "בנק", [ROLLING_TRACK], 48, "spitzer", 0)
    await checks.drain()
    recommendations = world.deps.rolling_recommendations

    await checks.send_offer(PERSON, check.id, OFFER_LINE, "גוף", [ROLLING_TRACK], 36, "balloon", 0)
    await checks.drain()

    beside = await recommendations.latest(check.id)
    assert beside is not None and beside.example_parts == ("balloon",)
    (offer,) = await world.deps.awaiting.list(check.id)

    await checks.answer_amount(PERSON, check.id, offer.id, True, None)
    await checks.send(PERSON, check.id, "כן, באותם תנאים")
    await checks.drain()

    answered = await recommendations.latest(check.id)
    assert answered is not None
    assert (answered.balloon.preferred, answered.example_parts) == (offer.id, ())


async def test_a_rolling_turn_that_ends_on_an_offers_card_recommends_and_asks_no_ceiling(
    world: World,
) -> None:
    """An offer saved by the model that waits for its lender ends the turn with no further model
    call; the stand-in tool saves it as the model's own tool does."""

    async def hold_offer() -> str:
        """Holds a balloon offer of a smaller amount."""
        track = {
            "principal": "30000",
            "term_months": 48,
            "rate_kind": "fixed",
            "annual_rate": "6.0",
            "cpi_linked": False,
            "method": "balloon",
            "balloon_amount": "30000",
        }
        return await RollingTools(PERSON.id, check.id, world.deps).save_offer([track], "גוף")

    call = {"name": "hold_offer", "args": {}, "id": "call-hold", "type": "tool_call"}
    model = ScriptedChatModel(replies=[AIMessage("", tool_calls=[call])])
    checks = runner(world, model, engine_tools=[StructuredTool.from_function(coroutine=hold_offer)])
    check = await rolling_check(world, checks)
    await RollingTools(PERSON.id, check.id, world.deps).save_form_offer(
        "בנק", [ROLLING_TRACK], 48, "spitzer", 0
    )

    await checks.send(PERSON, check.id, "קיבלתי הצעה לבלון של 30,000")
    await checks.drain()

    types = [type for type, _ in await stored(world, check.id)]
    assert types.index("offer.awaiting") < max(
        i for i, type in enumerate(types) if type == "rolling.recommended"
    )
    assert types[-1] == "turn.status"
    assert "turn.failed" not in types
    assert "question.asked" not in types
    assert await world.deps.rolling_recommendations.latest(check.id) is not None


async def test_a_rolling_check_with_a_ceiling_gets_none_of_a_loans_follow_ups(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY)]))
    check = await rolling_check(world, checks)
    await RollingTools(PERSON.id, check.id, world.deps).set_ceiling("500")

    await checks.send_offer(PERSON, check.id, OFFER_LINE, "בנק", [ROLLING_TRACK], 84, "spitzer", 0)
    await checks.drain()

    types = [type for type, _ in await stored(world, check.id)]
    assert "rolling.recommended" in types
    assert "question.asked" not in types


async def test_a_rolling_turn_that_showed_a_scenario_ends_with_the_next_scenario_form(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[shows_scenario(cpi_per_year="5"), AIMessage("סיכום")])
    checks = runner(world, model)
    check = await rolling_check(world, checks)
    world.engine.scenarios = on_scenario("5", "0") * 2

    await checks.send(PERSON, check.id, "ואם המדד יעלה 5% בשנה?")
    await checks.drain()

    asked = [data for type, data in await stored(world, check.id) if type == "question.asked"]
    assert [data["question"] for data in asked] == [{"kind": "scenario", "movement": "prime"}]


async def test_a_rolling_plan_on_a_check_of_any_kind_is_refused(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    with_loan, folder, rolling = [await checks.create(PERSON) for _ in range(3)]
    await world.checks.set_loan(with_loan.id, LOAN)
    await world.checks.set_folder(folder.id)
    plan = RollingPlan(Decimal(150000), Decimal(50000), Decimal(90000), 48)
    await world.checks.set_rolling(rolling.id, plan, None)

    for check in (with_loan, folder, rolling):
        before = await world.checks.get(PERSON.id, check.id)
        with pytest.raises(CheckNotFreshError):
            await checks.send_rolling(PERSON, check.id, ROLLING_LINE, *ROLLING_AMOUNTS, None)
        assert await world.checks.get(PERSON.id, check.id) == before
        assert await stored(world, check.id) == []


CHAT_LINE = "אני רוצה לבנות הלוואה מתגלגלת יחד בצ'אט."


async def collecting_check(checks: CheckRunner) -> Check:
    check = await checks.create(PERSON)
    await checks.send_rolling_chat(PERSON, check.id, CHAT_LINE)
    await checks.drain()
    return check


def opens_the_plan(purpose: str | None = None) -> AIMessage:
    price, own_capital, years, sale_price = ROLLING_AMOUNTS
    figures = {
        "price": str(price),
        "own_capital": str(own_capital),
        "years": years,
        "sale_price": str(sale_price),
        "purpose": purpose,
    }
    call = {"name": "open_rolling_plan", "args": figures, "id": "call-open", "type": "tool_call"}
    return AIMessage("", tool_calls=[call])


async def test_a_rolling_plan_built_in_the_chat_starts_with_a_fixed_question_and_no_model_call(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[])
    checks = runner(world, model)

    check = await collecting_check(checks)

    events = await stored(world, check.id)
    assert [type for type, _ in events] == [
        "rolling.collecting",
        "message.user",
        "turn.status",
        "message.assistant",
        "turn.status",
    ]
    assert events[3][1]["text"] == ROLLING_CHAT_STARTED
    assert model.received == []
    assert (await checks.message_status(PERSON)).left == TURN_LIMIT


@pytest.mark.parametrize("goal", [None, "רכב משפחתי"])
async def test_the_chat_and_the_card_open_equal_rolling_checks(
    world: World, goal: str | None
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[opens_the_plan(goal)]))
    by_card = await rolling_check(world, checks, goal)
    by_chat = await collecting_check(checks)
    asked = len(await stored(world, by_chat.id))

    await checks.send(PERSON, by_chat.id, "150 אלף, יש לי 50, 4 שנים, 90 אלף")
    await checks.drain()

    def of_the_plan(events: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, dict[str, Any]]]:
        """The events but those of the line that told the figures, whose place and count are the
        route's, without the ids each check's records have of their own."""
        route = {"message.user", "message.counted", "turn.status"}
        ids = {"option_id", "message_id"}
        return [
            (type, {key: value for key, value in data.items() if key not in ids})
            for type, data in events
            if type not in route
        ]

    card_events = of_the_plan(await stored(world, by_card.id))
    assert [type for type, _ in card_events] == [
        "rolling.set",
        "option.saved",
        "option.saved",
        "message.assistant",
    ]
    assert of_the_plan((await stored(world, by_chat.id))[asked:]) == card_events
    opened = [await world.checks.get(PERSON.id, check.id) for check in (by_card, by_chat)]
    assert all(isinstance(check, RollingCheck) and check.purpose == goal for check in opened)
    assert replace(opened[0], id=by_chat.id, created_at=opened[1].created_at) == opened[1]

    said = (await checks._graph.aget_state(check_config(PERSON.id, by_chat.id))).values["messages"]
    assert said[-1].content == ROLLING_REPLY
    assert (await checks.message_status(PERSON)).left == TURN_LIMIT - 1


async def test_a_yes_to_a_regular_loan_opens_it_as_a_new_checks_chat_does(world: World) -> None:
    def called(name: str, **args: object) -> AIMessage:
        call = {"name": name, "args": args, "id": f"call-{name}", "type": "tool_call"}
        return AIMessage("", tool_calls=[call])

    opens_the_loan = [called("set_loan", amount="100000", purpose="רכב"), called("ask_term")]
    checks = runner(world, ScriptedChatModel(replies=opens_the_loan * 2))
    world.engine.pricing = priced_for_a_part
    new = await checks.create(PERSON)
    by_plan = await collecting_check(checks)
    asked = len(await stored(world, by_plan.id))

    for check, text in ((new, "הלוואה של 100,000 לרכב"), (by_plan, "כן")):
        await checks.send(PERSON, check.id, text)
        await checks.drain()

    def without_ids(events: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, dict[str, Any]]]:
        own = {"message_id", "question_id", "text"}
        return [(type, {k: v for k, v in data.items() if k not in own}) for type, data in events]

    opened = without_ids(await stored(world, new.id))
    assert [type for type, _ in opened if type in ("loan.set", "question.asked")] == [
        "loan.set",
        "question.asked",
    ]
    assert without_ids((await stored(world, by_plan.id))[asked:]) == opened


async def test_a_later_turn_of_a_plan_opened_in_the_chat_repeats_no_opening_reply(
    world: World,
) -> None:
    change = {
        "name": "set_rolling_plan",
        "args": {"sale_price": "80000"},
        "id": "call-change",
        "type": "tool_call",
    }
    replies = [opens_the_plan(), AIMessage("", tool_calls=[change]), AIMessage("עדכנתי")]
    checks = runner(world, ScriptedChatModel(replies=replies))
    world.engine.pricing = priced_for_a_part
    check = await collecting_check(checks)
    for text in ("150 אלף, 50 אלף, 4 שנים, 90 אלף", "הרכב יימכר ב-80 אלף"):
        await checks.send(PERSON, check.id, text)
        await checks.drain()

    events = await stored(world, check.id)
    assert [type for type, _ in events].count("rolling.set") == 2
    said = [data["text"] for type, data in events if type == "message.assistant"]
    assert said == [ROLLING_CHAT_STARTED, ROLLING_REPLY, "עדכנתי"]


async def test_the_opening_card_still_makes_a_collecting_check_any_type(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    world.engine.pricing = priced_for_a_part
    loan, rolling, folder = [await collecting_check(checks) for _ in range(3)]

    await checks.send_opening(PERSON, loan.id, OPENING, None, Decimal(45000), mortgage=False)
    await checks.send_rolling(PERSON, rolling.id, ROLLING_LINE, *ROLLING_AMOUNTS, None)
    await checks.drain()
    await checks.make_folder(PERSON, folder.id)

    assert loan_of(await world.checks.get(PERSON.id, loan.id)) is not None
    assert isinstance(await world.checks.get(PERSON.id, rolling.id), RollingCheck)
    assert is_folder(await world.checks.get(PERSON.id, folder.id))


async def test_a_statement_is_taken_while_a_plan_is_built_in_the_chat(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage("כמה עולה הרכב המתוכנן לרכישה?")]))
    check = await collecting_check(checks)
    await checks.send(PERSON, check.id, "שלום")
    await checks.drain()
    expect_sample_statement(world)

    await checks.send_statement(PERSON, check.id, b"text")
    await checks.drain()

    assert is_folder(await world.checks.get(PERSON.id, check.id))
    assert "statement.read" in [type for type, _ in await stored(world, check.id)]


async def test_a_plan_is_not_built_in_the_chat_of_a_check_that_is_no_longer_new(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage("שלום")]))
    with_loan, folder, spoken = [await checks.create(PERSON) for _ in range(3)]
    await world.checks.set_loan(with_loan.id, LOAN)
    await world.checks.set_folder(folder.id)
    await checks.send(PERSON, spoken.id, "שלום")
    await checks.drain()
    collecting = await collecting_check(checks)

    for check in (with_loan, folder, spoken, collecting):
        before = await stored(world, check.id)
        with pytest.raises(CheckNotFreshError):
            await checks.send_rolling_chat(PERSON, check.id, CHAT_LINE)
        assert await stored(world, check.id) == before


async def test_a_new_check_becomes_a_mortgage_folder(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)

    await checks.make_folder(PERSON, check.id)

    assert is_folder(await world.checks.get(PERSON.id, check.id))
    assert (await stored(world, check.id))[-1] == ("mortgage.folder", {})


async def test_a_check_with_finances_and_no_message_may_become_a_folder(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)
    await checks.save_finances(PERSON, check.id, {"net_fixed_income": "8000"})

    await checks.make_folder(PERSON, check.id)

    assert is_folder(await world.checks.get(PERSON.id, check.id))


async def test_a_check_with_a_loan_or_a_message_does_not_become_a_folder(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    with_loan = await checks.create(PERSON)
    await world.checks.set_loan(with_loan.id, LOAN)
    with_message = await checks.create(PERSON)
    await checks.send_unanswered(PERSON, with_message.id, "שלום")
    await checks.drain()

    for check in (with_loan, with_message):
        before = await stored(world, check.id)
        with pytest.raises(CheckNotFreshError):
            await checks.make_folder(PERSON, check.id)
        assert not is_folder(await world.checks.get(PERSON.id, check.id))
        assert await stored(world, check.id) == before


async def test_a_folder_is_not_made_a_folder_again(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)
    await checks.make_folder(PERSON, check.id)

    with pytest.raises(CheckNotFreshError):
        await checks.make_folder(PERSON, check.id)

    assert await stored(world, check.id) == [("mortgage.folder", {})]


async def test_a_folder_is_not_made_of_an_archived_or_another_persons_check(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    archived = await checks.create(PERSON)
    await world.checks.archive(archived.id, NOW)
    omers = await checks.create(OTHER_PERSON)

    with pytest.raises(CheckArchivedError):
        await checks.make_folder(PERSON, archived.id)
    with pytest.raises(CheckNotFoundError):
        await checks.make_folder(PERSON, omers.id)
    assert await stored(world, archived.id) == []
    assert await stored(world, omers.id) == []


async def test_an_opening_on_a_folder_is_refused(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)
    await checks.make_folder(PERSON, check.id)
    before = await stored(world, check.id)

    with pytest.raises(FolderHoldsNoLoanError):
        await checks.send_opening(PERSON, check.id, OPENING, "רכב", Decimal(45000), mortgage=True)

    assert loan_of(await world.checks.get(PERSON.id, check.id)) is None
    assert await stored(world, check.id) == before


async def test_a_folder_is_copied_as_a_folder(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    source = await checks.create(PERSON)
    await checks.make_folder(PERSON, source.id)

    clone = await checks.clone(PERSON, source.id)

    assert is_folder(clone)
    assert is_folder(await world.checks.get(PERSON.id, clone.id))


OFFER_LINE = "קיבלתי הצעה. הגורם המממן: בנק. (1) פריים פלוס 1.5%, לא צמוד למדד."
FORM_TRACK = {"rate_kind": "prime", "rate": "1.5", "cpi_linked": False}


async def test_an_offer_from_the_form_is_saved_before_the_turn_and_never_read_by_the_model(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    tools = CheckTools(PERSON.id, check.id, world.deps)
    await tools.set_loan(None, "80000")
    await tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION] * 6

    await checks.send_offer(PERSON, check.id, OFFER_LINE, "בנק", [FORM_TRACK], 84, "spitzer", 0)
    await checks.drain()

    (option,) = await world.options.list(check.id)
    assert (option.loan, option.lender, option.max_term_months) == (
        {"tracks": [PRIME_TRACK]},
        "בנק",
        84,
    )
    types = [type for type, _ in await stored(world, check.id)]
    assert types.index("message.user") < types.index("option.saved") < types.index("turn.status")
    assert model.tool_choices == [None]
    person, saving, saved, recommending, recommended = model.received[0][-5:]
    assert isinstance(person, HumanMessage) and person.content == OFFER_LINE
    assert isinstance(saving, AIMessage) and isinstance(saved, ToolMessage)
    (call,) = saving.tool_calls
    assert (call["name"], call["args"]["tracks"], call["args"]["lender"]) == (
        "save_offer",
        [{**PRIME_TRACK, "term_months": 84}],
        "בנק",
    )
    assert saved.tool_call_id == call["id"]
    assert "track 1" in str(saved.content)
    assert [call["name"] for call in recommending.tool_calls] == [RECOMMEND]
    assert "preferred_option_id: option-1" in str(recommended.content)


async def test_the_card_of_a_form_offer_that_waits_for_its_lender_follows_the_persons_message(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY)]))
    check = await checks.create(PERSON)
    tools = CheckTools(PERSON.id, check.id, world.deps)
    await tools.set_loan(None, "80000")
    await tools.set_term(84)
    world.engine.simulations = [PRIME_SIMULATION] * 6

    await checks.send_offer(PERSON, check.id, OFFER_LINE, "בנק", [FORM_TRACK], 60, "spitzer", 0)
    await checks.drain()

    types = [type for type, _ in await stored(world, check.id)]
    assert types.index("message.user") < types.index("offer.awaiting")


async def test_an_offer_from_the_form_is_saved_with_the_repayment_method_the_form_asked_for(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY)]))
    check = await checks.create(PERSON)
    tools = CheckTools(PERSON.id, check.id, world.deps)
    await tools.set_loan(None, "80000")
    await tools.set_term(48)
    world.engine.simulations = [PRIME_SIMULATION] * 6

    await checks.send_offer(
        PERSON, check.id, OFFER_LINE, "בנק", [FORM_TRACK], 84, "equal_principal", 0
    )
    await checks.drain()

    (option,) = await world.options.list(check.id)
    assert option.loan == {"tracks": [{**PRIME_TRACK, "method": "equal_principal"}]}


async def test_an_offer_from_the_form_before_a_loan_is_refused_and_records_nothing(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)
    before = await stored(world, check.id)

    with pytest.raises(ToolError, match="loan"):
        await checks.send_offer(PERSON, check.id, OFFER_LINE, "בנק", [FORM_TRACK], 84, "spitzer", 0)

    assert await world.options.list(check.id) == []
    assert await stored(world, check.id) == before


TERM_CONFIRMED = "אישור: 60 חודשים"


async def opened_check(world: World, checks: CheckRunner) -> tuple[Check, int]:
    """A check whose opening card was answered, so its last question is the term card, and the
    number of events it holds."""
    check = await checks.create(PERSON)
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    await checks.send_opening(PERSON, check.id, OPENING, "רכב", Decimal(60000), mortgage=False)
    await checks.drain()
    return check, len(await stored(world, check.id))


async def card_term(world: World, check_id: str) -> int:
    """The term the check's term card shows."""
    (card,) = [data for type, data in await stored(world, check_id) if type == "question.asked"]
    return cast(int, card["question"]["term_months"])


async def test_a_confirmed_term_with_no_option_opens_the_offer_form_with_no_model_call(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check, opened = await opened_check(world, checks)
    await world.checks.set_term(check.id, await card_term(world, check.id))

    await checks.send_term_confirmation(PERSON, check.id, TERM_CONFIRMED)
    await checks.drain()

    events = (await stored(world, check.id))[opened:]
    assert [type for type, _ in events] == [
        "message.user",
        "turn.status",
        "question.asked",
        "turn.status",
    ]
    question = events[2][1]["question"]
    assert (question["kind"], question["lender"], question["tracks"]) == ("offer", None, [])
    assert model.received == []


async def test_a_typed_term_with_no_option_shows_its_card_before_the_offer_form(
    world: World,
) -> None:
    """A term the term card did not show is priced on a card of its own, which says the check
    has no ceiling, so the person sees its payment before the offer form."""
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check, opened = await opened_check(world, checks)
    typed = await card_term(world, check.id) - 12
    await world.checks.set_term(check.id, typed)
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]

    await checks.send_term_confirmation(PERSON, check.id, "אישור: 36 חודשים")
    await checks.drain()

    events = (await stored(world, check.id))[opened:]
    assert [type for type, _ in events] == [
        "message.user",
        "turn.status",
        "question.asked",
        "question.asked",
        "turn.status",
    ]
    card = events[2][1]["question"]
    assert (card["kind"], card["term_months"]) == ("term", typed)
    assert card["basis"] == {"kind": "typed", "ceiling_set": False}
    assert events[3][1]["question"]["kind"] == "offer"
    assert model.received == []

    await checks.send(PERSON, check.id, "מקס, פריים פלוס 1.5")
    await checks.drain()
    said = [m for m in model.received[0] if isinstance(m, AIMessage)]
    assert said[-1].content == TYPED_TERM_SHOWN.format(
        term_months=typed, no_ceiling=TYPED_TERM_NO_CEILING
    )


async def test_a_confirmed_term_with_examples_only_runs_the_model(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    await world.checks.set_loan(check.id, LOAN)
    await world.checks.set_term(check.id, 60)
    await world.options.add(
        Option(
            "example-1",
            check.id,
            {"tracks": [PRIME_TRACK]},
            "example",
            None,
            None,
            None,
            PRIME_SIMULATION.figures,
            NOW,
        )
    )

    await checks.send_term_confirmation(PERSON, check.id, TERM_CONFIRMED)
    await checks.drain()

    assert model.received[0][-1].content == TERM_CONFIRMED
    assert "question.asked" not in [type for type, _ in await stored(world, check.id)]


async def test_a_confirmed_term_with_a_saved_offer_runs_the_model(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await recommended_check(world, checks)

    await checks.send_term_confirmation(PERSON, check.id, TERM_CONFIRMED)
    await checks.drain()

    assert (await checks.message_status(PERSON)).left == TURN_LIMIT - 1
    assert model.received[0][-1].content == TERM_CONFIRMED
    assert ("message.assistant", REPLY) in [
        (type, data.get("text")) for type, data in await stored(world, check.id)
    ]


async def test_a_confirmed_term_with_an_awaiting_offer_runs_the_model(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)
    await world.checks.set_loan(check.id, LOAN)
    await world.checks.set_term(check.id, 60)
    await world.deps.awaiting.save(awaiting_offer(check.id, "awaiting-1", "אוויס", None))

    await checks.send_term_confirmation(PERSON, check.id, TERM_CONFIRMED)
    await checks.drain()

    assert model.received[0][-1].content == TERM_CONFIRMED
    assert "question.asked" not in [type for type, _ in await stored(world, check.id)]


async def test_a_slow_turn_is_logged_with_its_time_and_model_calls(world: World) -> None:
    async def slow() -> str:
        world.clock.value += timedelta(seconds=20)
        return "loan_amount: 80000"

    model = ScriptedChatModel(replies=[calls_size_loan(), AIMessage(REPLY)])
    checks = runner(world, model, [engine_tool(slow)])
    check = await checks.create(PERSON)

    with structlog.testing.capture_logs() as logs:
        await checks.send(PERSON, check.id, "כמה ללוות?")
        await checks.drain()

    assert {
        "event": "slow turn",
        "check_id": check.id,
        "seconds": 20,
        "model_calls": 2,
        "log_level": "warning",
    } in logs


async def test_a_quick_turn_logs_nothing(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage(REPLY)]))
    check = await checks.create(PERSON)

    with structlog.testing.capture_logs() as logs:
        await checks.send(PERSON, check.id, "שלום")
        await checks.drain()

    assert [entry for entry in logs if entry["event"] == "slow turn"] == []


CEILING_SKIP = "דילוג על: מה ההחזר החודשי הגבוה ביותר שנוח לך?"


async def test_a_skipped_ceiling_question_is_stored_with_no_model_call_and_no_reply(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    check = await checks.create(PERSON)

    await checks.send_unanswered(PERSON, check.id, CEILING_SKIP)
    await checks.drain()

    events = await stored(world, check.id)
    assert [type for type, _ in events] == ["message.user", "turn.status", "turn.status"]
    assert model.received == []

    await checks.send(PERSON, check.id, "מה הריבית היום?")
    await checks.drain()
    said = [message for message in model.received[0] if not isinstance(message, SystemMessage)]
    assert [message.content for message in said] == ["מה הריבית היום?"]


async def test_the_two_replies_cost_no_message_and_keep_the_send_guards(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)
    await world.checks.set_loan(check.id, LOAN)
    await checks.send_term_confirmation(PERSON, check.id, TERM_CONFIRMED)
    await checks.drain()
    await checks.send_term_confirmation(PERSON, check.id, TERM_CONFIRMED)
    await checks.drain()
    await checks.send_term_confirmation(PERSON, check.id, TERM_CONFIRMED)
    await checks.drain()
    fresh = await checks.create(PERSON)

    assert (await checks.message_status(PERSON)).left == TURN_LIMIT
    await world.checks.archive(check.id, NOW)
    with pytest.raises(CheckArchivedError):
        await checks.send_term_confirmation(PERSON, check.id, TERM_CONFIRMED)
    with pytest.raises(CheckArchivedError):
        await checks.send_opening(PERSON, check.id, OPENING, "רכב", Decimal(45000), mortgage=False)
    with pytest.raises(CheckNotFoundError):
        await checks.send_opening(
            OTHER_PERSON, fresh.id, OPENING, "רכב", Decimal(45000), mortgage=False
        )


async def test_a_retry_never_reruns_an_earlier_retry_phrase(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY), AIMessage("שוב")])
    strong = ScriptedChatModel(replies=[])
    checks = runner(world, model, retry_model=strong)
    check = await checks.create(PERSON)

    for _ in range(2):
        await checks.send(PERSON, check.id, "נסה שוב, אח שלי")
        await checks.drain()

    assert strong.received == []
    assert [received[-1].content for received in model.received] == ["נסה שוב, אח שלי"] * 2


async def test_only_a_message_that_reaches_the_model_counts_toward_the_cap(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY) for _ in range(TURN_LIMIT)])
    checks = runner(world, model)
    check = await checks.create(PERSON)

    for _ in range(TURN_LIMIT + 1):
        await checks.send_unanswered(PERSON, check.id, CEILING_SKIP)
        await checks.drain()
    assert await checks.message_status(PERSON) == MessageStatus(TURN_LIMIT, TURN_LIMIT, None)

    for _ in range(TURN_LIMIT):
        await checks.send(PERSON, check.id, "שלום")
        await checks.drain()
    await checks.send_unanswered(PERSON, check.id, CEILING_SKIP)
    await checks.drain()
    with pytest.raises(TurnLimitError):
        await checks.send(PERSON, check.id, "שלום")


async def test_message_status_counts_down_and_names_when_the_next_message_frees(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY) for _ in range(TURN_LIMIT)])
    checks = runner(world, model, turn_limit_overrides={OTHER_PERSON.email: TURN_LIMIT + 3})
    check = await checks.create(PERSON)

    await checks.send(PERSON, check.id, "שלום")
    await checks.drain()
    assert await checks.message_status(PERSON) == MessageStatus(
        TURN_LIMIT, TURN_LIMIT - 1, NOW + WINDOW
    )
    assert await checks.message_status(OTHER_PERSON) == MessageStatus(
        TURN_LIMIT + 3, TURN_LIMIT + 3, None
    )

    world.clock.value = NOW + timedelta(hours=1)
    await checks.send(PERSON, check.id, "שלום")
    await checks.drain()
    assert await checks.message_status(PERSON) == MessageStatus(TURN_LIMIT, 0, NOW + WINDOW)

    world.clock.value = NOW + WINDOW
    assert await checks.message_status(PERSON) == MessageStatus(
        TURN_LIMIT, 1, NOW + timedelta(hours=1) + WINDOW
    )


async def plan_a_mortgage(checks: CheckRunner, folder: Check) -> None:
    await checks.send_mortgage_plan(
        PERSON, folder.id, Decimal(900000), Decimal("33.33"), term_months=240, payment_ceiling=None
    )
    await checks.drain()


async def test_a_planned_mortgage_loads_its_tracks_with_no_model_call(world: World) -> None:
    model = ScriptedChatModel(replies=[])
    checks = runner(world, model)
    folder = await a_folder(checks)
    world.engine.simulations = list(SAMPLE_SIMULATIONS)

    await plan_a_mortgage(checks, folder)

    assert model.received == []
    assert (await checks.message_status(PERSON)).left == TURN_LIMIT
    events = await stored(world, folder.id)
    (sent,) = [data["text"] for type, data in events if type == "message.user"]
    assert sent.split("\n\n") == [
        "מסלולי המשכנתא שלי בתכנון.",
        "מסלול 1: ריבית קבועה, לא צמוד. הריבית 4.62%. יתרת הקרן 300,015 ₪. נותרו 240 חודשים.",
        "מסלול 2: פריים. הריבית פריים. יתרת הקרן 299,970 ₪. נותרו 240 חודשים.",
        "מסלול 3: ריבית קבועה, צמוד למדד. הריבית 3.29%. יתרת הקרן 300,015 ₪. נותרו 240 חודשים.",
    ]
    (added,) = [data for type, data in events if type == "mortgage_tracks.added"]
    assert [created["name"] for created in added["created"]] == ["מסלול 1", "מסלול 2", "מסלול 3"]
    assert added["skipped"] == []
    tracks = [
        check for check in await world.checks.list(PERSON.id) if folder_of(check) == folder.id
    ]
    assert sorted(check.loan.amount for check in tracks if check.loan is not None) == [
        Decimal(299970),
        Decimal(300015),
        Decimal(300015),
    ]
    assert (
        "plan_mortgage",
        {
            "principal": Decimal(900000),
            "prime_share": Decimal("33.33"),
            "term_months": 240,
            "payment_ceiling": None,
        },
    ) in world.engine.calls
    assert events[-1] == ("turn.status", {"status": "idle"})
    planned = {"amount": "900000", "term_months": 240, "payment_ceiling": None}
    assert ("mortgage.planned", {**planned, "first_payment": "5932.58"}) in events


async def test_a_plan_with_an_offer_loads_its_tracks_under_the_bank_at_its_rates(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[])
    checks = runner(world, model)
    folder = await a_folder(checks)
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    rates = PlanRates(Decimal("4.92"), Decimal("-0.29"), Decimal("3.59"))

    await checks.send_mortgage_plan(
        PERSON,
        folder.id,
        Decimal(900000),
        Decimal("33.33"),
        term_months=240,
        payment_ceiling=None,
        offer=PlanOffer("בנק א'", rates),
    )
    await checks.drain()

    events = await stored(world, folder.id)
    (sent,) = [data["text"] for type, data in events if type == "message.user"]
    assert sent.split("\n\n")[0] == "הצעת המשכנתא של בנק א'."
    assert "סכום 300,015 ₪. ל-240 חודשים." in sent
    (planned,) = [data for type, data in events if type == "mortgage.planned"]
    assert planned["offer"] == {
        "lender": "בנק א'",
        "fixed_rate": "4.92",
        "prime_margin": "-0.29",
        "linked_rate": "3.59",
    }
    assert lender_of(await world.checks.get(PERSON.id, folder.id)) == "בנק א'"
    (call,) = [asked for name, asked in world.engine.calls if name == "plan_mortgage"]
    assert call["rates"] == rates
    # The offer is weighed against the averages at once, as a table and with no model call.
    assert model.received == []
    (shown,) = [data for type, data in events if type == "refinance.shown"]
    assert shown["offer"] is True
    assert [row["name"] for row in shown["rows"]] == ["מסלול 1", "מסלול 2", "מסלול 3"]
    types = [type for type, _ in events]
    assert types.index("mortgage.planned") < types.index("refinance.shown")


async def test_a_plan_cut_short_after_its_tracks_load_keeps_none_of_it(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)
    world.engine.simulations = list(SAMPLE_SIMULATIONS)

    async def fail(self: CheckTools) -> None:
        raise RuntimeError("the comparison was not drawn")

    monkeypatch.setattr(CheckTools, "show_offer_comparison", fail)

    async with world.bus.subscribe(check_channel(folder.id)) as published:
        await checks.send_mortgage_plan(
            PERSON,
            folder.id,
            Decimal(900000),
            Decimal("33.33"),
            term_months=240,
            payment_ceiling=None,
            offer=PlanOffer(
                "בנק א'", PlanRates(Decimal("4.92"), Decimal("-0.29"), Decimal("3.59"))
            ),
        )
        await checks.drain()
        shown = []
        while not published.empty():
            shown.append(published.get_nowait()["type"])

    assert [check.id for check in await world.checks.list(PERSON.id)] == [folder.id]
    assert await world.plans.of_folder(folder.id) is None
    assert lender_of(await world.checks.get(PERSON.id, folder.id)) is None
    types = [type for type, _ in await stored(world, folder.id)]
    assert "mortgage_tracks.added" not in types and "mortgage.planned" not in types
    assert types[-2:] == ["turn.failed", "turn.status"]
    assert "mortgage_tracks.added" not in shown and "mortgage.planned" not in shown


async def test_a_plan_without_an_offer_names_no_offer(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)
    world.engine.simulations = list(SAMPLE_SIMULATIONS)

    await plan_a_mortgage(checks, folder)

    events = await stored(world, folder.id)
    (planned,) = [data for type, data in events if type == "mortgage.planned"]
    assert "offer" not in planned
    assert "refinance.shown" not in [type for type, _ in events]


async def test_a_plan_no_term_brings_under_its_limit_tells_the_person(world: World) -> None:
    model = ScriptedChatModel(replies=[])
    checks = runner(world, model)
    folder = await a_folder(checks)
    world.engine.simulations = list(SAMPLE_SIMULATIONS)

    await checks.send_mortgage_plan(
        PERSON,
        folder.id,
        Decimal(900000),
        Decimal("33.33"),
        term_months=None,
        payment_ceiling=Decimal(5000),
    )
    await checks.drain()

    assert model.received == []
    events = await stored(world, folder.id)
    (told,) = [data["text"] for type, data in events if type == "message.assistant"]
    assert "הראשון" in told and "5,933 ₪" in told and "5,000 ₪" in told
    (planned,) = [data for type, data in events if type == "mortgage.planned"]
    assert planned["amount"] == "900000" and planned["payment_ceiling"] == "5000"
    assert [type for type, _ in events].index("mortgage_tracks.added") < [
        type for type, _ in events
    ].index("mortgage.planned")
    assert [type for type, _ in events].index("mortgage_tracks.added") < [
        type for type, _ in events
    ].index("message.assistant")


async def test_a_plan_in_a_folder_that_holds_a_track_is_refused_and_loads_nothing(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    await plan_a_mortgage(checks, folder)
    before = await stored(world, folder.id)

    with pytest.raises(PlanNeedsEmptyFolderError):
        await plan_a_mortgage(checks, folder)

    assert await stored(world, folder.id) == before


async def test_a_plan_in_a_check_that_is_no_folder_is_refused(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)

    with pytest.raises(PlanNeedsEmptyFolderError):
        await plan_a_mortgage(checks, check)


async def test_a_plan_the_engine_refuses_records_nothing(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)
    before = await stored(world, folder.id)
    world.engine.plan_error = EngineError("the plan's prime track of 500 ₪ is under 1,000 ₪")

    with pytest.raises(EngineError, match="500 ₪"):
        await plan_a_mortgage(checks, folder)

    assert await stored(world, folder.id) == before


async def test_two_simultaneous_plans_load_the_tracks_once(world: World) -> None:
    """Both sends find the folder empty and wait on the engine; the first loads its tracks and
    ends its turn before the engine answers the second."""
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)
    world.engine.simulations = list(SAMPLE_SIMULATIONS) * 2
    answers = [asyncio.Event(), asyncio.Event()]
    plan = world.engine.plan_mortgage
    asked = 0

    async def held(*args: Any, **kwargs: Any) -> EnginePlan:
        nonlocal asked
        answer = answers[asked]
        asked += 1
        await answer.wait()
        return await plan(*args, **kwargs)

    world.engine.plan_mortgage = held  # type: ignore[method-assign]
    first, second = (
        asyncio.create_task(
            checks.send_mortgage_plan(
                PERSON,
                folder.id,
                Decimal(900000),
                Decimal("33.33"),
                term_months=240,
                payment_ceiling=None,
            )
        )
        for _ in range(2)
    )
    while asked < 2:
        await asyncio.sleep(0)

    answers[0].set()
    await first
    await checks.drain()
    answers[1].set()
    with pytest.raises(PlanNeedsEmptyFolderError):
        await second

    tracks = [
        check for check in await world.checks.list(PERSON.id) if folder_of(check) == folder.id
    ]
    assert len(tracks) == 3


async def test_a_plan_from_a_banks_offer_is_recorded_as_offered(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    rates = PlanRates(Decimal("4.92"), Decimal("-0.29"), Decimal("3.59"))

    await checks.send_mortgage_plan(
        PERSON,
        folder.id,
        Decimal(1_000_000),
        Decimal("33.33"),
        term_months=None,
        payment_ceiling=Decimal(7_500),
        offer=PlanOffer("בנק א'", rates),
    )
    await checks.drain()

    plan = await world.plans.of_folder(folder.id)
    assert plan is not None
    assert plan.terms == PlanTerms(
        "offered",
        Decimal(1_000_000),
        Decimal(7_500),
        world.engine.plan.term_months,
        OfferRates(Decimal("4.92"), Decimal("-0.29"), Decimal("3.59")),
    )
    assert [(track.position, track.name) for track in plan.tracks] == [
        (1, "מסלול 1"),
        (2, "מסלול 2"),
        (3, "מסלול 3"),
    ]


async def test_a_plan_at_the_averages_is_recorded_as_planned(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)
    world.engine.simulations = list(SAMPLE_SIMULATIONS)

    await plan_a_mortgage(checks, folder)

    plan = await world.plans.of_folder(folder.id)
    assert plan is not None
    assert plan.terms == PlanTerms("planned", Decimal(900000), None, 240, None)


def read_track(**changed: Any) -> dict[str, Any]:
    return {
        "bank_number": "5",
        "kind": "fixed",
        "cpi_linked": False,
        "principal_balance": "250000",
        "linkage_on_principal": None,
        "payoff_amount": "250100.00",
        "rate": "4.20",
        "prime_margin": None,
        "end_date": "2040-10-01",
        "monthly_payment": "1971",
        "next_rate_change_date": None,
    } | changed


def read_statement(**changed: Any) -> dict[str, Any]:
    """A reading of three tracks, the figures of the sample mortgage's, so the engine's captured
    simulations of the sample price them."""
    return {
        "is_mortgage": True,
        "bank": "בנק א'",
        "statement_date": "2026-12-18",
        "total_payoff": None,
        "total_monthly_payment": None,
        "other_fees": None,
        "tracks": [
            read_track(),
            read_track(
                bank_number="8",
                kind="prime",
                principal_balance="180000",
                rate="5.5",
                prime_margin="-0.50",
                end_date="2046-10-01",
                monthly_payment=None,
            ),
            read_track(
                bank_number="9",
                cpi_linked=True,
                principal_balance="120000",
                linkage_on_principal="14500",
                rate="3.10",
                end_date="2036-10-01",
                monthly_payment="1307",
            ),
        ],
    } | changed


def expect_sample_statement(world: World) -> None:
    """The next upload reads read_statement, and the engine prices its three tracks for the
    card's payment checks."""
    world.reader.readings.append(read_statement())
    world.engine.simulations = list(SAMPLE_SIMULATIONS)


async def test_an_uploaded_statement_is_read_and_waits_for_the_persons_confirmation(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[])
    checks = runner(world, model)
    folder = await a_folder(checks)
    expect_sample_statement(world)

    await checks.send_statement(PERSON, folder.id, "יתרת הקרן 250,000".encode())
    await checks.drain()

    assert world.reader.read_texts == [("יתרת הקרן 250,000", folder.id, PERSON.id)]
    events = await stored(world, folder.id)
    types = [type for type, _ in events]
    assert ("message.user", {"text": STATEMENT_SENT}) in events
    assert "message.counted" in types
    (read,) = [data for type, data in events if type == "statement.read"]
    assert read["bank"] == "בנק א'"
    assert [track["name"] for track in read["tracks"]] == ["מסלול 5", "מסלול 8", "מסלול 9"]
    assert [track["months"] for track in read["tracks"]] == [168, 240, 120]
    assert events[-1] == ("turn.status", {"status": "idle"})
    # Nothing loads before the person confirms what was read, and the agent's model is not asked.
    assert [check.id for check in await world.checks.list(PERSON.id)] == [folder.id]
    assert model.received == []


async def test_the_sample_statement_is_shown_with_no_model_call_and_no_message_counted(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[])
    checks = runner(world, model)
    folder = await a_folder(checks)
    # One pricing per track, and two more for each of the three prime tracks, whose printed
    # payments these simulations do not give.
    world.engine.simulations = list(SAMPLE_SIMULATIONS) * 4

    await checks.send_statement(PERSON, folder.id, SAMPLE_STATEMENT_FILE.read_bytes())
    await checks.drain()

    assert world.reader.read_texts == []
    events = await stored(world, folder.id)
    assert "message.counted" not in [type for type, _ in events]
    (read,) = [data for type, data in events if type == "statement.read"]
    assert read["bank"] == "בנק דוגמא-ישראל בע״מ"
    assert [track["months"] for track in read["tracks"]] == [156, 144, 216, 144, 120, 120]
    assert read["missed"] == []
    assert model.received == []


async def test_an_upload_in_a_new_check_makes_it_a_mortgage_folder(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    check = await checks.create(PERSON)
    expect_sample_statement(world)

    await checks.send_statement(PERSON, check.id, b"text")
    await checks.drain()

    assert is_folder(await world.checks.get(PERSON.id, check.id))
    types = [type for type, _ in await stored(world, check.id)]
    assert types.index("mortgage.folder") < types.index("message.user")


async def test_an_upload_where_no_mortgage_can_start_is_refused_and_records_nothing(
    world: World,
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[AIMessage("שלום")]))
    talked = await checks.create(PERSON)
    await checks.send(PERSON, talked.id, "שלום")
    await checks.drain()
    before = await stored(world, talked.id)

    with pytest.raises(StatementNeedsEmptyCheckError):
        await checks.send_statement(PERSON, talked.id, b"text")

    assert await stored(world, talked.id) == before
    assert world.reader.read_texts == []


async def test_a_file_with_no_text_is_refused_before_anything_is_recorded(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)
    before = await stored(world, folder.id)

    with pytest.raises(UnreadablePdfError):
        await checks.send_statement(PERSON, folder.id, b"scan")

    assert await stored(world, folder.id) == before


@pytest.mark.parametrize(
    ("reading", "line"),
    [
        (read_statement(is_mortgage=False, tracks=[]), NOT_A_STATEMENT),
        (read_statement(tracks=[read_track(rate="about four")]), STATEMENT_UNREADABLE),
    ],
)
async def test_a_file_that_yields_no_mortgage_gets_a_line_and_no_card(
    world: World, reading: dict[str, Any], line: str
) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)
    world.reader.readings.append(reading)

    await checks.send_statement(PERSON, folder.id, b"text")
    await checks.drain()

    events = await stored(world, folder.id)
    assert [data["text"] for type, data in events if type == "message.assistant"] == [line]
    assert "statement.read" not in [type for type, _ in events]
    assert events[-1] == ("turn.status", {"status": "idle"})


async def test_a_confirmed_statement_loads_its_tracks_with_no_model_call(world: World) -> None:
    model = ScriptedChatModel(replies=[])
    checks = runner(world, model)
    folder = await a_folder(checks)
    expect_sample_statement(world)
    await checks.send_statement(PERSON, folder.id, b"text")
    await checks.drain()
    world.engine.simulations = list(SAMPLE_SIMULATIONS)

    await checks.confirm_statement(PERSON, folder.id)
    await checks.drain()

    tracks = [
        check for check in await world.checks.list(PERSON.id) if folder_of(check) == folder.id
    ]
    assert [check.term_months for check in tracks] == [168, 240, 120]
    assert lender_of(await world.checks.get(PERSON.id, folder.id)) == "בנק א'"
    plan = await world.plans.of_folder(folder.id)
    assert plan is not None and plan.terms == HELD_TERMS
    events = await stored(world, folder.id)
    sent = [data["text"] for type, data in events if type == "message.user"]
    assert sent[-1].split("\n\n")[0] == "מסלולי המשכנתא שלי בבנק א'."
    assert "מסלול 8: פריים. הריבית פריים מינוס 0.5%." in sent[-1]
    assert [type for type, _ in events].count("message.counted") == 1
    assert model.received == []
    assert events[-1] == ("turn.status", {"status": "idle"})


async def test_a_folder_turn_reads_a_loaded_statement_without_its_tracks_lines(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(REPLY)])
    checks = runner(world, model)
    folder = await a_folder(checks)
    expect_sample_statement(world)
    await checks.send_statement(PERSON, folder.id, b"text")
    await checks.drain()
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    await checks.confirm_statement(PERSON, folder.id)
    await checks.drain()

    await checks.send(PERSON, folder.id, "מה עכשיו?")
    await checks.drain()

    *_, earlier, asked = model.received[0]
    assert earlier.content.startswith(
        "שאלות קודמות בשיחה זאת:\n- העליתי דוח יתרות לסילוק.\n\n"
        "השאלה הקודמת היתה: מסלולי המשכנתא שלי בבנק א'.\n"
        "[פירוט המסלולים שנטענו לתיק הושמט מכאן; track_statement קורא אותו]\n"
        "והתשובה היתה: "
    )
    assert (type(asked), asked.content) == (HumanMessage, "מה עכשיו?")


async def test_a_confirmation_with_no_statement_read_is_refused(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)

    with pytest.raises(StatementNotReadError):
        await checks.confirm_statement(PERSON, folder.id)


async def test_a_second_confirmation_is_refused_once_the_tracks_loaded(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)
    expect_sample_statement(world)
    await checks.send_statement(PERSON, folder.id, b"text")
    await checks.drain()
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    await checks.confirm_statement(PERSON, folder.id)
    await checks.drain()

    with pytest.raises(StatementNeedsEmptyCheckError):
        await checks.confirm_statement(PERSON, folder.id)


async def test_an_upload_over_the_monthly_limit_is_refused(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage("שלום")])
    checks = runner(world, model, turn_limit_overrides={PERSON.email: 1})
    other = await checks.create(PERSON)
    await checks.send(PERSON, other.id, "שלום")
    await checks.drain()
    folder = await a_folder(checks)

    with pytest.raises(TurnLimitError):
        await checks.send_statement(PERSON, folder.id, b"text")

    assert world.reader.read_texts == []


async def test_a_read_statement_states_each_tracks_computed_payment(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)
    expect_sample_statement(world)

    await checks.send_statement(PERSON, folder.id, b"text")
    await checks.drain()

    (read,) = [data for type, data in await stored(world, folder.id) if type == "statement.read"]
    assert read["revised"] is False
    assert [track["computed_payment"] for track in read["tracks"]] == [
        str(simulation.figures.first_payment) for simulation in SAMPLE_SIMULATIONS
    ]
    assert [track["problem"] for track in read["tracks"]] == [None, None, None]


def corrected(**changed: Any) -> CorrectedTrack:
    """The read statement's first track as its card sends it back."""
    track = CorrectedTrack(
        name="מסלול 5",
        rate_kind="fixed",
        rate=Decimal("4.20"),
        cpi_linked=False,
        amount=Decimal(250000),
        end=date(2040, 10, 1),
        linkage=None,
        next_payment=Decimal(1971),
        next_change=None,
        payoff=None,
        edited=False,
    )
    return replace(track, **changed)


async def test_a_corrected_statement_takes_the_cards_place_and_is_what_loads(world: World) -> None:
    model = ScriptedChatModel(replies=[])
    checks = runner(world, model)
    folder = await a_folder(checks)
    expect_sample_statement(world)
    await checks.send_statement(PERSON, folder.id, b"text")
    await checks.drain()
    before = [type for type, _ in await stored(world, folder.id)]
    world.engine.simulations = [SAMPLE_SIMULATIONS[0]]

    await checks.correct_statement(
        PERSON, folder.id, [corrected(end=date(2038, 10, 1), edited=True)]
    )

    events = await stored(world, folder.id)
    assert [type for type, _ in events] == [*before, "statement.read"]
    revised = events[-1][1]
    assert (revised["revised"], revised["bank"]) == (True, "בנק א'")
    assert [(t["name"], t["months"], t["edited"]) for t in revised["tracks"]] == [
        ("מסלול 5", 144, True)
    ]
    assert model.received == []

    world.engine.simulations = [SAMPLE_SIMULATIONS[0]]
    await checks.confirm_statement(PERSON, folder.id)
    await checks.drain()

    tracks = [
        check for check in await world.checks.list(PERSON.id) if folder_of(check) == folder.id
    ]
    assert [check.term_months for check in tracks] == [144]


async def test_a_correction_with_no_statement_read_is_refused(world: World) -> None:
    checks = runner(world, ScriptedChatModel(replies=[]))
    folder = await a_folder(checks)

    with pytest.raises(StatementNotReadError):
        await checks.correct_statement(PERSON, folder.id, [corrected()])
