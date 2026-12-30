"""A track of a mortgage the person already holds, read from the figures the model extracted of
their text, as a mortgage track that starts today: code computes every figure the text implies
(the amount with its linkage, the months left, the prime margin, the months to a rate change),
and the model computes none.

- mortgage_lender: the one bank the described tracks name, refusing tracks that name two, or a
  bank other than the one the folder's earlier tracks named
- loaded_track: one described track as a LoadedTrack, with the engine's Track arguments, or as
  Skipped with the reason it cannot be loaded and the figures it lacks; a described track that
  breaks the tool's contract raises ToolError
- track_excerpt: the lines of a loaded mortgage's text that are one track's, matched line by
  line, so a track's check opens with the lines about it alone
- months_between: the payments from next month through a given month
- payment_differs: whether code's first payment and the bank's next payment are far enough
  apart that the person should check what was read
- DEFAULT_LENDER, MAX_TRACKS, PAYMENT_MISMATCH: the lender of tracks when neither their text nor
  their folder names one, the most tracks a call loads, and the share of the bank's payment
  within which the two agree
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, get_args

from loan_agent.application.tool_arguments import (
    MAX_ANNUAL_RATE,
    MAX_MORTGAGE_TERM,
    MAX_PRIME_SPREAD,
    MIN_ANNUAL_RATE,
    MIN_MORTGAGE_PRINCIPAL,
    MIN_PRIME_SPREAD,
    ToolError,
    decimal_argument,
    require_named_lender,
)
from loan_agent.domain.models import MAX_PRINCIPAL

# failed: the track was priced, and building its check failed.
SkipReason = Literal["missing", "ended", "amount", "rate", "term", "change", "failed"]
DescribedKind = Literal["fixed", "prime", "changing"]
_DESCRIBED_KINDS: tuple[DescribedKind, ...] = get_args(DescribedKind)
DEFAULT_LENDER = "הבנק שלי"
MAX_TRACKS = 12
# The same share an offer's reading is matched to its quoted payment by.
PAYMENT_MISMATCH = Decimal("0.01")

# What a bank prints around a number: the shekel and percent signs, spaces and thousands commas.
_NUMBER_DECORATION = re.compile(r"[₪%,\s]")
_MONTH = re.compile(r"(\d{4})-(\d{2})")
# The direction marks a bank's site copies with its text, which the model may drop.
_BIDI_MARKS = re.compile("[\u200e\u200f\u202a-\u202e]")
_WHITESPACE = re.compile(r"\s+")
_COPY_LINES = "copy only the track's own whole lines of the person's message, word for word"


@dataclass(frozen=True)
class Skipped:
    position: int
    """The track's 1-based place in the call."""
    name: str | None
    reason: SkipReason
    missing: tuple[str, ...]
    """For reason missing, the absent figures of: rate, amount_left, end, next_change_month;
    empty otherwise."""


@dataclass(frozen=True)
class LoadedTrack:
    position: int
    name: str | None
    lender: str
    amount: Decimal
    """The principal still owed with the linkage added to it."""
    term_months: int
    track: Mapping[str, object]
    """The engine's Track arguments: a mortgage track repaid in equal payments."""
    next_change_month: date | None
    """The first of the month the rate changes in, for a track that changes within its term."""
    next_payment: Decimal | None
    """The bank's next monthly payment, when the text states it."""
    excerpt: str
    """The lines about this track in the text it was loaded from, as track_excerpt returns
    them."""


def mortgage_lender(tracks: Sequence[Mapping[str, object]], held: str | None) -> str | None:
    """held is the bank the folder's earlier tracks named, None while none did. A mortgage comes
    from one bank, so tracks that name two, or name a bank other than held, raise ToolError;
    None when neither the tracks nor held name one."""
    named = {lender for track in tracks if (lender := _optional_text(track, "lender")) is not None}
    for lender in named:
        require_named_lender(lender)
    if len(named) > 1:
        raise ToolError(
            f"the tracks name more than one bank ({', '.join(sorted(named))}), and a mortgage "
            "comes from one bank; no check was created. Ask the person in one line which bank "
            "holds the mortgage"
        )
    if held is not None and named and named != {held}:
        raise ToolError(
            f"this folder holds the tracks of {held}, and these name {named.pop()}; a folder holds "
            "one bank's mortgage, so no check was created. Tell the person in one line to open a "
            "new mortgage folder for the other bank's tracks"
        )
    return held if held is not None else next(iter(named), None)


