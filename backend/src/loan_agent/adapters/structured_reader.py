"""The TextReader over a chat model: one call with fixed instructions, the text as the only
message, no tools and no history, answered in JSON the provider holds to a schema."""

from collections.abc import Mapping
from typing import cast

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from loan_agent.ports.model_calls import RUN_CHECK_ID, RUN_USER_ID


class StructuredReader:
    def __init__(
        self, model: BaseChatModel, instruction: str, name: str, schema: Mapping[str, object]
    ) -> None:
        """name labels the schema for the provider. strict makes the provider refuse an answer
        outside the schema, so every field of it is present."""
        self._instruction = SystemMessage(instruction)
        self._model = model.with_structured_output(
            {"name": name, "strict": True, "schema": dict(schema)}, method="json_schema"
        )

    async def read(self, text: str, *, check_id: str, user_id: str) -> Mapping[str, object]:
        answer = await self._model.ainvoke(
            [self._instruction, HumanMessage(text)],
            config={"metadata": {RUN_CHECK_ID: check_id, RUN_USER_ID: user_id}},
        )
        return cast(Mapping[str, object], answer)
