"""The agent loop runs the model and its tools until the model answers, keeps each check's
conversation in checkpoints keyed by that check, and shows the model tool summaries only."""

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any, cast, get_args

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.ai import UsageMetadata
from langchain_core.tools import BaseTool, StructuredTool, ToolException
from langgraph.checkpoint.memory import InMemorySaver

from fakes import (
    BALLOON_SIMULATION,
    LEUMI_READINGS,
    NOW,
    PRIME_SIMULATION,
    PRIME_TRACK,
    Clock,
    FakeLoanEngine,
    Ids,
    InMemoryAwaitingOfferRepository,
    InMemoryCheckRepository,
    InMemoryFinancesRepository,
    InMemoryMortgagePlanRepository,
    InMemoryOptionRepository,
    InMemoryRecommendationRepository,
    InMemoryRollingRecommendationRepository,
    InMemoryTakenLoanRepository,
    RecordingSink,
    ScriptedChatModel,
    SnapshotTransaction,
    awaiting_offer,
    engine_fixture,
    loan_of,
    new_check,
    reading,
    readings_of,
    track_seed,
)
from loan_agent.adapters.engine_mcp import MODEL_ENGINE_TOOLS
from loan_agent.adapters.model_call_recorder import ModelCallRecorder
from loan_agent.application.agent_graph import (
    COLLECTING_TOOLS,
    EVALUATION_HEADING,
    FOLDER_TOOLS,
    LOAN_TOOLS,
    RECOMMEND,
    RECOMMENDATION_HEADING,
    ROLLING_TOOLS,
    SYSTEM_PROMPT,
    SYSTEM_PROMPTS,
    TRACK_TOOLS,
    TURN_KINDS,
    AskArgs,
    AskOfferArgs,
    AskQuestion,
    AskTermArgs,
    ChooseOptionArgs,
    IfPrimeMovesArgs,
    OfferTrackArgs,
    PrimeMoveArgs,
    QuestionField,
    ReadOfferArgs,
    ReportTakenArgs,
    SetCeilingArgs,
    SetLoanArgs,
    SetRollingPlanArgs,
    SetTermArgs,
    ShowScenarioArgs,
    TakenPaidArgs,
    TrackArgs,
    TurnKind,
    UpdateFinancesArgs,
    _after_tools,
    build_agent_graph,
    check_config,
    prompt_for,
    tools_for,
    turn_kind,
)
from loan_agent.application.check_tools import (
    ASKED_RESULT,
    READING_ON_SCREEN,
    CheckTools,
    ToolDeps,
)
from loan_agent.application.rolling_tools import PLAN_OPENED, RollingTools
from loan_agent.application.tool_arguments import MAX_TERM
from loan_agent.application.turn_state import turn_state
from loan_agent.domain.models import (
    HELD_TERMS,
    PURPOSE_MAX_LENGTH,
    Check,
    Finances,
    LoanCheck,
    LoanRequest,
    OptionSource,
    Recommendation,
    RollingCheck,
    RollingPlan,
    part_of,
)
from loan_agent.platform.checkpointer import checkpoint_serde
from loan_agent.ports.engine import EngineError, ScenarioFigures, Simulation
from loan_agent.ports.events import (
    OFFER_AWAITING,
    OFFER_DROPPED,
    OFFER_IDENTIFIED,
    OFFER_SETTLED,
    QUESTION_ASKED,
    ROLLING_COLLECTING,
    SCENARIO_SHOWN,
    STATUS_SHOWN,
    TURN_STEP,
)
from loan_agent.ports.model_calls import ModelCall
from loan_agent.ports.repositories import Transaction

PERSON = "1001"
CHECK = "check-1"
INSTRUCTIONS = {kind: SystemMessage(text) for kind, text in SYSTEM_PROMPTS.items()}
OTHER_PERSON = "2002"
OTHER_CHECK = "check-2"
SIMULATION_SUMMARY = "first_payment: 1887.99\nworst_peak_payment: 2038.63"
CHECK_TOOL_NAMES = {
    "set_mortgage_ceiling",
    "set_track_terms",
    "set_loan",
    "set_rolling_plan",
    "open_rolling_plan",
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
    "ask",
    "show_chart",
    "show_scenario",
    "show_status",
    "sum_tracks",
    "refinance_at_average",
    "track_statement",
}


@dataclass
class World:
    checks: InMemoryCheckRepository
    options: InMemoryOptionRepository
    recommendations: InMemoryRecommendationRepository
    engine: FakeLoanEngine
    sink: RecordingSink
    deps: ToolDeps
    saver: InMemorySaver


@pytest.fixture
async def world() -> World:
    clock = Clock()
    checks = InMemoryCheckRepository()
    options = InMemoryOptionRepository()
    recommendations = InMemoryRecommendationRepository()
    rolling_recommendations = InMemoryRollingRecommendationRepository()
    engine = FakeLoanEngine()
    sink = RecordingSink()
    await checks.add(new_check(CHECK, PERSON, NOW))
    await checks.add(new_check(OTHER_CHECK, OTHER_PERSON, NOW))
    awaiting, plans = InMemoryAwaitingOfferRepository(), InMemoryMortgagePlanRepository(checks)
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
        transaction=SnapshotTransaction(
            checks, options, awaiting, recommendations, rolling_recommendations, plans, sink
        ),
        clock=clock,
        new_id=Ids("option"),
    )
    return World(
        checks,
        options,
        recommendations,
        engine,
        sink,
        deps,
        InMemorySaver(serde=checkpoint_serde()),
    )


def fake_simulate_loan() -> BaseTool:
    """Stands in for the engine's MCP tool: the model reads the summary; the full result rides
    along as the tool message's artifact, which the model never sees."""

    async def simulate_loan(loan: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        return SIMULATION_SUMMARY, engine_fixture("simulate_loan_unlinked_prime")

    return StructuredTool.from_function(
        coroutine=simulate_loan,
        name="simulate_loan",
        description="Simulate a loan",
        response_format="content_and_artifact",
    )


def engine_tool(name: str) -> BaseTool:
    """Stands in for one of the engine's tools by its name alone."""

    async def engine_call() -> str:
        return ""

    return StructuredTool.from_function(coroutine=engine_call, name=name, description=name)


def failing_engine_tool(error: Exception) -> BaseTool:
    async def suggest_tracks(principal: str) -> str:
        raise error

    return StructuredTool.from_function(
        coroutine=suggest_tracks, name="suggest_tracks", description="Suggest tracks"
    )


def calls(*tool_calls: tuple[str, dict[str, Any]]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"name": name, "args": args, "id": f"call-{name}-{index}", "type": "tool_call"}
            for index, (name, args) in enumerate(tool_calls)
        ],
    )


def run(
    world: World,
    model: ScriptedChatModel,
    engine_tools: list[BaseTool] | None = None,
    follow_up_model: ScriptedChatModel | None = None,
) -> Any:
    return build_agent_graph(
        model,
        follow_up_model=model if follow_up_model is None else follow_up_model,
        instructions=INSTRUCTIONS,
        engine_tools=[fake_simulate_loan()] if engine_tools is None else engine_tools,
        tool_deps=world.deps,
        checkpointer=world.saver,
    )


def said(text: str) -> dict[str, Any]:
    return {"messages": [HumanMessage(text)]}


def tool_messages(messages: list[Any]) -> list[ToolMessage]:
    return [message for message in messages if isinstance(message, ToolMessage)]


class RecordedCalls:
    def __init__(self) -> None:
        self.added: list[ModelCall] = []

    async def add(self, call: ModelCall) -> None:
        self.added.append(call)


async def test_a_model_call_of_a_check_run_is_recorded_for_its_check_and_person(
    world: World,
) -> None:
    calls = RecordedCalls()
    usage = UsageMetadata(input_tokens=10, output_tokens=2, total_tokens=12)
    model = ScriptedChatModel(
        replies=[AIMessage("שלום", usage_metadata=usage)],
        callbacks=[ModelCallRecorder("openai:gpt-5-mini", "turn", calls)],
    )

    await run(world, model).ainvoke(said("שלום"), check_config(PERSON, CHECK))

    assert [(call.check_id, call.user_id) for call in calls.added] == [(CHECK, PERSON)]


async def test_tool_call_runs_and_model_sees_summary_only(world: World) -> None:
    model = ScriptedChatModel(
        replies=[
            calls(("simulate_loan", {"loan": {"tracks": [PRIME_TRACK]}})),
            AIMessage("ההחזר החודשי הוא כ-1,888 ₪"),
        ]
    )
    graph = run(world, model)

    state = await graph.ainvoke(said("כמה אשלם?"), check_config(PERSON, CHECK))

    (result,) = tool_messages(state["messages"])
    assert result.content == SIMULATION_SUMMARY
    assert result.artifact["tracks"][0]["schedule"], "the page still receives the schedule"
    assert len(model.received) == 2
    seen = [message.content for message in model.received[1]]
    assert SIMULATION_SUMMARY in seen
    assert not [content for content in seen if "schedule" in str(content)]
    assert state["messages"][-1].content == "ההחזר החודשי הוא כ-1,888 ₪"


async def test_code_recommends_the_option_that_fits_once_the_examples_are_saved(
    world: World,
) -> None:
    await world.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(80000)))
    await world.checks.set_term(CHECK, 48)
    await world.checks.set_ceiling(CHECK, Decimal(1500), "stated")
    # The three examples, the first and the third above the ceiling; the last prices the
    # recommended option at the shorter term the engine's search finds.
    above = replace(PRIME_SIMULATION.figures, worst_peak_payment=Decimal(2100))
    world.engine.simulations = [
        PRIME_SIMULATION,
        BALLOON_SIMULATION,
        replace(PRIME_SIMULATION, figures=above),
        BALLOON_SIMULATION,
    ]
    model = ScriptedChatModel(replies=[calls(("save_examples", {})), AIMessage("ההמלצה מוכנה")])

    state = await run(world, model).ainvoke(said("מה ההמלצה?"), check_config(PERSON, CHECK))

    assert len(model.received) == 2
    (recommended,) = [
        message
        for message in model.received[1]
        if isinstance(message, ToolMessage) and message.name == RECOMMEND
    ]
    assert "preferred_option_id: option-2" in str(recommended.content)
    recommendation = await world.recommendations.latest(CHECK)
    assert recommendation is not None
    assert recommendation.preferred_option_id == "option-2"
    assert state["messages"][-1].content == "ההמלצה מוכנה"


async def test_thread_resumes_from_checkpoint(world: World) -> None:
    first = ScriptedChatModel(replies=[AIMessage("שלום! למה ההלוואה?")])
    await run(world, first).ainvoke(said("שלום"), check_config(PERSON, CHECK))

    # A graph built afresh on the same saver stands in for a later visit after a restart.
    second = ScriptedChatModel(replies=[AIMessage("רכב ב-55 אלף, הבנתי")])
    await run(world, second).ainvoke(said("לרכב"), check_config(PERSON, CHECK))

    (seen,) = second.received
    assert [message.content for message in seen[2:]] == [
        "שלום",
        "שלום! למה ההלוואה?",
        "לרכב",
    ]


async def test_model_cannot_choose_user_or_check(world: World) -> None:
    model = ScriptedChatModel(
        replies=[
            calls(
                (
                    "set_loan",
                    {
                        "purpose": "רכב",
                        "amount": "55000",
                        "user_id": OTHER_PERSON,
                        "check_id": OTHER_CHECK,
                    },
                )
            ),
            calls(("set_loan", {"purpose": "רכב", "amount": "55000"})),
            AIMessage("נשמר"),
        ]
    )
    graph = run(world, model)

    state = await graph.ainvoke(said("רכב ב-55 אלף"), check_config(PERSON, CHECK))

    for tool in model.tools:
        if tool.name in CHECK_TOOL_NAMES:
            properties = tool.tool_call_schema.model_json_schema()["properties"]
            assert not {"user_id", "check_id", "thread_id"} & set(properties)
    smuggled, saved = tool_messages(state["messages"])
    assert smuggled.status == "error"
    assert saved.status == "success"
    assert loan_of(await world.checks.get(PERSON, CHECK)) == LoanRequest("רכב", Decimal(55000))
    assert loan_of(await world.checks.get(OTHER_PERSON, OTHER_CHECK)) is None
    assert [event.check_id for event in world.sink.events] == [CHECK]


FLAGGED = RuntimeError(
    "Invalid prompt: your prompt was flagged as potentially violating our usage policy."
)


async def test_a_prompt_the_provider_flags_is_sent_once_more(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage("שלום")], errors=[FLAGGED])

    result = await run(world, model).ainvoke(said("שלום"), check_config(PERSON, CHECK))

    assert result["messages"][-1].content == "שלום"
    first, second = model.received
    assert first == second


async def test_a_prompt_flagged_twice_fails_the_turn(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage("שלום")], errors=[FLAGGED, FLAGGED])

    with pytest.raises(RuntimeError, match="flagged"):
        await run(world, model).ainvoke(said("שלום"), check_config(PERSON, CHECK))


async def test_another_provider_error_is_not_retried(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage("שלום")], errors=[RuntimeError("rate limited")])

    with pytest.raises(RuntimeError, match="rate limited"):
        await run(world, model).ainvoke(said("שלום"), check_config(PERSON, CHECK))
    assert len(model.received) == 1


