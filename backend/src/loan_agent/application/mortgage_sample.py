"""The page's sample mortgage, a fixed text of three made-up tracks that a mortgage folder offers
to fill the chat box with, and the tracks as add_mortgage_tracks takes them, so the sample sent
as given loads with no model reading.

- SAMPLE_FILE: the text's file name in the page's build directory, which the page also serves
- is_sample: whether a sent text is the sample, line endings and outer whitespace aside
- sample_tracks: the three tracks' figures, each with its line of the text as its excerpt
"""

from collections.abc import Mapping

SAMPLE_FILE = "mortgage-sample.txt"
_TRACK_LINE_START = "מסלול "
_LENDER = "בנק לדוגמא"
# The figures as the text states them, in the order of its track lines.
_FIGURES: tuple[Mapping[str, object], ...] = (
    {
        "name": "מסלול 1",
        "rate_kind": "fixed",
        "rate_today": "4.20%",
        "cpi_linked": False,
        "amount_left": "250,000 ₪",
        "months_left": 168,
        "next_payment": "1,971 ₪",
        "lender": _LENDER,
    },
    {
        "name": "מסלול 2",
        "rate_kind": "prime",
        "prime_margin": "-0.50%",
        "cpi_linked": False,
        "amount_left": "180,000 ₪",
        "months_left": 240,
        "lender": _LENDER,
    },
    {
        "name": "מסלול 3",
        "rate_kind": "fixed",
        "rate_today": "3.10%",
        "cpi_linked": True,
        "amount_left": "120,000 ₪",
        "linkage_on_principal": "14,500 ₪",
        "months_left": 120,
        "next_payment": "1,307 ₪",
        "lender": _LENDER,
    },
)


def _normalised(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


def is_sample(text: str, sample: str) -> bool:
    return _normalised(text) == _normalised(sample)


def sample_tracks(sample: str) -> list[Mapping[str, object]]:
    lines = [line for line in sample.splitlines() if line.startswith(_TRACK_LINE_START)]
    assert len(lines) == len(_FIGURES), f"the sample holds {len(lines)} track lines, not 3"
    return [{**figures, "excerpt": line} for figures, line in zip(_FIGURES, lines, strict=True)]
