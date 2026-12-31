"""The domain models refuse values they cannot hold (a zero loan amount, a negative figure, a
ceiling without its source, a timestamp without a time zone), derive figures from their own
fields, and encode option figures and readings as JSON-ready text that decodes back."""

import dataclasses
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from loan_agent.domain.errors import FinancesError, LoanError
from loan_agent.domain.models import (
    FIRST_PAYMENT_TARGET,
    AwaitingOffer,
    Check,
    Finances,
    LoanCheck,
    LoanRequest,
    MortgageFolder,
    NewCheck,
    Option,
    OptionFigures,
    OptionPrice,
    OptionSource,
    Part,
    PartChoice,
    Reading,
    Recommendation,
    RollingCheck,
    RollingPlan,
    RollingPlanError,
    RollingRecommendation,
    TakenLoan,
    TakenStanding,
    UntilChange,
    part_of,
    payments_made,
    quote_covers,
    whole_balloon,
)


def figures(worst: Decimal | None) -> OptionFigures:
    return OptionFigures(
        first_payment=Decimal(1000),
        payment_after_grace=None,
        peak_payment=Decimal(1100),
        worst_peak_payment=worst,
        worst_start=None,
        worst_end=None,
        total_paid_low=None if worst is None else Decimal(58000),
        total_paid_high=None if worst is None else Decimal(63000),
        balloon_due=None,
        total_paid=Decimal(60000),
        rate_as_of=date(2026, 10, 1),
        cpi_as_of=date(2026, 9, 1),
        price=None,
        until_change=None,
    )


NOW = datetime(2026, 10, 1, 8, 0, tzinfo=UTC)


def make_check(**overrides: Any) -> NewCheck:
    return NewCheck(**{"id": "c1", "user_id": "1001", "created_at": NOW, **overrides})


def test_finances_missing_lists_both_until_told() -> None:
    finances = Finances()
    assert finances.missing() == ("net_fixed_income", "fixed_expenses")

    finances = finances.merged({"net_fixed_income": "20000.50"})
    assert finances.net_fixed_income == Decimal("20000.50")
    assert finances.missing() == ("fixed_expenses",)
    assert finances.merged({"fixed_expenses": 9000}).missing() == ()


@pytest.mark.parametrize(
    ("finances", "has_figures"),
    [
        (Finances(), False),
        (Finances(net_fixed_income=Decimal(1)), True),
        (Finances(fixed_expenses=Decimal(0)), True),
        (Finances(Decimal(1), Decimal(2)), True),
    ],
)
def test_finances_have_figures_once_any_is_told(finances: Finances, has_figures: bool) -> None:
    assert finances.has_figures() is has_figures


@pytest.mark.parametrize(
    ("update", "field"),
    [
        ({"colour": 1}, "colour"),
        ({"fixed_expenses": "-1"}, "fixed_expenses"),
        ({"fixed_expenses": 1.5}, "fixed_expenses"),
        ({"net_fixed_income": "abc"}, "net_fixed_income"),
    ],
)
def test_finances_refuse_a_negative_amount(update: dict[str, object], field: str) -> None:
    with pytest.raises(FinancesError, match=field):
        Finances().merged(update)


def test_engine_profile_refuses_incomplete_finances() -> None:
    with pytest.raises(FinancesError, match="fixed_expenses"):
        Finances(net_fixed_income=Decimal(1)).engine_profile()


def test_engine_profile_sends_decimal_strings() -> None:
    finances = Finances().merged({"net_fixed_income": "20000.50", "fixed_expenses": Decimal(9000)})
    assert finances.engine_profile() == {"net_fixed_income": "20000.50", "fixed_expenses": "9000"}


def test_a_loan_request_refuses_a_zero_amount() -> None:
    assert LoanRequest("רכב", Decimal(100000)).amount == Decimal(100000)
    assert LoanRequest(None, Decimal(1)).purpose is None
    with pytest.raises(LoanError, match="amount"):
        LoanRequest("רכב", Decimal(0))


def test_the_term_card_assumes_a_first_payment_of_1000() -> None:
    assert FIRST_PAYMENT_TARGET == Decimal(1000)