async def test_system_prompt_is_hebrew_and_first(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage("שלום")])
    graph = run(world, model)

    await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))

    (seen,) = model.received
    assert isinstance(seen[0], SystemMessage)
    assert seen[0].content == SYSTEM_PROMPTS["loan"]
    assert isinstance(seen[1], SystemMessage)
    assert not [message for message in seen[2:] if isinstance(message, SystemMessage)]
    letters = re.findall(r"[^\W\d_]", SYSTEM_PROMPT)
    hebrew = re.findall(r"[א-ת]", SYSTEM_PROMPT)
    assert len(hebrew) > 0.8 * len(letters)


async def test_every_model_call_reads_today_s_date_ahead_of_the_check_s_state(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage("שלום")])

    await run(world, model).ainvoke(said("שלום"), check_config(PERSON, CHECK))

    (seen,) = model.received
    today, *state = seen[1].text.splitlines()
    assert today == f"today: {NOW.date().isoformat()}"
    assert state


def test_a_term_past_the_longest_is_refused_at_once_with_no_question_first() -> None:
    flat = " ".join(SYSTEM_PROMPTS["loan"].split())
    assert f"יותר מ-{MAX_TERM} חודשים מ-today" in flat
    assert "ענה מיד, בהודעה אחת ובלי לשאול דבר לפני כן" in flat
    assert "שהתשלום הראשון חודש אחרי today" in flat
    assert "גבוה מההחזר שהגורם המממן יגבה בפועל, על פני מספר החודשים שהאדם מסר" in flat


async def test_only_an_admin_s_graph_binds_the_prime_average_form(world: World) -> None:
    model = ScriptedChatModel(replies=[])
    build_agent_graph(
        model,
        follow_up_model=model,
        instructions=INSTRUCTIONS,
        engine_tools=[],
        tool_deps=world.deps,
        checkpointer=world.saver,
        admin=True,
    )

    assert {tool.name for tool in model.tools} == {*CHECK_TOOL_NAMES, "ask_prime_average"}


async def test_model_is_bound_to_engine_and_check_tools(world: World) -> None:
    model = ScriptedChatModel(replies=[])
    run(world, model)

    assert {tool.name for tool in model.tools} == {"simulate_loan", *CHECK_TOOL_NAMES}


async def test_save_offer_schema_types_money_as_decimal_strings(world: World) -> None:
    model = ScriptedChatModel(
        replies=[
            calls(
                (
                    "save_offer",
                    {"tracks": [{**PRIME_TRACK, "principal": 80000.5}]},
                )
            ),
            AIMessage("אתקן"),
        ]
    )
    graph = run(world, model)

    state = await graph.ainvoke(said("הצעה מהבנק"), check_config(PERSON, CHECK))

    (refusal,) = tool_messages(state["messages"])
    assert refusal.status == "error"
    assert "principal" in str(refusal.content)
    assert world.engine.calls == []


async def test_engine_tool_error_reaches_model(world: World) -> None:
    model = ScriptedChatModel(
        replies=[calls(("suggest_tracks", {"principal": "-1"})), AIMessage("אבדוק שוב")]
    )
    graph = run(world, model, [failing_engine_tool(ToolException("principal must be >= 0"))])

    state = await graph.ainvoke(said("כמה ללוות?"), check_config(PERSON, CHECK))

    (error,) = tool_messages(state["messages"])
    assert error.content == "principal must be >= 0"
    assert error in model.received[1]


async def test_tool_call_holding_a_nul_character_is_refused_before_it_runs(world: World) -> None:
    model = ScriptedChatModel(
        replies=[calls(("suggest_tracks", {"principal": "1\x00"})), AIMessage("אשלח שוב")]
    )
    graph = run(world, model, [failing_engine_tool(RuntimeError("the tool ran"))])

    state = await graph.ainvoke(said("כמה ללוות?"), check_config(PERSON, CHECK))

    (refusal,) = tool_messages(state["messages"])
    assert refusal.status == "error"
    assert "NUL" in str(refusal.content)
    assert refusal in model.received[1]


async def test_unexpected_tool_failure_ends_the_turn(world: World) -> None:
    model = ScriptedChatModel(replies=[calls(("suggest_tracks", {"principal": "1"}))])
    graph = run(world, model, [failing_engine_tool(RuntimeError("engine unreachable"))])

    with pytest.raises(RuntimeError, match="engine unreachable"):
        await graph.ainvoke(said("כמה ללוות?"), check_config(PERSON, CHECK))


def test_system_prompt_names_the_same_loan_sources_as_the_page() -> None:
    copy = (Path(__file__).parents[3] / "frontend/src/copy.ts").read_text(encoding="utf-8")
    match = re.search(r"OFFER_SOURCES = '(.+)'", copy)
    assert match is not None
    assert match[1] in SYSTEM_PROMPT


def test_the_page_the_prompt_and_the_tool_hold_a_goal_to_the_same_length() -> None:
    copy = (Path(__file__).parents[3] / "frontend/src/check/copy.ts").read_text(encoding="utf-8")
    match = re.search(r"GOAL_MAX_LENGTH = (\d+)", copy)
    assert match is not None
    assert int(match[1]) == PURPOSE_MAX_LENGTH
    assert f"עד {PURPOSE_MAX_LENGTH} תווים" in SYSTEM_PROMPT
    assert f"at most {PURPOSE_MAX_LENGTH} characters" in str(
        SetLoanArgs.model_fields["purpose"].description
    )


def test_system_prompt_quotes_the_opening_line_with_and_without_a_goal() -> None:
    assert '"רכב: הלוואה בסך 45,000 ₪", "הלוואה בסך 45,000 ₪"' in SYSTEM_PROMPT


def test_system_prompt_and_track_schema_say_a_margin_under_prime_is_negative() -> None:
    assert "פריים מינוס" in SYSTEM_PROMPT
    assert "-0.25" in str(TrackArgs.model_fields["prime_spread"].description)


def test_the_prompt_keeps_the_borrowers_verb_apart_from_the_lenders() -> None:
    assert '"ללוות", לעולם לא "להלוות"' in " ".join(SYSTEM_PROMPT.split())


def test_the_prompt_keeps_the_conversation_to_money_matters() -> None:
    flat = " ".join(SYSTEM_PROMPT.split())
    assert '"אני עוזר רק בנושאים כספיים: הלוואות, ריבית, מדד וניהול הכסף."' in flat
    assert '"סכם את המצב"' in flat


def test_the_prompt_answers_what_now_with_the_status_on_the_screen() -> None:
    assert "show_status" in SYSTEM_PROMPT


async def test_a_status_on_the_screen_ends_the_turn_with_no_reply(world: World) -> None:
    await car_loan_of_60_months(world)
    model = ScriptedChatModel(replies=[calls(("show_status", {}))])
    following = ScriptedChatModel(replies=[])

    state = await run(world, model, follow_up_model=following).ainvoke(
        said("מה עכשיו?"), check_config(PERSON, CHECK)
    )

    assert following.received == []
    assert [m.name for m in tool_messages(state["messages"])] == ["show_status"]
    assert [event.type for event in world.sink.events] == [STATUS_SHOWN]


def test_the_prompt_sends_a_held_mortgage_to_the_upload_and_names_no_loading_tool() -> None:
    assert "add_mortgage_tracks" not in SYSTEM_PROMPT
    assert "דוח היתרות לסילוק מהבנק כקובץ PDF, בכפתור האטב שבתיבת ההודעה" in SYSTEM_PROMPT


def test_a_kind_s_instructions_hold_the_shared_parts_and_its_own() -> None:
    text = "shared\n<!-- loan -->\nof a loan\n<!-- /loan -->\n<!-- folder -->\nof a folder\n"
    text += "<!-- /folder -->\nshared again\n"

    assert prompt_for("loan", text) == "shared\nof a loan\nshared again\n"
    assert prompt_for("folder", text) == "shared\nof a folder\nshared again\n"


@pytest.mark.parametrize(
    "text",
    ["<!-- loan -->\nnever closed\n", "<!-- /folder -->\n", "<!-- loan -->\n<!-- /folder -->\n"],
)
def test_instructions_with_an_unbalanced_part_mark_are_refused(text: str) -> None:
    with pytest.raises(AssertionError):
        prompt_for("loan", text)


@pytest.mark.parametrize("kind", TURN_KINDS)
def test_a_kind_s_instructions_name_no_tool_of_the_other_kind(kind: TurnKind) -> None:
    own = {
        "loan": LOAN_TOOLS,
        # A track's instructions are a loan's, with a part that says which tools it lacks.
        "track": LOAN_TOOLS,
        "folder": FOLDER_TOOLS,
        "rolling": ROLLING_TOOLS,
        "collecting": COLLECTING_TOOLS,
    }[kind]
    other = (LOAN_TOOLS | FOLDER_TOOLS | ROLLING_TOOLS | COLLECTING_TOOLS) - own
    named = set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", SYSTEM_PROMPTS[kind]))

    assert not named & other
    assert "<!--" not in SYSTEM_PROMPTS[kind]


def test_the_folder_s_instructions_are_the_shorter_and_hold_its_section_alone() -> None:
    assert "## תיק משכנתא" in SYSTEM_PROMPTS["folder"]
    assert "## תיק משכנתא" not in SYSTEM_PROMPTS["loan"]
    assert "## הודעת ההמלצה" in SYSTEM_PROMPTS["loan"]
    assert "## הודעת ההמלצה" not in SYSTEM_PROMPTS["folder"]
    assert len(SYSTEM_PROMPTS["folder"]) < len(SYSTEM_PROMPTS["loan"]) / 2


async def test_a_folder_s_turn_is_offered_the_folder_s_tools_and_its_instructions(
    world: World,
) -> None:
    await world.checks.set_folder(CHECK)
    model = ScriptedChatModel(replies=[AIMessage("שלום")])

    await run(world, model).ainvoke(said("שלום"), check_config(PERSON, CHECK))

    (offered,) = model.offered
    assert FOLDER_TOOLS <= set(offered)
    assert not LOAN_TOOLS & set(offered)
    assert {"ask", "show_chart", "simulate_loan"} <= set(offered)
    assert model.received[0][0].content == SYSTEM_PROMPTS["folder"]


async def test_a_track_s_turn_is_offered_only_tools_that_change_nothing(world: World) -> None:
    await world.checks.set_folder(CHECK)
    await world.checks.add(track_seed("track-1", PERSON, NOW))
    await world.deps.plans.load(CHECK, "plan-1", HELD_TERMS, NOW, [("track-1", "מסלול 1")])
    model = ScriptedChatModel(replies=[AIMessage("שלום")])

    await run(world, model).ainvoke(said("שלום"), check_config(PERSON, "track-1"))

    (offered,) = model.offered
    assert TRACK_TOOLS <= set(offered)
    assert not (LOAN_TOOLS - TRACK_TOOLS) & set(offered)
    assert not FOLDER_TOOLS & set(offered)
    assert {"ask", "show_chart", "simulate_loan"} <= set(offered)
    assert model.received[0][0].content == SYSTEM_PROMPTS["track"]


def test_a_track_s_instructions_are_a_loan_s_with_its_own_part() -> None:
    text = "shared\n<!-- loan -->\nof a loan\n<!-- /loan -->\n<!-- track -->\nof a track\n"
    text += "<!-- /track -->\n<!-- folder -->\nof a folder\n<!-- /folder -->\n"

    assert prompt_for("track", text) == "shared\nof a loan\nof a track\n"
    assert prompt_for("loan", text) == "shared\nof a loan\n"
    assert "## מסלול של תיק משכנתא" in SYSTEM_PROMPTS["track"]
    assert "## מסלול של תיק משכנתא" not in SYSTEM_PROMPTS["loan"]
    assert "## מסלול של תיק משכנתא" not in SYSTEM_PROMPTS["folder"]


async def test_a_loan_s_turn_is_offered_the_loan_s_tools_and_its_instructions(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[AIMessage("שלום")])

    await run(world, model).ainvoke(said("שלום"), check_config(PERSON, CHECK))

    (offered,) = model.offered
    assert LOAN_TOOLS <= set(offered)
    assert not FOLDER_TOOLS & set(offered)
    assert {"ask", "show_chart", "simulate_loan"} <= set(offered)
    assert model.received[0][0].content == SYSTEM_PROMPTS["loan"]


def test_every_check_tool_belongs_to_a_kind_or_is_named_as_shared() -> None:
    """A new tool is placed on purpose: in a kind's set, or among the tools every kind gets."""
    shared = {"ask", "show_chart"}

    placed = LOAN_TOOLS | FOLDER_TOOLS | ROLLING_TOOLS | COLLECTING_TOOLS
    assert placed | shared == set(CHECK_TOOL_NAMES)
    assert COLLECTING_TOOLS - LOAN_TOOLS == {"open_rolling_plan"}
    assert not COLLECTING_TOOLS & (FOLDER_TOOLS | ROLLING_TOOLS)
    assert not (LOAN_TOOLS | ROLLING_TOOLS) & FOLDER_TOOLS
    assert ROLLING_TOOLS - LOAN_TOOLS == {"set_rolling_plan"}
    assert not shared & (LOAN_TOOLS | FOLDER_TOOLS | ROLLING_TOOLS)


