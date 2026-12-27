"""The schedule table of a saved option follows the engine's rows: each principal is the fall of
the balance, a linked track's indexation lands in the interest, the fees stay out of the interest,
and the totals are the option's stored figures, so a simulation of another total is refused."""

from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from fakes import BALLOON_SIMULATION, NOW, PRIME_SIMULATION, engine_fixture
from loan_agent.application.schedule_table import schedule_table
from loan_agent.domain.models import Option
from loan_agent.ports.engine import Simulation

PRIME_TRACK = {"principal": "80000", "term_months": 48, "rate_kind": "prime", "cpi_linked": False}
BALLOON_TRACK = {
    "principal": "80000",
    "term_months": 48,
    "rate_kind": "fixed",
    "cpi_linked": True,
    "method": "balloon",
}


def option_of(track: Mapping[str, object], simulation: Simulation) -> Option:
    return Option(
        id="option-1",
        check_id="check-1",
        loan={"tracks": [track]},
        source="offer",
        lender="Bank",
        offer_date=None,
        max_term_months=None,
        summary=simulation.figures,
        created_at=NOW,
    )


def rows_of(name: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = engine_fixture(name)["tracks"][0]["schedule"]
    return rows


def test_an_unlinked_track_keeps_the_engines_rows_but_an_agora_of_rounding() -> None:
    table = schedule_table(option_of(PRIME_TRACK, PRIME_SIMULATION), PRIME_SIMULATION.structured)

    engine_rows = rows_of("simulate_loan_unlinked_prime")
    assert len(table["rows"]) == 48
    for row, engine in zip(table["rows"], engine_rows, strict=True):
        assert [row[key] for key in ("month", "payment", "balance")] == [
            engine[key] for key in ("month", "payment", "balance")
        ]
        assert abs(Decimal(row["interest"]) - Decimal(engine["interest"])) <= Decimal("0.01")
        assert Decimal(row["interest"]) + Decimal(row["principal"]) == Decimal(
            engine["interest"]
        ) + Decimal(engine["principal"])


def test_a_linked_track_moves_the_indexation_from_the_principal_to_the_interest() -> None:
    table = schedule_table(
        option_of(BALLOON_TRACK, BALLOON_SIMULATION), BALLOON_SIMULATION.structured
    )

    first = table["rows"][0]
    assert (first["payment"], first["interest"], first["principal"]) == (
        "1273.80",
        "459.34",
        "814.47",
    )


@pytest.mark.parametrize(
    ("track", "simulation"),
    [(PRIME_TRACK, PRIME_SIMULATION), (BALLOON_TRACK, BALLOON_SIMULATION)],
)
def test_the_principals_sum_to_the_loan_and_each_one_is_the_balances_fall(
    track: Mapping[str, object], simulation: Simulation
) -> None:
    rows = schedule_table(option_of(track, simulation), simulation.structured)["rows"]

    assert sum(Decimal(row["principal"]) for row in rows) == Decimal(80000)
    opening = Decimal(80000)
    for row in rows:
        assert Decimal(row["balance"]) == opening - Decimal(row["principal"])
        opening = Decimal(row["balance"])


def test_grace_months_are_rows_with_no_principal() -> None:
    interest_only = [
        {
            "month": month,
            "payment": "416.67",
            "interest": "416.67",
            "principal": "0.00",
            "balance": "80000.00",
        }
        for month in (1, 2, 3)
    ]
    repaying = [
        {**row, "month": row["month"] + 3} for row in rows_of("simulate_loan_unlinked_prime")
    ]
    total = Decimal("90623.31") + 3 * Decimal("416.67")
    simulation = {
        "total_paid": str(total),
        "tracks": [{"schedule": interest_only + repaying}],
    }
    option = option_of({**PRIME_TRACK, "grace_months": 3}, PRIME_SIMULATION)
    option = replace(option, summary=replace(option.summary, total_paid=total))

    rows = schedule_table(option, simulation)["rows"]

    assert [Decimal(row["principal"]) for row in rows[:3]] == [0, 0, 0]
    assert Decimal(rows[3]["principal"]) > 0
    assert sum(Decimal(row["principal"]) for row in rows) == Decimal(80000)


def test_the_totals_are_the_options_figures_with_the_interest_their_remainder() -> None:
    table = schedule_table(option_of(PRIME_TRACK, PRIME_SIMULATION), PRIME_SIMULATION.structured)

    assert table["totals"] == {"payment": "90623.31", "interest": "10623.31", "principal": "80000"}
    assert (table["one_time_fee"], table["monthly_fee"]) == ("0", "0")


def test_the_fees_are_not_interest() -> None:
    track = {**PRIME_TRACK, "one_time_fee": "500", "monthly_fee": 10, "prime_spread": None}

    table = schedule_table(option_of(track, PRIME_SIMULATION), PRIME_SIMULATION.structured)

    assert (table["one_time_fee"], table["monthly_fee"]) == ("500", "10")
    assert table["totals"]["interest"] == "9643.31"


def test_a_fee_saved_as_none_is_no_fee() -> None:
    track = {**PRIME_TRACK, "one_time_fee": None, "monthly_fee": None}

    table = schedule_table(option_of(track, PRIME_SIMULATION), PRIME_SIMULATION.structured)

    assert table["totals"]["interest"] == "10623.31"


def test_a_simulation_of_another_total_is_refused() -> None:
    other = replace(
        PRIME_SIMULATION,
        figures=replace(PRIME_SIMULATION.figures, total_paid=Decimal(90000)),
    )

    with pytest.raises(ValueError, match="90623.31"):
        schedule_table(option_of(PRIME_TRACK, other), PRIME_SIMULATION.structured)
