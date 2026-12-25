"""A model's reading of a text into the fields code asked for."""

from collections.abc import Mapping
from typing import Protocol


class TextReader(Protocol):
    """Reads one text, apart from any conversation, and answers with JSON of the reader's
    schema. The call is recorded as made for the check and the person."""

    async def read(self, text: str, *, check_id: str, user_id: str) -> Mapping[str, object]: ...
