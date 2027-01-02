"""Checks over HTTP: a person creates, lists, reads, clones, archives, restores and deletes only
their own checks, makes a new one a mortgage folder, saves a check's finances, term and answers
on its awaiting offers, sends messages and the answers to the page's cards within the turn rules,
and their ID token never reaches a checkpoint. Startup ends the turns a stopped process left
running; the health probe answers while the process runs and the readiness probe needs the
database."""

import asyncio
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest
from app_world import (
    DANA,
    DANA_TOKEN,
    FINANCES,
    LOAN,
    OMER,
    OMER_TOKEN,
    World,
    seed_recommended_check,
)
from fastapi.testclient import TestClient
from httpx import Response
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.checkpoint.memory import InMemorySaver

from fakes import (
    NOW,
    PRIME_SIMULATION,
    PRIME_TRACK,
    PROPOSED_TERM,
    SAMPLE_SIMULATIONS,
    awaiting_offer,
    folder_of,
    is_folder,
    loan_check,
    loan_of,
    new_check,
    track_seed,
)
from loan_agent.domain.models import (
    HELD_TERMS,
    PURPOSE_MAX_LENGTH,
    Finances,
    LoanRequest,
    OfferRates,
    OptionSource,
    PlanTerms,
    RollingCheck,
    whole_balloon,
)
from loan_agent.platform.api.checks import MAX_STATEMENT_BYTES
from loan_agent.platform.check_runner import FAILURE_MESSAGE
from loan_agent.ports.engine import EngineError, PlanRates, PrimeMargin, Simulation
from pdf_files import page_stream, pdf

TIMEOUT_SECONDS = 5.0
BANK_RATES = OfferRates(Decimal("4.5"), Decimal("-0.5"), Decimal("3.2"))


def test_create_answers_201_with_a_new_check_of_the_signed_in_person(
    world: World, client: TestClient
) -> None:
    response = client.post("/api/checks")
    assert response.status_code == 201
    check_id = response.json()["id"]
    assert response.json() == {"id": check_id}
    assert world.checks.rows[check_id] == new_check(check_id, DANA.id, NOW)


def test_account_data_gives_the_averages_a_mortgage_plan_starts_at(
    world: World, client: TestClient
) -> None:
    assert client.get("/api/account-data").json()["mortgage_plan_rates"] == {
        "fixed_rate": "4.62",
        "linked_rate": "3.29",
        "prime_margin": None,
    }

    world.engine.prime_margin = PrimeMargin(Decimal("-0.59"), date(2026, 11, 1))

    assert client.get("/api/account-data").json()["mortgage_plan_rates"]["prime_margin"] == "-0.59"


def test_list_shows_only_the_persons_checks_newest_first(world: World, client: TestClient) -> None:
    seed_recommended_check(world)
    world.checks.rows["c-new"] = new_check("c-new", DANA.id, NOW + timedelta(days=1))
    world.checks.rows["c-omer"] = new_check("c-omer", OMER.id, NOW)

    response = client.get("/api/account-data")

    assert response.status_code == 200
    assert response.json()["market_rates"] == {
        "average": "7.9",
        "above_from": "8.15",
        "fixed_example": "7.5",
        "prime_margin_example": "3",
    }
    assert response.json()["mortgage_market_rates"] == {
        "average": "4.62",
        "above_from": "4.87",
        "fixed_example": "4.5",
        "prime_margin_example": "0.5",
    }
    assert response.json()["checks"] == [
        {
            "id": "c-new",
            "kind": "new",
            "created_at": "2026-10-28T09:00:00Z",
            "archived": False,
            "messages": None,
            "has_finances": True,
        },
        {
            "id": "c-rec",
            "kind": "loan",
            "created_at": "2026-10-27T09:00:00Z",
            "loan": {"purpose": "רכב משפחתי", "amount": "120000", "mortgage": False},
            "term_months": 60,
            "recommendation": {
                "preferred_option_id": "o1",
                "alternative_option_id": None,
                "loan_amount": "80000.00",
                "payment_ceiling": "4700.00",
                "checked": True,
                "created_at": "2026-10-27T09:00:00Z",
            },
            "taken": None,
            "recommends_examples_only": False,
            "compares_options": False,
            "archived": False,
            "messages": None,
            "has_finances": True,
            "awaiting_offers": [],
        },
    ]


def test_list_shows_a_checks_awaiting_offers_oldest_first(world: World, client: TestClient) -> None:
    seed_recommended_check(world)
    world.awaiting.rows["c-rec"] = [
        awaiting_offer("c-rec", "a1", "סוכנות אוויס רכבים", Decimal(969)),
        awaiting_offer("c-rec", "a2", "בנק הפועלים", None),
    ]

    [listed] = client.get("/api/account-data").json()["checks"]

    assert listed["awaiting_offers"] == [
        {"id": "a1", "lender": "סוכנות אוויס רכבים", "monthly_payment": "969"},
        {"id": "a2", "lender": "בנק הפועלים", "monthly_payment": None},
    ]


@pytest.mark.parametrize(
    ("finances", "ceiling", "has_finances"),
    [
        (Finances(), None, False),
        (Finances(fixed_expenses=Decimal(6500)), None, True),
        (Finances(), Decimal(1000), True),
    ],
)
def test_list_says_whether_the_check_holds_a_ceiling_or_a_finances_figure(
    world: World,
    client: TestClient,
    finances: Finances,
    ceiling: Decimal | None,
    has_finances: bool,
) -> None:
    source = None if ceiling is None else "stated"
    world.checks.rows["c1"] = new_check("c1", DANA.id, NOW, ceiling, source)
    world.finances.rows[DANA.id] = finances

    [listed] = client.get("/api/account-data").json()["checks"]

    assert listed["has_finances"] is has_finances


def test_a_check_dates_its_messages_once_the_person_sends_it_one(
    world: World, client: TestClient
) -> None:
    world.replies(AIMessage("שלום"))
    empty = client.post("/api/checks").json()["id"]
    sent = client.post("/api/checks").json()["id"]
    client.post(f"/api/checks/{sent}/messages", json={"text": "שלום"})
    world.drain(client)

    messages = {
        check["id"]: check["messages"] for check in client.get("/api/account-data").json()["checks"]
    }

    assert messages[empty] is None
    assert messages[sent]["first_at"] <= messages[sent]["last_at"]


@pytest.mark.parametrize(
    ("first", "second", "alternative", "examples_only"),
    [
        ("example", "example", None, True),
        ("example", "example", "o2", True),
        ("offer", "example", "o2", False),
        ("example", "offer", "o2", False),
        ("example", "offer", None, True),
        ("offer", "example", None, False),
    ],
)
def test_list_says_whether_the_recommendation_names_only_examples(
    world: World,
    client: TestClient,
    first: OptionSource,
    second: OptionSource,
    alternative: str | None,
    examples_only: bool,
) -> None:
    seed_recommended_check(world)
    seeded = world.options.rows["c-rec"][0]
    world.options.rows["c-rec"] = [
        replace(seeded, source=first),
        replace(seeded, id="o2", source=second),
    ]
    world.recommendations.rows["c-rec"] = replace(
        world.recommendations.rows["c-rec"], alternative_option_id=alternative
    )

    [listed] = client.get("/api/account-data").json()["checks"]

    assert listed["recommends_examples_only"] is examples_only


def test_list_shows_the_rate_of_a_track_loaded_in_a_folder(
    world: World, client: TestClient
) -> None:
    seed_recommended_check(world)
    seeded = world.options.rows["c-rec"][0]
    assert seeded.summary.price is not None
    track = cast(list[dict[str, object]], seeded.loan["tracks"])[0]
    world.options.rows["c-rec"] = [
        replace(
            seeded,
            existing=True,
            loan={"tracks": [{**track, "rate_changes_after_months": 36}]},
        )
    ]

    [listed] = client.get("/api/account-data").json()["checks"]
    assert listed["kind"] == "loan" and "track" not in listed

    asyncio.run(world.plans.load("c-folder", "plan-1", HELD_TERMS, NOW, [("c-rec", "מסלול 5")]))
    [listed] = client.get("/api/account-data").json()["checks"]

    assert (listed["kind"], listed["folder_id"]) == ("track", "c-folder")
    assert listed["track"] == {
        "name": "מסלול 5",
        "position": 1,
        "rate_kind": "changing",
        "rate_today": str(seeded.summary.price.rate_today),
        "cpi_linked": track["cpi_linked"],
        "first_payment": str(seeded.summary.first_payment),
        "total_paid": str(seeded.summary.total_paid),
    }


@pytest.mark.parametrize(
    ("terms", "named", "plan_only"),
    [
        (PlanTerms("planned", Decimal(1000000), None, 240, None), "o-held", True),
        # A real offer the person added to the track's check is an offer that was evaluated.
        (PlanTerms("planned", Decimal(1000000), None, 240, None), "o-bank", False),
        (PlanTerms("offered", Decimal(1000000), None, 240, BANK_RATES), "o-held", False),
        (HELD_TERMS, "o-held", False),
    ],
)
def test_list_says_whether_a_tracks_recommendation_names_only_a_plan_no_bank_offered(
    world: World, client: TestClient, terms: PlanTerms, named: str, plan_only: bool
) -> None:
    seed_recommended_check(world)
    seeded = world.options.rows["c-rec"][0]
    world.options.rows["c-rec"] = [
        replace(seeded, id="o-held", existing=True),
        replace(seeded, id="o-bank"),
    ]
    world.recommendations.rows["c-rec"] = replace(
        world.recommendations.rows["c-rec"], preferred_option_id=named
    )
    asyncio.run(world.plans.load("c-folder", "plan-1", terms, NOW, [("c-rec", "מסלול 1")]))

    [listed] = client.get("/api/account-data").json()["checks"]

    assert listed["recommends_plan_only"] is plan_only


def test_a_tracks_summary_carries_its_position(world: World, client: TestClient) -> None:
    seed_recommended_check(world)
    seeded = world.options.rows["c-rec"][0]
    world.options.rows["c-rec"] = [replace(seeded, existing=True)]
    asyncio.run(world.checks.add(track_seed("c-gone", "another-person", NOW)))
    loaded = [("c-gone", "מסלול 1"), ("c-rec", None)]
    asyncio.run(world.plans.load("c-folder", "plan-1", HELD_TERMS, NOW, loaded))

    [listed] = client.get("/api/account-data").json()["checks"]

    assert (listed["track"]["name"], listed["track"]["position"]) == (None, 2)
    assert listed["kind"] == "track"


