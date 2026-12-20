"""What the agent's tools share in reading their arguments, kept apart from the tools so a pure
module that reads a tool's arguments needs none of them.

- ToolError: a refusal whose message tells the model what is wrong and what to do next
- decimal_argument: a number the model passed, as a Decimal, refused when it is not one
- require_named_lender: refuses a lender that is the word for a lender rather than its name
- The engine's limits on a loan's term, a mortgage track's principal and a track's rate, which
  the agent cannot import; the engine refuses a value outside them
"""

from decimal import Decimal, InvalidOperation

# MIN_TERM, MIN_MORTGAGE_TERM, MAX_TERM and MAX_MORTGAGE_TERM of the engine's limits: the shortest
# and the longest term of a consumer loan and of a mortgage track.
MIN_TERM = 6
MIN_MORTGAGE_TERM = 1
MAX_TERM = 84
MAX_MORTGAGE_TERM = 360
# MIN_MORTGAGE_PRINCIPAL, MAX_PRINCIPAL, MIN_ANNUAL_RATE, MAX_ANNUAL_RATE, MIN_PRIME_SPREAD and
# MAX_PRIME_SPREAD of the engine's limits. The lowest spread is minus the engine's prime margin
# over the Bank of Israel rate, so a prime track's rate goes no lower than that rate itself.
MIN_MORTGAGE_PRINCIPAL = Decimal(1000)
MAX_PRINCIPAL = Decimal(10000000)
MIN_ANNUAL_RATE = Decimal(0)
MAX_ANNUAL_RATE = Decimal(30)
MIN_PRIME_SPREAD = Decimal("-1.5")
MAX_PRIME_SPREAD = Decimal(20)
# MAX_PRIME_SHARE of the engine's limits: the largest part of a planned mortgage at a prime rate,
# in percent.
MAX_PRIME_SHARE = Decimal("66.66")


class ToolError(Exception):
    pass


def decimal_argument(name: str, value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, str | int | Decimal):
        raise ToolError(f'{name} must be a decimal string such as "55000", not {value!r}')
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ToolError(f"{name} is not a number: {value!r}") from None
    if not amount.is_finite():
        raise ToolError(f"{name} must be a finite number, not {value!r}")
    return amount


# The words for "a lender" in the person's own sentences, which a model can take for a name.
_GENERIC_LENDERS = frozenset(
    {"גורם מממן", "הגורם המממן", "גוף מלווה", "הגוף המלווה", "מלווה", "המלווה"}
)


def require_named_lender(lender: str | None) -> None:
    """Refuses a lender that is the word for a lender rather than its name, so no offer is
    saved, awaits or is loaded under one of _GENERIC_LENDERS."""
    if lender is not None and lender.strip() in _GENERIC_LENDERS:
        raise ToolError(
            f"{lender!r} means 'a lender', not its name; use the name the person gave (in the "
            "offer form's line it follows 'הגורם המממן:'), or ask the person for it"
        )