def test_a_rolling_turn_keeps_its_tools_and_no_other_kind_is_offered_its_own(world: World) -> None:
    model = ScriptedChatModel(replies=[])
    run(world, model, [engine_tool(name) for name in sorted(MODEL_ENGINE_TOOLS)])

    def offered(kind: TurnKind) -> set[str]:
        return {tool.name for tool in tools_for(kind, model.tools)}

    # The shared instructions name market_series.
    assert offered("rolling") == ROLLING_TOOLS | {"ask", "show_chart", "market_series"}
    assert offered("collecting") == {"open_rolling_plan", "set_loan"}
    for kind in set(TURN_KINDS) - {"rolling", "collecting"}:
        assert not {"set_rolling_plan", "open_rolling_plan"} & offered(kind)
        assert offered(kind) >= MODEL_ENGINE_TOOLS


def test_a_rolling_turn_reads_save_offer_as_taking_the_amount_the_lender_quoted(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[])
    run(world, model, [])

    def shown(kind: TurnKind) -> tuple[str, dict[str, Any]]:
        (tool,) = [tool for tool in tools_for(kind, model.tools) if tool.name == "save_offer"]
        return tool.description, tool.args

    description, args = shown("rolling")
    loan_description, loan_args = shown("loan")
    assert "the amount the lender quoted" in description
    assert "the amount the lender quoted" in args["tracks"]["description"]
    assert "whole loan amount" not in args["tracks"]["description"]
    assert "priced for the check's loan amount" in loan_description
    assert "each for the whole loan amount" in loan_args["tracks"]["description"]
    # The arguments themselves are a loan's.
    assert {**args, "tracks": None} == {**loan_args, "tracks": None}
    assert args["tracks"]["items"] == loan_args["tracks"]["items"]


def test_a_rolling_turn_reads_read_offer_as_taking_a_balloon_and_its_part(world: World) -> None:
    model = ScriptedChatModel(replies=[])
    run(world, model, [])

    def shown(kind: TurnKind) -> tuple[str, dict[str, Any]]:
        (tool,) = [tool for tool in tools_for(kind, model.tools) if tool.name == "read_offer"]
        return tool.description, tool.args

    description, args = shown("rolling")
    loan_description, loan_args = shown("loan")
    assert "A balloon is read as paying the interest alone each month" in description
    assert "Never for an offer with a balloon or a grace period" in loan_description
    assert args.keys() - loan_args.keys() == {"part"}
    assert {name: args[name] for name in loan_args} == loan_args


@pytest.mark.parametrize(
    "rule",
    [
        # A typed offer with a payment or an open type gets its card for either part.
        "עוברת ל-read_offer, גם עבור הבלון, עם part (regular או balloon)",
        # A partial balloon reaches the tool with both sums, so the tool refuses it.
        "ו-balloon_amount הוא הסכום שמשלמים בסוף",
        # One stated sum, of the loan or of its end, is the whole balloon.
        'כשנאמר סכום אחד בלבד, של ההלוואה או לסוף ("בלון של 30,000"), הוא שניהם',
        "בבדיקה מתגלגלת הבלון נפרע כולו בסוף",
        # The principal is the lender's, never raised to the part's.
        "principal הוא הסכום שנקב הגורם המממן, או סכום החלק כשלא נקב בסכום",
        # Words that tell no part.
        "עם choices של 'הלוואה רגילה' ו-'בלון'",
        # A waiting offer is corrected in place, or after its card.
        "קודם עונים על הכרטיס שלה",
    ],
)
def test_the_rolling_part_states_each_rule_of_an_offer(rule: str) -> None:
    assert rule in " ".join(SYSTEM_PROMPTS["rolling"].split())


def test_the_rolling_part_is_read_by_a_rolling_turn_alone() -> None:
    before, opened, rest = SYSTEM_PROMPT.partition("<!-- rolling -->\n")
    part, closed, after = rest.partition("<!-- /rolling -->\n")
    assert opened and closed
    assert len(part) < 6000

    prompt = SYSTEM_PROMPTS["rolling"]
    assert part in prompt
    assert len(prompt) < 20000
    for of_a_loan in ("ask_term", "כרטיס מספר החודשים", "## מהלך השיחה", "## הודעת ההמלצה"):
        assert of_a_loan not in prompt
    assert (
        "בבדיקה מתגלגלת מסיימים עם ההון העצמי שמתחילים איתו. אפשר לעדכן את ההון העצמי או את שווי "
        "המכירה, והתכנית תחושב מחדש."
    ) in " ".join(prompt.split())
    # Every other kind reads the file as if the part were not in it, to the last byte.
    for kind in set(TURN_KINDS) - {"rolling"}:
        assert SYSTEM_PROMPTS[kind] == prompt_for(kind, before + after)


@pytest.mark.parametrize("kind", ["loan", "rolling"])
def test_a_loans_turn_and_a_rolling_one_say_when_each_type_of_loan_fits(kind: TurnKind) -> None:
    prompt = " ".join(SYSTEM_PROMPTS[kind].split())
    assert prompt.count("מתי איזו הלוואה: הלוואה מתגלגלת מתאימה למי שההון העצמי שלו נמוך") == 1


def test_the_collecting_part_is_short_and_read_with_the_manner_of_writing_alone() -> None:
    before, opened, rest = SYSTEM_PROMPT.partition("<!-- collecting -->\n")
    part, closed, after = rest.partition("<!-- /collecting -->\n")
    assert opened and closed
    assert len(part) < 3200

    prompt = SYSTEM_PROMPTS["collecting"]
    assert prompt.endswith(part)
    assert re.findall("^## (.+)$", prompt, re.MULTILINE) == [
        "סגנון ומילים",
        "בניית תכנית מתגלגלת",
    ]
    for question in (
        "כמה עולה הרכב המתוכנן לרכישה?",
        "כמה כסף יש לך לשים? (כולל תמורה מרכב נוכחי)",
        "בעוד כמה שנים הרכב מתוכנן להימכר? (אפשר לשנות בהמשך)",
        "בכמה הוא יימכר אז, להערכתך?",
    ):
        assert f'"{question}"' in part
    # Every other kind reads the file as if the part and the marks of the manner were not in it.
    for kind in set(TURN_KINDS) - {"collecting"}:
        unmarked = re.sub("<!-- /?manner -->\n", "", before + after)
        assert SYSTEM_PROMPTS[kind] == prompt_for(kind, unmarked)


@pytest.mark.parametrize(
    "rule",
    [
        # A question about the questions is answered, briefly and with no figure of the model's.
        '("מה זה בלון?"), הסבר במשפט קצר אחד, בלי מספר, ושאל שוב את השאלה הפתוחה',
        "על נושא אחר אל תענה: כתוב משפט אחד שמחזיר לשאלה הפתוחה",
        "רק האדם נותן מספר",
        # The one amount the model computes, which the person confirms before it is used.
        "חוץ מסכום של הלוואה רגילה, שמחושב משני מספרים של האדם והוא מאשר אותו",
        # No own capital makes no rolling plan, so the person hears it before the other questions,
        # and with the other three figures already given the plan is not tried.
        '"אין לי", גם כששאר הנתונים ידועים: אל תמשיך לשאלות הבאות ואל תקרא ל-open_rolling_plan',
        '"הלוואה מתגלגלת צריכה סכום שיש לך לשים."',
        '"מחיר המכירה צריך להיות גבוה מהסכום שיש לך לשים ב-10,000 ₪ לפחות. בלי זה אין בלון."',
        # The chat opens the regular loan itself, once the person agrees to its amount.
        '"לפתוח במקום זאת הלוואה רגילה על X ₪?", כש-X הוא מחיר הרכב פחות הסכום שיש לאדם לשים',
        'כשאחד מהשניים לא ידוע, שאל "על איזה סכום לפתוח הלוואה רגילה?"',
        "רק אחרי שהאדם אישר את הסכום, או כתב סכום אחר להלוואה, קרא ל-set_loan",
        "כשהאדם לא רוצה הלוואה רגילה, שאל שוב את השאלה הפתוחה",
        "כש-set_loan מסרב, אמור במשפט אחד למה ושאל על איזה סכום",
        'כשהאדם רוצה משכנתא: "את סוג ההלוואה אפשר לשנות בכרטיס למעלה."',
        # A figure given ahead of its question is said back, so the message does not read ignored.
        'פתח במשפט קצר שחוזר עליו ("רשמתי: מחיר המכירה 65,000 ₪."), ואז שאל על הבא שחסר',
        # Nothing holds an offer or a ceiling before the plan is built, so the person hears when.
        '"את ההצעה אפשר לתת אחרי שהתכנית תיבנה."',
        '"את ההחזר החודשי אפשר לקבוע אחרי שהתכנית תיבנה."',
        # A plan runs whole years.
        'מספר חודשים שמתחלק ב-12 הוא מספר השנים שלו ("48 חודשים" הם 4)',
        'כתוב "התכנית נבנית לשנים שלמות, מ-1 עד 7." ושאל שוב את השאלה השלישית',
        "כשהאדם שואל איזו הלוואה מתאימה לו",
    ],
)
def test_the_collecting_part_states_each_rule_of_its_answers(rule: str) -> None:
    assert rule in " ".join(SYSTEM_PROMPTS["collecting"].split())


@pytest.mark.parametrize(
    ("kind", "rule"),
    [
        # A sale below the balloon leaves a sum to bring, not a negative sum in hand.
        ("rolling", "כשהמחיר שבשאלה נמוך מהבלון, המכירה לא פורעת אותו: כתוב כמה חסר"),
        # One loan for the whole purchase is for neither part until the person says which.
        ("rolling", 'כתוב ב-lead_in "התכנית בנויה משתי הלוואות."'),
        # A prime track stated as its rate today is saved as said; the margin is code's to derive.
        ("rolling", "נשמר עם prime_rate_today: לעולם אל תשאל על המרווח ואל תחשב אותו"),
        ("loan", "נשמר עם prime_rate_today: לעולם אל תשאל על המרווח ואל תחשב אותו"),
        # The type of a balloon's or a grace offer's rate is one question, not three.
        ("loan", "'ריבית קבועה', 'פריים: זאת הריבית היום' ו-'פריים ועוד המספר הזה'"),
        ("loan", '"זאת בדיקה של הלוואה רגילה; להלוואה מתגלגלת אפשר לפתוח בדיקה חדשה."'),
    ],
)
def test_a_part_states_what_to_do_with_a_message_it_did_not_foresee(kind: str, rule: str) -> None:
    assert rule in " ".join(SYSTEM_PROMPTS[kind].split())


def test_the_collecting_part_sends_no_one_to_the_card_for_a_regular_loan() -> None:
    assert 'לבחור "רגילה"' not in " ".join(SYSTEM_PROMPTS["collecting"].split())


ROLLING_PLAN = RollingPlan(
    price=Decimal(150000), own_capital=Decimal(50000), sale_price=Decimal(90000), months=48
)
REGULAR_OFFER: Mapping[str, object] = {
    "principal": "60000",
    "term_months": 48,
    "rate_kind": "fixed",
    "annual_rate": "5.0",
    "cpi_linked": False,
    "method": "spitzer",
}
BALLOON_OFFER: Mapping[str, object] = {
    **REGULAR_OFFER,
    "principal": "40000",
    "annual_rate": "6.0",
    "method": "balloon",
    "balloon_amount": "40000",
}


def priced_by_part(loan: Mapping[str, object]) -> Simulation:
    """The spec's two payments, 1,382 and 200, by the repayment method."""
    (track,) = cast(list[Mapping[str, object]], loan["tracks"])
    balloon = track["method"] == "balloon"
    figures = replace(
        PRIME_SIMULATION.figures,
        peak_payment=Decimal(200 if balloon else 1382),
        balloon_due=Decimal(str(track["balloon_amount"])) if balloon else None,
    )
    return replace(PRIME_SIMULATION, figures=figures)


async def rolling_turn(world: World, *replies: AIMessage) -> tuple[ScriptedChatModel, list[Any]]:
    """Runs one turn of the rolling check; returns the model and the turn's own messages."""
    model = ScriptedChatModel(replies=list(replies))
    graph = run(world, model)
    config = check_config(PERSON, CHECK)
    earlier = (await graph.aget_state(config)).values.get("messages", [])
    state = await graph.ainvoke(said("הודעה"), config)
    return model, state["messages"][len(earlier) :]


@pytest.fixture
async def rolling(world: World) -> World:
    await world.checks.set_rolling(CHECK, ROLLING_PLAN, "רכב")
    world.engine.pricing = priced_by_part
    return world


PLAN_ARGS = {"price": "150000", "own_capital": "50000", "years": 4, "sale_price": "90000"}


@pytest.fixture
async def collecting(world: World) -> World:
    await world.sink.emit(CHECK, ROLLING_COLLECTING, {})
    world.engine.pricing = priced_by_part
    return world


async def test_a_collecting_turn_is_offered_its_two_tools_and_reads_its_part_and_the_date_alone(
    collecting: World,
) -> None:
    check = await collecting.checks.get(PERSON, CHECK)
    assert await turn_kind(check, collecting.deps.sink) == "collecting"

    model, _ = await rolling_turn(collecting, AIMessage("כמה עולה הרכב המתוכנן לרכישה?"))

    assert [set(offered) for offered in model.offered] == [COLLECTING_TOOLS]
    first, *rest = model.received[0]
    assert first.content == SYSTEM_PROMPTS["collecting"]
    today, said_now = rest
    assert today.text == f"today: {NOW.date().isoformat()}"
    assert isinstance(said_now, HumanMessage)


