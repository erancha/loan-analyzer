"""The track of an existing mortgage, read from what the model extracted of the person's text:
its figures as the bank prints them, its term from today, its prime margin from today's prime,
the month its rate changes, the reasons a track is not loaded, and the one bank a mortgage's
tracks come from."""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal

import pytest

from loan_agent.application.loaded_tracks import (
    DEFAULT_LENDER,
    LoadedTrack,
    Skipped,
    loaded_track,
    mortgage_lender,
    payment_differs,
    track_excerpt,
)
from loan_agent.application.tool_arguments import ToolError

TODAY = date(2026, 12, 18)
PRIME = Decimal("4.75")
FIXED: Mapping[str, object] = {
    "name": "מסלול 9",
    "rate_kind": "fixed",
    "rate_today": "4.270000%",
    "cpi_linked": True,
    "amount_left": "118,511.28 ₪",
    "linkage_on_principal": "23,268.87 ₪",
    "end_month": "2038-12",
}
EXCERPT = "מסלול 9: קבועה צמודה, 4.27%"


def loaded(described: Mapping[str, object], lender: str | None = None) -> LoadedTrack:
    track = loaded_track(1, described, EXCERPT, lender, TODAY, PRIME)
    assert isinstance(track, LoadedTrack)
    return track


def skipped(described: Mapping[str, object]) -> Skipped:
    track = loaded_track(2, described, EXCERPT, None, TODAY, PRIME)
    assert isinstance(track, Skipped)
    return track


def test_a_fixed_track_reads_the_banks_figures() -> None:
    track = loaded(FIXED)
    assert track.position == 1
    assert track.name == "מסלול 9"
    assert track.lender == DEFAULT_LENDER
    assert track.amount == Decimal("141780.15")
    assert track.term_months == 144
    assert track.next_change_month is None
    assert track.next_payment is None
    assert track.excerpt == EXCERPT
    assert dict(track.track) == {
        "principal": "141780.15",
        "term_months": 144,
        "rate_kind": "fixed",
        "annual_rate": "4.270000",
        "cpi_linked": True,
        "method": "spitzer",
        "mortgage": True,
    }
    assert Decimal(str(track.track["annual_rate"])) == Decimal("4.27")


def test_the_amount_is_the_amount_left_alone_without_linkage() -> None:
    described = {key: value for key, value in FIXED.items() if key != "linkage_on_principal"}
    assert loaded(described).amount == Decimal("118511.28")


def test_months_left_wins_over_the_end_month() -> None:
    assert loaded({**FIXED, "months_left": 100}).term_months == 100


def test_a_track_whose_last_payment_is_this_month_has_ended() -> None:
    track = skipped({**FIXED, "end_month": "2026-12"})
    assert (track.position, track.name, track.reason, track.missing) == (
        2,
        "מסלול 9",
        "ended",
        (),
    )


def test_a_prime_track_takes_its_margin_when_given() -> None:
    track = loaded({**FIXED, "rate_kind": "prime", "rate_today": "4.25%", "prime_margin": "-0.6"})
    assert track.track["rate_kind"] == "prime"
    assert track.track["prime_spread"] == "-0.6"
    assert "annual_rate" not in track.track


def test_a_prime_track_without_a_margin_is_its_rate_less_todays_prime() -> None:
    track = loaded({**FIXED, "rate_kind": "prime", "rate_today": "4.25%"})
    assert Decimal(str(track.track["prime_spread"])) == Decimal("-0.5")


def test_a_changing_track_is_fixed_until_its_change_month() -> None:
    track = loaded({**FIXED, "rate_kind": "changing", "next_change_month": "2030-01"})
    assert track.track["rate_kind"] == "fixed"
    assert track.track["rate_changes_after_months"] == 36
    assert track.next_change_month == date(2030, 1, 1)


def test_a_change_month_not_after_next_month_is_refused() -> None:
    track = skipped({**FIXED, "rate_kind": "changing", "next_change_month": "2027-01"})
    assert track.reason == "change"


def test_a_change_at_or_past_the_end_of_the_term_leaves_a_fixed_track() -> None:
    for month in ("2039-01", "2040-06"):
        track = loaded({**FIXED, "rate_kind": "changing", "next_change_month": month})
        assert "rate_changes_after_months" not in track.track
        assert track.next_change_month is None


def test_a_change_month_for_another_kind_is_the_models_mistake() -> None:
    with pytest.raises(ToolError, match="next_change_month"):
        loaded_track(1, {**FIXED, "next_change_month": "2030-01"}, EXCERPT, None, TODAY, PRIME)


def test_every_missing_figure_is_named() -> None:
    described = {"rate_kind": "changing", "cpi_linked": False}
    track = skipped(described)
    assert track.reason == "missing"
    assert track.name is None
    assert track.missing == ("rate", "amount_left", "end", "next_change_month")


