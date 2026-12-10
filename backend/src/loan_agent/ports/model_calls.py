"""The record of the model's calls: the one source of what the model cost, which
docker-helper.sh --costs and the administrator's dashboard both read.

- Usage: the tokens of one call at each rate
- ModelCall: one answered call, with the check and the person it served and its dollars
- ModelCallStore: keeps each call
- RUN_CHECK_ID, RUN_USER_ID: the keys of a run's metadata that name the check and the person, so a
  model call made inside the run knows whom it served
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol, runtime_checkable

RUN_CHECK_ID = "check_id"
RUN_USER_ID = "user_id"


@dataclass(frozen=True)
class Usage:
    """Billed tokens of one call. input_tokens are the ones billed at the full input price, so
    they leave out the tokens read from or written to the prompt cache. output_tokens include
    the reasoning, which reasoning_tokens counts apart; it is 0 when the provider reports none."""

    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    reasoning_tokens: int


@dataclass(frozen=True)
class ModelCall:
    check_id: str
    user_id: str
    kind: str
    """What the call was for (turn, follow-up, retry turn), as the costs report groups it."""
    model: str
    """The provider:model setting."""
    usage: Usage
    seconds: float
    cost: Decimal
    """Dollars at the listed prices of the model."""


@runtime_checkable
class ModelCallStore(Protocol):
    async def add(self, call: ModelCall) -> None: ...
