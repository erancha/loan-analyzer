"""turn-timing.sh's scenarios. The demo-mortgage ones plan the two folders the mortgage demo shows
from one offer, each market average plus 0.3, under two ceilings, and require every track to stand
above its average. The rolling one opens a rolling check, brings two offers for the regular part,
one for the balloon and a ceiling, and holds each recommendation to the pair rule and the plan to
its amounts."""

import importlib.util
import re
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "tools" / "turn_timing.py"
_spec = importlib.util.spec_from_file_location("turn_timing", SCRIPT)
assert _spec is not None and _spec.loader is not None
turn_timing = importlib.util.module_from_spec(_spec)
# dataclasses resolves a class's annotations through its module's entry in sys.modules.
sys.modules["turn_timing"] = turn_timing
_spec.loader.exec_module(turn_timing)

ACCOUNT_DATA = {
    "mortgage_plan_rates": {"fixed_rate": "4.62", "linked_rate": "3.29", "prime_margin": "-0.59"}
}


@pytest.mark.parametrize(
    ("scenario", "ceiling"), [("demo-mortgage", "7500"), ("demo-mortgage-earlier", "5000")]
)
def test_demo_mortgage_plans_a_folder_from_an_offer_above_each_average(scenario, ceiling):
    folder, plan = turn_timing.SCENARIOS[scenario].steps

    assert (folder.method, folder.path, folder.takes_turn) == ("POST", "/folder", False)
    assert (plan.method, plan.path, plan.takes_turn) == ("POST", "/mortgage-plan", True)
    assert plan.all_above
    assert plan.body_from(ACCOUNT_DATA) == {
        "amount": "1000000",
        "prime_share": "33.33",
        "payment_ceiling": ceiling,
        "offer": {
            "lender": "בנק א'",
            "fixed_rate": "4.92",
            "prime_margin": "-0.29",
            "linked_rate": "3.59",
        },
    }


def test_a_table_with_a_track_not_above_its_average_is_a_problem():
    rows = [
        {"name": "מסלול 1", "against": "above"},
        {"name": "מסלול 2", "against": "similar"},
    ]

    assert turn_timing._above_average_problems([{"rows": rows[:1]}]) == []
    assert turn_timing._above_average_problems([{"rows": rows}]) == [
        "מסלול 2 is similar, not above its average"
    ]
    assert turn_timing._above_average_problems([]) == ["no comparison table followed the plan"]


def test_the_script_takes_every_scenario():
    script = SCRIPT.with_name("turn-timing.sh").read_text()
    accepted = "".join(re.findall(r"scenarios\+?='([^']+)'", script)).split("|")

    assert sorted(accepted) == sorted(turn_timing.SCENARIOS)


def test_rolling_opens_on_the_plan_and_brings_three_offers_and_a_ceiling():
    scenario = turn_timing.SCENARIOS["rolling"]
    opening, regular, falling, balloon, ceiling, less_capital = scenario.steps

    assert (opening.method, opening.path, opening.takes_turn) == ("POST", "/rolling", True)
    amounts = {"price": "150000", "own_capital": "50000", "years": 4, "sale_price": "90000"}
    assert opening.body.items() >= amounts.items()
    assert scenario.rolling == opening.body
    offers = [regular.body["offer"], falling.body["offer"]]
    assert [offer["method"] for offer in offers] == ["spitzer", "equal_principal"]
    assert "בתשלומים חודשיים שווים" in offers[0]["line"]
    assert "בקרן שווה, כשהתשלום יורד עם הזמן" in offers[1]["line"]
    for offer in offers:
        (track,) = offer["tracks"]
        assert (track["rate_kind"], track["cpi_linked"]) == ("fixed", False)
    assert len({(offer["lender"], offer["tracks"][0]["rate"]) for offer in offers}) == 2
    assert "בלון" in balloon.body["text"]
    assert "1,500 ₪" in ceiling.body["text"]
    assert less_capital.body == {"text": "אסתפק ב-45,000 ₪ בסוף"}
    after = [regular, falling, balloon, ceiling, less_capital]
    assert all(step.path == "/messages" and step.checks_recommendation for step in after)
    assert [step.ceiling for step in after] == [None, None, None, Decimal(1500), Decimal(1500)]
    # Until the balloon is typed its part holds an example, one option as the offer after it is.
    assert [step.options for step in after] == [2, None, None, None, None]
    assert scenario.options == 3


def _first_payment_and_total(offer):
    """What the form's fixed, unlinked offer of 60,000 over 48 months pays first and in all."""
    monthly, months = Decimal(offer["tracks"][0]["rate"]) / 1200, 48
    if offer["method"] == "equal_principal":
        interest = 60000 * monthly
        return 60000 / Decimal(months) + interest, 60000 + interest * (months + 1) / 2
    payment = 60000 * monthly / (1 - (1 + monthly) ** -months)
    return payment, payment * months


def test_rolling_s_regular_offers_change_places_once_the_ceiling_is_set():
    """The cheaper in total has the higher payment, so with no ceiling the rule names one, and
    under a ceiling that no pair fits, the other."""
    _, regular, falling, *_ = turn_timing.SCENARIOS["rolling"].steps
    payment, total = _first_payment_and_total(regular.body["offer"])
    first, falling_total = _first_payment_and_total(falling.body["offer"])

    assert falling_total < total
    assert 1500 - 200 < payment < first


PLAN = {"price": "150000", "own_capital": "50000", "years": 4, "sale_price": "90000"}