def test_a_folder_totals_the_tracks_listed_with_it(world: World, client: TestClient) -> None:
    seed_recommended_check(world)
    seeded = replace(world.options.rows["c-rec"][0], existing=True)
    world.options.rows["c-rec"] = [seeded]
    world.checks.rows["c-folder"] = new_check("c-folder", DANA.id, NOW).as_folder()
    asyncio.run(world.checks.add(track_seed("c-second", DANA.id, NOW)))
    world.options.rows["c-second"] = [replace(seeded, id="o-second")]
    asyncio.run(world.checks.add(track_seed("c-shut", DANA.id, NOW)))
    world.options.rows["c-shut"] = [replace(seeded, id="o-shut")]
    loaded = [("c-rec", "מסלול 1"), ("c-second", "מסלול 2"), ("c-shut", "מסלול 3")]
    asyncio.run(world.plans.load("c-folder", "plan-1", HELD_TERMS, NOW, loaded))
    asyncio.run(world.checks.archive("c-shut", NOW))

    listed = client.get("/api/account-data").json()["checks"]

    [folder] = [check for check in listed if check["kind"] == "folder"]
    assert folder["totals"] == {
        "balance": str(seeded.principal * 2),
        "first_payment": str(seeded.summary.first_payment * 2),
        "total_paid": str(seeded.summary.total_paid * 2),
    }
    assert client.get("/api/archived-checks").json()[0]["kind"] == "track"


@pytest.mark.parametrize(
    ("second", "compares"),
    [
        (None, False),
        # The check's term is 60 months: an option of another term is off the card.
        ({"source": "offer"}, False),
        ({"source": "example"}, False),
        ({"source": "offer", "loan": {"tracks": [{**PRIME_TRACK, "term_months": 60}]}}, True),
        ({"source": "example", "loan": {"tracks": [{**PRIME_TRACK, "term_months": 60}]}}, True),
    ],
)
def test_list_says_whether_the_recommendation_compares_more_than_one_option(
    world: World, client: TestClient, second: dict[str, object] | None, compares: bool
) -> None:
    seed_recommended_check(world)
    seeded = world.options.rows["c-rec"][0]
    if second is not None:
        added = replace(seeded, id="o2", **second)  # type: ignore[arg-type]
        world.options.rows["c-rec"].append(added)

    [listed] = client.get("/api/account-data").json()["checks"]

    assert listed["compares_options"] is compares


def test_get_shows_the_loan_figures_options_and_the_recommendation(
    world: World, client: TestClient
) -> None:
    seed_recommended_check(world)

    response = client.get("/api/checks/c-rec")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == "c-rec"
    assert body["loan"] == {"purpose": "רכב משפחתי", "amount": "120000", "mortgage": False}
    assert (body["term_months"], body["payment_ceiling"], body["ceiling_source"]) == (
        60,
        "4700.00",
        "finances",
    )
    assert body["finances"] == {"net_fixed_income": "14000", "fixed_expenses": "6500"}
    assert body["options"] == [
        {
            "id": "o1",
            "source": "offer",
            "lender": "בנק הפועלים",
            "offer_date": "2026-10-27",
            "max_term_months": None,
            "loan": {"tracks": [PRIME_TRACK]},
            "figures": {
                "first_payment": "1887.99",
                "payment_after_grace": None,
                "peak_payment": "1887.99",
                "worst_peak_payment": "2038.63",
                "worst_start": "2022-04-01",
                "worst_end": "2026-03-01",
                "total_paid_low": "90549.92",
                "total_paid_high": "96665.48",
                "balloon_due": None,
                "total_paid": "90623.31",
                "rate_as_of": "2026-10-26",
                "cpi_as_of": "2026-09-01",
                "price": {
                    "rate_today": "6.25",
                    "against_market": "below",
                    "market_rate": "7.9",
                    "market_rate_month": "2026-08-01",
                },
                "until_change": None,
            },
            "created_at": "2026-10-27T09:00:00Z",
        }
    ]
    assert body["recommendation"] == {
        "preferred_option_id": "o1",
        "alternative_option_id": None,
        "reasoning": "ההחזר החודשי נמוך מהתקרה",
        "loan_amount": "80000.00",
        "payment_ceiling": "4700.00",
        "checked": True,
        "created_at": "2026-10-27T09:00:00Z",
    }
    assert body["archived"] is False


def test_a_new_check_has_nothing_set_yet(client: TestClient) -> None:
    check_id = client.post("/api/checks").json()["id"]
    body = client.get(f"/api/checks/{check_id}").json()
    assert body == {
        "id": check_id,
        "kind": "new",
        "created_at": body["created_at"],
        "archived": False,
        "payment_ceiling": None,
        "ceiling_source": None,
        "finances": {"net_fixed_income": None, "fixed_expenses": None},
    }


def test_another_persons_check_is_404_like_an_unknown_one(world: World, public_key: Path) -> None:
    with world.client(public_key, token=OMER_TOKEN) as omer:
        omers = omer.post("/api/checks").json()["id"]
    with world.client(public_key, token=DANA_TOKEN) as dana:
        for check_id in (omers, "no-such-check"):
            assert dana.get(f"/api/checks/{check_id}").status_code == 404
            sent = dana.post(f"/api/checks/{check_id}/messages", json={"text": "שלום"})
            assert sent.status_code == 404
            assert dana.get(f"/api/checks/{check_id}/events").status_code == 404
    assert world.events.rows == {}


def test_a_message_is_accepted_with_202_and_runs_a_turn(world: World, client: TestClient) -> None:
    world.replies(AIMessage("שלום, מה ההכנסה החודשית שלך?"))
    check_id = client.post("/api/checks").json()["id"]

    response = client.post(f"/api/checks/{check_id}/messages", json={"text": "אני רוצה רכב"})
    world.drain(client)

    assert response.status_code == 202
    assert [event.type for event in world.events.rows[check_id]] == [
        "message.user",
        "message.counted",
        "turn.status",
        "message.assistant",
        "turn.status",
    ]


def test_the_market_sample_is_accepted_with_202_and_answered_without_the_model(
    world: World, client: TestClient
) -> None:
    check_id = client.post("/api/checks").json()["id"]

    response = client.post(f"/api/checks/{check_id}/market-sample", json={"text": "פריים"})
    world.drain(client)

    assert response.status_code == 202
    assert [event.type for event in world.events.rows[check_id]] == [
        "message.user",
        "turn.status",
        "message.assistant",
        "chart.shown",
        "chart.shown",
        "turn.status",
    ]


def test_the_offer_sample_is_accepted_with_202_and_answered_without_the_model(
    world: World, client: TestClient
) -> None:
    check_id = client.post("/api/checks").json()["id"]

    response = client.post(f"/api/checks/{check_id}/offer-sample", json={"text": "קיבלתי הצעה"})
    world.drain(client)

    assert response.status_code == 202
    assert [event.type for event in world.events.rows[check_id]][:2] == [
        "message.user",
        "turn.status",
    ]


OPENING = {
    "text": "רכב: הלוואה בסך 45,000 ₪",
    "purpose": "רכב",
    "amount": "45000",
    "mortgage": False,
}


PRIME_AVERAGE = {"text": "ממוצע פריים", "margin": "-0.59", "month": "2026-09-01"}


def test_an_admin_s_prime_average_is_accepted_with_202_and_recorded(
    world: World, public_key: Path
) -> None:
    with world.client(public_key, admin_emails=DANA.email) as client:
        check_id = client.post("/api/checks").json()["id"]

        response = client.post(f"/api/checks/{check_id}/prime-average", json=PRIME_AVERAGE)
        world.drain(client)

    assert response.status_code == 202
    assert world.engine.prime_margin == PrimeMargin(Decimal("-0.59"), date(2026, 9, 1))


def test_a_prime_average_from_a_person_who_is_not_an_admin_is_403(
    world: World, public_key: Path
) -> None:
    with world.client(public_key, token=OMER_TOKEN, admin_emails=DANA.email) as client:
        check_id = client.post("/api/checks").json()["id"]

        response = client.post(f"/api/checks/{check_id}/prime-average", json=PRIME_AVERAGE)

    assert response.status_code == 403
    assert world.engine.prime_margin is None


MAIL_ACCOUNT = {
    "smtp_host": "smtp.example.com",
    "smtp_port": 587,
    "smtp_user": "sender@example.com",
    "smtp_pass": "app-password",
}


def test_the_agent_that_sends_reminders_emails_its_admins_a_due_one_once_it_serves(
    world: World, public_key: Path
) -> None:
    settings = {"admin_emails": DANA.email, "admin_reminders": True, **MAIL_ACCOUNT}
    with world.client(public_key, **settings) as client:
        client.portal.call(asyncio.sleep, 0.05)  # type: ignore[union-attr]

    (mail,) = world.mailer.sent
    assert mail.to == (DANA.email,)
    assert world.reminders.sent_on == NOW.date()


def test_an_agent_with_reminders_off_emails_no_one(world: World, public_key: Path) -> None:
    with world.client(public_key, admin_emails=DANA.email, **MAIL_ACCOUNT) as client:
        client.portal.call(asyncio.sleep, 0.05)  # type: ignore[union-attr]

    assert world.mailer.sent == []


def test_the_opening_is_accepted_with_202_and_saves_the_loan(
    world: World, client: TestClient
) -> None:
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    check_id = client.post("/api/checks").json()["id"]

    response = client.post(f"/api/checks/{check_id}/opening", json=OPENING)
    world.drain(client)

    assert response.status_code == 202
    assert loan_of(world.checks.rows[check_id]) == LoanRequest("רכב", Decimal(45000))
    assert [event.type for event in world.events.rows[check_id]][:3] == [
        "loan.set",
        "message.user",
        "turn.status",
    ]


def test_an_opening_marked_a_mortgage_saves_the_loan_as_one(
    world: World, client: TestClient
) -> None:
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    check_id = client.post("/api/checks").json()["id"]

    response = client.post(f"/api/checks/{check_id}/opening", json={**OPENING, "mortgage": True})
    world.drain(client)

    assert response.status_code == 202
    assert loan_of(world.checks.rows[check_id]) == LoanRequest("רכב", Decimal(45000), mortgage=True)
    assert client.get(f"/api/checks/{check_id}").json()["loan"]["mortgage"] is True


def test_a_refused_opening_is_422_with_the_reason(world: World, client: TestClient) -> None:
    world.engine.suggest_error = EngineError("principal below 10000")
    check_id = client.post("/api/checks").json()["id"]

    response = client.post(f"/api/checks/{check_id}/opening", json={**OPENING, "amount": "500"})

    assert response.status_code == 422
    assert "principal below 10000" in response.json()["detail"]
    assert check_id not in world.events.rows


