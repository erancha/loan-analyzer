"""A payoff statement as a model read it: parsed, checked against its own totals, and turned
into the tracks a mortgage folder loads."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from fakes import SAMPLE_PRIME_SIMULATION, SAMPLE_SIMULATIONS, FakeLoanEngine
from loan_agent.application.mortgage_text import TrackFigures
from loan_agent.application.statement import (
    CorrectedTrack,
    StatementReadingError,
    payment_checks,
    recorded_figures,
    revised_record,
    statement_figures,
    statement_from,
    statement_record,
    totals_missed,
)
from loan_agent.ports.engine import Simulation

TODAY = date(2026, 12, 24)
PRIME = Decimal("4.75")
UNCHECKED = {"computed_payment": None, "differs": False, "problem": None}


def track(**changed: Any) -> dict[str, Any]:
    return {
        "bank_number": "5",
        "kind": "fixed",
        "cpi_linked": False,
        "principal_balance": "117283.19",
        "linkage_on_principal": None,
        "payoff_amount": "117578.07",
        "rate": "3.99",
        "prime_margin": None,
        "end_date": "2038-12-01",
        "monthly_payment": "1026.27",
        "next_rate_change_date": None,
    } | changed


def reading(*tracks: dict[str, Any], **changed: Any) -> dict[str, Any]:
    return {
        "is_mortgage": True,
        "bank": "בנק א'",
        "statement_date": "2026-12-24",
        "total_payoff": "117578.07",
        "total_monthly_payment": "1026.27",
        "other_fees": None,
        "tracks": list(tracks) if tracks else [track()],
    } | changed


def test_a_reading_becomes_a_statement_of_exact_figures() -> None:
    statement = statement_from(reading(other_fees="60.00", total_payoff="117638.07"))

    assert statement is not None
    assert (statement.bank, statement.issued) == ("בנק א'", date(2026, 12, 24))
    assert (statement.total_payoff, statement.fees) == (Decimal("117638.07"), Decimal("60.00"))
    (only,) = statement.tracks
    assert (only.number, only.kind, only.cpi_linked) == ("5", "fixed", False)
    assert (only.principal, only.rate, only.end) == (
        Decimal("117283.19"),
        Decimal("3.99"),
        date(2038, 12, 1),
    )
    assert (only.payment, only.payoff) == (Decimal("1026.27"), Decimal("117578.07"))


def test_a_figure_is_read_through_what_a_bank_prints_around_it() -> None:
    statement = statement_from(reading(track(rate="3.990000%", principal_balance="117,283.19 ₪")))

    assert statement is not None
    assert (str(statement.tracks[0].rate), statement.tracks[0].principal) == (
        "3.99",
        Decimal("117283.19"),
    )


def test_a_whole_rate_keeps_its_digits() -> None:
    statement = statement_from(reading(track(rate="10.000000")))

    assert statement is not None
    assert str(statement.tracks[0].rate) == "10"


def test_a_text_that_holds_no_mortgage_is_no_statement() -> None:
    assert statement_from(reading(is_mortgage=False, tracks=[])) is None


@pytest.mark.parametrize(
    "broken",
    [
        reading(track(rate="about four")),
        reading(track(rate="NaN")),
        reading(track(end_date="12/2038")),
        reading(track(principal_balance=None)),
        reading(tracks=[]),
        reading(track(kind="balloon")),
    ],
)
def test_a_reading_code_cannot_take_figures_from_is_refused(broken: dict[str, Any]) -> None:
    with pytest.raises(StatementReadingError):
        statement_from(broken)


def test_tracks_that_add_up_to_the_statements_totals_miss_none() -> None:
    two = reading(
        track(),
        track(bank_number="9", payoff_amount="1000.00", monthly_payment="10.00"),
        total_payoff="118638.07",
        total_monthly_payment="1036.27",
        other_fees="60.00",
    )
    statement = statement_from(two)
    assert statement is not None

    assert totals_missed(statement) == ()


def test_a_total_the_tracks_do_not_add_up_to_is_named() -> None:
    statement = statement_from(reading(total_payoff="200000.00", total_monthly_payment="999.00"))
    assert statement is not None

    assert totals_missed(statement) == ("payoff", "payment")


def test_a_total_the_statement_does_not_print_is_not_checked() -> None:
    statement = statement_from(reading(total_payoff=None, total_monthly_payment=None))
    assert statement is not None

    assert totals_missed(statement) == ()


def figures_of(*tracks: dict[str, Any]) -> tuple[TrackFigures, ...]:
    statement = statement_from(reading(*tracks, total_payoff=None, total_monthly_payment=None))
    assert statement is not None
    return statement_figures(statement, TODAY, PRIME)


def test_a_fixed_track_runs_from_next_month_through_its_last_month() -> None:
    assert figures_of(track()) == (
        TrackFigures(
            "fixed",
            Decimal("3.99"),
            False,
            Decimal("117283.19"),
            144,
            None,
            Decimal("1026.27"),
            name="מסלול 5",
        ),
    )


def test_a_prime_track_takes_the_margin_the_statement_prints() -> None:
    (prime,) = figures_of(track(kind="prime", rate="4.10", prime_margin="-0.65"))

    assert (prime.rate_kind, prime.rate) == ("prime", Decimal("-0.65"))


def test_a_prime_track_with_no_margin_printed_takes_its_rate_less_todays_prime() -> None:
    (prime,) = figures_of(track(kind="prime", rate="4.10"))

    assert prime.rate == Decimal("-0.65")


def test_a_linked_changing_track_keeps_its_linkage_and_its_change_month() -> None:
    (changing,) = figures_of(
        track(
            kind="changing",
            cpi_linked=True,
            linkage_on_principal="22999.32",
            next_rate_change_date="2030-01-01",
        )
    )

    assert (changing.rate_kind, changing.cpi_linked) == ("changing", True)
    assert (changing.linkage, changing.next_change) == (Decimal("22999.32"), date(2030, 1, 1))


def test_a_changing_track_with_no_change_date_is_refused() -> None:
    with pytest.raises(StatementReadingError):
        figures_of(track(kind="changing"))


def test_a_track_with_no_number_is_named_by_its_place() -> None:
    (unnamed,) = figures_of(track(bank_number=None))

    assert unnamed.name is None


def test_a_statements_record_gives_its_figures_back() -> None:
    statement = statement_from(
        reading(
            track(),
            track(
                bank_number="4",
                kind="changing",
                cpi_linked=True,
                linkage_on_principal="22999.32",
                next_rate_change_date="2030-01-01",
                payoff_amount="1000.00",
            ),
            total_payoff="999999.00",
            other_fees="60.00",
        )
    )
    assert statement is not None
    figures = statement_figures(statement, TODAY, PRIME)

    record = statement_record(statement, figures, [UNCHECKED, UNCHECKED], TODAY)

    assert record["bank"] == "בנק א'"
    assert record["issued"] == "2026-12-24"
    assert (record["total_payoff"], record["total_payment"]) == ("999999.00", "1026.27")
    assert record["fees"] == "60.00"
    assert record["missed"] == ["payoff", "payment"]
    assert record["revised"] is False
    assert record["tracks"][1] == {
        "name": "מסלול 4",
        "rate_kind": "changing",
        "rate": "3.99",
        "cpi_linked": True,
        "amount": "117283.19",
        "months": 144,
        "end": "2038-12",
        "linkage": "22999.32",
        "next_payment": "1026.27",
        "next_change": "2030-01",
        "payoff": "1000.00",
        "edited": False,
        **UNCHECKED,
    }
    assert recorded_figures(record) == figures


def sample_fixed(**changed: Any) -> TrackFigures:
    """The sample mortgage's first track, which SAMPLE_SIMULATIONS[0] prices at 1,970.75 a month."""
    figures = TrackFigures(
        "fixed", Decimal("4.20"), False, Decimal(250000), 168, None, Decimal(1971)
    )
    return replace(figures, **changed)


