"""The agent loop runs the model and its tools until the model answers, keeps each check's
conversation in checkpoints keyed by that check, and shows the model tool summaries only."""

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any, get_args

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
    RecordingSink,
    ScriptedChatModel,
    SnapshotTransaction,
    awaiting_offer,
    engine_fixture,
    loan_of,
    new_check,
    track_seed,
)
from loan_agent.adapters.engine_mcp import MODEL_ENGINE_TOOLS
from loan_agent.adapters.model_call_recorder import ModelCallRecorder
from loan_agent.application.agent_graph import (
    EVALUATION_HEADING,
    FOLDER_TOOLS,
    LOAN_TOOLS,
    RECOMMEND,
    RECOMMENDATION_HEADING,
    SYSTEM_PROMPT,
    SYSTEM_PROMPTS,
    TRACK_TOOLS,
    TURN_KINDS,
    AskArgs,
    AskOfferArgs,
    AskQuestion,
    AskTermArgs,
    ChooseOptionArgs,
    OfferTrackArgs,
    QuestionField,
    ReadOfferArgs,
    SetCeilingArgs,
    SetLoanArgs,
    SetTermArgs,
    ShowScenarioArgs,
    TrackArgs,
    TurnKind,
    UpdateFinancesArgs,
    _after_tools,
    build_agent_graph,
    check_config,
    prompt_for,
)
from loan_agent.application.check_tools import (
    ASKED_RESULT,
    READING_ON_SCREEN,
    CheckTools,
    ToolDeps,
)
from loan_agent.application.turn_state import turn_state
from loan_agent.domain.models import (
    HELD_TERMS,
    PURPOSE_MAX_LENGTH,
    Finances,
    LoanRequest,
    OptionSource,
    Recommendation,
)
from loan_agent.platform.checkpointer import checkpoint_serde
from loan_agent.ports.events import (
    OFFER_AWAITING,
    OFFER_DROPPED,
    OFFER_IDENTIFIED,
    OFFER_SETTLED,
    QUESTION_ASKED,
    STATUS_SHOWN,
    TURN_STEP,
)
from loan_agent.ports.model_calls import ModelCall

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
        plans=plans,
        engine=engine,
        sink=sink,
        transaction=SnapshotTransaction(checks, options, awaiting, recommendations, plans, sink),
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
    other = LOAN_TOOLS if kind == "folder" else FOLDER_TOOLS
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
    """A new tool is placed on purpose: in a kind's set, or among the tools both kinds get."""
    shared = {"ask", "show_chart"}

    assert LOAN_TOOLS | FOLDER_TOOLS | shared == set(CHECK_TOOL_NAMES)
    assert not LOAN_TOOLS & FOLDER_TOOLS


def test_the_instructions_say_where_a_statement_comes_from_and_hold_no_address() -> None:
    for kind in TURN_KINDS:
        assert "במוקד המשכנתאות של הבנק" in SYSTEM_PROMPTS[kind]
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
    def stand_in(name: str) -> BaseTool:
        async def engine_call() -> str:
            return ""

        return StructuredTool.from_function(coroutine=engine_call, name=name, description=name)

    model = ScriptedChatModel(replies=[])
    run(world, model, [stand_in(name) for name in sorted(MODEL_ENGINE_TOOLS)])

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
        *ReadOfferArgs.model_fields,
        *ShowScenarioArgs.model_fields,
    }
    state_keys = {
        line.split(":")[0] for line in (await turn_state(PERSON, CHECK, world.deps)).splitlines()
    }
    # The keys only a mortgage folder's state holds, which CHECK is not.
    state_keys |= {"tracks_total", "mortgage_payment_ceiling"}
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
        "others_total",
        "chosen_total",
        "first_payment_total",
        "first_payment_total_before",
        "above_average",
        "difference_total",
        "mortgage_first_payment",
        "not_above_average",
        "not_compared",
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
