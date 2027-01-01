"""The chat model is built from a provider:model spec, with Anthropic requests marked for
prompt caching, an OpenAI or xAI model given the reasoning effort it is built with and every call
recorded under the kind it is built for; the fixed instructions get a cache entry of their own on
an OpenAI model that charges for cache writes."""

import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langchain_xai import ChatXAI

from loan_agent.adapters.chat_model import build_chat_model, instructions_message
from loan_agent.adapters.model_call_recorder import ModelCallRecorder
from loan_agent.ports.model_calls import ModelCall

MESSAGES = [SystemMessage("הנחיות"), HumanMessage("שלום")]


class NoCalls:
    async def add(self, call: ModelCall) -> None:
        raise AssertionError("these tests make no model call")


CALLS = NoCalls()


def test_anthropic_requests_cache_the_prompt_prefix() -> None:
    model = build_chat_model("anthropic:claude-haiku-5-5", "test-key", "turn", CALLS)

    assert isinstance(model, ChatAnthropic)
    payload = model._get_request_payload(MESSAGES)
    assert payload["cache_control"] == {"type": "ephemeral"}
    assert payload["system"] == "הנחיות"


def test_openai_model_uses_the_key_and_no_cache_marker() -> None:
    model = build_chat_model("openai:gpt-5-mini", "test-key", "turn", CALLS)

    assert isinstance(model, ChatOpenAI)
    assert model.openai_api_key is not None
    assert model.openai_api_key.get_secret_value() == "test-key"
    assert "cache_control" not in model._get_request_payload(MESSAGES)


def test_every_call_is_recorded_under_the_kind_the_model_is_built_for() -> None:
    model = build_chat_model("openai:gpt-5-mini", "test-key", "retry turn", CALLS)

    [recorder] = model.callbacks
    assert isinstance(recorder, ModelCallRecorder)
    assert (recorder.spec, recorder.kind, recorder.store) == (
        "openai:gpt-5-mini",
        "retry turn",
        CALLS,
    )


def test_an_openai_model_built_with_an_effort_sends_it() -> None:
    model = build_chat_model("openai:gpt-5-mini", "test-key", "follow-up", CALLS, "low")

    assert model._get_request_payload(MESSAGES)["reasoning_effort"] == "low"


def test_an_openai_model_built_without_an_effort_leaves_the_provider_default() -> None:
    model = build_chat_model("openai:gpt-5-mini", "test-key", "turn", CALLS)

    assert "reasoning_effort" not in model._get_request_payload(MESSAGES)


def test_an_effort_for_an_anthropic_model_is_refused() -> None:
    with pytest.raises(ValueError, match="LLM_FOLLOW_UP_EFFORT"):
        build_chat_model("anthropic:claude-haiku-5-5", "test-key", "follow-up", CALLS, "low")


def test_an_xai_model_uses_the_key_and_no_cache_marker() -> None:
    model = build_chat_model("xai:grok-4.7", "test-key", "turn", CALLS)

    assert isinstance(model, ChatXAI)
    assert model.xai_api_key is not None
    assert model.xai_api_key.get_secret_value() == "test-key"
    payload = model._get_request_payload(MESSAGES)
    assert payload["model"] == "grok-4.7"
    assert "cache_control" not in payload


def test_an_xai_model_built_with_an_effort_sends_it() -> None:
    model = build_chat_model("xai:grok-4.7", "test-key", "follow-up", CALLS, "low")

    assert model._get_request_payload(MESSAGES)["extra_body"] == {"reasoning_effort": "low"}


def test_an_xai_model_is_not_asked_to_skip_its_thinking() -> None:
    with pytest.raises(ValueError, match="LLM_FOLLOW_UP_EFFORT"):
        build_chat_model("xai:grok-4.7", "test-key", "follow-up", CALLS, "none")


def test_instructions_for_an_openai_model_that_charges_for_cache_writes_end_a_cache_entry() -> None:
    model = build_chat_model("openai:gpt-6.1-terra", "test-key", "turn", CALLS)
    instructions = instructions_message("openai:gpt-6.1-terra", "הנחיות")

    payload = model._get_request_payload([instructions, SystemMessage("מצב"), HumanMessage("שלום")])

    first, second, _ = payload["messages"]
    assert first == {
        "role": "system",
        "content": [
            {"type": "text", "text": "הנחיות", "prompt_cache_breakpoint": {"mode": "explicit"}}
        ],
    }
    assert second == {"role": "system", "content": "מצב"}


@pytest.mark.parametrize(
    "spec", ["anthropic:claude-haiku-5-5", "openai:gpt-5-mini", "xai:grok-4.7"]
)
def test_instructions_for_any_other_model_are_plain_text(spec: str) -> None:
    assert instructions_message(spec, "הנחיות") == SystemMessage("הנחיות")
