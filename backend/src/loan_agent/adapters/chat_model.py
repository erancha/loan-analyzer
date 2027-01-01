"""Builds the agent's chat model from a provider:model spec and an API key, and the message that
carries its fixed instructions, each in the form the provider caches.

Core building blocks:
- build_chat_model: the chat model of one kind of call
- instructions_message: the fixed instructions as the message that opens every request
"""

from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage

from loan_agent.adapters.model_call_recorder import ModelCallRecorder
from loan_agent.adapters.model_costs import PRICE_PER_MILLION, model_id
from loan_agent.ports.model_calls import ModelCallStore


def build_chat_model(
    spec: str,
    api_key: str,
    kind: str,
    calls: ModelCallStore,
    reasoning_effort: str | None = None,
) -> BaseChatModel:
    """spec: provider and model, e.g. anthropic:claude-haiku-5-5, openai:gpt-6.1-terra or
    xai:grok-4.7, one whose prices model_costs.py lists; kind: what its calls are for, the group
    docker-helper.sh --costs sums them under; calls: where each answered call is recorded;
    reasoning_effort: how long an OpenAI or xAI reasoning model thinks before it answers (none,
    minimal, low, medium or high), the provider's default when None. An xAI model always thinks,
    so none is refused for it here rather than by its API on every call.

    Anthropic requests carry a top-level cache_control, which marks the request's last block, so
    the tools, the system prompt and the conversation so far are cached together: all of them
    repeat on every model call of a turn and every turn of a check. OpenAI caches a request up
    to its latest message without being asked; instructions_message adds the entry that outlives
    a change in the middle of the request. xAI caches the start of a request that repeats an
    earlier one's, without being asked.
    """
    options: dict[str, Any] = {
        "api_key": api_key,
        "callbacks": [ModelCallRecorder(spec, kind, calls)],
    }
    if spec.startswith("anthropic:"):
        options["model_kwargs"] = {"cache_control": {"type": "ephemeral"}}
        if reasoning_effort is not None:
            raise ValueError(
                f"{spec!r} takes no reasoning effort; leave LLM_FOLLOW_UP_EFFORT blank"
            )
    elif reasoning_effort is not None:
        if spec.startswith("xai:") and reasoning_effort == "none":
            raise ValueError(
                f"{spec!r} cannot skip its thinking; set LLM_FOLLOW_UP_EFFORT to low, medium "
                "or high, or leave it blank"
            )
        options["reasoning_effort"] = reasoning_effort
    return init_chat_model(spec, **options)


def instructions_message(spec: str, text: str) -> SystemMessage:
    """The fixed instructions as the system message that opens every request to spec's model.

    An OpenAI model that charges for cache writes keeps one cache entry per request, ending at the
    request's latest message, and reuses an entry only for a request that begins with all of it.
    The message after the instructions changes whenever the check does, so no later request
    begins with such an entry. The prompt_cache_breakpoint field on the instructions makes the
    request keep a second entry, which ends with them, so a later request begins with that entry
    whatever follows the instructions.
    """
    if not spec.startswith("openai:") or PRICE_PER_MILLION[model_id(spec)][3] == 0:
        return SystemMessage(text)
    return SystemMessage(
        [{"type": "text", "text": text, "prompt_cache_breakpoint": {"mode": "explicit"}}]
    )