def test_a_prime_track_with_neither_rate_nor_margin_misses_its_rate() -> None:
    described = {key: value for key, value in FIXED.items() if key != "rate_today"}
    assert skipped({**described, "rate_kind": "prime"}).missing == ("rate",)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"amount_left": "999", "linkage_on_principal": "0"}, "amount"),
        ({"amount_left": "10,000,000", "linkage_on_principal": "0.01"}, "amount"),
        ({"months_left": 361}, "term"),
        ({"rate_today": "30.01%"}, "rate"),
        ({"rate_today": "-0.1"}, "rate"),
        ({"rate_kind": "prime", "prime_margin": "-1.6"}, "rate"),
        ({"rate_kind": "prime", "prime_margin": "20.1"}, "rate"),
    ],
)
def test_a_figure_outside_the_engines_range_is_refused(
    change: Mapping[str, object], reason: str
) -> None:
    assert skipped({**FIXED, **change}).reason == reason


def test_the_lender_and_the_banks_next_payment_are_kept() -> None:
    track = loaded({**FIXED, "next_payment": "1,026.27 ₪"}, "לאומי")
    assert track.lender == "לאומי"
    assert track.next_payment == Decimal("1026.27")


def test_a_payment_within_one_percent_of_the_banks_does_not_differ() -> None:
    assert payment_differs(Decimal("1026.20"), Decimal("1026.27")) is False
    assert payment_differs(Decimal(1100), Decimal("1026.27")) is True


# A statement as a bank's site copies it: a header line every track shares, a bidi mark and a
# run of spaces inside a line, and a blank line between the tracks.
STATEMENT = (
    "בנק לדוגמא, משכנתא 12345\n\u200fמסלול 1:   קבועה לא צמודה, 4.20%\n\nמסלול 2: פריים -0.50%\n"
)


def test_a_tracks_excerpt_is_the_persons_own_lines_in_their_order() -> None:
    excerpt = "מסלול 1: קבועה לא צמודה, 4.20%\nבנק לדוגמא, משכנתא 12345"
    assert track_excerpt(excerpt, STATEMENT, 1) == (
        "בנק לדוגמא, משכנתא 12345\n\u200fמסלול 1:   קבועה לא צמודה, 4.20%"
    )


def test_a_line_the_excerpt_repeats_is_stored_once() -> None:
    excerpt = "מסלול 2: פריים -0.50%\n\nמסלול 2: פריים -0.50%"
    assert track_excerpt(excerpt, STATEMENT, 2) == "מסלול 2: פריים -0.50%"


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("מסלול 2: פריים -0.60%", "a changed figure"),
        ("5", "part of a line"),
        ("מסלול 2: פריים", "the start of a line"),
    ],
)
def test_a_line_not_in_the_message_is_refused_naming_its_track(line: str, why: str) -> None:
    excerpt = f"בנק לדוגמא, משכנתא 12345\n{line}"
    with pytest.raises(ToolError, match=f"track 2.*{line!r}.*whole lines.*word for word"):
        track_excerpt(excerpt, STATEMENT, 2)


@pytest.mark.parametrize("excerpt", ["", " \n\u200f\n"])
def test_an_empty_excerpt_is_refused(excerpt: str) -> None:
    with pytest.raises(ToolError, match="track 3.*whole lines.*word for word"):
        track_excerpt(excerpt, STATEMENT, 3)


def test_a_one_line_message_is_every_tracks_excerpt() -> None:
    message = "יש לי שני מסלולים: קבועה 4.2% על 250,000 ופריים מינוס 0.5 על 180,000"
    assert track_excerpt(message, message, 1) == message
    assert track_excerpt(f" {message} ", message, 2) == message


def test_the_mortgage_lender_is_the_one_bank_the_tracks_name() -> None:
    assert mortgage_lender([{**FIXED, "lender": "לאומי"}, FIXED], None) == "לאומי"
    assert mortgage_lender([FIXED, FIXED], None) is None
    assert mortgage_lender([FIXED], "לאומי") == "לאומי"
    assert mortgage_lender([{**FIXED, "lender": "לאומי"}], "לאומי") == "לאומי"


def test_tracks_of_two_banks_are_refused() -> None:
    with pytest.raises(ToolError, match="more than one bank"):
        mortgage_lender([{**FIXED, "lender": "לאומי"}, {**FIXED, "lender": "הפועלים"}], None)


def test_tracks_of_a_bank_other_than_the_folders_are_refused() -> None:
    with pytest.raises(ToolError, match="new mortgage folder"):
        mortgage_lender([{**FIXED, "lender": "הפועלים"}], "לאומי")