async def test_a_regular_loan_opened_while_collecting_goes_on_as_a_loans_turn(
    collecting: World,
) -> None:
    """The call after set_loan reads a loan's instructions, tools and state, so the same turn
    shows the term card."""
    model, messages = await rolling_turn(
        collecting, calls(("set_loan", {"amount": "100000"})), calls(("ask_term", {}))
    )

    assert [received[0].content for received in model.received] == [
        SYSTEM_PROMPTS["collecting"],
        SYSTEM_PROMPTS["loan"],
    ]
    assert LOAN_TOOLS <= set(model.offered[1])
    assert "open_rolling_plan" not in model.offered[1]
    assert "100000" in str(model.received[1][1].content)
    assert [message.status for message in tool_messages(messages)] == ["success", "success"]
    check = await collecting.checks.get(PERSON, CHECK)
    assert isinstance(check, LoanCheck) and check.loan == LoanRequest(None, Decimal(100000))
    assert await turn_kind(check, collecting.deps.sink) == "loan"


async def test_a_regular_loan_the_engine_refuses_leaves_the_check_collecting(
    collecting: World,
) -> None:
    collecting.engine.suggest_error = EngineError("principal must be at least 10000")
    model, messages = await rolling_turn(
        collecting, calls(("set_loan", {"amount": "5000"})), AIMessage("על איזה סכום?")
    )

    (refused,) = tool_messages(messages)
    assert refused.status == "error"
    assert "principal must be at least 10000" in refused.content
    assert model.received[1][0].content == SYSTEM_PROMPTS["collecting"]
    check = await collecting.checks.get(PERSON, CHECK)
    assert await turn_kind(check, collecting.deps.sink) == "collecting"


async def test_whatever_a_collecting_check_becomes_ends_the_collecting(collecting: World) -> None:
    await collecting.checks.set_loan(CHECK, LoanRequest(None, Decimal(45000)))
    check = await collecting.checks.get(PERSON, CHECK)
    assert await turn_kind(check, collecting.deps.sink) == "loan"


async def test_an_opened_plan_ends_the_turn_and_a_second_call_beside_it_opens_nothing(
    interleaving_collecting: World,
) -> None:
    collecting = interleaving_collecting
    model, messages = await rolling_turn(
        collecting, calls(("open_rolling_plan", PLAN_ARGS), ("open_rolling_plan", PLAN_ARGS))
    )

    assert len(model.received) == 1
    opened, refused = tool_messages(messages)
    assert opened.content == PLAN_OPENED
    assert "no longer new" in refused.content
    check = await collecting.checks.get(PERSON, CHECK)
    assert isinstance(check, RollingCheck) and check.plan == ROLLING_PLAN
    assert len(await collecting.options.list(CHECK)) == 2


@pytest.mark.parametrize(
    ("change", "refusal"),
    [
        ({"own_capital": "0"}, "own_capital must be greater than zero"),
        ({"years": 8}, "years must be a whole number"),
        ({"sale_price": "59999"}, "sale_price leaves the balloon loan under"),
        ({"sale_price": "145000"}, "sale_price leaves the regular loan under"),
    ],
)
async def test_figures_that_make_no_plan_are_refused_to_the_collecting_model_by_name(
    collecting: World, change: dict[str, object], refusal: str
) -> None:
    _, messages = await rolling_turn(
        collecting, calls(("open_rolling_plan", {**PLAN_ARGS, **change})), AIMessage("אי אפשר")
    )

    (refused,) = tool_messages(messages)
    assert refusal in refused.content
    assert f"The figure at fault is {next(iter(change))}" in refused.content
    check = await collecting.checks.get(PERSON, CHECK)
    assert await turn_kind(check, collecting.deps.sink) == "collecting"
    assert await collecting.options.list(CHECK) == []


async def test_a_rolling_check_s_turn_is_offered_its_tools_and_its_instructions(
    rolling: World,
) -> None:
    check = await rolling.checks.get(PERSON, CHECK)
    assert await turn_kind(check, rolling.deps.sink) == "rolling"

    model, _ = await rolling_turn(rolling, AIMessage("שלום"))

    (offered,) = model.offered
    # The run binds simulate_loan as the engine's tool, which prices loans outside the plan.
    assert set(offered) == ROLLING_TOOLS | {"ask", "show_chart"}
    assert model.received[0][0].content == SYSTEM_PROMPTS["rolling"]
    assert "rolling check: " in str(model.received[0][1].content)


async def test_a_rolling_turn_saves_both_offers_changes_the_plan_and_sets_the_ceiling(
    rolling: World,
) -> None:
    model, _ = await rolling_turn(
        rolling,
        calls(("save_offer", {"tracks": [REGULAR_OFFER], "lender": "קרן"})),
        calls(("save_offer", {"tracks": [BALLOON_OFFER], "lender": "מימון"})),
        calls(("set_ceiling", {"payment_ceiling": "1500"})),
        calls(("set_rolling_plan", {"sale_price": "80000"})),
        AIMessage("עדכנתי"),
    )

    check = await rolling.checks.get(PERSON, CHECK)
    assert isinstance(check, RollingCheck)
    assert check.plan == replace(ROLLING_PLAN, sale_price=Decimal(80000))
    assert (check.payment_ceiling, check.ceiling_source) == (1500, "stated")
    offers = await rolling.options.list(CHECK)
    assert [(offer.lender, offer.principal) for offer in offers] == [
        ("קרן", 70000),
        ("מימון", 30000),
    ]
    recommended = str(model.received[-1][-1].content)
    assert "payment_together: 1582" in recommended
    assert "pass the payment_ceiling by 82" in recommended


@pytest.mark.parametrize(
    ("change", "refusal"),
    [({"years": 8}, "years must be a whole number, 1 to 7"), ({"own_capital": "0"}, "own_capital")],
)
async def test_a_rolling_plan_that_does_not_fit_is_refused_to_the_model(
    rolling: World, change: dict[str, object], refusal: str
) -> None:
    _, messages = await rolling_turn(
        rolling, calls(("set_rolling_plan", change)), AIMessage("אי אפשר")
    )

    (refused,) = tool_messages(messages)
    assert refused.status == "error"
    assert refusal in refused.content
    check = await rolling.checks.get(PERSON, CHECK)
    assert isinstance(check, RollingCheck)
    assert check.plan == ROLLING_PLAN


async def test_a_lenders_no_leaves_a_rolling_check_with_both_examples_in_the_same_turn(
    rolling: World,
) -> None:
    """No recommendation is due with no real offer left, and the emptied part has its example
    before the model writes its reply."""
    smaller = {**BALLOON_OFFER, "principal": "30000", "balloon_amount": "30000"}
    await rolling_turn(rolling, calls(("save_offer", {"tracks": [smaller], "lender": "מימון"})))
    (waiting,) = await rolling.deps.awaiting.list(CHECK)

    model, _ = await rolling_turn(
        rolling,
        calls(("answer_offer_amount", {"awaiting_id": waiting.id, "covers": False})),
        AIMessage("אפשר לבקש הצעה מגורם אחר"),
    )

    assert await rolling.deps.awaiting.list(CHECK) == []
    held = await rolling.options.list(CHECK)
    assert [(part_of(option), option.source) for option in held] == [
        ("regular", "example"),
        ("balloon", "example"),
    ]
    assert await rolling.deps.rolling_recommendations.latest(CHECK) is None
    state = state_lines(model.received[-1][1].content)
    assert state["balloon_example"].startswith(held[1].id)


class YieldingEngine(FakeLoanEngine):
    """Lets every other running task go on before each answer, as an engine across a network does,
    so tool calls that run at once interleave at each price they take."""

    async def simulate(self, loan: Mapping[str, object]) -> Simulation:
        await asyncio.sleep(0)
        return await super().simulate(loan)

    async def suggest(
        self, principal: Decimal, term_months: int, *, mortgage: bool
    ) -> list[Mapping[str, object]]:
        await asyncio.sleep(0)
        return await super().suggest(principal, term_months, mortgage=mortgage)


class SeparateTransactions:
    """transaction, failing when a task opens one while another task's is open: in the database
    two such saves of one check may each wait for a row the other has locked."""

    def __init__(self, transaction: Transaction) -> None:
        self._transaction = transaction
        self._holder: asyncio.Task[Any] | None = None

    @asynccontextmanager
    async def __call__(self) -> AsyncIterator[None]:
        outer, task = self._holder, asyncio.current_task()
        assert outer in (None, task), "two saves of one check are open at once"
        self._holder = task
        try:
            async with self._transaction():
                yield
        finally:
            self._holder = outer


def interleaved(world: World, monkeypatch: pytest.MonkeyPatch) -> World:
    """world, whose tool calls that run at once interleave as they would over a real database."""
    get = world.checks.get

    async def yielding_get(user_id: str, check_id: str) -> Check:
        """Lets the other tasks go on before each read of the check, as a database does."""
        await asyncio.sleep(0)
        return await get(user_id, check_id)

    monkeypatch.setattr(world.checks, "get", yielding_get)
    engine = YieldingEngine(pricing=priced_by_part)
    transaction = SeparateTransactions(world.deps.transaction)
    deps = replace(world.deps, engine=engine, transaction=transaction)
    return replace(world, engine=engine, deps=deps)


@pytest.fixture
def interleaving(rolling: World, monkeypatch: pytest.MonkeyPatch) -> World:
    return interleaved(rolling, monkeypatch)


@pytest.fixture
def interleaving_collecting(collecting: World, monkeypatch: pytest.MonkeyPatch) -> World:
    return interleaved(collecting, monkeypatch)


@pytest.mark.parametrize("plan_first", [True, False])
async def test_a_plan_change_and_an_offer_of_one_reply_leave_what_one_after_the_other_would(
    interleaving: World, plan_first: bool
) -> None:
    world = interleaving
    await rolling_turn(
        world,
        calls(("save_offer", {"tracks": [BALLOON_OFFER], "lender": "מימון"})),
        AIMessage("שמרתי"),
    )
    both = [
        ("set_rolling_plan", {"price": "160000"}),
        ("save_offer", {"tracks": [REGULAR_OFFER], "lender": "קרן"}),
    ]

    await rolling_turn(world, calls(*(both if plan_first else reversed(both))), AIMessage("עדכנתי"))

    regular = [o for o in await world.options.list(CHECK) if part_of(o) == "regular"]
    waiting = [offer.amount for offer in await world.deps.awaiting.list(CHECK)]
    # An offer of 60,000 saved after the plan's 70,000 waits on its lender beside the example; one
    # saved before it is priced again.
    assert ([(o.source, o.principal) for o in regular], waiting) == (
        ([("example", 70000)], [60000]) if plan_first else ([("offer", 70000)], [])
    )
    assert await RollingTools(PERSON, CHECK, world.deps).recommend_when_due() is None


async def test_a_rolling_reply_that_asks_beside_a_save_runs_both_and_ends_the_turn(
    interleaving: World,
) -> None:
    """The question tool reads the whole reply from the graph's state."""
    _, messages = await rolling_turn(
        interleaving,
        calls(
            ("save_offer", {"tracks": [REGULAR_OFFER], "lender": "קרן"}),
            ("ask", {"question": {"text": "מה הריבית?"}}),
        ),
    )

    assert [(m.name, m.status) for m in tool_messages(messages)] == [
        ("save_offer", "success"),
        ("ask", "success"),
    ]


async def test_a_loans_calls_of_one_reply_run_together(world: World) -> None:
    await world.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(60000)))
    await world.checks.set_term(CHECK, 48)
    both_pricing = asyncio.Barrier(2)

    class MeetingEngine(FakeLoanEngine):
        async def simulate(self, loan: Mapping[str, object]) -> Simulation:
            async with asyncio.timeout(5):
                await both_pricing.wait()
            return await super().simulate(loan)

    world = replace(world, deps=replace(world.deps, engine=MeetingEngine(pricing=priced_by_part)))
    offers = [
        ("save_offer", {"tracks": [{**REGULAR_OFFER, "annual_rate": rate}], "lender": "קרן"})
        for rate in ("5.0", "4.0")
    ]

    await rolling_turn(world, calls(*offers), AIMessage("שמרתי"))

    assert len(await world.options.list(CHECK)) == 2


@pytest.mark.parametrize("same_offer", [True, False])
async def test_two_corrections_of_one_reply_are_saved_one_after_the_other(
    interleaving: World, same_offer: bool
) -> None:
    world = interleaving
    await rolling_turn(
        world,
        calls(("save_offer", {"tracks": [REGULAR_OFFER], "lender": "קרן"})),
        calls(("save_offer", {"tracks": [BALLOON_OFFER], "lender": "קרן"})),
        AIMessage("שמרתי"),
    )
    regular, balloon = [offer.id for offer in await world.options.list(CHECK)]

    def correction(offer: Mapping[str, object], rate: str, replaced: str) -> tuple[str, Any]:
        track = {**offer, "annual_rate": rate}
        return "save_offer", {"tracks": [track], "lender": "קרן", "replaces": [replaced]}

    _, messages = await rolling_turn(
        world,
        calls(
            correction(REGULAR_OFFER, "4.5", regular),
            correction(REGULAR_OFFER, "4.0", regular)
            if same_offer
            else correction(BALLOON_OFFER, "5.5", balloon),
        ),
        AIMessage("תיקנתי"),
    )

    held = [
        (part_of(offer), cast(Any, offer.loan["tracks"])[0]["annual_rate"])
        for offer in await world.options.list(CHECK)
    ]
    if same_offer:
        assert sorted(held) == [("balloon", "6.0"), ("regular", "4.5")]
        (refused,) = [each for each in tool_messages(messages) if each.status == "error"]
        assert f"replaces names {regular!r}, no option of this check" in refused.content
    else:
        assert sorted(held) == [("balloon", "5.5"), ("regular", "4.5")]
    assert await RollingTools(PERSON, CHECK, world.deps).recommend_when_due() is None


