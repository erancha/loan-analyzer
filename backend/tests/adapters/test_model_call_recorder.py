"""Each answered model call is recorded once: its check and person from the run's metadata, its
kind, the provider:model, the tokens billed at each rate, the reasoning tokens among the output,
the seconds it took and the dollars the tokens cost at the listed prices. A call the provider
fails is not recorded, and a record that cannot be written fails the call."""

from decimal import Decimal

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.messages.ai import UsageMetadata
from langchain_core.runnables import RunnableConfig

from loan_agent.adapters.model_call_recorder import ModelCallRecorder
from loan_agent.ports.model_calls import RUN_CHECK_ID, RUN_USER_ID, ModelCall, Usage

RUN: RunnableConfig = {"metadata": {RUN_CHECK_ID: "check-1", RUN_USER_ID: "person-1"}}


class Calls:
    def __init__(self) -> None:
        self.added: list[ModelCall] = []

    async def add(self, call: ModelCall) -> None:
        self.added.append(call)


class Unwritable:
    async def add(self, call: ModelCall) -> None:
        raise ConnectionError("the database is gone")


def answering(
    spec: str, kind: str, usage: UsageMetadata, calls: Calls | Unwritable
) -> GenericFakeChatModel:
    reply = AIMessage("ok", usage_metadata=usage)
    return GenericFakeChatModel(
        messages=iter([reply]), callbacks=[ModelCallRecorder(spec, kind, calls)]
    )


async def test_an_anthropic_call_bills_uncached_read_and_written_tokens_apart() -> None:
    usage = UsageMetadata(
        input_tokens=1500,
        output_tokens=200,
        total_tokens=1700,
        input_token_details={"cache_read": 1000, "cache_creation": 300},
    )
    calls = Calls()
    await answering("anthropic:claude-haiku-5-5", "turn", usage, calls).ainvoke("שלום", RUN)

    [call] = calls.added
    assert call == ModelCall(
        "check-1",
        "person-1",
        "turn",
        "anthropic:claude-haiku-5-5",
        Usage(200, 200, 1000, 300, 0),
        call.seconds,
        (200 * Decimal("0.10") + 200 * Decimal("0.50") + 1000 * Decimal("0.01")) / 1_000_000
        + 300 * Decimal("0.125") / 1_000_000,
    )


async def test_split_cache_writes_count_as_written_tokens() -> None:
    usage = UsageMetadata(
        input_tokens=500,
        output_tokens=10,
        total_tokens=510,
        input_token_details={"cache_read": 0, "ephemeral_5m_input_tokens": 400},
    )
    calls = Calls()
    await answering("anthropic:claude-haiku-5-5", "turn", usage, calls).ainvoke("שלום", RUN)

    [call] = calls.added
    assert (call.usage.input_tokens, call.usage.cache_write_tokens) == (100, 400)


async def test_an_openai_call_bills_its_cached_prefix_at_the_cached_price() -> None:
    usage = UsageMetadata(
        input_tokens=1000,
        output_tokens=50,
        total_tokens=1050,
        input_token_details={"cache_read": 800},
        output_token_details={"reasoning": 30},
    )
    calls = Calls()
    await answering("openai:gpt-5-mini", "retry turn", usage, calls).ainvoke("שלום", RUN)

    [call] = calls.added
    assert (call.kind, call.usage) == ("retry turn", Usage(200, 50, 800, 0, 30))
    assert call.cost == (200 * Decimal("0.25") + 50 * 2 + 800 * Decimal("0.025")) / 1_000_000


async def test_an_openai_call_bills_the_prefix_it_writes_to_the_cache_at_the_write_price() -> None:
    """A GPT-6 model reports the tokens it wrote to the cache, and OpenAI bills them above the
    input price."""
    usage = UsageMetadata(
        input_tokens=21240,
        output_tokens=56,
        total_tokens=21296,
        input_token_details={"cache_read": 0, "cache_creation": 21237},
    )
    calls = Calls()
    await answering("openai:gpt-6.1-terra", "turn", usage, calls).ainvoke("שלום", RUN)

    [call] = calls.added
    assert call.usage == Usage(3, 56, 0, 21237, 0)
    assert call.cost == (3 * 1 + 56 * 5 + 21237 * Decimal("1.25")) / 1_000_000


async def test_an_xai_call_bills_its_cached_prefix_at_the_cached_price() -> None:
    usage = UsageMetadata(
        input_tokens=1000,
        output_tokens=50,
        total_tokens=1050,
        input_token_details={"cache_read": 800},
        output_token_details={"reasoning": 30},
    )
    calls = Calls()
    await answering("xai:grok-4.7", "turn", usage, calls).ainvoke("שלום", RUN)

    [call] = calls.added
    assert call.usage == Usage(200, 50, 800, 0, 30)
    assert call.cost == (200 * 2 + 50 * 6 + 800 * Decimal("0.5")) / 1_000_000


async def test_a_call_the_provider_fails_is_not_recorded() -> None:
    calls = Calls()
    model = GenericFakeChatModel(
        messages=iter([]), callbacks=[ModelCallRecorder("openai:gpt-5-mini", "turn", calls)]
    )
    with pytest.raises(RuntimeError):
        await model.ainvoke("שלום", RUN)

    assert calls.added == []


async def test_a_call_whose_record_cannot_be_written_fails() -> None:
    usage = UsageMetadata(input_tokens=10, output_tokens=1, total_tokens=11)
    model = answering("openai:gpt-5-mini", "turn", usage, Unwritable())

    with pytest.raises(ConnectionError):
        await model.ainvoke("שלום", RUN)


async def test_a_call_outside_a_check_run_is_refused() -> None:
    usage = UsageMetadata(input_tokens=10, output_tokens=1, total_tokens=11)
    calls = Calls()

    with pytest.raises(KeyError):
        await answering("openai:gpt-5-mini", "turn", usage, calls).ainvoke("שלום")
    assert calls.added == []


def test_a_model_without_a_listed_price_is_refused() -> None:
    with pytest.raises(ValueError, match="PRICE_PER_MILLION"):
        ModelCallRecorder("openai:gpt-unlisted", "turn", Calls())