def _option(option_id, part, payment, total, source="offer", **track):
    balloon = part == "balloon"
    principal = "40000" if balloon else "60000"
    held = {
        "method": "balloon" if balloon else "spitzer",
        "principal": principal,
        "term_months": 48,
        **track,
    }
    figures = {"peak_payment": payment, "total_paid": total}
    return {"id": option_id, "source": source, "loan": {"tracks": [held]}, "figures": figures}


def _view(options, regular, balloon, together, ceiling=None, **plan):
    return {
        "plan": {
            "price": "150000",
            "own_capital": "50000",
            "sale_price": "90000",
            "months": 48,
            **plan,
        },
        "options": options,
        "recommendation": {
            "regular": {"preferred_option_id": regular},
            "balloon": {"preferred_option_id": balloon},
            "payment_together": together,
            "payment_ceiling": ceiling,
        },
    }


# The cheapest regular offer in total has the higher payment.
CHEAP = _option("cheap", "regular", "1400", "66000")
LIGHT = _option("light", "regular", "1300", "67000")
BALLOON = _option("balloon", "balloon", "200", "49600")
EXAMPLE = _option("example", "balloon", "250", "52000", source="example")


@pytest.mark.parametrize(
    ("options", "regular", "balloon", "together", "ceiling"),
    [
        ([CHEAP, LIGHT, BALLOON], "cheap", "balloon", "1600", None),
        ([CHEAP, LIGHT, BALLOON], "cheap", "balloon", "1600", "1600"),
        ([CHEAP, LIGHT, BALLOON], "light", "balloon", "1500", "1550"),
        ([CHEAP, LIGHT, BALLOON], "light", "balloon", "1500", "1000"),
        ([CHEAP, EXAMPLE], "cheap", None, "1650", None),
    ],
    ids=["no ceiling", "at the ceiling", "the sum decides", "no pair fits", "an example stands in"],
)
def test_a_pair_by_the_rule_is_no_problem(options, regular, balloon, together, ceiling):
    view = _view(options, regular, balloon, together, ceiling)
    limit = None if ceiling is None else Decimal(ceiling)

    assert turn_timing._rolling_problems(view, PLAN, len(options), limit) == []


@pytest.mark.parametrize(
    ("view", "problem"),
    [
        (
            _view([CHEAP, LIGHT, BALLOON], "light", "balloon", "1500", None),
            "prefers light for the regular part, expected cheap (ceiling none)",
        ),
        (
            _view([CHEAP, LIGHT, BALLOON], "cheap", "balloon", "1400", None),
            "the two payments together are 1400, expected 1600",
        ),
        (
            _view([CHEAP, LIGHT, BALLOON], "cheap", "balloon", "1600", "1700"),
            "card not updated: made for ceiling 1700, not none",
        ),
        (
            _view([CHEAP, LIGHT, BALLOON], "cheap", "balloon", "1600", own_capital="45000"),
            "the plan's own_capital is 45000, not 50000",
        ),
        (
            _view(
                [CHEAP, LIGHT, _option("other", "balloon", "200", "49600", principal="45000")],
                "cheap",
                "other",
                "1600",
            ),
            "option other is of 45000 for 48 months, not the balloon part's 40000 for 48",
        ),
        (
            _view(
                [CHEAP, LIGHT, _option("other", "balloon", "200", "49600", term_months=60)],
                "cheap",
                "other",
                "1600",
            ),
            "option other is of 40000 for 60 months, not the balloon part's 40000 for 48",
        ),
        ({**_view([], None, None, "0"), "options": [CHEAP]}, "1 options saved, not 3"),
        (
            {**_view([CHEAP, LIGHT, BALLOON], None, None, "0"), "recommendation": None},
            "no recommendation",
        ),
        (
            _view([CHEAP, LIGHT, CHEAP], "cheap", None, "1400"),
            "the balloon part holds neither an offer nor an example",
        ),
    ],
)
def test_a_recommendation_against_the_pair_rule_or_the_plan_is_a_problem(view, problem):
    assert turn_timing._rolling_problems(view, PLAN, 3, None) == [problem]


@pytest.mark.parametrize(
    ("rolling", "problem"),
    [(PLAN, "held to the pair rule"), (None, "held to a loan's rule")],
)
def test_a_run_holds_a_rolling_scenario_to_the_pair_rule(monkeypatch, rolling, problem):
    monkeypatch.setattr(
        turn_timing, "_rolling_problems", lambda *checked: ["held to the pair rule"]
    )
    monkeypatch.setattr(
        turn_timing, "_recommendation_problems", lambda *checked: ["held to a loan's rule"]
    )
    events = turn_timing.TurnEvents(1, 0.5, [], [], None, {}, [], [], [])
    monkeypatch.setattr(turn_timing, "_wait_for_turn", lambda *waited: events)

    def answer(request):
        if request.url.path == "/api/account-data":
            return httpx.Response(200, json={"checks": []})
        return httpx.Response(200, json={"id": "check-1"})

    agent = SimpleNamespace(
        client=httpx.Client(transport=httpx.MockTransport(answer), base_url="http://agent"),
        model_calls_after=lambda check_id, last: ([], last),
        provider_requests_after=lambda offset: (0, [], offset),
    )
    step = turn_timing.Step(
        "offer", "POST", "/messages", {}, takes_turn=True, checks_recommendation=True
    )
    scenario = turn_timing.Scenario([step], 1, rolling=rolling)

    (turn,), _ = turn_timing.run_once(agent, scenario, None, 0, keep=False)

    assert turn.problems == [problem]