async def test_an_unknown_awaiting_id_of_a_rolling_check_is_refused_to_the_model(
    rolling: World,
) -> None:
    _, messages = await rolling_turn(
        rolling,
        calls(("answer_offer_amount", {"awaiting_id": "option-99", "covers": True})),
        AIMessage("איזו הצעה?"),
    )

    (refused,) = tool_messages(messages)
    assert "holds no awaiting offer 'option-99'" in refused.content


async def test_a_recommendation_made_after_a_card_ended_the_turn_reaches_the_next_one(
    rolling: World,
) -> None:
    await rolling_turn(
        rolling,
        calls(("save_offer", {"tracks": [REGULAR_OFFER], "lender": "קרן"})),
        AIMessage("שמרתי"),
    )
    smaller = {**BALLOON_OFFER, "principal": "30000", "balloon_amount": "30000"}
    await rolling_turn(rolling, calls(("save_offer", {"tracks": [smaller], "lender": "מימון"})))
    # What the runner does once a card ended the turn.
    await RollingTools(PERSON, CHECK, rolling.deps).recommend_when_due()

    model, _ = await rolling_turn(rolling, AIMessage("הנה"))

    recommendation = state_lines(model.received[0][1].content)["recommendation"]
    assert "(lender קרן, highest monthly payment 1382)" in recommendation
    assert "balloon part: no compared offer" in recommendation
    assert "payment_together 1582" in recommendation


async def test_a_partial_balloon_is_refused_to_the_model_with_the_reason(rolling: World) -> None:
    partial = {**BALLOON_OFFER, "balloon_amount": "25000"}

    _, messages = await rolling_turn(
        rolling,
        calls(("save_offer", {"tracks": [partial], "lender": "מימון"})),
        AIMessage("הבלון נפרע כולו בסוף"),
    )

    (refused,) = tool_messages(messages)
    assert refused.status == "error"
    assert "repaid whole at the end" in refused.content
    assert {option.source for option in await rolling.options.list(CHECK)} == {"example"}


async def test_a_rolling_turn_reads_an_offer_in_words_for_the_regular_part(rolling: World) -> None:
    rolling.engine.readings = readings_of(
        reading("fixed_unlinked", "5.0", "1382", "5.0", "60000", 48),
        reading("fixed_linked", "5.0", "1400", "5.0", "60000", 48),
    )

    model, messages = await rolling_turn(
        rolling, calls(("read_offer", {"part": "regular", "lender": "בנק", "stated_rate": "5"}))
    )

    assert len(model.received) == 1, "the card on the screen ends the turn"
    assert messages[-1].content == READING_ON_SCREEN
    (offer,) = await rolling.deps.awaiting.list(CHECK)
    assert (offer.lender, offer.amount, offer.term_months) == ("בנק", 60000, 48)


async def test_a_rolling_turn_reads_a_balloon_in_words_and_the_card_ends_the_turn(
    rolling: World,
) -> None:
    rolling.engine.readings = readings_of(
        reading("fixed_unlinked", "6", "200.00", "6", "40000", 48, interest_only=True),
        reading("prime_margin", "1.25", "200.00", "6", "40000", 48, interest_only=True),
        payment_rate="6",
    )
    typed = {"part": "balloon", "lender": "מימון", "monthly_payment": "200"}

    model, messages = await rolling_turn(rolling, calls(("read_offer", typed)))

    assert len(model.received) == 1, "the card on the screen ends the turn"
    assert messages[-1].content == READING_ON_SCREEN
    (offer,) = await rolling.deps.awaiting.list(CHECK)
    assert (offer.lender, offer.amount, offer.term_months) == ("מימון", 40000, 48)
    assert not any(option.source == "offer" for option in await rolling.options.list(CHECK))


async def test_a_loans_read_offer_takes_no_part(world: World) -> None:
    await car_loan_of_60_months(world)
    typed = {"part": "balloon", "lender": "מימון", "monthly_payment": "200"}
    _, messages = await rolling_turn(world, calls(("read_offer", typed)), AIMessage("שגיאה"))

    (result,) = tool_messages(messages)
    assert result.status == "error"
    assert "part" in str(result.content)


async def test_a_rolling_turn_prefers_the_offer_the_person_chose(rolling: World) -> None:
    dearer = {**REGULAR_OFFER, "annual_rate": "6.5"}
    await rolling_turn(
        rolling,
        calls(("save_offer", {"tracks": [REGULAR_OFFER], "lender": "קרן"})),
        calls(("save_offer", {"tracks": [dearer], "lender": "בנק"})),
        AIMessage("שמרתי"),
    )
    chosen = next(o for o in await rolling.options.list(CHECK) if o.lender == "בנק")

    _, messages = await rolling_turn(
        rolling,
        calls(("choose_option", {"option_id": chosen.id, "person_words": "את הבנק"})),
        AIMessage("עדכנתי"),
    )

    (result,) = tool_messages(messages)
    assert f"regular_preferred_option_id: {chosen.id}" in result.content
    stored = await rolling.deps.rolling_recommendations.latest(CHECK)
    assert stored is not None
    assert (stored.regular.preferred, stored.regular.person_choice) == (chosen.id, chosen.id)


async def test_a_rolling_turn_shows_one_scenario_table_and_reads_it_by_part(
    rolling: World,
) -> None:
    on_scenario = ScenarioFigures(
        cpi_per_year=Decimal(5),
        prime_per_year=Decimal(0),
        cpi_like_last_years=None,
        prime_like_last_years=None,
        first_payment=Decimal(1382),
        max_payment=Decimal(1382),
        total_paid=Decimal(66336),
    )
    # The two examples, each on the scenario and in today's calculation.
    rolling.engine.scenarios = [on_scenario] * 4

    _, messages = await rolling_turn(
        rolling, calls(("show_scenario", {"cpi_per_year": "5"})), AIMessage("הדוגמא מועדפת")
    )

    (result,) = tool_messages(messages)
    assert "Of the regular part: " in result.content
    assert "Of the balloon part: " in result.content
    (table,) = [event.data for event in rolling.sink.events if event.type == SCENARIO_SHOWN]
    assert len(table["rows"]) == 2


async def test_a_rolling_turn_saves_finances_and_derives_the_ceiling(rolling: World) -> None:
    await rolling_turn(
        rolling,
        calls(("update_finances", {"net_fixed_income": "12000"})),
        calls(("update_finances", {"fixed_expenses": "8000"})),
        AIMessage("נשמר"),
    )

    check = await rolling.checks.get(PERSON, CHECK)
    assert isinstance(check, RollingCheck)
    assert (check.payment_ceiling, check.ceiling_source) == (
        rolling.engine.bounds.payment_ceiling,
        "finances",
    )


async def test_a_rolling_turn_that_shows_the_status_ends_with_no_reply(rolling: World) -> None:
    model, messages = await rolling_turn(rolling, calls(("show_status", {})))

    assert len(model.received) == 1
    assert messages[-1].name == "show_status"
    assert STATUS_SHOWN in [event.type for event in rolling.sink.events]


@pytest.mark.parametrize(
    ("question", "refusal"),
    [
        ({"field": "own_capital"}, "own_capital is already known: 50000"),
        ({"field": "amount"}, "amount is already known: 100000"),
        ({"offer_clone": True}, "a rolling check is not cloned"),
    ],
)
async def test_a_rolling_check_is_not_asked_what_its_plan_holds_nor_for_a_clone(
    rolling: World, question: dict[str, object], refusal: str
) -> None:
    _, messages = await rolling_turn(
        rolling,
        calls(("ask", {"question": question})),
        calls(("ask", {"question": {"text": "מה הריבית?"}})),
    )

    refused, asked = tool_messages(messages)
    assert refusal in refused.content
    assert asked.content == ASKED_RESULT


def state_lines(block: Any) -> dict[str, str]:
    return dict(line.split(": ", 1) for line in str(block).splitlines())


def test_the_instructions_say_where_a_statement_comes_from_and_hold_no_address() -> None:
    for kind in TURN_KINDS:
        # A turn that collects a rolling plan's figures leads to the card for a mortgage.
        assert ("במוקד המשכנתאות של הבנק" in SYSTEM_PROMPTS[kind]) == (kind != "collecting")
        assert not re.findall(r"https?://|www\.", SYSTEM_PROMPTS[kind])
        assert not re.findall(r"\*\d{4}", SYSTEM_PROMPTS[kind])


async def test_tool_activity_names_every_agent_tool(world: World) -> None:
    """The page shows a Hebrew activity for each tool a turn.step names, from toolActivity.ts."""
    model = ScriptedChatModel(replies=[])
    run(world, model, [])
    activity = (Path(__file__).parents[3] / "frontend/src/check/toolActivity.ts").read_text(
        encoding="utf-8"
    )
    named = set(re.findall(r"^  ([a-z_]+): '", activity, re.MULTILINE))
    # The admins' tool is bound on their graph alone.
    assert named == {tool.name for tool in model.tools} | MODEL_ENGINE_TOOLS | {"ask_prime_average"}


async def test_each_model_call_publishes_its_step_and_the_tools_it_chose(world: World) -> None:
    await car_loan_of_60_months(world)
    model = ScriptedChatModel(
        replies=[calls(("set_ceiling", {"amount": "3000"})), AIMessage("נשמר")]
    )

    await run(world, model).ainvoke(said("עד 3,000 בחודש"), check_config(PERSON, CHECK))

    steps = [event.data for event in world.sink.live if event.type == TURN_STEP]
    assert steps == [
        {"step": 1, "tools": []},
        {"step": 1, "tools": ["set_ceiling"]},
        {"step": 2, "tools": []},
    ]


async def test_every_tool_the_system_prompt_names_is_bound(world: World) -> None:
    model = ScriptedChatModel(replies=[])
    run(world, model, [engine_tool(name) for name in sorted(MODEL_ENGINE_TOOLS)])

    identifiers = set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", SYSTEM_PROMPT))
    tool_fields = {
        *SetLoanArgs.model_fields,
        *AskTermArgs.model_fields,
        *AskOfferArgs.model_fields,
        *OfferTrackArgs.model_fields,
        *SetTermArgs.model_fields,
        *SetCeilingArgs.model_fields,
        *UpdateFinancesArgs.model_fields,
        *TrackArgs.model_fields,
        *AskQuestion.model_fields,
        *AskArgs.model_fields,
        *ChooseOptionArgs.model_fields,
        *ReportTakenArgs.model_fields,
        *TakenPaidArgs.model_fields,
        *PrimeMoveArgs.model_fields,
        *IfPrimeMovesArgs.model_fields,
        *ReadOfferArgs.model_fields,
        *ShowScenarioArgs.model_fields,
        *SetRollingPlanArgs.model_fields,
    }
    state_keys = {
        line.split(":")[0] for line in (await turn_state(PERSON, CHECK, world.deps)).splitlines()
    }
    # The keys only a mortgage folder's state holds, which CHECK is not, and the one only a check
    # with a confirmed taken loan holds.
    state_keys |= {"tracks_total", "mortgage_payment_ceiling", "taken_loan"}
    # Keys of a tool's result that the prompt tells the model how to use.
    result_keys = {
        "preferred_ceiling_margin",
        "alternative_ceiling_margin",
        "payment_changes",
        "payment_after_grace",
        "worst_case",
        "preferred_figures",
        "alternative_figures",
        "preferred_price",
        "alternative_price",
        "only_option",
        "preferred_unchanged",
        "interest_cost",
        "rate_today",
        "total_paid_in_past_periods",
        "total_paid",
        "worst_past_payment",
        "peak_payment",
        "next_step",
        "payment_together",
        "others_total",
        "chosen_total",
        "first_payment_total",
        "first_payment_total_before",
        "above_average",
        "difference_total",
        "mortgage_first_payment",
        "not_above_average",
        "not_compared",
        "with_no_repayment",
        "lower_payment",
        "shorter_term",
    }
    named_tools = (
        (identifiers - set(get_args(OptionSource)) - set(get_args(QuestionField)) - tool_fields)
        - state_keys
        - result_keys
    )
    assert "choose_option" in named_tools
    assert named_tools <= {tool.name for tool in model.tools}
    assert re.search(r"\bask\b", SYSTEM_PROMPT)
    assert "ask" in {tool.name for tool in model.tools}


async def test_ask_ends_the_turn_after_the_tool_node(world: World) -> None:
    model = ScriptedChatModel(
        replies=[
            AIMessage(
                content="כדי להעריך אני צריך כמה מספרים.",
                tool_calls=[
                    {
                        "name": "ask",
                        "args": {"question": {"field": "net_fixed_income"}},
                        "id": "call-ask-0",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage("never reached"),
        ]
    )
    graph = run(world, model)
    state = await graph.ainvoke(said("רוצה מכונית"), check_config(PERSON, CHECK))
    assert len(model.received) == 1
    assert isinstance(state["messages"][-1], ToolMessage)
    assert state["messages"][-1].content == ASKED_RESULT
    assert [e.type for e in world.sink.events] == [QUESTION_ASKED]
    assert world.sink.events[0].data == {
        "question": {
            "field": "net_fixed_income",
            "text": None,
            "choices": None,
            "offer_clone": False,
        },
        "lead_in": None,
    }


async def test_ask_offer_ends_the_turn_with_the_form_on_the_screen(world: World) -> None:
    await world.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(60000)))
    track = {"rate_kind": "prime", "rate": "0.5", "cpi_linked": False}
    model = ScriptedChatModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "ask_offer",
                        "args": {"lender": "קרן הפנסיה", "tracks": [track]},
                        "id": "call-offer-0",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage("never reached"),
        ]
    )
    graph = run(world, model)
    state = await graph.ainvoke(said("קיבלתי הצעה מקרן הפנסיה"), check_config(PERSON, CHECK))
    assert len(model.received) == 1
    assert state["messages"][-1].content == ASKED_RESULT
    assert world.sink.events[-1].data == {
        "question": {
            "kind": "offer",
            "lender": "קרן הפנסיה",
            "tracks": [track],
            "max_term_months": None,
        },
        "lead_in": None,
    }


