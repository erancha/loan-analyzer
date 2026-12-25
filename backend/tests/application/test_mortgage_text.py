"""One renderer writes a mortgage's tracks as the text a folder loads, the sample included."""

import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from loan_agent.application.mortgage_sample import SAMPLE_TEXT, SAMPLE_TRACKS, is_sample
from loan_agent.application.mortgage_text import (
    TrackFigures,
    described_tracks,
    mortgage_text,
    track_line,
)

# The sample's text, which folders that loaded it store and is_sample matches; the recorded
# engine fixtures price these tracks.
_FIXED = (
    "מסלול 1: ריבית קבועה, לא צמוד. הריבית 4.20%. יתרת הקרן 250,000 ₪. נותרו 168 חודשים. "
    "ההחזר החודשי הקרוב 1,971 ₪."
)
_PRIME = "מסלול 2: פריים. הריבית פריים מינוס 0.50%. יתרת הקרן 180,000 ₪. נותרו 240 חודשים."
_LINKED = (
    "מסלול 3: ריבית קבועה, צמוד למדד. הריבית 3.10%. יתרת הקרן 120,000 ₪, ועוד הפרשי הצמדה על "
    "הקרן 14,500 ₪. נותרו 120 חודשים. ההחזר החודשי הקרוב 1,307 ₪."
)
OFFERED = f"מסלולי המשכנתא שלי בבנק לדוגמא.\n\n{_FIXED}\n\n{_PRIME}\n\n{_LINKED}"
FIXTURES = Path(__file__).parents[1] / "adapters/fixtures/engine"


def test_the_sample_text_reads_as_the_page_s_sample_always_did() -> None:
    assert SAMPLE_TEXT == OFFERED
    assert is_sample(SAMPLE_TEXT.replace("\n", "\r\n") + "\n")
    assert not is_sample(SAMPLE_TEXT.replace("4.20", "4.25"))


def test_each_described_track_s_excerpt_is_its_own_line() -> None:
    lines = [line for line in SAMPLE_TEXT.splitlines() if line.startswith("מסלול ")]

    assert [track["excerpt"] for track in SAMPLE_TRACKS] == lines
    assert [track["name"] for track in SAMPLE_TRACKS] == ["מסלול 1", "מסלול 2", "מסלול 3"]
    assert {track["lender"] for track in SAMPLE_TRACKS} == {"בנק לדוגמא"}


@pytest.mark.parametrize(
    ("margin", "words"),
    [("-0.50", "פריים מינוס 0.50%"), ("0.60", "פריים פלוס 0.60%"), ("0", "פריים")],
)
def test_a_prime_margin_reads_minus_plus_or_plain_prime(margin: str, words: str) -> None:
    figures = TrackFigures("prime", Decimal(margin), False, Decimal(180000), 240)

    assert track_line(2, figures) == (
        f"מסלול 2: פריים. הריבית {words}. יתרת הקרן 180,000 ₪. נותרו 240 חודשים."
    )


@pytest.mark.parametrize(("track", "fixture"), [(0, "fixed"), (2, "linked")])
def test_each_fixed_sample_track_states_the_first_payment_the_engine_prices(
    track: int, fixture: str
) -> None:
    """A person who sends the sample unchanged sees no mismatch with the bank's payment; a
    fixed track's price reads no market data, so the stated payment never drifts."""
    priced = json.loads((FIXTURES / f"simulate_loan_sample_{fixture}.json").read_text())
    first = Decimal(str(priced["tracks"][0]["first_payment"])).quantize(Decimal(1), ROUND_HALF_UP)

    assert SAMPLE_TRACKS[track]["next_payment"] == f"{first:,} ₪"


def test_a_bank_s_offer_reads_as_an_offer() -> None:
    tracks = [
        TrackFigures("fixed", Decimal("4.92"), False, Decimal(300015), 240),
        TrackFigures("prime", Decimal("-0.29"), False, Decimal(299970), 240),
    ]

    assert mortgage_text("בנק א'", tracks, offer=True).split("\n\n") == [
        "הצעת המשכנתא של בנק א'.",
        "מסלול 1: ריבית קבועה, לא צמוד. הריבית 4.92%. סכום 300,015 ₪. ל-240 חודשים.",
        "מסלול 2: פריים. הריבית פריים מינוס 0.29%. סכום 299,970 ₪. ל-240 חודשים.",
    ]


def test_a_changing_track_states_the_month_its_rate_changes_in() -> None:
    figures = TrackFigures(
        "changing",
        Decimal("4.27"),
        True,
        Decimal("118511.28"),
        156,
        Decimal("22999.32"),
        Decimal("1185.88"),
        next_change=date(2030, 1, 1),
        name="מסלול 4",
    )

    assert track_line(1, figures) == (
        "מסלול 4: ריבית משתנה, צמוד למדד. הריבית 4.27%. יתרת הקרן 118,511.28 ₪, ועוד הפרשי "
        "הצמדה על הקרן 22,999.32 ₪. נותרו 156 חודשים. הריבית תתעדכן ב-01/2030. "
        "ההחזר החודשי הקרוב 1,185.88 ₪."
    )
    (described,) = described_tracks("בנק א'", [figures])
    assert described["name"] == "מסלול 4"
    assert described["rate_kind"] == "changing"
    assert described["rate_today"] == "4.27%"
    assert described["next_change_month"] == "2030-01"