def test_a_ceiling_needs_its_source() -> None:
    with pytest.raises(AssertionError):
        make_check(payment_ceiling=Decimal(2000))
    with pytest.raises(AssertionError):
        make_check(ceiling_source="stated")
    check = make_check(payment_ceiling=Decimal(2000), ceiling_source="stated")
    assert check.payment_ceiling == Decimal(2000)


def test_a_recommendation_without_a_ceiling_is_unchecked() -> None:
    def recommendation(ceiling: Decimal | None) -> Recommendation:
        return Recommendation("c1", "o1", None, "why", Decimal(100000), ceiling, NOW)

    assert not recommendation(None).checked
    assert recommendation(Decimal(2000)).checked


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(ValueError, match="created_at"):
        make_check(created_at=datetime(2026, 1, 1))
    make_check(created_at=datetime(2026, 1, 1, tzinfo=UTC))


def test_a_check_is_one_of_the_kinds() -> None:
    with pytest.raises(AssertionError):
        Check(id="c1", user_id="1001", created_at=NOW)


def test_a_new_check_given_a_loan_keeps_its_ceiling() -> None:
    new = make_check(payment_ceiling=Decimal(2000), ceiling_source="stated")
    loan = LoanRequest("רכב", Decimal(60000))

    assert new.with_loan(loan) == LoanCheck(
        id="c1",
        user_id="1001",
        created_at=NOW,
        payment_ceiling=Decimal(2000),
        ceiling_source="stated",
        loan=loan,
    )


def test_a_new_check_made_a_folder_keeps_no_ceiling_and_no_finances() -> None:
    new = make_check(payment_ceiling=Decimal(2000), ceiling_source="stated")

    assert new.as_folder() == MortgageFolder(id="c1", user_id="1001", created_at=NOW)


def test_a_copy_is_open_and_a_tracks_copy_sits_in_no_folder() -> None:
    later = datetime(2026, 10, 2, 8, 0, tzinfo=UTC)
    loan = replace(
        make_check(archived_at=NOW).with_loan(LoanRequest(None, Decimal(100000), mortgage=True)),
        term_months=240,
    )
    folder = MortgageFolder(id="f", user_id="1001", created_at=NOW, archived_at=NOW, lender="לאומי")

    assert loan.as_track("f").copied("c2", later) == replace(
        loan, id="c2", created_at=later, archived_at=None
    )
    assert folder.copied("f2", later) == MortgageFolder(
        id="f2", user_id="1001", created_at=later, lender="לאומי"
    )
    assert make_check(archived_at=NOW).copied("c2", later) == make_check(id="c2", created_at=later)


def test_option_figures_encode_as_json_ready_text_and_decode_back() -> None:
    worst = OptionFigures(
        first_payment=Decimal("1273.80"),
        payment_after_grace=None,
        peak_payment=Decimal("1376.53"),
        worst_peak_payment=Decimal("1482.61"),
        worst_start=date(2021, 5, 1),
        worst_end=date(2025, 4, 1),
        total_paid_low=Decimal("91716.73"),
        total_paid_high=Decimal("101326.32"),
        balloon_due=Decimal("32472.96"),
        total_paid=Decimal("96049.73"),
        rate_as_of=date(2026, 10, 26),
        cpi_as_of=date(2026, 9, 1),
        price=OptionPrice(
            rate_today=Decimal("4.9"),
            against_market=None,
            market_rate=Decimal("7.9"),
            market_rate_month=date(2026, 8, 1),
        ),
        until_change=None,
    )

    assert worst.to_json() == {
        "first_payment": "1273.80",
        "payment_after_grace": None,
        "peak_payment": "1376.53",
        "worst_peak_payment": "1482.61",
        "worst_start": "2021-05-01",
        "worst_end": "2025-04-01",
        "total_paid_low": "91716.73",
        "total_paid_high": "101326.32",
        "balloon_due": "32472.96",
        "total_paid": "96049.73",
        "rate_as_of": "2026-10-26",
        "cpi_as_of": "2026-09-01",
        "price": {
            "rate_today": "4.9",
            "against_market": None,
            "market_rate": "7.9",
            "market_rate_month": "2026-08-01",
        },
        "until_change": None,
    }
    for value in (worst, figures(None)):
        assert OptionFigures.from_json(value.to_json()) == value