def test_an_opening_with_no_goal_saves_the_loan_without_one(
    world: World, client: TestClient
) -> None:
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    check_id = client.post("/api/checks").json()["id"]

    response = client.post(f"/api/checks/{check_id}/opening", json={**OPENING, "purpose": None})
    world.drain(client)

    assert response.status_code == 202
    assert loan_of(world.checks.rows[check_id]) == LoanRequest(None, Decimal(45000))


ROLLING = {
    "text": "אני רוצה הלוואה מתגלגלת",
    "price": "150000",
    "own_capital": "50000",
    "years": 4,
    "sale_price": "90000",
    "purpose": None,
}


def test_a_rolling_plan_is_accepted_with_202_and_answered_with_no_model_call(
    world: World, client: TestClient
) -> None:
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    check_id = client.post("/api/checks").json()["id"]

    response = client.post(f"/api/checks/{check_id}/rolling", json=ROLLING)
    world.drain(client)

    assert response.status_code == 202
    check = world.checks.rows[check_id]
    assert isinstance(check, RollingCheck)
    assert (check.plan.amount_of("regular"), check.plan.amount_of("balloon")) == (60000, 40000)
    types = [event.type for event in world.events.rows[check_id]]
    assert types[:4] == ["rolling.set", "option.saved", "option.saved", "message.user"]
    assert "message.assistant" in types
    assert "message.counted" not in types
    assert world.model.received == []


def test_a_rolling_plan_the_engine_cannot_price_is_422_and_may_be_sent_again(
    world: World, client: TestClient
) -> None:
    world.engine.simulations = [PRIME_SIMULATION, EngineError("the engine is down")]
    check_id = client.post("/api/checks").json()["id"]

    refused = client.post(f"/api/checks/{check_id}/rolling", json=ROLLING)
    world.drain(client)

    assert refused.status_code == 422
    assert "the engine is down" in refused.json()["detail"]
    assert world.checks.rows[check_id] == new_check(check_id, DANA.id, NOW)
    assert check_id not in world.events.rows

    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    again = client.post(f"/api/checks/{check_id}/rolling", json=ROLLING)
    world.drain(client)

    assert again.status_code == 202
    assert len(world.options.rows[check_id]) == 2


def test_a_rolling_plan_built_in_the_chat_is_accepted_once_with_202(
    world: World, client: TestClient
) -> None:
    check_id = client.post("/api/checks").json()["id"]
    line = {"text": "אני רוצה לבנות הלוואה מתגלגלת יחד בצ'אט."}

    response = client.post(f"/api/checks/{check_id}/rolling-chat", json=line)
    world.drain(client)

    assert response.status_code == 202
    assert world.events.rows[check_id][0].type == "rolling.collecting"
    assert world.model.received == []
    assert client.post(f"/api/checks/{check_id}/rolling-chat", json=line).status_code == 409


def test_a_rolling_check_refuses_every_other_opening_with_409(
    world: World, client: TestClient
) -> None:
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    check_id = client.post("/api/checks").json()["id"]
    client.post(f"/api/checks/{check_id}/rolling", json=ROLLING)
    world.drain(client)
    check, events = world.checks.rows[check_id], list(world.events.rows[check_id])

    answers = [
        client.post(f"/api/checks/{check_id}/rolling", json=ROLLING),
        client.post(f"/api/checks/{check_id}/opening", json=OPENING),
        client.post(f"/api/checks/{check_id}/folder"),
        client.post(
            f"/api/checks/{check_id}/mortgage-plan",
            json={"amount": "900000", "prime_share": "33", "term_months": 240},
        ),
        client.post(
            f"/api/checks/{check_id}/statement", content=pdf(page_stream((72, 720, "text")))
        ),
    ]

    assert [(answer.status_code, answer.json()["check_id"]) for answer in answers] == [
        (409, check_id)
    ] * 5
    assert world.checks.rows[check_id] == check
    assert world.events.rows[check_id] == events


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"sale_price": "59999"}, "sale_price"),
        ({"years": 8}, "years"),
    ],
)
def test_amounts_that_make_no_rolling_plan_are_422_naming_the_field(
    world: World, client: TestClient, change: Mapping[str, object], field: str
) -> None:
    check_id = client.post("/api/checks").json()["id"]

    response = client.post(f"/api/checks/{check_id}/rolling", json={**ROLLING, **change})

    assert response.status_code == 422
    assert response.json()["field"] == field
    assert field in response.json()["detail"]
    assert check_id not in world.events.rows


def test_a_rolling_plan_with_a_blank_or_long_goal_or_a_figure_of_0_is_422(
    client: TestClient,
) -> None:
    check_id = client.post("/api/checks").json()["id"]
    for change in (
        {"purpose": ""},
        {"purpose": "   "},
        {"purpose": "א" * (PURPOSE_MAX_LENGTH + 1)},
        {"price": "0"},
        {"own_capital": "0"},
    ):
        response = client.post(f"/api/checks/{check_id}/rolling", json={**ROLLING, **change})
        assert response.status_code == 422


def test_an_opening_with_a_blank_or_long_goal_or_no_amount_is_422(client: TestClient) -> None:
    check_id = client.post("/api/checks").json()["id"]
    for body in (
        {**OPENING, "purpose": ""},
        {**OPENING, "purpose": "   "},
        {**OPENING, "purpose": "א" * (PURPOSE_MAX_LENGTH + 1)},
        {**OPENING, "amount": "0"},
    ):
        assert client.post(f"/api/checks/{check_id}/opening", json=body).status_code == 422


FORM_OFFER = {
    "line": "קיבלתי הצעה. הגורם המממן: בנק. (1) פריים פלוס 1.5%, לא צמוד למדד.",
    "lender": "בנק",
    "tracks": [{"rate_kind": "prime", "rate": "1.5", "cpi_linked": False}],
    "max_term_months": 84,
    "method": "spitzer",
}


def test_an_offer_from_the_form_is_accepted_with_202_and_saved(
    world: World, client: TestClient
) -> None:
    world.replies(AIMessage("מוכן"))
    world.engine.simulations = [PRIME_SIMULATION] * 6
    check_id = client.post("/api/checks").json()["id"]
    client.post(f"/api/checks/{check_id}/opening", json=OPENING)
    world.drain(client)
    client.put(f"/api/checks/{check_id}/term", json={"term_months": 48})

    response = client.post(f"/api/checks/{check_id}/messages", json={"offer": FORM_OFFER})
    world.drain(client)

    assert response.status_code == 202
    texts = [e.data.get("text") for e in world.events.rows[check_id] if e.type == "message.user"]
    assert texts[-1] == FORM_OFFER["line"]
    assert "option.saved" in [event.type for event in world.events.rows[check_id]]


def test_an_offer_from_the_form_after_the_term_card_was_skipped_sets_the_term_and_is_recommended(
    world: World, client: TestClient
) -> None:
    world.replies(AIMessage("מוכן"))
    world.engine.simulations = [PRIME_SIMULATION] * 6
    check_id = client.post("/api/checks").json()["id"]
    client.post(f"/api/checks/{check_id}/opening", json=OPENING)
    world.drain(client)
    skip = {"text": "אקבע החזר חודשי מרבי בהמשך."}
    client.post(f"/api/checks/{check_id}/unanswered", json=skip)
    world.drain(client)
    start = len(world.events.rows[check_id])

    response = client.post(f"/api/checks/{check_id}/messages", json={"offer": FORM_OFFER})
    assert response.status_code == 202, response.text
    world.drain(client)

    types = [event.type for event in world.events.rows[check_id][start:]]
    saved = ["message.user", "option.saved", "term.set"]
    assert types[: len(saved)] == saved
    assert types.count("term.set") == 1
    assert "recommendation.presented" in types
    assert "turn.failed" not in types
    check = client.get(f"/api/checks/{check_id}").json()
    assert check["term_months"] == PROPOSED_TERM.term_months
    conversation = world.model.received[-1]
    (call,) = [
        call
        for message in conversation
        if isinstance(message, AIMessage)
        for call in message.tool_calls
        if call["name"] == "save_offer"
    ]
    assert call["args"]["tracks"][0]["term_months"] == 84


def priced_by_part(loan: Mapping[str, object]) -> Simulation:
    """A payment of 1,400 for a regular loan and of 200 for a whole balloon."""
    (track,) = cast(list[Mapping[str, object]], loan["tracks"])
    balloon = whole_balloon(track)
    figures = replace(
        PRIME_SIMULATION.figures,
        peak_payment=Decimal(200 if balloon else 1400),
        balloon_due=Decimal(str(track["principal"])) if balloon else None,
    )
    return replace(PRIME_SIMULATION, figures=figures)


@pytest.fixture
def rolling_id(world: World, client: TestClient) -> str:
    """Dana's check of the plan of ROLLING, with an example for each part."""
    world.engine.pricing = priced_by_part
    check_id: str = client.post("/api/checks").json()["id"]
    assert client.post(f"/api/checks/{check_id}/rolling", json=ROLLING).status_code == 202
    world.drain(client)
    return check_id


def send_rolling_offer(
    world: World, client: TestClient, check_id: str, method: str, **change: object
) -> None:
    world.replies(AIMessage("שמרתי"))
    offer = {**FORM_OFFER, "method": method, **change}
    response = client.post(f"/api/checks/{check_id}/messages", json={"offer": offer})
    assert response.status_code == 202
    world.drain(client)


def offered_ids(world: World, check_id: str) -> list[str]:
    return [option.id for option in world.options.rows[check_id] if option.source == "offer"]


ROLLING_PLAN = {
    "price": "150000",
    "own_capital": "50000",
    "sale_price": "90000",
    "months": 48,
    "regular": "60000",
    "balloon": "40000",
    "borrowed": "100000",
}


def test_a_rolling_check_with_no_offer_is_listed_and_viewed_with_its_plan(
    world: World, client: TestClient, rolling_id: str
) -> None:
    [listed] = client.get("/api/account-data").json()["checks"]
    viewed = client.get(f"/api/checks/{rolling_id}").json()

    assert listed == {
        "id": rolling_id,
        "kind": "rolling",
        "created_at": listed["created_at"],
        "archived": False,
        "messages": listed["messages"],
        "plan": ROLLING_PLAN,
        "purpose": None,
        "recommendation": None,
        "compares_options": False,
        "has_finances": False,
        "awaiting_offers": [],
    }
    assert [option["source"] for option in viewed.pop("options")] == ["example", "example"]
    assert viewed == {
        "id": rolling_id,
        "kind": "rolling",
        "created_at": listed["created_at"],
        "archived": False,
        "plan": ROLLING_PLAN,
        "purpose": None,
        "payment_ceiling": None,
        "ceiling_source": None,
        "finances": {"net_fixed_income": None, "fixed_expenses": None},
        "recommendation": None,
        "awaiting_offers": [],
    }


