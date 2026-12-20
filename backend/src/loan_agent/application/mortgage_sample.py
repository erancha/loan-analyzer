"""The page's sample mortgage, three made-up tracks that a mortgage folder offers to fill the
chat box with: its text, and the tracks as add_mortgage_tracks takes them, so the sample sent as
given loads with no model reading.

- SAMPLE_TEXT: the text the page fills the chat box with
- SAMPLE_TRACKS: the three tracks, each with its line of the text as its excerpt
- is_sample(): whether a sent text is the sample, line endings and outer whitespace aside
"""

from decimal import Decimal

from loan_agent.application.mortgage_text import TrackFigures, described_tracks, mortgage_text

_LENDER = "בנק לדוגמא"
# Each fixed track states the first payment the engine prices for it, so the sample loads with
# no mismatch against the lender's payment.
_FIGURES = (
    TrackFigures("fixed", Decimal("4.20"), False, Decimal(250000), 168, None, Decimal(1971)),
    TrackFigures("prime", Decimal("-0.50"), False, Decimal(180000), 240),
    TrackFigures(
        "fixed", Decimal("3.10"), True, Decimal(120000), 120, Decimal(14500), Decimal(1307)
    ),
)

SAMPLE_TEXT = mortgage_text(_LENDER, _FIGURES)
SAMPLE_TRACKS = described_tracks(_LENDER, _FIGURES)


def _normalised(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


def is_sample(text: str) -> bool:
    return _normalised(text) == SAMPLE_TEXT