def test_option_figures_stored_before_the_engine_priced_rates_decode_without_a_price() -> None:
    stored = {key: value for key, value in figures(None).to_json().items() if key != "price"}
    assert OptionFigures.from_json(stored).price is None


def test_figures_stored_without_payment_after_grace_load() -> None:
    encoded = figures(None).to_json()
    del encoded["payment_after_grace"]
    assert OptionFigures.from_json(encoded).payment_after_grace is None


def test_lasting_payment_is_the_payment_after_grace() -> None:
    plain = figures(None)
    grace = dataclasses.replace(plain, payment_after_grace=Decimal(1500))

    assert plain.lasting_payment == Decimal(1000)
    assert grace.lasting_payment == Decimal(1500)
    assert OptionFigures.from_json(grace.to_json()) == grace


def test_option_figures_of_a_rate_that_changes_round_trip_until_the_change() -> None:
    changing = dataclasses.replace(
        figures(None), until_change=UntilChange(36, Decimal(42000), Decimal(90000))
    )

    assert changing.to_json()["until_change"] == {
        "months": 36,
        "paid": "42000",
        "balance": "90000",
    }
    assert OptionFigures.from_json(changing.to_json()) == changing


def test_option_figures_stored_without_a_rate_change_decode_with_none() -> None:
    stored = {key: value for key, value in figures(None).to_json().items() if key != "until_change"}
    assert OptionFigures.from_json(stored).until_change is None


def test_an_offer_costs_its_total_minus_the_principal() -> None:
    option = Option(
        id="o1",
        check_id="c1",
        loan={"tracks": [{"principal": "45000", "term_months": 60}]},
        source="offer",
        lender="לאומי",
        offer_date=None,
        max_term_months=None,
        summary=dataclasses.replace(figures(None), total_paid=Decimal("58368.40")),
        created_at=NOW,
    )
    assert option.principal == Decimal(45000)
    assert option.interest_cost == Decimal("13368.40")


@pytest.mark.parametrize(
    ("term", "source", "track_term", "for_term"),
    [
        (None, "example", 48, True),
        (60, "example", 48, False),
        (60, "example", 60, True),
        (60, "offer", 48, False),
        (60, "offer", 60, True),
    ],
)
def test_an_option_is_for_the_term_when_every_track_runs_for_it(
    term: int | None, source: OptionSource, track_term: int, for_term: bool
) -> None:
    option = Option(
        id="o1",
        check_id="c1",
        loan={"tracks": [{"principal": "45000", "term_months": track_term}]},
        source=source,
        lender=None,
        offer_date=None,
        max_term_months=None,
        summary=figures(None),
        created_at=NOW,
    )
    assert option.for_term(term) is for_term


LINKED_READING = Reading(
    kind="fixed_linked",
    track={"principal": "45000", "term_months": 60, "rate_kind": "fixed", "cpi_linked": True},
    first_payment=Decimal("970.61"),
    total_rate=Decimal("10.58"),
    approximate=True,
)


def test_a_reading_encodes_as_json_ready_text_and_decodes_back() -> None:
    encoded = LINKED_READING.to_json()

    assert encoded == {
        "kind": "fixed_linked",
        "track": dict(LINKED_READING.track),
        "first_payment": "970.61",
        "total_rate": "10.58",
        "approximate": True,
    }
    assert Reading.from_json(encoded) == LINKED_READING


def test_a_reading_of_an_unknown_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="prime_or_fixed"):
        Reading.from_json({**LINKED_READING.to_json(), "kind": "prime_or_fixed"})


def test_an_awaiting_offer_with_a_naive_created_at_is_refused() -> None:
    with pytest.raises(ValueError, match="created_at"):
        AwaitingOffer(
            id="a1",
            check_id="c1",
            lender="בנק הפועלים",
            amount=Decimal(45000),
            term_months=60,
            max_term_months=None,
            stated_rate=None,
            monthly_payment=Decimal(969),
            payment_rate=Decimal("10.58"),
            type_words=(),
            readings=(LINKED_READING,),
            likely=None,
            prime=Decimal("4.75"),
            rate_as_of=date(2026, 10, 20),
            created_at=datetime(2026, 10, 1, 8, 0),
        )


