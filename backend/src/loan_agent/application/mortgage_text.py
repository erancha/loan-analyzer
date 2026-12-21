"""A mortgage's tracks as the text a mortgage folder loads, written from their figures, so the
text a person reads and the tracks add_mortgage_tracks takes never differ.

- TrackFigures: one track's figures
- track_line(): the track's line of the text
- mortgage_text(): the whole text, an opening line naming the lender and a line per track
- described_tracks(): the tracks as add_mortgage_tracks takes them, each with its line as its
  excerpt
- shekels_text(): an amount as the text writes it
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal


@dataclass(frozen=True)
class TrackFigures:
    rate_kind: Literal["fixed", "prime"]
    rate: Decimal
    """A fixed track's annual percent today; a prime track's margin over prime, negative under
    it."""
    cpi_linked: bool
    amount: Decimal
    """The principal still owed, ₪, without linkage."""
    months: int
    linkage: Decimal | None = None
    """Linkage accrued on the principal, ₪; None when the text states none."""
    next_payment: Decimal | None = None
    """The lender's next payment, ₪; None when the text states none."""


def shekels_text(amount: Decimal) -> str:
    return f"{amount:,} ₪"


def _name(position: int) -> str:
    return f"מסלול {position}"


def _prime_rate(margin: Decimal) -> str:
    if margin == 0:
        return "פריים"
    return f"פריים {'מינוס' if margin < 0 else 'פלוס'} {abs(margin)}%"


def track_line(position: int, figures: TrackFigures) -> str:
    """The line of the track at position, counted from 1."""
    prime = figures.rate_kind == "prime"
    owed = f"יתרת הקרן {shekels_text(figures.amount)}"
    if figures.linkage is not None:
        owed += f", ועוד הפרשי הצמדה על הקרן {shekels_text(figures.linkage)}"
    kind = "פריים" if prime else "ריבית קבועה"
    # A prime track is unlinked as a rule, so only a linked one has its linkage said.
    if figures.cpi_linked:
        kind += ", צמוד למדד"
    elif not prime:
        kind += ", לא צמוד"
    sentences = [
        kind,
        f"הריבית {_prime_rate(figures.rate) if prime else f'{figures.rate}%'}",
        owed,
        f"נותרו {figures.months} חודשים",
    ]
    if figures.next_payment is not None:
        sentences.append(f"ההחזר החודשי הקרוב {shekels_text(figures.next_payment)}")
    return f"{_name(position)}: {'. '.join(sentences)}."


def mortgage_text(lender: str, tracks: Sequence[TrackFigures]) -> str:
    lines = [track_line(position, figures) for position, figures in enumerate(tracks, 1)]
    return "\n\n".join([f"מסלולי המשכנתא שלי ב{lender}.", *lines])


def described_tracks(lender: str, tracks: Sequence[TrackFigures]) -> list[Mapping[str, object]]:
    return [_described(position, lender, figures) for position, figures in enumerate(tracks, 1)]


def _described(position: int, lender: str, figures: TrackFigures) -> Mapping[str, object]:
    described: dict[str, object] = {
        "name": _name(position),
        "rate_kind": figures.rate_kind,
        "cpi_linked": figures.cpi_linked,
        "amount_left": shekels_text(figures.amount),
        "months_left": figures.months,
        "lender": lender,
        "excerpt": track_line(position, figures),
    }
    described["prime_margin" if figures.rate_kind == "prime" else "rate_today"] = f"{figures.rate}%"
    if figures.linkage is not None:
        described["linkage_on_principal"] = shekels_text(figures.linkage)
    if figures.next_payment is not None:
        described["next_payment"] = shekels_text(figures.next_payment)
    return described
