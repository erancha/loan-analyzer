"""A mortgage plan's terms and the positions of the tracks loaded into it."""

from decimal import Decimal

import pytest

from loan_agent.domain.models import OfferRates, PlanTerms, track_positions


def test_positions_follow_the_number_a_name_ends_with() -> None:
    assert track_positions(0, ["מסלול 10", None, "מסלול 2"]) == [2, 3, 1]


def test_later_tracks_are_placed_after_those_a_plan_holds() -> None:
    assert track_positions(3, ["מסלול 1", "פריים"]) == [4, 5]


def test_names_without_a_number_keep_the_order_given() -> None:
    assert track_positions(0, ["ב", None, "א"]) == [1, 2, 3]


def test_tracks_of_one_number_keep_the_order_given() -> None:
    assert track_positions(0, ["מסלול 2", "פריים 2", "מסלול 1"]) == [2, 3, 1]


def test_only_an_offered_plan_holds_an_offer() -> None:
    rates = OfferRates(Decimal("4.92"), Decimal("-0.29"), Decimal("3.59"))
    with pytest.raises(AssertionError):
        PlanTerms("planned", Decimal(1_000_000), None, 186, rates)
    with pytest.raises(AssertionError):
        PlanTerms("offered", Decimal(1_000_000), None, 186, None)