@pytest.mark.parametrize(
    ("amount", "term", "longest", "check_term", "covers"),
    [
        (45000, 60, None, 60, True),
        (45000, 60, None, None, True),
        (45000, 60, None, 54, False),
        (45000, 24, None, 54, False),
        (20000, 54, None, 54, False),
        (50000, 54, None, 54, True),
        (45000, 54, 60, 54, True),
        (45000, 60, 60, 60, True),
        (45000, 48, 48, 54, False),
    ],
)
def test_a_quote_covers_the_check_at_its_amount_and_term(
    amount: int, term: int, longest: int | None, check_term: int | None, covers: bool
) -> None:
    assert quote_covers(Decimal(amount), term, longest, Decimal(45000), check_term) is covers


def plan(**overrides: Any) -> RollingPlan:
    amounts: dict[str, Any] = {
        "price": Decimal(150000),
        "own_capital": Decimal(50000),
        "sale_price": Decimal(90000),
        "months": 48,
    }
    return RollingPlan(**{**amounts, **overrides})


def rolling_check(**overrides: Any) -> RollingCheck:
    return make_check(**overrides).as_rolling(plan(), "רכב")


def test_a_rolling_plan_derives_its_two_amounts() -> None:
    assert plan().amount_of("regular") == Decimal(60000)
    assert plan().amount_of("balloon") == Decimal(40000)
    assert plan().borrowed == Decimal(100000)


@pytest.mark.parametrize(
    "overrides",
    [
        {"sale_price": Decimal(60000)},
        {"sale_price": Decimal(140000)},
        {"own_capital": Decimal(1)},
        {"own_capital": Decimal(130000), "sale_price": Decimal(140000)},
        {"price": Decimal(10090000)},
        {"price": Decimal(10110000), "sale_price": Decimal(10050000)},
        {"months": 12},
        {"months": 84},
    ],
)
def test_a_rolling_plan_holds_its_limits(overrides: dict[str, Any]) -> None:
    plan(**overrides)


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"price": Decimal(0)}, "price"),
        ({"own_capital": Decimal(0)}, "own_capital"),
        ({"own_capital": Decimal(-1)}, "own_capital"),
        ({"sale_price": Decimal(59999)}, "sale_price"),
        ({"sale_price": Decimal(140001)}, "sale_price"),
        ({"own_capital": Decimal(130001), "sale_price": Decimal(140000)}, "own_capital"),
        ({"own_capital": Decimal(140000)}, "own_capital"),
        ({"price": Decimal(10090001)}, "price"),
        ({"price": Decimal(10110001), "sale_price": Decimal(10050001)}, "sale_price"),
        ({"months": 0}, "months"),
        ({"months": 50}, "months"),
        ({"months": 90}, "months"),
        ({"months": 96}, "months"),
    ],
)
def test_a_rolling_plan_names_the_amount_at_fault(overrides: dict[str, Any], field: str) -> None:
    with pytest.raises(RollingPlanError) as raised:
        plan(**overrides)
    assert raised.value.field == field


def test_a_rolling_plan_encodes_as_json_ready_text_and_decodes_back() -> None:
    encoded = plan().to_json()
    assert encoded == {
        "price": "150000",
        "own_capital": "50000",
        "sale_price": "90000",
        "months": 48,
    }
    assert RollingPlan.from_json(encoded) == plan()


def test_a_new_check_made_rolling_keeps_its_ceiling() -> None:
    check = rolling_check(payment_ceiling=Decimal(2000), ceiling_source="stated", archived_at=NOW)

    assert (check.id, check.user_id, check.created_at, check.archived_at) == (
        "c1",
        "1001",
        NOW,
        NOW,
    )
    assert (check.payment_ceiling, check.ceiling_source) == (Decimal(2000), "stated")
    assert (check.plan, check.purpose) == (plan(), "רכב")