async def checked(*tracks: TrackFigures, simulations: int = 1) -> list[dict[str, Any]]:
    engine = FakeLoanEngine()
    engine.simulations = list(SAMPLE_SIMULATIONS[:simulations])
    return await payment_checks(tracks, "בנק א'", engine, TODAY, PRIME, TODAY)


async def test_a_track_whose_computed_payment_is_the_statements_is_not_marked() -> None:
    assert await checked(sample_fixed()) == [
        {"computed_payment": "1970.75", "differs": False, "problem": None}
    ]


async def test_a_track_whose_computed_payment_is_far_from_the_statements_is_marked() -> None:
    (check,) = await checked(sample_fixed(next_payment=Decimal(2500)))

    assert (check["computed_payment"], check["differs"]) == ("1970.75", True)


async def test_an_unlinked_track_is_marked_when_its_payment_is_more_than_a_shekel_off() -> None:
    (check,) = await checked(sample_fixed(next_payment=Decimal("1972.00")))

    assert check["differs"] is True


async def test_a_linked_track_is_not_marked_within_one_percent_of_the_statements() -> None:
    (check,) = await checked(sample_fixed(cpi_linked=True, next_payment=Decimal(1985)))

    assert check["differs"] is False


def priced_at(payment: str) -> Simulation:
    figures = replace(SAMPLE_PRIME_SIMULATION.figures, first_payment=Decimal(payment))
    return replace(SAMPLE_PRIME_SIMULATION, figures=figures)


