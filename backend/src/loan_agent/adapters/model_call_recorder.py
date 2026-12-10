"""Records each answered call of a LangChain chat model in the ModelCallStore."""

import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from loan_agent.ports.model_calls import RUN_CHECK_ID, RUN_USER_ID, ModelCall, ModelCallStore, Usage

from .model_costs import call_cost, require_price

# Anthropic reports a cache write either as one count or split by the entry's lifetime.
_CACHE_WRITE_KEYS = ("cache_creation", "ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")


def _count(details: Mapping[str, object], key: str) -> int:
    """A provider leaves out, or sets to None, a count its reply does not report."""
    value = details.get(key)
    if value is None:
        return 0
    assert isinstance(value, int), f"{key} is {value!r}, not a token count"
    return value


@dataclass(frozen=True)
class _Started:
    at: float
    """perf_counter seconds."""
    check_id: str
    user_id: str


class ModelCallRecorder(AsyncCallbackHandler):
    """Attached to one chat model: each answered call is recorded under the kind given here, for
    the check and the person its run's metadata names, which every call of the agent's runs has.
    LangChain counts a call's cached tokens inside input_tokens, for both providers, so they are
    taken out of it to bill each at its own rate. A provider that fails a call bills nothing and
    leaves no record.

    raise_error makes LangChain fail the call when the record cannot be written, rather than log
    the error and go on, so the costs never silently lose a call."""

    raise_error = True

    def __init__(self, spec: str, kind: str, store: ModelCallStore):
        require_price(spec)
        self.spec = spec
        self.kind = kind
        self.store = store
        # Key: the run id of a call in flight.
        self._started: dict[UUID, _Started] = {}

    async def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list[list[BaseMessage]],
        *,
        run_id: UUID,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        assert metadata is not None, f"a {self.kind} call ran with no run metadata"
        self._started[run_id] = _Started(
            time.perf_counter(), metadata[RUN_CHECK_ID], metadata[RUN_USER_ID]
        )

    async def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        started = self._started.pop(run_id)
        [[generation]] = response.generations
        assert isinstance(generation, ChatGeneration)
        message = generation.message
        assert isinstance(message, AIMessage) and message.usage_metadata is not None, (
            f"{self.spec} answered without token usage"
        )
        usage = message.usage_metadata
        details = usage.get("input_token_details", {})
        read = _count(details, "cache_read")
        written = sum(_count(details, key) for key in _CACHE_WRITE_KEYS)
        reasoning = _count(usage.get("output_token_details", {}), "reasoning")
        billed = Usage(
            usage["input_tokens"] - read - written,
            usage["output_tokens"],
            read,
            written,
            reasoning,
        )
        await self.store.add(
            ModelCall(
                started.check_id,
                started.user_id,
                self.kind,
                self.spec,
                billed,
                time.perf_counter() - started.at,
                call_cost(self.spec, billed),
            )
        )

    async def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self._started.pop(run_id)