@pytest.mark.parametrize(("part", "amount"), [("regular", 60000), ("balloon", 40000)])
def test_a_part_of_a_rolling_check_is_a_loan_check_with_no_ceiling(part: Part, amount: int) -> None:
    check = rolling_check(payment_ceiling=Decimal(2000), ceiling_source="stated")

    of_part = check.part_check(part)

    assert type(of_part) is LoanCheck
    assert (of_part.id, of_part.user_id, of_part.created_at) == ("c1", "1001", NOW)
    assert of_part.loan == LoanRequest("רכב", Decimal(amount))
    assert of_part.term_months == 48
    assert (of_part.payment_ceiling, of_part.ceiling_source) == (None, None)


def test_a_rolling_check_is_not_copied() -> None:
    with pytest.raises(NotImplementedError):
        rolling_check().copied("c2", NOW)


def test_a_rolling_recommendation_encodes_as_json_ready_text_and_decodes_back() -> None:
    recommendation = RollingRecommendation(
        check_id="c1",
        regular=PartChoice(preferred="o1", alternative="o2", person_choice="o1"),
        balloon=PartChoice(preferred=None, alternative=None, person_choice=None),
        payment_ceiling=Decimal("1500.00"),
        ceiling_source="stated",
        payment_together=Decimal("1582.40"),
        example_parts=("balloon",),
        reasoning="הזולה",
    )

    encoded = recommendation.to_json()

    assert encoded == {
        "check_id": "c1",
        "regular": {"preferred": "o1", "alternative": "o2", "person_choice": "o1"},
        "balloon": {"preferred": None, "alternative": None, "person_choice": None},
        "payment_ceiling": "1500.00",
        "ceiling_source": "stated",
        "payment_together": "1582.40",
        "example_parts": ["balloon"],
        "reasoning": "הזולה",
    }
    assert RollingRecommendation.from_json(encoded) == recommendation
    unchecked = replace(recommendation, payment_ceiling=None, ceiling_source=None)
    assert RollingRecommendation.from_json(unchecked.to_json()) == unchecked


def option_of(track: dict[str, object]) -> Option:
    return Option("o1", "c1", {"tracks": [track]}, "offer", "בנק", None, None, figures(None), NOW)


@pytest.mark.parametrize(
    ("track", "part"),
    [
        ({"method": "balloon", "principal": "40000", "balloon_amount": "40000.00"}, "balloon"),
        ({"method": "balloon", "principal": "40000", "balloon_amount": "20000"}, "regular"),
        ({"method": "equal_payment", "principal": "40000"}, "regular"),
    ],
)
def test_only_a_whole_balloon_is_the_balloon_part(track: dict[str, object], part: str) -> None:
    assert whole_balloon(track) is (part == "balloon")
    assert part_of(option_of(track)) == part


@pytest.mark.parametrize(
    ("today", "made"),
    [
        (date(2026, 10, 31), 0),
        (date(2026, 11, 1), 1),
        (date(2026, 11, 30), 1),
        (date(2026, 12, 1), 2),
        (date(2031, 10, 1), 60),
        (date(2040, 1, 1), 60),
        (date(2026, 10, 1), 0),
    ],
)
def test_a_payment_falls_due_on_the_loans_day_of_every_month_up_to_its_term(
    today: date, made: int
) -> None:
    assert payments_made(date(2026, 11, 1), today, 60) == made


def test_a_taken_loan_stands_on_its_principal_until_its_first_payment() -> None:
    track = {"principal": "150000", "term_months": 3}
    balances = (Decimal("100500.10"), Decimal("50400.20"), Decimal("0.00"))
    taken = TakenLoan(
        "c1",
        "o1",
        "בנק",
        {"tracks": [track]},
        figures(None),
        balances,
        False,
        date(2026, 11, 1),
        NOW,
    )

    assert taken.standing(date(2026, 10, 20)) == TakenStanding(3, Decimal(150000))
    assert taken.standing(date(2026, 12, 15)) == TakenStanding(1, Decimal("50400.20"))
    assert taken.standing(date(2027, 6, 1)) == TakenStanding(0, Decimal("0.00"))