async def test_ask_schema_shown_to_the_model_hides_the_injected_state(world: World) -> None:
    model = ScriptedChatModel(replies=[])
    run(world, model)
    ask = next(tool for tool in model.tools if tool.name == "ask")
    assert set(ask.tool_call_schema.model_json_schema()["properties"]) == {"question", "lead_in"}


async def test_two_ask_calls_with_equal_ids_are_still_two_questions(world: World) -> None:
    def ask_call(field: str) -> Any:
        return {"name": "ask", "args": {"question": {"field": field}}, "id": "same"}

    twice = AIMessage(
        content="", tool_calls=[ask_call("net_fixed_income"), ask_call("fixed_expenses")]
    )
    model = ScriptedChatModel(replies=[twice, AIMessage("סליחה")])
    graph = run(world, model)
    await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))
    assert world.sink.events == []
    assert len(model.received) == 2


async def test_ask_ends_the_turn_even_when_a_sibling_call_fails(world: World) -> None:
    model = ScriptedChatModel(
        replies=[
            calls(
                ("update_finances", {"net_fixed_income": "-5"}),
                ("ask", {"question": {"field": "net_fixed_income"}}),
            ),
            AIMessage("never reached"),
        ]
    )
    graph = run(world, model)
    state = await graph.ainvoke(said("יש לי מינוס"), check_config(PERSON, CHECK))
    assert len(model.received) == 1
    results = tool_messages(state["messages"])
    assert {r.status for r in results} == {"error", "success"}


async def test_a_refused_ask_returns_to_the_model(world: World) -> None:
    await world.deps.finances.set(PERSON, Finances(net_fixed_income=Decimal(12000)))
    model = ScriptedChatModel(
        replies=[
            calls(("ask", {"question": {"field": "net_fixed_income"}})),
            AIMessage("אז נמשיך"),
        ]
    )
    graph = run(world, model)
    state = await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))
    assert len(model.received) == 2
    assert state["messages"][-1].content == "אז נמשיך"


async def test_two_asks_in_one_message_are_both_refused(world: World) -> None:
    model = ScriptedChatModel(
        replies=[
            calls(
                ("ask", {"question": {"field": "net_fixed_income"}}),
                ("ask", {"question": {"field": "fixed_expenses"}}),
            ),
            AIMessage("אשאל אחת"),
        ]
    )
    graph = run(world, model)
    state = await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))
    assert all(r.status == "error" for r in tool_messages(state["messages"]))
    assert not [e for e in world.sink.events if e.type == QUESTION_ASKED]
    assert len(model.received) == 2


async def test_ask_schema_wants_exactly_one_of_field_and_text(world: World) -> None:
    model = ScriptedChatModel(
        replies=[
            calls(("ask", {"question": {"field": "amount", "text": "כמה?"}})),
            calls(("ask", {"question": {"choices": ["כן"]}})),
            AIMessage("אתקן"),
        ]
    )
    graph = run(world, model)
    state = await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))
    assert all(r.status == "error" for r in tool_messages(state["messages"]))
    assert len(model.received) == 3


async def test_ask_refuses_an_empty_question_and_a_single_choice(world: World) -> None:
    model = ScriptedChatModel(
        replies=[
            calls(("ask", {"question": {"text": ""}})),
            calls(("ask", {"question": {"text": "איזה רכב?", "choices": ["חדש"]}})),
            AIMessage("אתקן"),
        ]
    )
    graph = run(world, model)
    state = await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))
    empty, single = tool_messages(state["messages"])
    assert (empty.status, single.status) == ("error", "error")
    assert "text" in str(empty.content) and "choices" in str(single.content)
    assert not world.sink.events
    assert len(model.received) == 3


async def test_ask_offers_a_clone_only_after_a_recommendation(world: World) -> None:
    offer = ("ask", {"question": {"offer_clone": True}})
    model = ScriptedChatModel(replies=[calls(offer), AIMessage("אין עוד המלצה")])
    graph = run(world, model)
    state = await graph.ainvoke(said("ומה עם 1,000 בחודש?"), check_config(PERSON, CHECK))
    assert tool_messages(state["messages"])[0].status == "error"
    assert not world.sink.events

    await world.recommendations.save(Recommendation(CHECK, "o1", None, "כי", Decimal(1), None, NOW))
    model.replies.append(calls(offer))
    await graph.ainvoke(said("ומה עם 1,000 בחודש?"), check_config(PERSON, CHECK))
    assert [e.data for e in world.sink.events] == [
        {
            "question": {"field": None, "text": None, "choices": None, "offer_clone": True},
            "lead_in": None,
        }
    ]


async def test_ask_schema_keeps_a_clone_offer_free_of_field_text_and_choices(world: World) -> None:
    model = ScriptedChatModel(
        replies=[
            calls(("ask", {"question": {"offer_clone": True, "text": "לשכפל?"}})),
            AIMessage("אתקן"),
        ]
    )
    graph = run(world, model)
    state = await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))
    assert tool_messages(state["messages"])[0].status == "error"


async def test_state_block_carries_page_saved_figures_without_a_tool_call(world: World) -> None:
    await world.deps.finances.set(PERSON, Finances(net_fixed_income=Decimal(8000)))
    await world.checks.set_loan(CHECK, LoanRequest("מכונית", Decimal(60000)))
    model = ScriptedChatModel(replies=[AIMessage("קיבלתי")])
    graph = run(world, model)
    await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))
    (seen,) = model.received
    block = seen[1].content
    assert "net_fixed_income: 8000" in block
    assert "fixed_expenses: not told" in block
    assert "missing: fixed_expenses" in block
    assert "מכונית" in block and "60000" in block


async def test_state_block_is_fresh_within_a_turn_and_never_checkpointed(world: World) -> None:
    model = ScriptedChatModel(
        replies=[calls(("update_finances", {"net_fixed_income": "5000"})), AIMessage("נשמר")]
    )
    graph = run(world, model)
    config = check_config(PERSON, CHECK)
    state = await graph.ainvoke(said("אני מרוויח 5000 נטו"), config)
    first, second = model.received
    assert "net_fixed_income: not told" in first[1].content
    assert "net_fixed_income: 5000" in second[1].content
    assert not [m for m in state["messages"] if isinstance(m, SystemMessage)]
    snapshot = await graph.aget_state(config)
    assert not [m for m in snapshot.values["messages"] if isinstance(m, SystemMessage)]


def recommendation_text() -> AIMessage:
    return AIMessage(f"**{RECOMMENDATION_HEADING}:** בנק לאומי, 2,028 ₪ בחודש.\nזאת הזולה")


async def test_a_recommendation_section_on_a_check_with_none_is_redone(world: World) -> None:
    model = ScriptedChatModel(replies=[recommendation_text(), AIMessage("אין עדיין המלצה")])
    graph = run(world, model)

    state = await graph.ainvoke(said("לקחת הלוואה"), check_config(PERSON, CHECK))

    assert len(model.received) == 2
    assert "the check has no recommendation" in model.received[1][-1].content
    assert [message.content for message in state["messages"]] == [
        "לקחת הלוואה",
        "אין עדיין המלצה",
    ]


async def test_an_evaluation_of_one_offer_on_a_check_with_none_is_redone(
    world: World,
) -> None:
    evaluation = AIMessage(f"**{EVALUATION_HEADING}**\nההצעה של לאומי")
    model = ScriptedChatModel(replies=[evaluation, AIMessage("עוד אין הצעה")])
    graph = run(world, model)

    state = await graph.ainvoke(said("הצעה"), check_config(PERSON, CHECK))

    assert len(model.received) == 2
    assert "the check has no recommendation" in model.received[1][-1].content
    assert state["messages"][-1].content == "עוד אין הצעה"


async def test_a_recommendation_is_redone_only_once(world: World) -> None:
    model = ScriptedChatModel(replies=[recommendation_text(), recommendation_text()])
    graph = run(world, model)

    state = await graph.ainvoke(said("לקחת הלוואה"), check_config(PERSON, CHECK))

    assert len(model.received) == 2
    assert RECOMMENDATION_HEADING in state["messages"][-1].content


async def test_a_recommendation_section_stands_once_the_check_has_a_recommendation(
    world: World,
) -> None:
    await world.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(80000)))
    world.engine.simulations = [PRIME_SIMULATION]
    first = ScriptedChatModel(
        replies=[calls(("save_offer", {"tracks": [PRIME_TRACK]})), recommendation_text()]
    )
    await run(world, first).ainvoke(said("הצעה"), check_config(PERSON, CHECK))
    assert len(first.received) == 2

    second = ScriptedChatModel(replies=[recommendation_text()])
    await run(world, second).ainvoke(said("מה ההמלצה?"), check_config(PERSON, CHECK))

    assert len(second.received) == 1


def test_the_recommendation_heading_is_the_one_the_system_prompt_asks_for() -> None:
    assert f"**{RECOMMENDATION_HEADING}:**" in SYSTEM_PROMPT
    assert f"**{EVALUATION_HEADING}:**" in SYSTEM_PROMPT


def test_the_page_links_the_headings_the_system_prompt_writes() -> None:
    """The page turns a recommendation reply's heading into a link to the card, so it reads the
    same two headings the prompt has the model write."""
    copy = (Path(__file__).parents[3] / "frontend/src/check/copy.ts").read_text(encoding="utf-8")
    assert f"REPLY_HEADINGS = ['{RECOMMENDATION_HEADING}', '{EVALUATION_HEADING}']" in copy


def test_the_prompt_keeps_the_recommendation_message_to_the_decision_and_its_links() -> None:
    """The card beside the conversation holds every figure, so the message that presents a
    recommendation is the decision and its reason in words, written with the phrases the page
    links into the card (the heading, the lenders' names and "בסך הכול"), and no figure of the
    card besides the preferred payment."""
    flat = " ".join(SYSTEM_PROMPT.split())
    assert "## הודעת ההמלצה" in SYSTEM_PROMPT
    assert "קצרה ככל האפשר, ועדיין מבהירה את ההחלטה" in flat
    assert "השורה השנייה היא הסיבה, במילים ובלי מספרים, עם החלופה בשמה" in flat
    assert '"היא הזולה בסך הכול מבין ההצעות שבתקרה שלך, ואחריה קרן פנסיה הראל."' in flat
    for dropped in ("שתיים-שלוש שורות", "בלי כותרות של חלקים", "המסלולים שבדקתי", '"חלופה:"'):
        assert dropped not in flat, dropped


def test_the_prompt_names_the_phrases_the_page_links_into_the_card() -> None:
    copy = (Path(__file__).parents[3] / "frontend/src/check/copy.ts").read_text(encoding="utf-8")
    assert "export const REPLY_TOTAL = 'בסך הכול'" in copy
    assert 'המילים "בסך הכול" מובילות לטבלת ההשוואה' in " ".join(SYSTEM_PROMPT.split())


def test_the_prompt_names_examples_only_by_the_counts_and_prices_every_offer() -> None:
    assert "option_counts" in SYSTEM_PROMPT
    for key in ("interest_cost", "rate_today", "preferred_price", "only_option"):
        assert key in SYSTEM_PROMPT, key
    assert "מתחת לתקרה" in SYSTEM_PROMPT


async def test_a_reply_with_an_english_word_is_rewritten_once(world: World) -> None:
    model = ScriptedChatModel(
        replies=[
            AIMessage("מטרה: מכונית, price: 50,000 ₪"),
            AIMessage("מטרה: מכונית, מחיר 50,000 ₪"),
        ]
    )
    graph = run(world, model)

    state = await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))

    assert len(model.received) == 2
    assert "English" in model.received[1][-1].content
    assert state["messages"][-1].content == "מטרה: מכונית, מחיר 50,000 ₪"


@pytest.mark.parametrize(
    "promise",
    [
        "טוב — אני הולך לחשב ולעדכן את ההשוואה. זה לוקח כמה שניות. אעדכן כשתהיה התוצאה.",
        "אחזור אליך עם ההשוואה",
        "אני הולכת לבדוק את זה",
        "אם תרצה, אחזור ואחשב את ההחזר בכל שנה",
        "רוצה שאחשב את זה?",
    ],
)
async def test_a_reply_promising_later_results_is_rewritten_once(
    world: World, promise: str
) -> None:
    model = ScriptedChatModel(replies=[AIMessage(promise), AIMessage("אין לי דרך לחזות את המדד")])
    graph = run(world, model)

    state = await graph.ainvoke(said("תשווה"), check_config(PERSON, CHECK))

    assert len(model.received) == 2
    assert "sees nothing after" in model.received[1][-1].content
    assert [message.content for message in state["messages"][1:]] == ["אין לי דרך לחזות את המדד"]