def test_a_rolling_form_offer_is_saved_at_its_parts_amount_and_recommended(
    world: World, client: TestClient, rolling_id: str
) -> None:
    send_rolling_offer(world, client, rolling_id, "balloon")

    (balloon,) = [o for o in world.options.rows[rolling_id] if o.source == "offer"]
    assert balloon.principal == 40000
    expected = {
        "regular": {"preferred_option_id": None, "alternative_option_id": None},
        "balloon": {"preferred_option_id": balloon.id, "alternative_option_id": None},
        "payment_together": "1600",
        "payment_ceiling": None,
        "checked": False,
        "above_ceiling": False,
        "example_parts": ["regular"],
    }
    [listed] = client.get("/api/account-data").json()["checks"]
    assert listed["recommendation"] == expected
    assert listed["compares_options"] is False
    recommendation = client.get(f"/api/checks/{rolling_id}").json()["recommendation"]
    assert recommendation.pop("reasoning")
    assert recommendation == expected


def test_a_typed_message_to_a_rolling_check_changes_its_plan_and_saves_its_offer(
    world: World, client: TestClient, rolling_id: str
) -> None:
    offered = {
        "principal": "70000",
        "term_months": 60,
        "rate_kind": "fixed",
        "annual_rate": "5.0",
        "cpi_linked": False,
        "method": "spitzer",
    }
    changes = [
        ("set_rolling_plan", {"price": "160000", "years": 5}),
        ("save_offer", {"tracks": [offered], "lender": "לאומי"}),
    ]
    world.replies(
        AIMessage(
            "",
            tool_calls=[
                {"name": name, "args": args, "id": f"call-{name}", "type": "tool_call"}
                for name, args in changes
            ],
        ),
        AIMessage("עדכנתי את התכנית ושמרתי את ההצעה."),
    )
    before = len(world.events.rows[rolling_id])
    text = "המחיר עלה ל-160,000 ואני רוצה 5 שנים. לאומי הציעו 70,000 בריבית קבועה של 5%"

    response = client.post(f"/api/checks/{rolling_id}/messages", json={"text": text})
    world.drain(client)

    assert response.status_code == 202
    viewed = client.get(f"/api/checks/{rolling_id}").json()
    assert (viewed["plan"]["price"], viewed["plan"]["months"]) == ("160000", 60)
    (offer,) = [option for option in viewed["options"] if option["source"] == "offer"]
    assert (offer["lender"], offer["loan"]["tracks"]) == ("לאומי", [offered])
    recommendation = viewed["recommendation"]
    assert recommendation["regular"]["preferred_option_id"] == offer["id"]
    assert recommendation["example_parts"] == ["balloon"]
    events = world.events.rows[rolling_id][before:]
    said = [event.data["text"] for event in events if event.type == "message.user"]
    assert said == [text]
    assert "message.counted" in [event.type for event in events]
    assert len(world.model.received) == 2


def test_a_rolling_recommendation_names_a_parts_alternative_and_a_sum_above_the_ceiling(
    world: World, client: TestClient, rolling_id: str
) -> None:
    client.put(
        f"/api/checks/{rolling_id}/finances",
        json={"net_fixed_income": "14000", "fixed_expenses": "6500"},
    )
    check = world.checks.rows[rolling_id]
    assert isinstance(check, RollingCheck)
    world.checks.rows[rolling_id] = replace(check, payment_ceiling=Decimal(1500))
    send_rolling_offer(world, client, rolling_id, "spitzer")
    send_rolling_offer(world, client, rolling_id, "balloon")
    send_rolling_offer(world, client, rolling_id, "balloon", lender="סוכנות הרכב")

    [listed] = client.get("/api/account-data").json()["checks"]

    regular, first, second = offered_ids(world, rolling_id)
    recommendation = listed["recommendation"]
    assert recommendation["regular"] == {
        "preferred_option_id": regular,
        "alternative_option_id": None,
    }
    assert set(recommendation["balloon"].values()) == {first, second}
    assert (recommendation["payment_together"], recommendation["payment_ceiling"]) == (
        "1600",
        "1500",
    )
    assert (recommendation["checked"], recommendation["above_ceiling"]) == (True, True)
    assert recommendation["example_parts"] == []
    assert listed["compares_options"] is True
    assert listed["has_finances"] is True


def test_an_awaiting_offer_of_a_rolling_check_is_served_with_its_part_until_answered(
    world: World, client: TestClient, rolling_id: str
) -> None:
    send_rolling_offer(world, client, rolling_id, "balloon", max_term_months=36)
    (waiting,) = world.awaiting.rows[rolling_id]
    served = [
        {
            "id": waiting.id,
            "lender": FORM_OFFER["lender"],
            "monthly_payment": None,
            "part": "balloon",
        }
    ]

    [listed] = client.get("/api/account-data").json()["checks"]
    assert listed["awaiting_offers"] == served
    assert client.get(f"/api/checks/{rolling_id}").json()["awaiting_offers"] == served

    answered = client.put(
        f"/api/checks/{rolling_id}/awaiting-offers/{waiting.id}/amount", json={"covers": True}
    )

    assert answered.status_code == 204
    assert client.get(f"/api/checks/{rolling_id}").json()["awaiting_offers"] == []
    assert offered_ids(world, rolling_id) == [waiting.id]


def test_a_confirmed_reading_of_a_rolling_check_is_saved_for_the_regular_part(
    world: World, client: TestClient, rolling_id: str
) -> None:
    offer = awaiting_offer(rolling_id, "a1", "בנק", None, amount=Decimal(60000))
    track = {**offer.readings[0].track, "term_months": 48}
    readings = (replace(offer.readings[0], track=track),)
    world.awaiting.rows[rolling_id] = [replace(offer, term_months=48, readings=readings)]

    response = client.put(
        f"/api/checks/{rolling_id}/awaiting-offers/a1", json={"reading": "fixed_unlinked"}
    )
    unknown = client.put(
        f"/api/checks/{rolling_id}/awaiting-offers/a9", json={"reading": "fixed_unlinked"}
    )

    assert (response.status_code, unknown.status_code) == (204, 404)
    (saved,) = [o for o in world.options.rows[rolling_id] if o.source == "offer"]
    assert saved.principal == 60000


def test_put_finances_on_a_rolling_check_answers_it_with_the_derived_ceiling(
    client: TestClient, rolling_id: str
) -> None:
    response = client.put(
        f"/api/checks/{rolling_id}/finances",
        json={"net_fixed_income": "14000", "fixed_expenses": "6500"},
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["kind"], body["ceiling_source"]) == ("rolling", "finances")
    assert Decimal(body["payment_ceiling"]) > 0
    assert body["finances"] == {"net_fixed_income": "14000", "fixed_expenses": "6500"}


@pytest.mark.parametrize(
    "send",
    [
        lambda client, url: client.put(f"{url}/term", json={"term_months": 60}),
        lambda client, url: client.post(
            f"{url}/term-ceiling", json={"text": "עד 1,000", "payment_ceiling": "1000"}
        ),
        lambda client, url: client.post(f"{url}/term-confirmation", json={"text": "אישור"}),
        lambda client, url: client.post(f"{url}/clone"),
        lambda client, url: client.post(f"{url}/folder"),
        lambda client, url: client.post(f"{url}/statement-confirmation"),
        lambda client, url: client.put(f"{url}/statement", json={"tracks": [CORRECTED_TRACK]}),
    ],
    ids=[
        "term",
        "term-ceiling",
        "term-confirmation",
        "clone",
        "folder",
        "statement-confirmation",
        "statement-correction",
    ],
)
def test_what_a_rolling_check_does_not_have_is_refused_with_409(
    world: World,
    client: TestClient,
    rolling_id: str,
    send: Callable[[TestClient, str], Response],
) -> None:
    check, events = world.checks.rows[rolling_id], list(world.events.rows[rolling_id])

    answer = send(client, f"/api/checks/{rolling_id}")
    world.drain(client)

    assert (answer.status_code, answer.json()["check_id"]) == (409, rolling_id)
    assert world.checks.rows == {rolling_id: check}
    assert world.events.rows[rolling_id] == events


def test_a_rolling_check_answers_the_pages_own_lines_with_no_model_call(
    world: World, client: TestClient, rolling_id: str
) -> None:
    option_id = world.options.rows[rolling_id][0].id
    for route, extra, shown in (
        ("offer-sample", {}, "question.asked"),
        ("market-sample", {}, "chart.shown"),
        ("methods-question", {}, "message.assistant"),
        ("schedule", {"option_id": option_id}, "schedule.shown"),
        ("unanswered", {}, "turn.status"),
    ):
        start = len(world.events.rows[rolling_id])

        response = client.post(f"/api/checks/{rolling_id}/{route}", json={"text": "שורה", **extra})
        world.drain(client)

        assert response.status_code == 202, route
        types = [event.type for event in world.events.rows[rolling_id][start:]]
        assert shown in types, route
        assert "turn.failed" not in types, route
    assert world.model.received == []


def test_an_admins_prime_average_is_recorded_from_a_rolling_check(
    world: World, public_key: Path
) -> None:
    world.engine.pricing = priced_by_part
    with world.client(public_key, admin_emails=DANA.email) as admin:
        check_id = admin.post("/api/checks").json()["id"]
        admin.post(f"/api/checks/{check_id}/rolling", json=ROLLING)
        world.drain(admin)

        response = admin.post(f"/api/checks/{check_id}/prime-average", json=PRIME_AVERAGE)
        world.drain(admin)

    assert response.status_code == 202
    assert "turn.failed" not in [event.type for event in world.events.rows[check_id]]


def test_a_rolling_check_is_archived_restored_and_deleted(
    client: TestClient, rolling_id: str
) -> None:
    assert client.post(f"/api/checks/{rolling_id}/archive").status_code == 204
    [archived] = client.get("/api/archived-checks").json()
    assert (archived["kind"], archived["archived"]) == ("rolling", True)
    assert client.get("/api/account-data").json()["archived_count"] == 1

    assert client.post(f"/api/checks/{rolling_id}/restore").status_code == 204
    assert client.get(f"/api/checks/{rolling_id}").json()["archived"] is False

    assert client.delete(f"/api/checks/{rolling_id}").status_code == 204
    assert client.get("/api/account-data").json()["checks"] == []


def refused_form_offer(
    world: World, client: TestClient, offer: Mapping[str, object], reason: str
) -> Mapping[str, object]:
    """Posts the offer to a check of 48 months whose engine refuses it for the reason, asserts
    that the answer is 422 with it and that nothing is saved, and returns the track priced."""
    check_id = client.post("/api/checks").json()["id"]
    client.post(f"/api/checks/{check_id}/opening", json=OPENING)
    world.drain(client)
    client.put(f"/api/checks/{check_id}/term", json={"term_months": 48})
    world.engine.simulations = [EngineError(reason)]
    before = list(world.events.rows[check_id])

    response = client.post(f"/api/checks/{check_id}/messages", json={"offer": offer})

    assert response.status_code == 422
    assert reason in response.json()["detail"]
    assert client.get(f"/api/checks/{check_id}").json()["options"] == []
    assert world.events.rows[check_id] == before
    (track,) = world.engine.calls[-1][1]["tracks"]
    return track


