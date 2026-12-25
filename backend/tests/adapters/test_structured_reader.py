"""One reading of a text by a chat model, apart from any conversation."""

from typing import Any

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.runnables import RunnableConfig, RunnableLambda
from pydantic import Field

from loan_agent.adapters.structured_reader import StructuredReader

SCHEMA = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}


class Recording(FakeListChatModel):
    """A chat model whose structured answer is fixed, keeping what it was asked."""

    asked: list[Any] = Field(default_factory=list)

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        def answer(messages: Any, config: RunnableConfig) -> dict[str, object]:
            self.asked.append((schema, kwargs, messages, config["metadata"]))
            return {"is_mortgage": False}

        return RunnableLambda(answer)


async def test_a_text_is_read_alone_under_the_instruction_and_the_schema() -> None:
    model = Recording(responses=[])
    reader = StructuredReader(model, "Read the statement.", "mortgage_reading", SCHEMA)

    answer = await reader.read("יתרת הקרן 100", check_id="check-1", user_id="1001")

    assert answer == {"is_mortgage": False}
    ((schema, options, messages, metadata),) = model.asked
    assert schema == {"name": "mortgage_reading", "strict": True, "schema": SCHEMA}
    assert options == {"method": "json_schema"}
    assert [(message.type, message.content) for message in messages] == [
        ("system", "Read the statement."),
        ("human", "יתרת הקרן 100"),
    ]
    assert (metadata["check_id"], metadata["user_id"]) == ("check-1", "1001")