async def test_a_promise_is_rewritten_only_once(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage("אעדכן בקרוב"), AIMessage("אעדכן בקרוב")])
    graph = run(world, model)

    state = await graph.ainvoke(said("תשווה"), check_config(PERSON, CHECK))

    assert len(model.received) == 2
    assert state["messages"][-1].content == "אעדכן בקרוב"


def test_the_prompt_ends_every_turn_with_its_answer_and_sends_a_named_future_to_its_tool() -> None:
    assert "## התשובה נגמרת בתור הזה" in SYSTEM_PROMPT
    assert "show_scenario" in SYSTEM_PROMPT
    assert "total_paid_in_past_periods" in SYSTEM_PROMPT


async def test_a_reply_holding_a_nul_character_is_rewritten(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage("מטרה: מכו\x00נית"), AIMessage("מטרה: מכונית")])
    graph = run(world, model)

    state = await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))

    assert "NUL" in model.received[1][-1].content
    assert [message.content for message in state["messages"][1:]] == ["מטרה: מכונית"]


async def test_an_english_word_is_rewritten_only_once(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage("price: 1"), AIMessage("price: 1")])
    graph = run(world, model)

    state = await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))

    assert len(model.received) == 2
    assert state["messages"][-1].content == "price: 1"


async def test_an_english_name_the_person_wrote_stands(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage("קיבלתי הצעה מ-Max")])
    graph = run(world, model)

    await graph.ainvoke(said("הצעה מ-Max"), check_config(PERSON, CHECK))

    assert len(model.received) == 1


async def test_a_rewritten_reply_is_logged_as_a_warning_naming_its_english_words(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    model = ScriptedChatModel(
        replies=[AIMessage("ההפרש slight, price 3"), AIMessage("ההפרש במקצת, מחיר 3")]
    )

    with caplog.at_level(logging.WARNING):
        await run(world, model).ainvoke(said("שלום"), check_config(PERSON, CHECK))

    (record,) = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "price, slight" in record.getMessage()
    assert CHECK in record.getMessage()


async def test_a_hebrew_reply_with_numbers_and_shekels_stands(world: World) -> None:
    model = ScriptedChatModel(replies=[AIMessage("פריים + 1.5% ל-30 חודשים: 1,322 ₪")])
    graph = run(world, model)

    await graph.ainvoke(said("שלום"), check_config(PERSON, CHECK))

    assert len(model.received) == 1


async def test_ask_term_ends_the_turn(world: World) -> None:
    await world.checks.set_loan(CHECK, LoanRequest(None, Decimal(80000)))
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    model = ScriptedChatModel(replies=[calls(("ask_term", {})), AIMessage("never reached")])
    graph = run(world, model)

    state = await graph.ainvoke(said("אני צריך הלוואה של 80,000"), check_config(PERSON, CHECK))

    assert len(model.received) == 1
    assert state["messages"][-1].content == ASKED_RESULT
    assert [e.data for e in world.sink.events] == [
        {
            "question": {
                "kind": "term",
                "term_months": 24,
                "first_payment": "1887.99",
                "basis": {"kind": "first_payment_target", "amount": "1000", "fits": True},
                "market": {"rate": "7.9", "month": "2026-08-01", "mortgage": False},
            },
            "lead_in": None,
        }
    ]


async def test_ask_term_and_ask_in_one_message_are_both_refused(world: World) -> None:
    await world.checks.set_loan(CHECK, LoanRequest(None, Decimal(80000)))
    model = ScriptedChatModel(
        replies=[
            calls(("ask_term", {}), ("ask", {"question": {"field": "purpose"}})),
            AIMessage("אשאל אחת"),
        ]
    )
    graph = run(world, model)

    state = await graph.ainvoke(said("80,000"), check_config(PERSON, CHECK))

    assert all(r.status == "error" for r in tool_messages(state["messages"]))
    assert not world.sink.events
    assert len(model.received) == 2


def test_the_prompt_saves_the_three_examples_in_one_call_one_of_them_a_pension_funds() -> None:
    """The model cannot save part of the examples: the prompt names only the call that saves
    all three, never one that saves a single example or lists the tracks to save."""
    for single in ("save_option", "suggest_tracks", "שתי הדוגמאות"):
        assert single not in SYSTEM_PROMPT, single
    assert SYSTEM_PROMPT.count("save_examples") >= 4
    assert "קרן פנסיה" in SYSTEM_PROMPT


def test_the_prompt_gives_one_form_for_a_tracks_price_and_places_the_ceiling_on_its_line() -> None:
    """The price is the interest ahead of the total it adds up to, in every example the prompt
    gives; a track whose payment never changes has no historical line, so its distance from
    the ceiling ends the line of its payment."""
    flat = " ".join(SYSTEM_PROMPT.split())
    assert "₪ על 45,000 ₪" not in flat
    assert '"ריבית של כ-13,368 ₪; סכום כולל להחזר: 58,368 ₪ (45,000 + 13,368)"' in flat
    assert '"2,028 ₪ בחודש, 8% מתחת לתקרה שלך של 2,200 ₪"' in flat
    assert "על מסלול שההחזר שלו קבוע אל תכתוב מילה על תקופה היסטורית" in flat


def test_the_prompt_limits_offers_to_what_a_tool_does() -> None:
    """The model offers and reports only actions one of its tools performs. The prompt names
    what a person may ask for and no tool does (approaching a lender, a file, an email, a
    month-by-month schedule), and it forbids asking for contact details."""
    flat = " ".join(SYSTEM_PROMPT.split())
    assert "אין כלי שעושה את זה: אל תציע" in flat
    assert "רק על מה שכלי עשה בתור הזה" in flat
    for missing in ("פנייה לגורם מממן", "קובץ", "לוח תשלומים חודשי", "כתובת מייל"):
        assert missing in flat, missing


def test_the_prompt_gives_a_yes_or_no_question_its_choices() -> None:
    """A free question without choices is drawn as a text box, so a question answered by yes
    or no, or by one of a few answers, carries them as choices the person taps."""
    flat = " ".join(SYSTEM_PROMPT.split())
    assert "choices של 'כן' ו-'לא'" in flat
    assert "בלי choices המסך מציג תיבת טקסט" in flat
    assert "yes or no" in AskQuestion.model_fields["choices"].description


def test_the_prompt_words_the_historical_payment_as_what_would_have_happened() -> None:
    """The worst period is a scenario, what the payment would have reached had the loan run
    through it, never something that happened to the person."""
    flat = " ".join(SYSTEM_PROMPT.split())
    for happened in ("ההחזר הגיע", "הפריים הגיע", "ההחזר עלה"):
        assert happened not in flat, happened
    assert "הוא היה מגיע עד 930 ₪" in flat
    assert 'לעולם לא "הגיע"' in flat


def test_the_prompt_no_longer_names_removed_tools() -> None:
    for removed in ("update_profile", "set_goal", "size_loan", "assess_affordability"):
        assert removed not in SYSTEM_PROMPT


def test_the_prompt_derives_the_ceiling_from_figures_the_person_already_told() -> None:
    assert "קרא ל-update_finances בלי שדות" in SYSTEM_PROMPT
    assert "previous_finances" not in SYSTEM_PROMPT


async def test_a_smaller_loan_is_asked_as_a_free_question_once_the_loan_is_saved(
    world: World,
) -> None:
    await world.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(60000)))
    model = ScriptedChatModel(
        replies=[
            calls(("ask", {"question": {"field": "amount"}})),
            calls(("ask", {"question": {"text": "כמה ללוות?"}})),
            AIMessage("never reached"),
        ]
    )
    graph = run(world, model)

    state = await graph.ainvoke(said("סכום אחר"), check_config(PERSON, CHECK))

    refused, asked = tool_messages(state["messages"])
    assert refused.status == "error" and "already known" in str(refused.content)
    assert asked.content == ASKED_RESULT
    assert "שאלה חופשית עם text" in SYSTEM_PROMPT


async def car_loan_of_60_months(world: World) -> None:
    await world.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(45000)))
    await world.checks.set_term(CHECK, 60)


AVIS_OFFER = {
    "lender": "אוויס",
    "amount": "45000",
    "term_months": 60,
    "monthly_payment": "969",
}
LEUMI_OFFER = {
    "lender": "לאומי",
    "amount": "45000",
    "term_months": 60,
    "stated_rate": "6",
    "monthly_payment": "972",
    "type_words": ["prime"],
}


def test_a_reply_with_no_tool_results_goes_back_to_the_model() -> None:
    assert _after_tools({"messages": [HumanMessage("שלום"), AIMessage("")]}) == "model"


def test_an_engine_result_of_content_blocks_goes_back_to_the_model() -> None:
    # The engine's tools answer through MCP with a list of content blocks, not a string.
    result = ToolMessage([{"type": "text", "text": "Track 1: rate today 10%"}], tool_call_id="1")

    assert _after_tools({"messages": [HumanMessage("שלום"), AIMessage(""), result]}) == "model"


async def test_an_offer_carded_on_the_screen_ends_the_turn(world: World) -> None:
    await car_loan_of_60_months(world)
    model = ScriptedChatModel(replies=[calls(("read_offer", AVIS_OFFER)), AIMessage("never")])

    state = await run(world, model).ainvoke(said("אוויס: 969 ₪ בחודש"), check_config(PERSON, CHECK))

    assert len(model.received) == 1
    assert state["messages"][-1].content == READING_ON_SCREEN
    assert [event.type for event in world.sink.events] == [OFFER_AWAITING]


async def test_an_identified_offer_goes_back_to_the_model_for_the_recommendation(
    world: World,
) -> None:
    await car_loan_of_60_months(world)
    world.engine.readings = LEUMI_READINGS
    world.engine.simulations = [PRIME_SIMULATION]
    model = ScriptedChatModel(
        replies=[
            calls(("read_offer", LEUMI_OFFER)),
            AIMessage(f"**{RECOMMENDATION_HEADING}**\nלקחת את ההצעה של לאומי"),
        ]
    )

    await run(world, model).ainvoke(said("לאומי: פריים 6, 972 ₪"), check_config(PERSON, CHECK))

    assert len(model.received) == 2
    assert OFFER_IDENTIFIED in [event.type for event in world.sink.events]
    recommendation = await world.recommendations.latest(CHECK)
    assert recommendation is not None
    assert recommendation.preferred_option_id == "option-1"


async def test_a_carded_offer_beside_an_identified_one_does_not_end_the_turn(world: World) -> None:
    await car_loan_of_60_months(world)
    # Avis states a payment and no number, so its card shows all four readings; only prime
    # plus 6 fits Leumi's 972.
    world.engine.readings = LEUMI_READINGS
    world.engine.simulations = [PRIME_SIMULATION]
    model = ScriptedChatModel(
        replies=[
            calls(("read_offer", AVIS_OFFER), ("read_offer", LEUMI_OFFER)),
            AIMessage("ההמלצה מוכנה"),
        ]
    )

    await run(world, model).ainvoke(said("אוויס ולאומי"), check_config(PERSON, CHECK))

    assert len(model.received) == 2
    types = [event.type for event in world.sink.events]
    assert OFFER_AWAITING in types and OFFER_IDENTIFIED in types


async def test_the_lenders_answer_on_the_amount_in_words_saves_the_short_offer(
    world: World,
) -> None:
    await world.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(80000)))
    await world.checks.set_term(CHECK, 60)
    await world.deps.awaiting.save(awaiting_offer(CHECK, "awaiting-1", "אוויס", None))
    world.engine.simulations = [PRIME_SIMULATION]
    model = ScriptedChatModel(
        replies=[
            calls(("answer_offer_amount", {"awaiting_id": "awaiting-1", "covers": True})),
            AIMessage("ההמלצה מוכנה"),
        ]
    )

    await run(world, model).ainvoke(
        said("אוויס אמרו שהם נותנים 80,000 באותם תנאים"), check_config(PERSON, CHECK)
    )

    (option,) = await world.options.list(CHECK)
    # The saved offer keeps the id the model knew it by while it waited on its lender.
    assert (option.id, option.lender) == ("awaiting-1", "אוויס")
    types = [event.type for event in world.sink.events]
    assert OFFER_SETTLED in types
    assert await world.recommendations.latest(CHECK) is not None


async def offer_saved_by_the_page(world: World) -> None:
    """An 80,000 loan over 60 months with Avis's prime offer saved, as the page's answer on an
    awaiting offer saves it before the turn that follows: no recommendation covers it yet."""
    await world.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(80000)))
    await world.checks.set_term(CHECK, 60)
    world.engine.simulations = [PRIME_SIMULATION]
    track = {
        "principal": "80000",
        "term_months": 60,
        "rate_kind": "prime",
        "prime_spread": "1.5",
        "cpi_linked": False,
        "method": "spitzer",
    }
    await CheckTools(PERSON, CHECK, world.deps).save_offer([track], "אוויס")


async def test_code_recommends_an_option_no_recommendation_covers_before_the_model_call(
    world: World,
) -> None:
    await offer_saved_by_the_page(world)
    model = ScriptedChatModel(replies=[AIMessage("ההמלצה מוכנה")])

    state = await run(world, model).ainvoke(
        said("אישור: 80,000 ₪ באותם תנאים אצל אוויס"), check_config(PERSON, CHECK)
    )

    (seen,) = model.received
    assert [message.name for message in seen if isinstance(message, ToolMessage)] == [RECOMMEND]
    assert model.tool_choices == [None]
    recommendation = await world.recommendations.latest(CHECK)
    assert recommendation is not None and recommendation.preferred_option_id == "option-1"
    assert [type(message) for message in state["messages"]] == [
        HumanMessage,
        AIMessage,
        ToolMessage,
        AIMessage,
    ]