def test_form_offer_whose_grace_reaches_the_term_is_refused(
    world: World, client: TestClient
) -> None:
    reason = "grace_months is 48, must be below term_months 48"

    track = refused_form_offer(world, client, {**FORM_OFFER, "grace_months": 48}, reason)

    assert (track["grace_months"], track["term_months"]) == (48, 48)


def test_form_offer_with_grace_on_a_balloon_is_refused(world: World, client: TestClient) -> None:
    reason = "grace_months must be 0 when method is 'balloon'"
    offer = {**FORM_OFFER, "method": "balloon", "grace_months": 12}

    track = refused_form_offer(world, client, offer, reason)

    assert (track["method"], track["grace_months"]) == ("balloon", 12)


def test_a_schedule_is_accepted_with_202_and_shown_for_an_option_the_check_holds(
    world: World, client: TestClient
) -> None:
    world.replies(AIMessage("מוכן"))
    world.engine.simulations = [PRIME_SIMULATION] * 6
    check_id = client.post("/api/checks").json()["id"]
    client.post(f"/api/checks/{check_id}/opening", json=OPENING)
    world.drain(client)
    client.put(f"/api/checks/{check_id}/term", json={"term_months": 48})
    client.post(f"/api/checks/{check_id}/messages", json={"offer": FORM_OFFER})
    world.drain(client)
    (saved, *_) = [e.data for e in world.events.rows[check_id] if e.type == "option.saved"]
    request = {"text": "לוח סילוקין", "option_id": saved["option_id"]}

    response = client.post(f"/api/checks/{check_id}/schedule", json=request)
    world.drain(client)

    assert response.status_code == 202
    assert world.events.rows[check_id][-2].type == "schedule.shown"
    for body in ({**request, "option_id": "option-9"}, {"text": "לוח סילוקין"}):
        assert client.post(f"/api/checks/{check_id}/schedule", json=body).status_code == 422


def test_a_reported_loan_is_confirmed_listed_and_taken_back(
    world: World, client: TestClient
) -> None:
    world.replies(AIMessage("מוכן"))
    world.engine.simulations = [PRIME_SIMULATION] * 7
    check_id = client.post("/api/checks").json()["id"]
    client.post(f"/api/checks/{check_id}/opening", json=OPENING)
    world.drain(client)
    client.put(f"/api/checks/{check_id}/term", json={"term_months": 48})
    client.post(f"/api/checks/{check_id}/messages", json={"offer": FORM_OFFER})
    world.drain(client)
    (saved, *_) = [e.data for e in world.events.rows[check_id] if e.type == "option.saved"]
    report = {"name": "report_taken", "args": {"option_id": saved["option_id"]}, "id": "call-1"}
    world.replies(AIMessage("", tool_calls=[report]))
    taken = f"/api/checks/{check_id}/taken"
    confirmation = {
        "text": "ההלוואה שלקחתי התחילה ב-27.09.2026.",
        "started_on": "2026-09-27",
        "paid_out_on": "2026-09-02",
    }

    assert client.post(taken, json=confirmation).status_code == 404
    client.post(f"/api/checks/{check_id}/messages", json={"text": "לקחתי את ההצעה של הבנק"})
    world.drain(client)
    assert world.events.rows[check_id][-2].type == "taken.proposed"
    # The first payment follows the day the loan was paid out.
    for paid_out_on in ("2026-09-27", "2026-10-01"):
        late = {**confirmation, "paid_out_on": paid_out_on}
        assert client.post(taken, json=late).status_code == 422
    response = client.post(taken, json=confirmation)
    world.drain(client)

    assert response.status_code == 202
    types = [event.type for event in world.events.rows[check_id]]
    assert types[-5:] == [
        "message.user",
        "taken.confirmed",
        "turn.status",
        "message.assistant",
        "turn.status",
    ]
    # Two payments fell due by the clock's 27.10.2026, the first on the loan's own day.
    assert world.events.rows[check_id][-2].data["text"] == (
        "רשמתי: ההלוואה מבנק התחילה ב-27.09.2026, בהחזר ראשון של 1,888 ₪. נותרו 46 חודשים "
        "והיתרה 77,050 ₪, בתנאי היום."
    )
    (listed,) = client.get("/api/account-data").json()["checks"]
    assert listed["taken"] == {"lender": "בנק", "started_on": "2026-09-27", "term_months": 48}
    assert client.delete(taken).status_code == 204
    assert world.events.rows[check_id][-1].type == "taken.withdrawn"
    (listed,) = client.get("/api/account-data").json()["checks"]
    assert listed["taken"] is None
    assert client.delete(taken).status_code == 404

    # A loan signed before it starts is recorded with its whole term left.
    world.replies(AIMessage("", tool_calls=[{**report, "id": "call-2"}]))
    client.post(f"/api/checks/{check_id}/messages", json={"text": "לקחתי את ההצעה של הבנק"})
    world.drain(client)
    # With no day it was paid out, it keeps the figures of its report.
    ahead = {"text": "ההלוואה שלקחתי תתחיל ב-15.01.2027.", "started_on": "2027-01-15"}
    assert client.post(taken, json=ahead).status_code == 202
    world.drain(client)
    recorded = world.events.rows[check_id][-2].data["text"]
    assert "תתחיל ב-15.01.2027" in recorded and "נותרו 48 חודשים" in recorded


def test_a_message_takes_text_or_an_offer_never_both_or_neither(client: TestClient) -> None:
    check_id = client.post("/api/checks").json()["id"]
    for body in ({"text": "שלום", "offer": FORM_OFFER}, {}):
        assert client.post(f"/api/checks/{check_id}/messages", json=body).status_code == 422


def test_a_skipped_ceiling_question_is_accepted_with_202_and_gets_no_reply(
    world: World, client: TestClient
) -> None:
    check_id = client.post("/api/checks").json()["id"]

    response = client.post(f"/api/checks/{check_id}/unanswered", json={"text": "דילוג על: תקרה"})
    world.drain(client)

    assert response.status_code == 202
    assert [event.type for event in world.events.rows[check_id]] == [
        "message.user",
        "turn.status",
        "turn.status",
    ]


def test_a_confirmed_term_is_accepted_with_202_and_opens_the_offer_form(
    world: World, client: TestClient
) -> None:
    check_id = client.post("/api/checks").json()["id"]
    new = world.checks.rows[check_id]
    world.checks.rows[check_id] = loan_check(check_id, new.user_id, NOW, LOAN, term_months=60)
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]

    response = client.post(f"/api/checks/{check_id}/term-confirmation", json={"text": "אישור"})
    world.drain(client)

    assert response.status_code == 202
    asked = [event for event in world.events.rows[check_id] if event.type == "question.asked"]
    assert [event.data["question"]["kind"] for event in asked] == ["term", "offer"]


def test_the_offer_form_has_no_skip_route(world: World, client: TestClient) -> None:
    check_id = client.post("/api/checks").json()["id"]

    response = client.post(f"/api/checks/{check_id}/offer-skip", json={"text": "דילוג"})

    assert response.status_code == 404
    assert check_id not in world.events.rows


def test_the_runners_replies_on_another_persons_check_are_404(
    world: World, public_key: Path
) -> None:
    with world.client(public_key, token=OMER_TOKEN) as omer:
        omers = omer.post("/api/checks").json()["id"]
    with world.client(public_key, token=DANA_TOKEN) as dana:
        for route, body in (
            ("opening", OPENING),
            ("term-confirmation", {"text": "אישור"}),
        ):
            assert dana.post(f"/api/checks/{omers}/{route}", json=body).status_code == 404
    assert loan_of(world.checks.rows[omers]) is None
    assert world.events.rows == {}


def test_an_empty_message_is_422(client: TestClient) -> None:
    check_id = client.post("/api/checks").json()["id"]
    for route in ("messages", "market-sample", "methods-question"):
        for text in ("", "   "):
            response = client.post(f"/api/checks/{check_id}/{route}", json={"text": text})
            assert response.status_code == 422


class Gate:
    """An engine tool that waits until opened, so a turn stays running."""

    def __init__(self) -> None:
        self.entered = threading.Event()
        self.opened = threading.Event()

    def tool(self) -> BaseTool:
        async def size_loan(goal_price: str) -> str:
            self.entered.set()
            await asyncio.to_thread(self.opened.wait, TIMEOUT_SECONDS)
            return "loan_amount: 80000"

        return StructuredTool.from_function(
            coroutine=size_loan, name="size_loan", description="Size the loan"
        )


@pytest.fixture
def gate(world: World) -> Iterator[Gate]:
    opened = Gate()
    world.engine_tools.append(opened.tool())
    yield opened
    opened.opened.set()


def calls_size_loan() -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"name": "size_loan", "args": {"goal_price": "1"}, "id": "call-1", "type": "tool_call"}
        ],
    )


def test_a_message_while_a_turn_runs_is_409_naming_the_check(
    world: World, gate: Gate, client: TestClient
) -> None:
    """gate comes before client, so the app is built with the gated tool."""
    world.replies(calls_size_loan(), AIMessage("הלוואה של 80,000"), AIMessage("בבקשה"))
    check_id = client.post("/api/checks").json()["id"]
    assert client.post(f"/api/checks/{check_id}/messages", json={"text": "א"}).status_code == 202
    assert gate.entered.wait(TIMEOUT_SECONDS)

    response = client.post(f"/api/checks/{check_id}/messages", json={"text": "ב"})

    assert response.status_code == 409
    assert response.json() == {
        "detail": f"check {check_id!r} is still answering",
        "check_id": check_id,
    }
    gate.opened.set()
    world.drain(client)
    assert client.post(f"/api/checks/{check_id}/messages", json={"text": "ג"}).status_code == 202


def test_delete_answers_204_and_removes_the_check_and_its_conversation(
    world: World, client: TestClient
) -> None:
    world.replies(AIMessage("שלום"))
    check_id = client.post("/api/checks").json()["id"]
    assert client.post(f"/api/checks/{check_id}/messages", json={"text": "א"}).status_code == 202
    world.drain(client)
    assert check_id in world.saver.storage

    assert client.delete(f"/api/checks/{check_id}").status_code == 204

    assert client.get(f"/api/checks/{check_id}").status_code == 404
    assert client.get("/api/account-data").json()["checks"] == []
    assert check_id not in world.saver.storage
    assert client.delete(f"/api/checks/{check_id}").status_code == 404