def loaded_track(
    position: int,
    described: Mapping[str, object],
    excerpt: str,
    lender: str | None,
    today: date,
    prime: Decimal,
) -> LoadedTrack | Skipped:
    """described holds the tool's fields of one track; excerpt is track_excerpt's of it; lender
    is mortgage_lender's of the call's tracks; prime is today's, in annual percent."""
    name = _optional_text(described, "name")
    kind = described.get("rate_kind")
    if kind not in _DESCRIBED_KINDS:
        raise ToolError(f"rate_kind must be one of {', '.join(_DESCRIBED_KINDS)}, not {kind!r}")
    cpi_linked = described.get("cpi_linked")
    if not isinstance(cpi_linked, bool):
        raise ToolError(f"cpi_linked must be true or false, not {cpi_linked!r}")
    if kind != "changing" and "next_change_month" in described:
        raise ToolError(
            f"next_change_month is for a changing track only, and this one is {kind}; pass it "
            "only for a rate fixed between change dates, with rate_kind changing"
        )
    if kind != "prime" and "prime_margin" in described:
        raise ToolError(f"prime_margin is for a prime track only, and this one is {kind}")

    rate_today = _optional_number(described, "rate_today")
    margin = _optional_number(described, "prime_margin")
    amount_left = _optional_number(described, "amount_left")
    linkage = _optional_number(described, "linkage_on_principal")
    months_left = described.get("months_left")
    if months_left is not None and (
        isinstance(months_left, bool) or not isinstance(months_left, int)
    ):
        raise ToolError(f"months_left must be a whole number, not {months_left!r}")
    end = _optional_month(described, "end_month")
    change = _optional_month(described, "next_change_month")

    missing = [
        figure
        for figure, absent in (
            ("rate", rate_today is None and margin is None),
            ("amount_left", amount_left is None),
            ("end", months_left is None and end is None),
            ("next_change_month", kind == "changing" and change is None),
        )
        if absent
    ]
    if missing:
        return Skipped(position, name, "missing", tuple(missing))

    def skip(reason: SkipReason) -> Skipped:
        return Skipped(position, name, reason, ())

    assert amount_left is not None
    if months_left is not None:
        term = months_left
    else:
        assert end is not None
        term = months_between(today, end)
    if term < 1:
        return skip("ended")
    if term > MAX_MORTGAGE_TERM:
        return skip("term")
    amount = amount_left if linkage is None else amount_left + linkage
    if not MIN_MORTGAGE_PRINCIPAL <= amount <= MAX_PRINCIPAL:
        return skip("amount")

    track: dict[str, object] = {"principal": str(amount), "term_months": term}
    if kind == "prime":
        if margin is None:
            assert rate_today is not None
            margin = rate_today - prime
        if not MIN_PRIME_SPREAD <= margin <= MAX_PRIME_SPREAD:
            return skip("rate")
        track |= {"rate_kind": "prime", "prime_spread": str(margin)}
    else:
        assert rate_today is not None
        if not MIN_ANNUAL_RATE <= rate_today <= MAX_ANNUAL_RATE:
            return skip("rate")
        track |= {"rate_kind": "fixed", "annual_rate": str(rate_today)}
    track |= {"cpi_linked": cpi_linked, "method": "spitzer", "mortgage": True}

    changes_in = None
    if change is not None:
        # Payments start next month, so the months at today's rate run up to the change month.
        months_to_change = months_between(today, change) - 1
        if months_to_change < 1:
            return skip("change")
        if months_to_change < term:
            changes_in = change
            track["rate_changes_after_months"] = months_to_change

    return LoadedTrack(
        position=position,
        name=name,
        lender=DEFAULT_LENDER if lender is None else lender,
        amount=amount,
        term_months=term,
        track=track,
        next_change_month=changes_in,
        next_payment=_optional_number(described, "next_payment"),
        excerpt=excerpt,
    )


def track_excerpt(excerpt: str, pasted: str, position: int) -> str:
    """The lines of pasted, the text a mortgage was loaded from, that the excerpt of the track at
    position names, as that text holds them, in their order, each once. A line matches when the
    two are equal once both drop their direction marks and their runs of whitespace; any other
    line of the excerpt, or an excerpt with no line, raises ToolError."""
    # Key: a line of pasted, normalised; value: its first occurrence as the person wrote it.
    originals: dict[str, str] = {}
    for line in pasted.splitlines():
        originals.setdefault(_normalised(line), line)
    named = [line for line in excerpt.splitlines() if _normalised(line)]
    if not named:
        raise ToolError(f"track {position}'s excerpt holds no line; {_COPY_LINES}")
    for line in named:
        if _normalised(line) not in originals:
            raise ToolError(
                f"track {position}'s excerpt line {line.strip()!r} is not a whole line of the "
                f"person's message; {_COPY_LINES}"
            )
    wanted = {_normalised(line) for line in named}
    return "\n".join(original for line, original in originals.items() if line in wanted)


def _normalised(line: str) -> str:
    return _WHITESPACE.sub(" ", _BIDI_MARKS.sub("", line)).strip()


def payment_differs(computed: Decimal, bank: Decimal) -> bool:
    return abs(computed - bank) > PAYMENT_MISMATCH * bank


def _optional_text(described: Mapping[str, object], field: str) -> str | None:
    value = described.get(field)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ToolError(f"{field} must be the text as written, or omitted, not {value!r}")
    return value.strip()


def _optional_number(described: Mapping[str, object], field: str) -> Decimal | None:
    value = described.get(field)
    if value is None:
        return None
    if isinstance(value, str):
        value = _NUMBER_DECORATION.sub("", value)
    return decimal_argument(field, value)


def _optional_month(described: Mapping[str, object], field: str) -> date | None:
    value = described.get(field)
    if value is None:
        return None
    match = _MONTH.fullmatch(value) if isinstance(value, str) else None
    if match is None or not 1 <= int(match[2]) <= 12:
        raise ToolError(f"{field} must be a month such as 2038-12, not {value!r}")
    return date(int(match[1]), int(match[2]), 1)


def months_between(today: date, month: date) -> int:
    """The months from the month after today through month, inclusive."""
    return (month.year - today.year) * 12 + month.month - today.month