async def test_a_later_turn_reads_the_conversation_without_the_earlier_recommendation(
    world: World,
) -> None:
    await offer_saved_by_the_page(world)
    model = ScriptedChatModel(replies=[AIMessage("ההמלצה מוכנה"), AIMessage("בבקשה")])
    graph = run(world, model)
    await graph.ainvoke(said("אישור: 80,000 ₪ באותם תנאים אצל אוויס"), check_config(PERSON, CHECK))

    state = await graph.ainvoke(said("תודה"), check_config(PERSON, CHECK))

    recommending, later = model.received
    assert [m.name for m in tool_messages(recommending)] == [RECOMMEND]
    assert tool_messages(later) == []
    assert not any(isinstance(m, AIMessage) and m.tool_calls for m in later)
    assert [m.name for m in tool_messages(state["messages"])] == [RECOMMEND]


async def test_a_folder_turn_reads_earlier_turns_as_a_note_and_not_as_its_own_replies(
    world: World,
) -> None:
    await world.checks.set_folder(CHECK)
    pasted = "המשכנתא שלי במזרחי טפחות"
    model = ScriptedChatModel(
        replies=[AIMessage("טענתי"), AIMessage("אין לי נתון מחושב"), AIMessage("400,991 ₪")]
    )
    graph = run(world, model)
    await graph.ainvoke(said(pasted), check_config(PERSON, CHECK))
    await graph.ainvoke(said("מה היתרה במסלולי הפריים?"), check_config(PERSON, CHECK))

    state = await graph.ainvoke(said("ועכשיו?"), check_config(PERSON, CHECK))

    first, second, third = model.received
    assert [type(message) for message in first] == [SystemMessage, SystemMessage, HumanMessage]
    previous = second[2]
    assert previous.text == f"השאלה הקודמת היתה: {pasted}\nוהתשובה היתה: טענתי"
    assert [type(message) for message in third] == [
        SystemMessage,
        SystemMessage,
        SystemMessage,
        HumanMessage,
    ]
    assert third[2].text == (
        "שאלות קודמות בשיחה זאת:\n"
        f"- {pasted}\n\n"
        "השאלה הקודמת היתה: מה היתרה במסלולי הפריים?\n"
        "והתשובה היתה: אין לי נתון מחושב"
    )
    assert third[3].text == "ועכשיו?"
    assert len(state["messages"]) == 6


async def test_a_turn_that_opens_with_codes_recommendation_reads_the_person_on_its_first_call(
    world: World,
) -> None:
    await offer_saved_by_the_page(world)
    model = ScriptedChatModel(replies=[AIMessage("מוכן")])
    following = ScriptedChatModel(replies=[])

    await run(world, model, follow_up_model=following).ainvoke(
        said("מה עכשיו?"), check_config(PERSON, CHECK)
    )

    assert (len(model.received), following.received) == (1, [])


async def test_the_first_call_of_a_turn_reads_the_person_and_the_next_ones_follow_up(
    world: World,
) -> None:
    await car_loan_of_60_months(world)
    nameless = {key: value for key, value in AVIS_OFFER.items() if key != "lender"}
    model = ScriptedChatModel(replies=[calls(("read_offer", nameless))])
    following = ScriptedChatModel(replies=[AIMessage("מי נתן את ההצעה?")])

    await run(world, model, follow_up_model=following).ainvoke(
        said("969 ₪ בחודש"), check_config(PERSON, CHECK)
    )

    assert (len(model.received), len(following.received)) == (1, 1)


async def test_the_person_choosing_a_dearer_option_moves_the_card_to_it(world: World) -> None:
    await world.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(80000)))
    await world.checks.set_term(CHECK, 60)
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    track = {
        "principal": "80000",
        "term_months": 60,
        "rate_kind": "prime",
        "prime_spread": "1.5",
        "cpi_linked": False,
        "method": "spitzer",
    }
    tools = CheckTools(PERSON, CHECK, world.deps)
    await tools.save_offer([track, {**track, "prime_spread": "2"}], "אוויס")
    await tools.recommend()
    latest = await world.recommendations.latest(CHECK)
    assert latest is not None
    dearer = "option-2" if latest.preferred_option_id == "option-1" else "option-1"
    model = ScriptedChatModel(
        replies=[
            calls(("choose_option", {"option_id": dearer, "person_words": "אני רוצה את השני"})),
            AIMessage("עודכן"),
        ]
    )

    await run(world, model).ainvoke(said("אני רוצה את השני"), check_config(PERSON, CHECK))

    chosen = await world.recommendations.latest(CHECK)
    assert chosen is not None
    assert (chosen.preferred_option_id, chosen.person_choice) == (dearer, "אני רוצה את השני")


async def test_the_lender_refusing_the_amount_in_words_drops_the_short_offer(
    world: World,
) -> None:
    await world.checks.set_loan(CHECK, LoanRequest("רכב", Decimal(80000)))
    await world.deps.awaiting.save(awaiting_offer(CHECK, "awaiting-1", "אוויס", None))
    model = ScriptedChatModel(
        replies=[
            calls(("answer_offer_amount", {"awaiting_id": "awaiting-1", "covers": False})),
            AIMessage("אפשר להביא הצעה מגורם מממן אחר"),
        ]
    )

    await run(world, model).ainvoke(said("אוויס לא נותנים יותר"), check_config(PERSON, CHECK))

    assert [event.type for event in world.sink.events] == [OFFER_DROPPED]
    assert await world.deps.awaiting.list(CHECK) == []
    assert len(model.received) == 2


async def test_a_refused_read_offer_goes_back_to_the_model(world: World) -> None:
    await car_loan_of_60_months(world)
    nameless = {key: value for key, value in AVIS_OFFER.items() if key != "lender"}
    model = ScriptedChatModel(
        replies=[calls(("read_offer", nameless)), AIMessage("מי נתן את ההצעה?")]
    )

    state = await run(world, model).ainvoke(said("969 ₪ בחודש"), check_config(PERSON, CHECK))

    (refusal,) = tool_messages(state["messages"])
    assert refusal.status == "error"
    assert "lender is missing" in str(refusal.content)
    assert len(model.received) == 2


async def test_read_offer_schema_takes_only_the_three_type_words(world: World) -> None:
    await car_loan_of_60_months(world)
    model = ScriptedChatModel(
        replies=[
            calls(("read_offer", {**AVIS_OFFER, "type_words": ["variable"]})),
            AIMessage("אתקן"),
        ]
    )

    state = await run(world, model).ainvoke(said("אוויס"), check_config(PERSON, CHECK))

    (refusal,) = tool_messages(state["messages"])
    assert refusal.status == "error"
    assert world.engine.calls == []
    (tool,) = [tool for tool in model.tools if tool.name == "read_offer"]
    schema = tool.tool_call_schema.model_json_schema()
    assert schema["properties"]["type_words"]["items"]["enum"] == ["prime", "fixed", "linked"]


HAREL_TRACKS = [
    {"rate_kind": "prime", "rate": "0.5", "cpi_linked": False},
    {"rate_kind": "fixed", "rate": "3.5", "cpi_linked": True},
]


async def test_harels_offer_in_words_without_a_term_opens_the_form_filled_in(
    world: World,
) -> None:
    await car_loan_of_60_months(world)
    model = ScriptedChatModel(
        replies=[
            calls(("ask_offer", {"lender": "הראל פנסיה", "tracks": HAREL_TRACKS})),
            AIMessage("never reached"),
        ]
    )

    state = await run(world, model).ainvoke(
        said("קיבלתי הצעה מהראל פנסיה: פריים פלוס חצי, או קבועה 3.5% צמודה"),
        check_config(PERSON, CHECK),
    )

    assert len(model.received) == 1
    assert state["messages"][-1].content == ASKED_RESULT
    (asked,) = world.sink.events
    assert (asked.type, asked.data["question"]) == (
        QUESTION_ASKED,
        {
            "kind": "offer",
            "lender": "הראל פנסיה",
            "tracks": HAREL_TRACKS,
            "max_term_months": None,
        },
    )


async def test_harels_offer_from_the_form_is_saved_directly(world: World) -> None:
    await car_loan_of_60_months(world)
    world.engine.simulations = [PRIME_SIMULATION, BALLOON_SIMULATION]
    of_the_check = {"principal": "45000", "term_months": 60, "method": "spitzer"}
    tracks = [
        {**of_the_check, "rate_kind": "prime", "prime_spread": "0.5", "cpi_linked": False},
        {**of_the_check, "rate_kind": "fixed", "annual_rate": "3.5", "cpi_linked": True},
    ]
    model = ScriptedChatModel(
        replies=[
            calls(
                (
                    "save_offer",
                    {"tracks": tracks, "lender": "הראל פנסיה", "max_term_months": 84},
                )
            ),
            AIMessage("ההמלצה מוכנה"),
        ]
    )
    form_line = (
        "קיבלתי הצעה מגורם מממן, הראל פנסיה: (1) פריים פלוס 0.5%, לא צמוד למדד (2) ריבית קבועה "
        "3.5%, צמוד למדד. לתקופה של עד 84 חודשים, בתשלומים חודשיים שווים."
    )

    await run(world, model).ainvoke(said(form_line), check_config(PERSON, CHECK))

    saved = await world.options.list(CHECK)
    assert [(option.source, option.lender) for option in saved] == [("offer", "הראל פנסיה")] * 2
    assert [event.type for event in world.sink.events if event.type == QUESTION_ASKED] == []
    assert not [event for event in world.sink.events if event.type.startswith("offer.")]


@pytest.mark.parametrize(
    "structure",
    [
        {"method": "balloon", "balloon_amount": "45000"},
        {"method": "spitzer", "grace_months": 12},
    ],
)
async def test_save_offer_hands_a_whole_balloon_and_a_grace_period_to_the_engine(
    world: World, structure: Mapping[str, object]
) -> None:
    await car_loan_of_60_months(world)
    world.engine.simulations = [PRIME_SIMULATION]
    track = {
        "principal": "45000",
        "term_months": 60,
        "rate_kind": "fixed",
        "annual_rate": "6",
        "cpi_linked": False,
        **structure,
    }
    model = ScriptedChatModel(
        replies=[
            calls(("save_offer", {"tracks": [track], "lender": "בנק"})),
            AIMessage("ההמלצה מוכנה"),
        ]
    )

    await run(world, model).ainvoke(said("הצעה עם גרייס או בלון"), check_config(PERSON, CHECK))

    assert ("simulate", {"tracks": [track]}) in world.engine.calls
    (option,) = await world.options.list(CHECK)
    assert option.loan == {"tracks": [track]}


def test_the_prompt_keeps_balloon_and_grace_offers_away_from_the_equal_payments_reading() -> None:
    flat = " ".join(SYSTEM_PROMPT.split())
    (_, _, offers) = flat.partition("6. השוואה והצעות אמיתיות: ")
    first_rule = offers[: offers.index("- הצעה בלי בלון ובלי גרייס שהאדם מתאר במילים")]
    assert first_rule.startswith("- הצעה עם בלון או גרייס")
    for words in (
        "עוברת ל-save_offer, ולעולם לא ל-read_offer, גם כשיש בה החזר חודשי",
        '"האם משלמים את הריבית כל חודש?"',
        "עוד אי אפשר לחשב כאן, ואל תשמור כלום",
        "balloon_amount הוא סכום ההלוואה כולו, בלי לשאול על הסכום",
    ):
        assert words in first_rule, words
    assert "הצעה שמחכה ויש בה בלון או גרייס לא עוברת ל-read_offer" in offers


def test_the_prompt_gives_a_grace_options_recommendation_both_payments() -> None:
    flat = " ".join(SYSTEM_PROMPT.split())
    (_, _, message) = flat.partition("## הודעת ההמלצה")
    rule = message[: message.index("- השורה השנייה היא הסיבה")]
    for words in (
        "payment_after_grace",
        "את שני ההחזרים",
        "ולעולם לא סכום אחד כהחזר החודשי",
        "500 ₪ בחודש ב-12 החודשים הראשונים, ואחריהם 2,349 ₪ בחודש",
    ):
        assert words in rule, words


async def test_the_offer_tools_descriptions_send_a_balloon_or_grace_offer_to_save_offer(
    world: World,
) -> None:
    model = ScriptedChatModel(replies=[])
    run(world, model)
    described = {tool.name: tool.description for tool in model.tools}

    never_read = "Never for an offer with a balloon or a grace period, which goes to save_offer"
    assert never_read in described["read_offer"]
    first_sentence = described["ask_offer"].split(". ")[0]
    assert "a balloon or a grace period goes to save_offer" in first_sentence


def test_the_prompt_takes_recent_years_from_the_engine_and_asks_how_many() -> None:
    assert "cpi_like_last_years" in SYSTEM_PROMPT
    assert '"3 שנים", "5 שנים", "10 שנים"' in SYSTEM_PROMPT


def test_the_prompt_answers_a_scenario_in_one_sentence() -> None:
    assert "משפט אחד בלבד" in SYSTEM_PROMPT


def test_the_prompt_names_saved_offers_before_suggesting_a_kind_of_track() -> None:
    assert "## לפני שאתה מציע סוג מסלול" in SYSTEM_PROMPT