def test_delete_of_another_persons_check_is_404_and_keeps_it(
    world: World, public_key: Path
) -> None:
    with world.client(public_key, token=OMER_TOKEN) as omer:
        omers = omer.post("/api/checks").json()["id"]
    with world.client(public_key, token=DANA_TOKEN) as dana:
        assert dana.delete(f"/api/checks/{omers}").status_code == 404
    assert omers in world.checks.rows


def test_delete_while_a_turn_runs_is_409_and_keeps_the_check(
    world: World, gate: Gate, client: TestClient
) -> None:
    """gate comes before client, so the app is built with the gated tool."""
    world.replies(calls_size_loan(), AIMessage("בבקשה"))
    check_id = client.post("/api/checks").json()["id"]
    assert client.post(f"/api/checks/{check_id}/messages", json={"text": "א"}).status_code == 202
    assert gate.entered.wait(TIMEOUT_SECONDS)

    response = client.delete(f"/api/checks/{check_id}")

    assert response.status_code == 409
    assert response.json()["check_id"] == check_id
    gate.opened.set()
    world.drain(client)
    assert client.delete(f"/api/checks/{check_id}").status_code == 204


def test_a_message_over_the_cap_is_429_with_retry_after_rounded_up(
    world: World, public_key: Path
) -> None:
    world.replies(AIMessage("שלום"))
    with world.client(public_key, agent_turn_limit=1, agent_turn_window_hours=24) as client:
        check_id = client.post("/api/checks").json()["id"]
        first = client.post(f"/api/checks/{check_id}/messages", json={"text": "א"})
        assert first.status_code == 202
        world.drain(client)
        world.clock.value = NOW + timedelta(seconds=30, microseconds=500_000)

        response = client.post(f"/api/checks/{check_id}/messages", json={"text": "ב"})

    assert response.status_code == 429
    assert response.headers["Retry-After"] == str(24 * 3600 - 30)
    body = response.json()
    assert datetime.fromisoformat(body["next_allowed"]) == NOW + timedelta(hours=24)
    assert "limit of 1" in body["detail"]


def stored_bytes(saver: InMemorySaver) -> list[bytes]:
    """Every serialized value the saver holds: each checkpoint and its metadata, the values nodes
    wrote since the last checkpoint, and the state values the checkpoints point at."""
    found: list[bytes] = []

    def walk(value: Any) -> None:
        if isinstance(value, bytes):
            found.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, tuple | list):
            for item in value:
                walk(item)

    walk(saver.storage)
    walk(saver.writes)
    walk(saver.blobs)
    return found


def test_no_checkpoint_blob_holds_the_id_token(world: World, client: TestClient) -> None:
    world.replies(
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "update_finances",
                    "args": {"net_fixed_income": "70000"},
                    "id": "call-finances",
                    "type": "tool_call",
                }
            ],
        ),
        AIMessage("שמרתי את ההכנסה"),
    )
    check_id = client.post("/api/checks").json()["id"]
    sent = client.post(f"/api/checks/{check_id}/messages", json={"text": "יש לי 70,000 ₪"})
    assert sent.status_code == 202
    world.drain(client)

    blobs = stored_bytes(world.saver)
    assert [event.type for event in world.events.rows[check_id]][-2:] == [
        "message.assistant",
        "turn.status",
    ]
    assert not [blob for blob in blobs if DANA_TOKEN.encode() in blob]
    assert [blob for blob in blobs if DANA.id.encode() in blob], "the scan sees the person"
    assert [blob for blob in blobs if b"70,000" in blob], "the scan sees the turn"


def test_startup_ends_turns_a_stopped_process_left_running(world: World, public_key: Path) -> None:
    world.checks.rows["c1"] = new_check("c1", DANA.id, NOW)
    asyncio.run(world.events.append("c1", "message.user", {"text": "שלום"}))
    asyncio.run(world.events.append("c1", "turn.status", {"status": "running"}))

    with world.client(public_key):
        pass

    assert [(event.type, event.data) for event in world.events.rows["c1"]][2:] == [
        ("turn.failed", {"message": FAILURE_MESSAGE}),
        ("turn.status", {"status": "idle"}),
    ]


def test_health_answers_while_the_process_runs(world: World, client: TestClient) -> None:
    world.database_error = ConnectionError("database down")
    assert client.get("/health").json() == {"status": "ok"}


def test_ready_needs_the_database(world: World, client: TestClient) -> None:
    assert client.get("/ready").json() == {"status": "ok"}
    world.database_error = ConnectionError("database down")
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not ready"}


def test_clone_answers_201_with_a_copy_of_the_check_and_its_conversation(
    world: World, client: TestClient
) -> None:
    seed_recommended_check(world)
    world.replies(AIMessage("שלום"))
    assert client.post("/api/checks/c-rec/messages", json={"text": "א"}).status_code == 202
    world.drain(client)

    response = client.post("/api/checks/c-rec/clone")

    assert response.status_code == 201
    clone_id = response.json()["id"]
    original = client.get("/api/checks/c-rec").json()
    clone = client.get(f"/api/checks/{clone_id}").json()
    assert {**clone, "id": "c-rec"} == original
    assert clone_id in world.saver.storage
    assert client.post("/api/checks/no-such-check/clone").status_code == 404


def test_a_message_to_an_archived_check_is_409(world: World, client: TestClient) -> None:
    seed_recommended_check(world)
    world.checks.rows["c-rec"] = replace(world.checks.rows["c-rec"], archived_at=NOW)

    response = client.post("/api/checks/c-rec/messages", json={"text": "א"})

    assert response.status_code == 409
    assert client.get("/api/checks/c-rec").json()["archived"] is True


def test_archive_and_restore_answer_204(world: World, client: TestClient) -> None:
    seed_recommended_check(world)

    assert client.post("/api/checks/c-rec/archive").status_code == 204
    loaded = client.get("/api/account-data").json()
    assert (loaded["checks"], loaded["archived_count"]) == ([], 1)
    (listed,) = client.get("/api/archived-checks").json()
    assert (listed["id"], listed["archived"]) == ("c-rec", True)
    assert client.post("/api/checks/c-rec/archive").status_code == 409

    assert client.post("/api/checks/c-rec/restore").status_code == 204
    loaded = client.get("/api/account-data").json()
    (listed,) = loaded["checks"]
    assert (listed["archived"], loaded["archived_count"]) == (False, 0)
    assert client.get("/api/archived-checks").json() == []
    assert client.post("/api/checks/c-rec/restore").status_code == 409


def test_a_new_check_becomes_a_folder_with_204_and_is_listed_and_viewed_as_one(
    world: World, client: TestClient
) -> None:
    check_id = client.post("/api/checks").json()["id"]
    assert client.get(f"/api/checks/{check_id}").json()["kind"] == "new"

    assert client.post(f"/api/checks/{check_id}/folder").status_code == 204

    (listed,) = client.get("/api/account-data").json()["checks"]
    assert listed == {
        "id": check_id,
        "kind": "folder",
        "created_at": listed["created_at"],
        "archived": False,
        "messages": None,
        "lender": None,
        "totals": None,
    }
    viewed = client.get(f"/api/checks/{check_id}").json()
    assert viewed == {
        "id": check_id,
        "kind": "folder",
        "created_at": viewed["created_at"],
        "archived": False,
        "lender": None,
    }
    assert [event.type for event in world.events.rows[check_id]] == ["mortgage.folder"]


def test_a_second_folder_mark_is_409_and_stores_one_event(world: World, client: TestClient) -> None:
    """Two tabs, or a double click, on one new check's skip."""
    check_id = client.post("/api/checks").json()["id"]
    assert client.post(f"/api/checks/{check_id}/folder").status_code == 204

    again = client.post(f"/api/checks/{check_id}/folder")

    assert (again.status_code, again.json()["check_id"]) == (409, check_id)
    assert [event.type for event in world.events.rows[check_id]] == ["mortgage.folder"]


def test_a_folder_of_a_check_with_a_loan_is_409_and_an_opening_on_a_folder_is_409(
    world: World, client: TestClient
) -> None:
    """Two tabs on one new check: whichever of the opening and the skip lands second is
    refused, and the check stays as the first left it."""
    world.engine.simulations = [PRIME_SIMULATION, PRIME_SIMULATION]
    opened = client.post("/api/checks").json()["id"]
    assert client.post(f"/api/checks/{opened}/opening", json=OPENING).status_code == 202
    world.drain(client)
    folder = client.post("/api/checks").json()["id"]
    assert client.post(f"/api/checks/{folder}/folder").status_code == 204

    refused_folder = client.post(f"/api/checks/{opened}/folder")
    refused_opening = client.post(f"/api/checks/{folder}/opening", json=OPENING)

    assert (refused_folder.status_code, refused_folder.json()["check_id"]) == (409, opened)
    assert (refused_opening.status_code, refused_opening.json()["check_id"]) == (409, folder)
    assert not is_folder(world.checks.rows[opened])
    assert loan_of(world.checks.rows[folder]) is None
    assert [event.type for event in world.events.rows[folder]] == ["mortgage.folder"]


def test_a_folder_of_another_persons_check_is_404_and_of_an_archived_one_409(
    world: World, public_key: Path
) -> None:
    with world.client(public_key, token=OMER_TOKEN) as omer:
        omers = omer.post("/api/checks").json()["id"]
    with world.client(public_key, token=DANA_TOKEN) as dana:
        assert dana.post(f"/api/checks/{omers}/folder").status_code == 404
        archived = dana.post("/api/checks").json()["id"]
        assert dana.post(f"/api/checks/{archived}/archive").status_code == 204
        assert dana.post(f"/api/checks/{archived}/folder").status_code == 409
    assert not is_folder(world.checks.rows[omers])
    assert not is_folder(world.checks.rows[archived])


def test_a_restored_check_takes_messages(world: World, client: TestClient) -> None:
    seed_recommended_check(world)
    world.replies(AIMessage("שלום"))
    assert client.post("/api/checks/c-rec/archive").status_code == 204
    assert client.post("/api/checks/c-rec/messages", json={"text": "א"}).status_code == 409

    assert client.post("/api/checks/c-rec/restore").status_code == 204

    assert client.post("/api/checks/c-rec/messages", json={"text": "א"}).status_code == 202
    world.drain(client)


