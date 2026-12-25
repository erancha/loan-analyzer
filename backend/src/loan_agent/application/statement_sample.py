"""The sample payoff statement the page offers for download: a made-up bank's statement of six
tracks, recognised by its bytes when uploaded and read with no model call. The reading states
each track's dates by their distance from today, so the sample is the same mortgage on any day.

- is_sample_statement(): whether an uploaded file is the sample, byte for byte
- sample_reading(): the sample as a reading of READING_SCHEMA, its dates counted from today
"""

import hashlib
from datetime import date
from typing import NamedTuple

from loan_agent.application.statement import StatementKind, month_ahead

# Of frontend/public/sample-payoff-statement.pdf.
_SHA256 = "9a0d1db604a70d7aa0c96ffc3d39d5e38d004ef0b9f88d58e9eacb3ed6fe2a49"


class _Track(NamedTuple):
    """A track's lines as the sample prints them, with months in place of its dates."""

    number: str
    kind: StatementKind
    cpi_linked: bool
    principal: str
    linkage: str | None
    payoff: str
    rate: str
    prime_margin: str | None
    months_left: int
    payment: str
    months_to_change: int | None = None


_TRACKS = (
    _Track("4", "changing", True, "94,809.02", "18,399.46", "113,513.08", "4.27", None, 156,
           "948.70", months_to_change=37),
    _Track("5", "fixed", False, "93,826.55", None, "94,062.45", "3.99", None, 144, "821.02"),
    _Track("8", "prime", False, "269,173.42", None, "270,138.02", "4.10", "-0.65", 216,
           "1,756.26"),
    _Track("9", "fixed", False, "494,013.30", None, "495,255.37", "3.99", None, 144,
           "4,322.82"),
    _Track("10", "prime", False, "6,568.41", None, "6,591.95", "4.10", "-0.65", 120, "66.64"),
    _Track("11", "prime", False, "45,050.40", None, "45,211.84", "4.10", "-0.65", 120,
           "457.06"),
)  # fmt: skip


def is_sample_statement(data: bytes) -> bool:
    return hashlib.sha256(data).hexdigest() == _SHA256


def _month(today: date, months: int | None) -> str | None:
    return None if months is None else f"{month_ahead(today, months)}-01"


def sample_reading(today: date) -> dict[str, object]:
    return {
        "is_mortgage": True,
        "bank": "בנק דוגמא-ישראל בע״מ",
        "statement_date": "2026-12-24",
        "total_payoff": "1,024,832.71",
        "total_monthly_payment": "8,372.50",
        "other_fees": "60.00",
        "tracks": [
            {
                "bank_number": track.number,
                "kind": track.kind,
                "cpi_linked": track.cpi_linked,
                "principal_balance": track.principal,
                "linkage_on_principal": track.linkage,
                "payoff_amount": track.payoff,
                "rate": track.rate,
                "prime_margin": track.prime_margin,
                "end_date": _month(today, track.months_left),
                "monthly_payment": track.payment,
                "next_rate_change_date": _month(today, track.months_to_change),
            }
            for track in _TRACKS
        ],
    }