def sample_prime(printed: str) -> TrackFigures:
    return TrackFigures(
        "prime", Decimal("-0.65"), False, Decimal("336466.78"), 216, None, Decimal(printed)
    )


async def test_a_prime_tracks_payment_is_checked_by_the_days_of_the_month_charged_last() -> None:
    engine = FakeLoanEngine()
    engine.simulations = [priced_at("2205.12"), priced_at("2195.33")]

    (check,) = await payment_checks(
        [sample_prime("2195.33")], "בנק א'", engine, TODAY, PRIME, date(2026, 12, 24)
    )

    assert check == {"computed_payment": "2205.12", "differs": False, "problem": None}
    # November's 30 days of the prime less 0.65: 4.10 x 12 x 30 / 365.
    by_days = engine.calls[1][1]["tracks"][0]
    assert (by_days["rate_kind"], by_days["annual_rate"]) == ("fixed", "4.043836")
    assert "prime_spread" not in by_days


async def test_a_prime_track_is_marked_when_no_month_charged_gives_its_payment() -> None:
    engine = FakeLoanEngine()
    engine.simulations = [priced_at("2205.12"), priced_at("2195.33"), priced_at("2218.88")]

    (check,) = await payment_checks(
        [sample_prime("2300.00")], "בנק א'", engine, TODAY, PRIME, date(2026, 12, 24)
    )

    assert (check["computed_payment"], check["differs"]) == ("2205.12", True)
    # October's 31 days after November's 30.
    assert engine.calls[2][1]["tracks"][0]["annual_rate"] == "4.178630"


async def test_a_prime_track_of_an_undated_statement_is_checked_by_the_monthly_rate_alone() -> None:
    engine = FakeLoanEngine()
    engine.simulations = [priced_at("2205.12")]

    (check,) = await payment_checks([sample_prime("2195.33")], "בנק א'", engine, TODAY, PRIME, None)

    assert check["differs"] is True


async def test_a_track_with_no_payment_printed_has_nothing_to_differ_from() -> None:
    (check,) = await checked(sample_fixed(next_payment=None))

    assert (check["computed_payment"], check["differs"]) == ("1970.75", False)


async def test_a_track_that_cannot_load_names_why_and_is_not_priced() -> None:
    assert await checked(sample_fixed(months=0), simulations=0) == [
        {"computed_payment": None, "differs": False, "problem": "ended"}
    ]


def test_a_revised_record_keeps_the_statements_totals_and_takes_the_corrected_tracks() -> None:
    statement = statement_from(
        reading(
            track(payoff_amount="118000.00", monthly_payment="1026.27"),
            track(bank_number="8", payoff_amount="2000.00", monthly_payment="500.00"),
            total_payoff="118060.00",
            total_monthly_payment="1026.27",
            other_fees="60.00",
        )
    )
    assert statement is not None
    read = statement_record(
        statement, statement_figures(statement, TODAY, PRIME), [UNCHECKED, UNCHECKED], TODAY
    )
    assert read["missed"] == ["payoff", "payment"]
    kept = CorrectedTrack(
        name="מסלול 5",
        rate_kind="fixed",
        rate=Decimal("4.10"),
        cpi_linked=False,
        amount=Decimal("117283.19"),
        end=date(2030, 12, 1),
        linkage=None,
        next_payment=Decimal("1026.27"),
        next_change=None,
        payoff=Decimal("118000.00"),
        edited=True,
    )
    check = {"computed_payment": "1026.30", "differs": False, "problem": None}

    record = revised_record(read, [kept], [check], TODAY)

    assert {key: record[key] for key in ("bank", "issued", "total_payoff", "fees")} == {
        key: read[key] for key in ("bank", "issued", "total_payoff", "fees")
    }
    assert (record["revised"], record["missed"]) == (True, [])
    assert record["tracks"] == [
        {
            "name": "מסלול 5",
            "rate_kind": "fixed",
            "rate": "4.10",
            "cpi_linked": False,
            "amount": "117283.19",
            "months": 48,
            "end": "2030-12",
            "linkage": None,
            "next_payment": "1026.27",
            "next_change": None,
            "payoff": "118000.00",
            "edited": True,
            **check,
        }
    ]
    assert recorded_figures(record)[0].months == 48