def test_put_finances_saves_and_derives_the_ceiling(world: World, client: TestClient) -> None:
    check_id = client.post("/api/checks").json()["id"]

    first = client.put(f"/api/checks/{check_id}/finances", json={"net_fixed_income": "14000"})
    assert first.status_code == 200
    assert first.json()["finances"] == {"net_fixed_income": "14000", "fixed_expenses": None}
    assert first.json()["payment_ceiling"] is None

    response = client.put(f"/api/checks/{check_id}/finances", json={"fixed_expenses": "6500"})

    assert response.status_code == 200
    body = response.json()
    assert body["finances"] == {"net_fixed_income": "14000", "fixed_expenses": "6500"}
    assert (body["payment_ceiling"], body["ceiling_source"]) == ("4700.00", "finances")
    assert client.get(f"/api/checks/{check_id}").json() == body
    assert world.events.rows[check_id][-1].type == "finances.updated"


def test_a_term_card_ceiling_is_accepted_and_refused_at_zero(
    world: World, client: TestClient
) -> None:
    seed_recommended_check(world)
    for amount in ("0", "-5"):
        refused = client.post(
            "/api/checks/c-rec/term-ceiling", json={"text": "תקרה", "payment_ceiling": amount}
        )
        assert refused.status_code == 422

    response = client.post(
        "/api/checks/c-rec/term-ceiling", json={"text": "תקרה", "payment_ceiling": "3000"}
    )
    world.drain(client)

    assert response.status_code == 202
    assert world.checks.rows["c-rec"].payment_ceiling == Decimal(3000)


def test_put_term_saves_the_confirmed_term(world: World, client: TestClient) -> None:
    seed_recommended_check(world)

    response = client.put("/api/checks/c-rec/term", json={"term_months": 72})

    assert response.status_code == 204
    assert world.checks.rows["c-rec"].term_months == 72
    # The check's one offer has a fixed term of 48 months, so it waits for its lender's answer
    # on the new term.
    term_set, removed, awaiting = world.events.rows["c-rec"][-3:]
    assert (term_set.type, removed.type, awaiting.type) == (
        "term.set",
        "options.removed",
        "offer.awaiting",
    )
    assert removed.data == {"option_ids": ["o1"], "recommendation_removed": True}
    assert "c-rec" not in world.recommendations.rows
    assert world.options.rows["c-rec"] == []
    assert [offer.id for offer in world.awaiting.rows["c-rec"]] == ["o1"]


def test_put_term_with_a_ceiling_saves_both(world: World, client: TestClient) -> None:
    seed_recommended_check(world)

    response = client.put(
        "/api/checks/c-rec/term", json={"term_months": 48, "payment_ceiling": "1000"}
    )

    assert response.status_code == 204
    check = world.checks.rows["c-rec"]
    assert (check.term_months, check.payment_ceiling, check.ceiling_source) == (
        48,
        Decimal(1000),
        "stated",
    )
    assert [event.type for event in world.events.rows["c-rec"][-3:]] == [
        "term.set",
        "options.removed",
        "ceiling.set",
    ]


def test_put_term_with_a_ceiling_of_zero_is_422(world: World, client: TestClient) -> None:
    seed_recommended_check(world)

    response = client.put(
        "/api/checks/c-rec/term", json={"term_months": 48, "payment_ceiling": "0"}
    )

    assert response.status_code == 422
    assert world.checks.rows["c-rec"].term_months != 48


def test_put_term_outside_6_to_120_is_422(world: World, client: TestClient) -> None:
    seed_recommended_check(world)
    for term in (5, 121):
        response = client.put("/api/checks/c-rec/term", json={"term_months": term})
        assert response.status_code == 422


def test_put_term_takes_a_mortgage_term_of_3_months(world: World, client: TestClient) -> None:
    mortgage = LoanRequest("משכנתא", Decimal(120000), True)
    world.checks.rows["c-m"] = loan_check("c-m", DANA.id, NOW, mortgage, 144)

    response = client.put("/api/checks/c-m/term", json={"term_months": 3})

    assert response.status_code == 204
    assert world.checks.rows["c-m"].term_months == 3


def test_put_term_to_an_archived_check_is_409(world: World, client: TestClient) -> None:
    seed_recommended_check(world)
    assert client.post("/api/checks/c-rec/archive").status_code == 204

    response = client.put("/api/checks/c-rec/term", json={"term_months": 72})

    assert response.status_code == 409


def seed_awaiting_offer(world: World, amount: Decimal = LOAN.amount) -> None:
    """An awaiting offer on the recommended check, quoted for its loan amount unless amount says
    otherwise."""
    seed_recommended_check(world)
    world.awaiting.rows["c-rec"] = [awaiting_offer("c-rec", "a1", "אוויס", None, amount)]


AMOUNT_URL = "/api/checks/c-rec/awaiting-offers/a1/amount"


def test_put_amount_saves_a_short_offer_at_the_loan_amount(
    world: World, client: TestClient
) -> None:
    seed_awaiting_offer(world, Decimal(45000))
    world.engine.simulations = [PRIME_SIMULATION]

    response = client.put(AMOUNT_URL, json={"covers": True, "reading": "fixed_unlinked"})

    assert response.status_code == 204
    assert [event.type for event in world.events.rows["c-rec"][-2:]] == [
        "option.saved",
        "offer.settled",
    ]
    assert world.awaiting.rows["c-rec"] == []


def test_put_amount_drops_a_short_offer_the_lender_does_not_cover(
    world: World, client: TestClient
) -> None:
    seed_awaiting_offer(world, Decimal(45000))

    response = client.put(AMOUNT_URL, json={"covers": False})

    assert response.status_code == 204
    (dropped,) = [event for event in world.events.rows["c-rec"] if event.type == "offer.dropped"]
    assert dropped.data == {
        "awaiting_id": "a1",
        "lender": "אוויס",
        "quoted_amount": "45000",
        "loan_amount": "120000",
        "quoted_term_months": 60,
        "max_term_months": None,
        "term_months": 60,
    }
    assert world.awaiting.rows["c-rec"] == []


def test_put_amount_is_422_for_an_offer_of_the_loan_amount_and_404_for_an_unknown_one(
    world: World, client: TestClient
) -> None:
    seed_awaiting_offer(world)

    assert client.put(AMOUNT_URL, json={"covers": False}).status_code == 422
    unknown = "/api/checks/c-rec/awaiting-offers/nope/amount"
    assert client.put(unknown, json={"covers": False}).status_code == 404
    assert len(world.awaiting.rows["c-rec"]) == 1


def test_put_awaiting_offer_saves_the_chosen_reading(world: World, client: TestClient) -> None:
    seed_awaiting_offer(world)
    world.engine.simulations = [PRIME_SIMULATION]

    response = client.put(
        "/api/checks/c-rec/awaiting-offers/a1", json={"reading": "fixed_unlinked"}
    )

    assert response.status_code == 204
    assert [event.type for event in world.events.rows["c-rec"][-2:]] == [
        "option.saved",
        "offer.settled",
    ]
    assert world.awaiting.rows["c-rec"] == []


def test_put_awaiting_offer_is_404_for_an_unknown_offer_and_a_second_confirmation(
    world: World, client: TestClient
) -> None:
    seed_awaiting_offer(world)
    url = "/api/checks/c-rec/awaiting-offers/a1"
    world.engine.simulations = [PRIME_SIMULATION]

    assert client.put(url, json={"reading": "fixed_unlinked"}).status_code == 204

    assert client.put(url, json={"reading": "fixed_unlinked"}).status_code == 404
    other = "/api/checks/c-rec/awaiting-offers/nope"
    assert client.put(other, json={"reading": "fixed_unlinked"}).status_code == 404


def test_put_awaiting_offer_is_404_for_another_persons_check(
    world: World, client: TestClient
) -> None:
    seed_awaiting_offer(world)
    world.checks.rows["c-rec"] = replace(world.checks.rows["c-rec"], user_id="other")

    response = client.put(
        "/api/checks/c-rec/awaiting-offers/a1", json={"reading": "fixed_unlinked"}
    )

    assert response.status_code == 404


def test_put_awaiting_offer_is_409_on_an_archived_check(world: World, client: TestClient) -> None:
    seed_awaiting_offer(world)
    assert client.post("/api/checks/c-rec/archive").status_code == 204

    response = client.put(
        "/api/checks/c-rec/awaiting-offers/a1", json={"reading": "fixed_unlinked"}
    )

    assert response.status_code == 409


@pytest.mark.parametrize("reading", ["prime_margin", "no_such_kind"])
def test_put_awaiting_offer_is_422_for_a_reading_the_offer_lacks(
    world: World, client: TestClient, reading: str
) -> None:
    seed_awaiting_offer(world)

    response = client.put("/api/checks/c-rec/awaiting-offers/a1", json={"reading": reading})

    assert response.status_code == 422
    assert len(world.awaiting.rows["c-rec"]) == 1


def test_put_finances_refuses_an_unknown_field(client: TestClient) -> None:
    check_id = client.post("/api/checks").json()["id"]

    response = client.put(f"/api/checks/{check_id}/finances", json={"savings": "1"})

    assert response.status_code == 422


def test_put_finances_names_the_figure_at_fault_with_422(world: World, client: TestClient) -> None:
    check_id = client.post("/api/checks").json()["id"]

    for body in ({"fixed_expenses": "-5"}, {"fixed_expenses": "abc"}, {"fixed_expenses": None}):
        response = client.put(f"/api/checks/{check_id}/finances", json=body)
        assert response.status_code == 422
        assert "fixed_expenses" in response.json()["detail"]
    assert world.finances.rows == {}


def test_put_finances_relays_an_engine_refusal_as_422_and_saves_nothing(
    world: World, client: TestClient
) -> None:
    world.engine.assess_error = EngineError("the profile is not accepted")
    check_id = client.post("/api/checks").json()["id"]
    client.put(f"/api/checks/{check_id}/finances", json={"net_fixed_income": "14000"})

    response = client.put(f"/api/checks/{check_id}/finances", json={"fixed_expenses": "6500"})

    assert response.status_code == 422
    assert "the profile is not accepted" in response.json()["detail"]
    assert world.finances.rows[DANA.id] == Finances(Decimal(14000), None)


def test_put_finances_to_an_archived_check_is_409(world: World, client: TestClient) -> None:
    seed_recommended_check(world)
    assert client.post("/api/checks/c-rec/archive").status_code == 204

    response = client.put("/api/checks/c-rec/finances", json={"fixed_expenses": "1"})

    assert response.status_code == 409
    assert world.finances.rows[DANA.id] == FINANCES


def test_put_finances_while_a_turn_runs_is_409(
    world: World, gate: Gate, client: TestClient
) -> None:
    """gate comes before client, so the app is built with the gated tool."""
    world.replies(calls_size_loan(), AIMessage("בבקשה"))
    check_id = client.post("/api/checks").json()["id"]
    assert client.post(f"/api/checks/{check_id}/messages", json={"text": "א"}).status_code == 202
    assert gate.entered.wait(TIMEOUT_SECONDS)

    response = client.put(f"/api/checks/{check_id}/finances", json={"fixed_expenses": "1"})

    assert response.status_code == 409
    assert response.json()["check_id"] == check_id
    gate.opened.set()
    world.drain(client)


def test_put_awaiting_offer_while_a_turn_runs_is_409(
    world: World, gate: Gate, client: TestClient
) -> None:
    """gate comes before client, so the app is built with the gated tool."""
    world.replies(calls_size_loan(), AIMessage("בבקשה"))
    check_id = client.post("/api/checks").json()["id"]
    assert client.post(f"/api/checks/{check_id}/messages", json={"text": "א"}).status_code == 202
    assert gate.entered.wait(TIMEOUT_SECONDS)

    response = client.put(
        f"/api/checks/{check_id}/awaiting-offers/a1", json={"reading": "fixed_unlinked"}
    )

    assert response.status_code == 409
    assert response.json()["check_id"] == check_id
    gate.opened.set()
    world.drain(client)


def test_put_finances_of_another_persons_check_is_404(world: World, public_key: Path) -> None:
    with world.client(public_key, token=OMER_TOKEN) as omer:
        omers = omer.post("/api/checks").json()["id"]
    with world.client(public_key, token=DANA_TOKEN) as dana:
        for check_id in (omers, "no-such-check"):
            response = dana.put(f"/api/checks/{check_id}/finances", json={"fixed_expenses": "1"})
            assert response.status_code == 404
    assert world.finances.rows == {}


def test_the_profile_route_is_gone(client: TestClient) -> None:
    assert client.get("/api/profile").status_code == 404


PLAN = {"amount": "900000", "prime_share": "33.33", "term_months": 240}


def a_folder_of(client: TestClient) -> str:
    check_id: str = client.post("/api/checks").json()["id"]
    assert client.post(f"/api/checks/{check_id}/folder").status_code == 204
    return check_id


def test_a_mortgage_plan_is_accepted_with_202_and_loads_its_tracks(
    world: World, public_key: Path
) -> None:
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    with world.client(public_key) as client:
        folder = a_folder_of(client)

        response = client.post(f"/api/checks/{folder}/mortgage-plan", json=PLAN)
        world.drain(client)
        second = client.post(f"/api/checks/{folder}/mortgage-plan", json=PLAN)

    assert response.status_code == 202
    assert len([c for c in world.checks.rows.values() if folder_of(c) == folder]) == 3
    assert second.status_code == 409


@pytest.mark.parametrize(
    "terms",
    [{}, {"term_months": 240, "payment_ceiling": "5000"}],
    ids=["neither", "both"],
)
def test_a_plan_with_both_or_neither_of_a_term_and_a_ceiling_answers_422(
    world: World, public_key: Path, terms: dict[str, object]
) -> None:
    with world.client(public_key) as client:
        folder = a_folder_of(client)
        body = {"amount": "900000", "prime_share": "33.33", **terms}

        assert client.post(f"/api/checks/{folder}/mortgage-plan", json=body).status_code == 422


@pytest.mark.parametrize("share", ["66.67", "33.333", "-1"])
def test_a_plan_with_a_prime_share_the_engine_does_not_take_answers_422(
    world: World, public_key: Path, share: str
) -> None:
    with world.client(public_key) as client:
        folder = a_folder_of(client)
        body = {**PLAN, "prime_share": share}

        assert client.post(f"/api/checks/{folder}/mortgage-plan", json=body).status_code == 422


OFFER = {"lender": "בנק א'", "fixed_rate": "4.92", "prime_margin": "-0.29", "linked_rate": "3.59"}


def test_a_plan_with_a_bank_s_offer_is_planned_at_its_rates(world: World, public_key: Path) -> None:
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    with world.client(public_key) as client:
        folder = a_folder_of(client)

        response = client.post(f"/api/checks/{folder}/mortgage-plan", json={**PLAN, "offer": OFFER})
        world.drain(client)

    assert response.status_code == 202
    (call,) = [asked for name, asked in world.engine.calls if name == "plan_mortgage"]
    assert call["rates"] == PlanRates(Decimal("4.92"), Decimal("-0.29"), Decimal("3.59"))


@pytest.mark.parametrize(
    "offer",
    [{**OFFER, "lender": "  "}, {**OFFER, "prime_margin": "-2"}, {**OFFER, "fixed_rate": "4.925"}],
    ids=["no lender", "margin under the lowest", "three decimals"],
)
def test_a_plan_with_an_offer_the_engine_does_not_take_answers_422(
    world: World, public_key: Path, offer: dict[str, str]
) -> None:
    with world.client(public_key) as client:
        folder = a_folder_of(client)
        body = {**PLAN, "offer": offer}

        assert client.post(f"/api/checks/{folder}/mortgage-plan", json=body).status_code == 422


def test_a_plan_the_engine_refuses_answers_422_with_the_reason(
    world: World, public_key: Path
) -> None:
    world.engine.plan_error = EngineError("the plan's prime track of 500 ₪ is under 1,000 ₪")
    with world.client(public_key) as client:
        folder = a_folder_of(client)

        response = client.post(f"/api/checks/{folder}/mortgage-plan", json=PLAN)

    assert response.status_code == 422
    assert "500 ₪" in response.json()["detail"]


READING = {
    "is_mortgage": True,
    "bank": "בנק א'",
    "statement_date": None,
    "total_payoff": None,
    "total_monthly_payment": None,
    "other_fees": None,
    "tracks": [
        {
            "bank_number": "5",
            "kind": "fixed",
            "cpi_linked": False,
            "principal_balance": "250000",
            "linkage_on_principal": None,
            "payoff_amount": None,
            "rate": "4.20",
            "prime_margin": None,
            "end_date": "2040-10-01",
            "monthly_payment": "1971",
            "next_rate_change_date": None,
        }
    ],
}
STATEMENT_PDF = pdf(page_stream((72, 700, "Principal 250,000")))
PDF_HEADERS = {"Content-Type": "application/pdf"}


def test_an_uploaded_statement_is_read_then_loads_on_confirmation(
    world: World, public_key: Path
) -> None:
    world.reader.readings.append(READING)
    world.engine.simulations = list(SAMPLE_SIMULATIONS[:1])
    with world.client(public_key) as client:
        folder = a_folder_of(client)

        sent = client.post(
            f"/api/checks/{folder}/statement", content=STATEMENT_PDF, headers=PDF_HEADERS
        )
        world.drain(client)
        read = [event for event in world.events.rows[folder] if event.type == "statement.read"]
        world.engine.simulations = list(SAMPLE_SIMULATIONS[:1])
        confirmed = client.post(f"/api/checks/{folder}/statement-confirmation")
        world.drain(client)

    assert sent.status_code == 202
    assert world.reader.read_texts[0][0] == "Principal 250,000"
    assert len(read) == 1
    assert confirmed.status_code == 202
    assert len([c for c in world.checks.rows.values() if folder_of(c) == folder]) == 1


CORRECTED_TRACK = {
    "name": "מסלול 5",
    "rate_kind": "fixed",
    "rate": "4.10",
    "cpi_linked": False,
    "amount": "250000",
    "end": "2038-10",
    "linkage": None,
    "next_payment": "1971",
    "next_change": None,
    "payoff": None,
    "edited": True,
}


def test_a_corrected_statement_is_recorded_as_a_revision_of_the_one_read(
    world: World, public_key: Path
) -> None:
    world.reader.readings.append(READING)
    world.engine.simulations = list(SAMPLE_SIMULATIONS[:1])
    with world.client(public_key) as client:
        folder = a_folder_of(client)
        client.post(f"/api/checks/{folder}/statement", content=STATEMENT_PDF, headers=PDF_HEADERS)
        world.drain(client)
        world.engine.simulations = list(SAMPLE_SIMULATIONS[:1])

        corrected = client.put(
            f"/api/checks/{folder}/statement", json={"tracks": [CORRECTED_TRACK]}
        )

    assert corrected.status_code == 204
    read = [event.data for event in world.events.rows[folder] if event.type == "statement.read"]
    assert [record["revised"] for record in read] == [False, True]
    assert [(t["rate"], t["end"], t["edited"]) for t in read[1]["tracks"]] == [
        ("4.10", "2038-10", True)
    ]


@pytest.mark.parametrize(
    "tracks",
    [[], [CORRECTED_TRACK | {"end": "2038-13"}], [CORRECTED_TRACK | {"rate": "NaN"}]],
)
def test_a_correction_the_card_could_not_have_sent_answers_422(
    world: World, public_key: Path, tracks: list[dict[str, Any]]
) -> None:
    with world.client(public_key) as client:
        folder = a_folder_of(client)

        response = client.put(f"/api/checks/{folder}/statement", json={"tracks": tracks})

    assert response.status_code == 422


def test_a_correction_with_no_statement_read_answers_409(world: World, public_key: Path) -> None:
    with world.client(public_key) as client:
        folder = a_folder_of(client)

        response = client.put(f"/api/checks/{folder}/statement", json={"tracks": [CORRECTED_TRACK]})

    assert response.status_code == 409


@pytest.mark.parametrize(
    ("body", "reason"),
    [(b"PK a spreadsheet", "not_pdf"), (pdf(b""), "no_text")],
)
def test_a_file_with_nothing_to_read_answers_422_with_the_reason(
    world: World, public_key: Path, body: bytes, reason: str
) -> None:
    with world.client(public_key) as client:
        folder = a_folder_of(client)

        response = client.post(f"/api/checks/{folder}/statement", content=body, headers=PDF_HEADERS)

    assert response.status_code == 422
    assert response.json()["reason"] == reason
    assert world.reader.read_texts == []


def test_a_file_over_the_size_limit_answers_413(world: World, public_key: Path) -> None:
    with world.client(public_key) as client:
        folder = a_folder_of(client)

        response = client.post(
            f"/api/checks/{folder}/statement",
            content=b"%PDF-" + b"0" * MAX_STATEMENT_BYTES,
            headers=PDF_HEADERS,
        )

    assert response.status_code == 413
    assert world.reader.read_texts == []


def test_a_statement_where_no_mortgage_can_start_answers_409(
    world: World, public_key: Path
) -> None:
    world.engine.simulations = list(SAMPLE_SIMULATIONS)
    with world.client(public_key) as client:
        folder = a_folder_of(client)
        client.post(f"/api/checks/{folder}/mortgage-plan", json=PLAN)
        world.drain(client)

        upload = client.post(
            f"/api/checks/{folder}/statement", content=STATEMENT_PDF, headers=PDF_HEADERS
        )
        confirmation = client.post(f"/api/checks/{folder}/statement-confirmation")

    assert (upload.status_code, confirmation.status_code) == (409, 409)
