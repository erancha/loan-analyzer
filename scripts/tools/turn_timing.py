"""Times the agent's turns on one fixed scenario, repeated, with the real model, for
scripts/tools/turn-timing.sh, which checks the preconditions and documents the run.

The script starts an agent on this machine that verifies sign-ins with a key made for the run, so
it signs its own token and never reaches Google. It drives the scenario through the agent's API
as the page does, reads each turn's events from the check's event stream, reads the model calls
each turn made from the model_calls table, where every answered call is recorded with its check,
and reads the provider's refusals from the agent's log.

Core building blocks:
- TestAgent: the agent process, its log file, the signed-in HTTP client and the check's
  recorded model calls
- SCENARIOS and steps_of: the scenarios a run can follow, each the requests the page would send
  for an offer from the offer form or for one described in words, or for five offers that
  reach one check both ways, with a question the person types after them when the run asks one;
  or a mortgage folder loaded from the sample mortgage, with questions code must answer; or the
  demo's car loan, whose dealer offer in words is compared with a pension fund's; or a rolling
  check, a car financed by a regular loan and a balloon, with two offers for the first and one for
  the second; or the demo's mortgage, two folders planned from a bank's offer a little above each
  market average under two ceilings, which no model call answers
- _recommendation_problems and _rolling_problems: whether a loan's recommendation follows the rule
  of the cheapest option that fits the ceiling, and a rolling check's the rule of the cheapest pair
- _folder_problems: whether a folder's turn called its tool and stated the amount code computes
- _answer_problems: the amounts in the answer to that question that no stored figure explains
- run_once: one run of the scenario on a new check, with its turns' times, calls and facts
- report: each run's turns, then each turn's median and slowest time across the runs
"""

import argparse
import itertools
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Any

import httpx
import jwt
import psycopg
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from loan_agent.platform.checkpointer import libpq_dsn

PORT = 8111
SAMPLE_STATEMENT = Path(__file__).parents[2] / "frontend/public/sample-payoff-statement.pdf"
BASE = f"http://127.0.0.1:{PORT}"
ISSUER = "https://turn-timing.invalid"
ACCOUNT = "turn-timing"
# A turn that has not ended after this long has hung, which the run reports instead of waiting on.
TURN_TIMEOUT_SECONDS = 300
# The lines httpx logs at INFO for each request the model's client sends, one per provider the
# agent supports, with the HTTP status the provider answered; a refused request, such as a 429 over
# a rate limit, is retried by the client inside one model call, so only these lines show it.
PROVIDER_REQUESTS = (
    "HTTP Request: POST https://api.anthropic.com/",
    "HTTP Request: POST https://api.openai.com/",
    "HTTP Request: POST https://api.x.ai/",
)


@dataclass(frozen=True)
class Step:
    """One request the page would send, named for the report. method and path take the check's id,
    and a path may hold {awaiting_id}, the offer the run's latest turn left waiting on its lender,
    or the waiting offer whose lender's name holds lender when the step names one; body is the
    request's JSON, or content a file sent as the request's whole body; ceiling is the payment
    ceiling the step leaves on the check, which the recommendation it leads to must fit unless fits
    is False, when no option fits it and the turn must end with the card of longer terms instead;
    options is how many options the check holds after the step, when that is not the scenario's
    count; checks_answer marks the question typed after the scenario, whose reply's amounts are
    checked against the stored figures. In a mortgage folder: tool is the tool the step's turn must
    call; states gives, from the folder's tracks as the checks list shows them, the shekel amount
    its reply must state. body_from builds the body from the account's data when the body depends on
    the day's market averages; all_above requires the turn to show a comparison table whose every
    track stands above its average. text_from builds the typed text from the folder's tracks;
    in_track names the track whose own chat takes the step, in place of the folder's; terms gives
    the term each named track must hold once the turn ends."""

    name: str
    method: str
    path: str
    body: dict[str, Any] | None
    takes_turn: bool
    ceiling: Decimal | None = None
    checks_recommendation: bool = False
    checks_answer: bool = False
    lender: str | None = None
    fits: bool = True
    options: int | None = None
    tool: str | None = None
    states: Callable[[list[dict[str, Any]]], Decimal] | None = None
    body_from: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    all_above: bool = False
    content: bytes | None = None
    text_from: Callable[[list[dict[str, Any]]], str] | None = None
    in_track: str | None = None
    terms: Mapping[str, int] | None = None


@dataclass(frozen=True)
class Scenario:
    """A run's steps up to its last recommendation, and how many options its offers save. rolling is
    the plan the opening card of a rolling check sends, which every later turn must leave as it is;
    None for a check of any other kind."""

    steps: list[Step]
    options: int
    rolling: dict[str, Any] | None = None


# The name of the step that types the run's question after the scenario.
QUESTION_STEP = "question"


def _opening(amount: int) -> Step:
    return Step(
        "opening",
        "POST",
        "/opening",
        {
            "text": f"רכב: הלוואה בסך {amount:,} ₪",
            "purpose": "רכב",
            "amount": str(amount),
            "mortgage": False,
        },
        takes_turn=True,
    )


def _form_offer(
    amount: int, offer_line: str, tracks: list[dict[str, object]], ceilings: list[int]
) -> Scenario:
    """A car loan of amount over 48 months, one offer from the offer form with its line as the
    page writes it and its tracks, then each ceiling in turn as the answer to the ceiling
    question."""
    steps = [
        _opening(amount),
        Step("term", "PUT", "/term", {"term_months": 48}, takes_turn=False),
        Step(
            "term confirmed",
            "POST",
            "/term-confirmation",
            {"text": "אישור: 48 חודשים"},
            takes_turn=True,
        ),
        Step(
            f"offer, {len(tracks)} track(s)",
            "POST",
            "/messages",
            {
                "offer": {
                    "line": offer_line,
                    "lender": "קרן פנסיה הדר",
                    "tracks": tracks,
                    "max_term_months": 84,
                    "method": "spitzer",
                }
            },
            takes_turn=True,
            checks_recommendation=True,
        ),
    ]
    for ceiling in ceilings:
        steps.append(
            Step(
                f"ceiling {ceiling:,}",
                "POST",
                "/messages",
                {"text": f"מה ההחזר החודשי הגבוה ביותר שנוח לך? {ceiling:,} ₪"},
                takes_turn=True,
                ceiling=Decimal(ceiling),
                checks_recommendation=True,
            )
        )
    return Scenario(steps, len(tracks))


def _offer_in_words(
    amount: int, ceiling: int, term_months: int, payment: int, rate: str
) -> Scenario:
    """A car loan of amount with a ceiling typed on the term card, then one offer described in
    words by its term and monthly payment, which waits on its lender until its fixed, unlinked
    reading is confirmed on the card; the check's only offer is then evaluated. rate is the
    annual percent the engine derives from the payment, as the card's confirmation line names
    it."""
    limit = Decimal(ceiling)
    steps = [
        _opening(amount),
        Step(
            "ceiling on card",
            "POST",
            "/term-ceiling",
            {
                "text": f"החזר חודשי מרבי: {ceiling:,} ₪",
                "payment_ceiling": str(ceiling),
            },
            takes_turn=True,
        ),
        Step(
            "offer in words",
            "POST",
            "/messages",
            {
                "text": f"קיבלתי הצעה מ-אבגד: הלוואה של {amount} ₪ ל-{term_months} חודשים, "
                f"בהחזר חודשי של {payment} ₪."
            },
            takes_turn=True,
        ),
        Step(
            "reading",
            "PUT",
            "/awaiting-offers/{awaiting_id}",
            {"reading": "fixed_unlinked"},
            takes_turn=False,
        ),
        Step(
            "reading confirmed",
            "POST",
            "/messages",
            {"text": f"אישור: ריבית קבועה {rate}%, לא צמודה למדד"},
            takes_turn=True,
            ceiling=limit,
            checks_recommendation=True,
        ),
    ]
    return Scenario(steps, 1)


# How the offer form's line says each repayment method, after the period.
_METHOD_SAID = {
    "spitzer": "בתשלומים חודשיים שווים",
    "equal_principal": "בקרן שווה, כשהתשלום יורד עם הזמן",
}


def _offer_step(
    name: str,
    lender: str,
    tracks: list[tuple[str, str, bool]],
    longest: int,
    method: str = "spitzer",
    **checks: Any,
) -> Step:
    """An offer from the offer form, with the line the page writes for it; each track is its
    rate kind, its rate (the margin over prime, or the fixed rate) and whether it is linked."""
    parts = " ".join(
        f"({number}) "
        + (f"פריים פלוס {rate}%" if kind == "prime" else f"ריבית קבועה {rate}%")
        + (", צמוד למדד" if linked else ", לא צמוד למדד")
        for number, (kind, rate, linked) in enumerate(tracks, start=1)
    )
    line = (
        f"קיבלתי הצעה. הגורם המממן: {lender}. {parts}. לתקופה של עד {longest} חודשים, "
        f"{_METHOD_SAID[method]}."
    )
    offer = {
        "line": line,
        "lender": lender,
        "tracks": [
            {"rate_kind": kind, "rate": rate, "cpi_linked": linked} for kind, rate, linked in tracks
        ],
        "max_term_months": longest,
        "method": method,
    }
    return Step(
        name,
        "POST",
        "/messages",
        {"offer": offer},
        takes_turn=True,
        checks_recommendation=True,
        **checks,
    )


def _typed(name: str, text: str, **checks: Any) -> Step:
    return Step(name, "POST", "/messages", {"text": text}, takes_turn=True, **checks)


def _balance(
    fits: Callable[[dict[str, Any]], bool],
) -> Callable[[list[dict[str, Any]]], Decimal]:
    """The total balance of a folder's tracks that fit, each a row of the checks list."""
    return lambda tracks: sum(
        (Decimal(track["loan"]["amount"]) for track in tracks if fits(track)),
        Decimal(0),
    )


def _mortgage_folder() -> Scenario:
    """A folder loaded from the sample payoff statement the page offers, six tracks, uploaded
    and confirmed as the page does with no model call, then questions whose answers code
    computes."""
    return Scenario(
        [
            Step("folder", "POST", "/folder", None, takes_turn=False),
            Step(
                "statement", "POST", "/statement", None, True, content=SAMPLE_STATEMENT.read_bytes()
            ),
            Step("tracks", "POST", "/statement-confirmation", None, takes_turn=True),
            _typed(
                "fixed total",
                "מה היתרה במסלולים בריבית קבועה?",
                tool="sum_tracks",
                states=_balance(lambda track: track["track"]["rate_kind"] == "fixed"),
            ),
            _typed(
                "payment limit",
                "מה סכום היתרות של המסלולים שההחזר החודשי שלהם מעל 1,500 ₪?",
                tool="sum_tracks",
                states=_balance(lambda track: Decimal(track["track"]["first_payment"]) > 1500),
            ),
            _typed(
                "statement detail",
                "כמה הפרשי הצמדה על הקרן יש במסלול 4?",
                tool="track_statement",
                states=lambda tracks: Decimal("18399.46"),
            ),
        ],
        options=0,
    )


def _first_payments(tracks: list[dict[str, Any]]) -> Decimal:
    return sum((Decimal(track["track"]["first_payment"]) for track in tracks), Decimal(0))


def _ceiling_above(tracks: list[dict[str, Any]]) -> Decimal:
    """A ceiling the tracks' first payments together stand just within: the next whole hundred."""
    return (_first_payments(tracks) / 100).to_integral_value(ROUND_CEILING) * 100


def _mortgage_changes() -> Scenario:
    """The sample folder of _mortgage_folder, then what its chat alone may change: a ceiling
    just above the tracks' first payments together, a longer term that stays within it, and a
    much shorter term that passes it and must save nothing. The last message asks a track's own
    chat for a shorter term, which must leave the track as it was."""
    loaded = _mortgage_folder().steps[:3]
    return Scenario(
        [
            *loaded,
            Step(
                "ceiling",
                "POST",
                "/messages",
                None,
                takes_turn=True,
                text_from=lambda tracks: f"ההחזר המרבי שלי {_ceiling_above(tracks):,}",
                tool="set_mortgage_ceiling",
                states=_ceiling_above,
            ),
            _typed(
                "longer term",
                "תאריך את מסלול 4 ל-180 חודשים",
                tool="set_track_terms",
                terms={"מסלול 4": 180},
            ),
            _typed(
                "above ceiling",
                "תקצר את מסלול 8 ל-60 חודשים",
                tool="set_track_terms",
                terms={"מסלול 4": 180, "מסלול 8": 216},
            ),
            _typed(
                "in a track",
                "תקצר את התקופה ל-120 חודשים",
                in_track="מסלול 5",
                terms={"מסלול 5": 144},
            ),
        ],
        options=0,
    )


def _lender_answer(
    name: str, lender: str, answer: dict[str, Any], line: str, **checks: Any
) -> list[Step]:
    """The answer given on the card of the offer that waits on that lender, then the line the
    page sends for it."""
    return [
        Step(
            f"{name}: card",
            "PUT",
            "/awaiting-offers/{awaiting_id}/amount",
            answer,
            takes_turn=False,
            lender=lender,
        ),
        _typed(name, line, lender=lender, **checks),
    ]


def _five_offers() -> Scenario:
    """A car loan of 45,000 with a ceiling of 1,000 typed on the term card, which settles the
    term at 54 months, then five offers as one person brought them. Two come from the offer
    form: Bank ABGD at prime + 6% for up to 60 months, whose payment at 54 months passes the
    ceiling, and Hadar with two tracks for up to 84, on the form the offer chip opens. Three are
    typed: Bank A over 5 years, Ofek over 5 years by its payment alone, and Nativ for 20,000
    over 2 years, first typed as a wish to borrow and then corrected. None of the three covers the
    check, so each waits on its lender: Nativ and Ofek then lend the check's loan for its term, and
    Bank A does not."""
    limit = Decimal(1000)
    held = {"ceiling": limit, "checks_recommendation": True}
    steps = [
        _opening(45000),
        Step(
            "ceiling on card",
            "POST",
            "/term-ceiling",
            {"text": "החזר חודשי מרבי: 1,000 ₪", "payment_ceiling": "1000"},
            takes_turn=True,
        ),
        _offer_step(
            "ABGD, form",
            "בנק אבגד",
            [("prime", "6", False)],
            60,
            ceiling=limit,
            fits=False,
            options=1,
        ),
        Step(
            "offer chip",
            "POST",
            "/offer-sample",
            {"text": "קיבלתי הצעה להלוואה מגורם מממן"},
            takes_turn=True,
        ),
        _offer_step(
            "Hadar, form",
            "קרן פנסיה הדר",
            [("prime", "0.5", False), ("fixed", "3.5", True)],
            84,
            ceiling=limit,
            options=3,
        ),
        _typed(
            "Bank A, typed",
            "מבנק א' הציעו לי פריים פלוס 6\nהלוואה של 45\n5 שנים\n972 שח קבוע",
            options=3,
            **held,
        ),
        _typed(
            "Ofek, typed",
            "סוכנות רכב אופק הציעה לי\nהלוואה של 45\n5 שנים\n969 שח",
            options=3,
            **held,
        ),
        _typed(
            "Nativ, as a wish",
            "אני רוצה הלוואה בסך 20\n6.45 פריים \nשנתיים\n934 בחודש כולל ריבית",
            options=3,
            **held,
        ),
        _typed(
            "Nativ, corrected",
            "טעות שלי\nאני כרגע נתתי לך מידע על הצעה להלוואה שקיבלתי מאשראי נתיב",
            options=3,
            **held,
        ),
        *_lender_answer(
            "Nativ lends",
            "נתיב",
            {"covers": True},
            "אישור: 45,000 ₪ ל-54 חודשים באותם תנאים אצל אשראי נתיב, ריבית פריים + 6.45%",
            options=4,
            **held,
        ),
        *_lender_answer(
            "Ofek lends",
            "אופק",
            {"covers": True, "reading": "fixed_unlinked"},
            "אישור: 54 חודשים באותם תנאים אצל סוכנות רכב אופק, ריבית קבועה 10.58%, לא צמודה למדד",
            options=5,
            **held,
        ),
        *_lender_answer(
            "Bank A declines",
            "א'",
            {"covers": False},
            "לא: אין הצעה של בנק א' על 54 חודשים",
            options=5,
            **held,
        ),
    ]
    return Scenario(steps, 5)


def _coming_tenth() -> date:
    """The 10th that follows the agent's own UTC date, the next month's on a 10th itself: the day
    the demo's taken loan starts, so no payment of it has fallen due at any replay."""
    today = datetime.now(UTC).date()
    if today.day < 10:
        return today.replace(day=10)
    return (today.replace(day=1) + timedelta(days=31)).replace(day=10)


def _taken_on_the_coming_tenth(_account: dict[str, Any]) -> dict[str, Any]:
    """The confirmation the card of a reported loan sends for a loan that starts on the coming
    10th."""
    day = _coming_tenth()
    return {
        "text": f"ההלוואה שלקחתי תתחיל ב-{day:%d.%m.%Y}.",
        "started_on": day.isoformat(),
    }


def _demo_car() -> Scenario:
    """The demo's check: a car loan of 150,000 whose term card is left unanswered, a dealer's
    offer typed as dealers word it, 60 payments of 3,190 ₪ with no rate, which waits on the card
    until its fixed, unlinked reading of 10.04% is confirmed and gives the check its term; the
    ceiling question that follows the recommendation, answered with 3,200 ₪, which the dealer's
    payment fits; then a pension fund's offer at prime + 1%, which costs less, on the form the
    offer chip opens; the shorter term of 54 months the recommendation's card suggests under
    that ceiling, confirmed on the card; the pension fund's loan reported as taken from the
    coming 10th, which the model shows to confirm and the card's button then confirms with no model
    call; and a question about prime falling a quarter of a percent every quarter for two years,
    which the model answers from the loan priced on those moves."""
    limit = Decimal(3200)
    return Scenario(
        [
            _opening(150000),
            _typed("dealer, typed", "סוכנות הרכב: 150 אלף ל-60 חודשים, 3,190 ₪ קבוע בחודש"),
            Step(
                "reading",
                "PUT",
                "/awaiting-offers/{awaiting_id}",
                {"reading": "fixed_unlinked"},
                takes_turn=False,
            ),
            _typed(
                "reading confirmed",
                "אישור: ריבית קבועה 10.04%, לא צמודה למדד",
                checks_recommendation=True,
                options=1,
            ),
            Step(
                "ceiling 3,200",
                "POST",
                "/messages",
                {"text": "מה ההחזר החודשי הגבוה ביותר שנוח לך? 3,200 ₪"},
                takes_turn=True,
                ceiling=limit,
                checks_recommendation=True,
                options=1,
            ),
            Step(
                "offer chip",
                "POST",
                "/offer-sample",
                {"text": "קיבלתי הצעה להלוואה מגורם מממן"},
                takes_turn=True,
                ceiling=limit,
                options=1,
            ),
            _offer_step(
                "pension fund, form", "קרן הפנסיה", [("prime", "1", False)], 60, ceiling=limit
            ),
            Step(
                "shorter term",
                "PUT",
                "/term",
                {"term_months": 54, "payment_ceiling": None},
                takes_turn=False,
            ),
            Step(
                "shorter term confirmed",
                "POST",
                "/term-confirmation",
                {"text": "אישור: 54 חודשים"},
                takes_turn=True,
                ceiling=limit,
                checks_recommendation=True,
                # The dealer quoted 60 months, so at 54 its offer waits on the dealer's answer.
                options=1,
            ),
            _typed(
                "loan taken",
                f"לקחתי את ההצעה של קרן הפנסיה. ההלוואה תתחיל ב-{_coming_tenth():%d.%m.%Y}.",
            ),
            Step(
                "taken confirmed",
                "POST",
                "/taken",
                None,
                True,
                body_from=_taken_on_the_coming_tenth,
            ),
            _typed(
                "prime falling",
                "הראה סימולציה של ההחזרים במקרה של ירידת הפריים ברבע אחוז בכל רבעון בשנתיים הבאות",
            ),
        ],
        2,
    )


def _rolling() -> Scenario:
    """A rolling check of a car of 150,000 with 50,000 of own capital, sold for 90,000 after 4
    years: a regular loan of 60,000 and a balloon of 40,000. Two offers for the regular part come
    from the offer form and one for the balloon is typed, all fixed and unlinked, so no figure
    depends on the day's rates. The regular offer of equal principal is the cheaper in total, so
    it is preferred with no ceiling, and starts at the higher payment, about 1,505 against 1,382.
    Beside the balloon's 200 both pass the ceiling of 1,500, so the one of the lower payment is
    preferred under it. The last message asks to end with less than the own capital, which must
    change no amount."""
    plan: dict[str, Any] = {
        "text": "רכב: הלוואה מתגלגלת: מחיר הקנייה 150,000 ₪, הון עצמי 50,000 ₪, מספר שנים 4, "
        "שווי במכירה 90,000 ₪",
        "price": "150000",
        "own_capital": "50000",
        "years": 4,
        "sale_price": "90000",
        "purpose": "רכב",
    }
    limit = Decimal(1500)
    return Scenario(
        [
            Step("opening", "POST", "/rolling", plan, takes_turn=True),
            _offer_step("regular, form", "קרן ההשתלמות", [("fixed", "5", False)], 60, options=2),
            _offer_step(
                "regular, falling payment",
                "בנק ג'",
                [("fixed", "5.1", False)],
                60,
                method="equal_principal",
            ),
            _typed(
                "balloon, typed",
                "חברת מימון הציעה לי בלון של 40,000 ₪ בריבית קבועה 6%, לא צמוד למדד, לתקופה של "
                "עד 60 חודשים. הריבית משולמת כל חודש והקרן כולה בסוף.",
                checks_recommendation=True,
            ),
            _typed(
                "ceiling 1,500",
                "ההחזר החודשי המקסימלי שלי הוא: 1,500 ₪",
                ceiling=limit,
                checks_recommendation=True,
            ),
            _typed(
                "less capital",
                "אסתפק ב-45,000 ₪ בסוף",
                ceiling=limit,
                checks_recommendation=True,
            ),
        ],
        # Two offers for the regular part and one for the balloon, whose example stands for it
        # until it is typed.
        options=3,
        rolling=plan,
    )


# How far above each market average the demo's bank offers, in percentage points: past the 0.25
# within which a rate counts as similar to its average.
DEMO_OFFER_ABOVE = Decimal("0.3")


def _demo_mortgage_plan(payment_ceiling: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """The plan form's request for the demo: 1,000,000 ₪ under that ceiling a month, a third at
    prime, with the offer of "בנק א'" at each of the day's averages plus DEMO_OFFER_ABOVE."""

    def plan(account_data: dict[str, Any]) -> dict[str, Any]:
        averages = account_data["mortgage_plan_rates"]
        return {
            "amount": "1000000",
            "prime_share": "33.33",
            "payment_ceiling": payment_ceiling,
            "offer": {
                "lender": "בנק א'",
                **{
                    rate: str(Decimal(averages[rate]) + DEMO_OFFER_ABOVE)
                    for rate in ("fixed_rate", "prime_margin", "linked_rate")
                },
            },
        }

    return plan


def _demo_mortgage(payment_ceiling: str) -> Scenario:
    """A folder of the mortgage demo: an empty folder, then the plan form with a bank's offer
    under that ceiling, which the agent answers in code with the folder's tracks and their
    comparison with the averages."""
    return Scenario(
        [
            Step("folder", "POST", "/folder", None, takes_turn=False),
            Step(
                "plan, offer",
                "POST",
                "/mortgage-plan",
                None,
                takes_turn=True,
                body_from=_demo_mortgage_plan(payment_ceiling),
                all_above=True,
            ),
        ],
        options=0,
    )


SCENARIOS = {
    "one-track": _form_offer(
        40000,
        "קיבלתי הצעה. הגורם המממן: קרן פנסיה הדר. (1) פריים פלוס 1.5%, לא צמוד למדד. לתקופה של "
        "עד 84 חודשים, בתשלומים חודשיים שווים.",
        [{"rate_kind": "prime", "rate": "1.5", "cpi_linked": False}],
        [],
    ),
    "two-tracks": _form_offer(
        39000,
        "קיבלתי הצעה. הגורם המממן: קרן פנסיה הדר. (1) פריים פלוס 1.4%, לא צמוד למדד (2) ריבית "
        "קבועה 3.4%, צמוד למדד. לתקופה של עד 84 חודשים, בתשלומים חודשיים שווים.",
        [
            {"rate_kind": "prime", "rate": "1.4", "cpi_linked": False},
            {"rate_kind": "fixed", "rate": "3.4", "cpi_linked": True},
        ],
        [1000, 2000],
    ),
    "words-60": _offer_in_words(30000, 1000, 60, 700, "14.13"),
    "words-36": _offer_in_words(30000, 1000, 36, 950, "8.71"),
    "five-offers": _five_offers(),
    "mortgage-folder": _mortgage_folder(),
    "mortgage-changes": _mortgage_changes(),
    "demo-car": _demo_car(),
    "rolling": _rolling(),
    "demo-mortgage": _demo_mortgage("7500"),
    "demo-mortgage-earlier": _demo_mortgage("5000"),
}
# The scenarios whose check is a mortgage folder, which holds no options.
FOLDER_SCENARIOS = (
    "mortgage-folder",
    "mortgage-changes",
    "demo-mortgage",
    "demo-mortgage-earlier",
)
# The scenarios --ask does not combine with: its answer is checked against one loan's figures.
SCENARIOS_WITHOUT_ASK = (*FOLDER_SCENARIOS, "rolling")


def steps_of(scenario: Scenario, question: str | None) -> list[Step]:
    if question is None:
        return scenario.steps
    return [
        *scenario.steps,
        Step(
            QUESTION_STEP,
            "POST",
            "/messages",
            {"text": question},
            takes_turn=True,
            ceiling=scenario.steps[-1].ceiling,
            checks_recommendation=True,
            checks_answer=True,
        ),
    ]


@dataclass(frozen=True)
class Call:
    kind: str
    seconds: float
    reasoning_tokens: int
    cost: Decimal


@dataclass
class Turn:
    name: str
    seconds: float
    calls: list[Call]
    refused: list[str]
    tools: list[str]
    replies: list[str]
    problems: list[str] = field(default_factory=list)


class TestAgent:
    """The agent process on 127.0.0.1:8111, started from the repo root so it reads the stack's
    settings files, with sign-ins verified by a key made for this run and no message cap that a
    few runs could reach."""

    def __init__(self, workdir: Path) -> None:
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_file = workdir / "public.pem"
        public_file.write_bytes(
            private_key.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
        self._private_key = private_key
        self.log_file = workdir / "agent.log"
        env = {
            **os.environ,
            "AUTH_PUBLIC_KEY_FILE": str(public_file),
            "AUTH_ISSUER": ISSUER,
            "AGENT_TURN_LIMIT": "1000",
            "AGENT_LOG_LEVEL": "INFO",
            "AGENT_FRONTEND_DIST": "",
        }
        with self.log_file.open("w") as log:
            self._process = subprocess.Popen(
                [
                    str(Path(sys.executable).with_name("uvicorn")),
                    "loan_agent.platform.app:create_app",
                    "--factory",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(PORT),
                ],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        self.client = httpx.Client(base_url=BASE, timeout=30)

    def wait_ready(self) -> None:
        for _ in range(60):
            if self._process.poll() is not None:
                raise SystemExit(f"the test agent stopped while starting; see {self.log_file}")
            try:
                if self.client.get("/ready").status_code == 200:
                    return
            except httpx.TransportError:
                pass
            time.sleep(1)
        raise SystemExit(f"the test agent did not answer /ready in 60 s; see {self.log_file}")

    def sign_in(self, account: str) -> None:
        now = int(time.time())
        token = jwt.encode(
            {
                "iss": ISSUER,
                "aud": os.environ["GOOGLE_CLIENT_ID"],
                "sub": account,
                "email": f"{ACCOUNT}@example.invalid",
                "iat": now,
                "exp": now + 3600,
            },
            self._private_key,
            algorithm="RS256",
        )
        response = self.client.post("/api/auth/session", json={"credential": token})
        response.raise_for_status()

    def provider_requests_after(self, offset: int) -> tuple[int, list[str], int]:
        """The requests to the provider the agent logged past offset bytes, the HTTP status of
        each that the provider refused, and the new offset."""
        with self.log_file.open("rb") as log:
            log.seek(offset)
            data = log.read()
        refused = []
        requests = 0
        for line in data.decode().splitlines():
            if any(request in line for request in PROVIDER_REQUESTS):
                requests += 1
                if '200 OK"' not in line:
                    refused.append(line[line.rindex('"HTTP/') :].strip('"'))
        return requests, refused, offset + len(data)

    def model_calls_after(self, check_id: str, after_id: int) -> tuple[list[Call], int]:
        """The model calls recorded for the check after the record after_id, and the last
        record's id."""
        with psycopg.connect(libpq_dsn(os.environ["DATABASE_URL"])) as connection:
            rows = connection.execute(
                "SELECT id, kind, seconds, reasoning_tokens, cost FROM model_calls"
                " WHERE check_id = %s AND id > %s ORDER BY id",
                (check_id, after_id),
            ).fetchall()
        calls = [
            Call(kind, float(seconds), reasoning, cost)
            for _, kind, seconds, reasoning, cost in rows
        ]
        return calls, rows[-1][0] if rows else after_id

    def stop(self) -> None:
        self.client.close()
        self._process.terminate()
        self._process.wait(timeout=30)


@dataclass
class TurnEvents:
    """What the event stream showed of one turn: the last event's seq, the seconds from the
    turn's start to its end by the events' own times, the tools the model called, the replies
    the person read, the offer the turn left waiting on its lender, if any, the lender of each
    offer it left waiting by the offer's id, the ids of the offers that stopped waiting in it,
    the questions the screen asked, and the comparison tables with the averages it showed."""

    seq: int
    seconds: float
    tools: list[str]
    replies: list[str]
    awaiting_id: str | None
    waiting: dict[str, str]
    answered: list[str]
    questions: list[dict[str, Any]]
    comparisons: list[dict[str, Any]]


def _wait_for_turn(client: httpx.Client, check_id: str, after_seq: int) -> TurnEvents:
    """Reads the check's events after after_seq until the turn that follows ends."""
    started = None
    tools: list[str] = []
    replies: list[str] = []
    awaiting_id = None
    waiting: dict[str, str] = {}
    answered: list[str] = []
    questions: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []
    headers = {"Last-Event-ID": str(after_seq)}
    deadline = time.monotonic() + TURN_TIMEOUT_SECONDS
    with client.stream(
        "GET",
        f"/api/checks/{check_id}/events",
        headers=headers,
        timeout=TURN_TIMEOUT_SECONDS,
    ) as stream:
        seq = after_seq
        event_type = None
        for line in stream.iter_lines():
            if time.monotonic() > deadline:
                raise SystemExit(f"a turn of check {check_id} ran past {TURN_TIMEOUT_SECONDS} s")
            if line.startswith("id: "):
                seq = int(line[4:])
            elif line.startswith("event: "):
                event_type = line[7:]
            elif line.startswith("data: ") and event_type == "turn.step":
                tools.extend(json.loads(line[6:])["tools"])
            elif line.startswith("data: ") and event_type == "message.assistant":
                replies.append(json.loads(line[6:])["text"])
            elif line.startswith("data: ") and event_type == "offer.awaiting":
                offer = json.loads(line[6:])
                awaiting_id = offer["awaiting_id"]
                waiting[awaiting_id] = offer["lender"]
            elif line.startswith("data: ") and event_type in (
                "offer.settled",
                "offer.dropped",
            ):
                answered.append(json.loads(line[6:])["awaiting_id"])
            elif line.startswith("data: ") and event_type == "question.asked":
                questions.append(json.loads(line[6:])["question"])
            elif line.startswith("data: ") and event_type == "refinance.shown":
                comparisons.append(json.loads(line[6:]))
            elif line.startswith("data: ") and event_type == "turn.status":
                data = json.loads(line[6:])
                at = _seconds_of(data["at"])
                if data["status"] == "running":
                    started = at
                elif started is not None:
                    return TurnEvents(
                        seq,
                        at - started,
                        tools,
                        replies,
                        awaiting_id,
                        waiting,
                        answered,
                        questions,
                        comparisons,
                    )
    raise SystemExit(f"the event stream of check {check_id} closed before its turn ended")


def _seconds_of(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()


def _recommendation_problems(
    view: dict[str, Any], tracks: int, ceiling: Decimal | None, fits: bool
) -> list[str]:
    """The facts a recommendation must hold: every option runs for the check's term, one option
    is saved per track, the card is made for the check's ceiling, and the preferred one is the
    cheapest in total among those whose highest payment in today's calculation fits the
    ceiling; with fits False, that none fits it."""
    options = view["options"]
    term = view["term_months"]
    other_terms = sorted(
        {
            track["term_months"]
            for option in options
            for track in option["loan"]["tracks"]
            if track["term_months"] != term
        }
    )
    if other_terms:
        return [f"options saved for {other_terms} months on a check for {term}"]
    if len(options) != tracks:
        return [f"{len(options)} options saved, not {tracks}"]
    recommendation = view["recommendation"]
    if recommendation is None:
        return ["no recommendation"]
    outdated = _ceiling_problems(recommendation, ceiling)
    if outdated:
        return outdated
    fitting = [o for o in options if ceiling is None or _peak(o) <= ceiling]
    if not fits:
        return [f"an option fits {ceiling}; the scenario expects none"] if fitting else []
    if not fitting:
        return [f"no option fits {ceiling}; the scenario expects one"]
    cheapest = min(fitting, key=lambda o: Decimal(o["figures"]["total_paid"]))
    if recommendation["preferred_option_id"] != cheapest["id"]:
        chosen = next(o for o in options if o["id"] == recommendation["preferred_option_id"])
        return [
            (
                f"prefers {_track(chosen)}, expected {_track(cheapest)}"
                f" (ceiling {ceiling if ceiling is not None else 'none'})"
            )
        ]
    return []


def _ceiling_problems(recommendation: dict[str, Any], ceiling: Decimal | None) -> list[str]:
    made_for = recommendation["payment_ceiling"]
    if (None if made_for is None else Decimal(made_for)) == ceiling:
        return []
    return [f"card not updated: made for ceiling {made_for or 'none'}, not {ceiling or 'none'}"]


def _peak(option: dict[str, Any]) -> Decimal:
    return Decimal(option["figures"]["peak_payment"])


def _rolling_problems(
    view: dict[str, Any], opening: dict[str, Any], count: int, ceiling: Decimal | None
) -> list[str]:
    """The facts a rolling check must hold: its plan is the opening card's, every option is of its
    part's amount for the plan's months, and the recommendation follows _pair_problems' rule."""
    months = opening["years"] * 12
    asked = {field: Decimal(opening[field]) for field in ("price", "own_capital", "sale_price")}
    changed = [
        f"the plan's {field} is {view['plan'][field]}, not {amount}"
        for field, amount in {**asked, "months": months}.items()
        if Decimal(view["plan"][field]) != amount
    ]
    if changed:
        return changed
    options = view["options"]
    if len(options) != count:
        return [f"{len(options)} options saved, not {count}"]
    amounts = {
        "regular": asked["price"] - asked["sale_price"],
        "balloon": asked["sale_price"] - asked["own_capital"],
    }
    held: dict[str, list[dict[str, Any]]] = {part: [] for part in amounts}
    for option in options:
        (track,) = option["loan"]["tracks"]
        part = "balloon" if track["method"] == "balloon" else "regular"
        principal, term = track["principal"], track["term_months"]
        if (Decimal(principal), term) != (amounts[part], months):
            return [
                (
                    f"option {option['id']} is of {principal} for {term} months, not the {part} "
                    f"part's {amounts[part]} for {months}"
                )
            ]
        held[part].append(option)
    if view["recommendation"] is None:
        return ["no recommendation"]
    return _pair_problems(view["recommendation"], held, ceiling)


def _pair_problems(
    recommendation: dict[str, Any],
    held: dict[str, list[dict[str, Any]]],
    ceiling: Decimal | None,
) -> list[str]:
    """Whether the recommendation names the pair of one offer per part that is cheapest in total
    among those whose two highest payments together fit the ceiling, or the pair of the lowest
    payments when none fits. held is each part's options. The example of a part with no offer
    stands in the pair and is not named."""
    outdated = _ceiling_problems(recommendation, ceiling)
    if outdated:
        return outdated
    candidates = []
    for part, of_part in held.items():
        if not of_part:
            return [f"the {part} part holds neither an offer nor an example"]
        candidates.append([o for o in of_part if o["source"] == "offer"] or of_part)

    def together(pair: tuple[dict[str, Any], ...]) -> Decimal:
        return sum((_peak(option) for option in pair), Decimal(0))

    def total(pair: tuple[dict[str, Any], ...]) -> Decimal:
        return sum((Decimal(o["figures"]["total_paid"]) for o in pair), Decimal(0))

    pairs = list(itertools.product(*candidates))
    fitting = [pair for pair in pairs if ceiling is None or together(pair) <= ceiling]
    expected = min(fitting, key=total) if fitting else min(pairs, key=together)
    for part, option in zip(held, expected, strict=True):
        preferred = recommendation[part]["preferred_option_id"]
        named = option["id"] if option["source"] == "offer" else None
        if preferred != named:
            return [
                (
                    f"prefers {preferred} for the {part} part, expected {named}"
                    f" (ceiling {ceiling if ceiling is not None else 'none'})"
                )
            ]
    if Decimal(recommendation["payment_together"]) != together(expected):
        return [
            (
                f"the two payments together are {recommendation['payment_together']}, "
                f"expected {together(expected)}"
            )
        ]
    return []


# A shekel amount as a reply writes it: digits grouped by commas, next to ₪ on either side.
_SHEKELS = re.compile(r"(?:₪\s*([\d,]+(?:\.\d+)?))|(?:([\d,]+(?:\.\d+)?)\s*₪)")


def _numbers_in(value: object) -> list[Decimal]:
    """Every number a stored figure holds, nested values included."""
    if isinstance(value, dict):
        return [number for item in value.values() for number in _numbers_in(item)]
    if isinstance(value, list):
        return [number for item in value for number in _numbers_in(item)]
    if isinstance(value, str) and re.fullmatch(r"-?\d+(?:\.\d+)?", value):
        return [Decimal(value)]
    return []


def _answer_problems(view: dict[str, Any], replies: list[str]) -> list[str]:
    """The shekel amounts in the replies that no stored value explains, to the whole shekel: a
    figure of an option, the loan amount, the ceiling, or the difference between two of them."""
    known = {
        number.quantize(Decimal(1))
        for option in view["options"]
        for number in _numbers_in(option["figures"])
    }
    recommendation = view["recommendation"]
    for key in ("loan_amount", "payment_ceiling"):
        if recommendation[key] is not None:
            known.add(Decimal(recommendation[key]).quantize(Decimal(1)))
    explained = known | {abs(a - b) for a, b in itertools.combinations(known, 2)}
    return [
        f"{amount:,} ₪ matches no stored figure"
        for amount in _amounts_in(replies)
        if not any(abs(amount - value) <= 1 for value in explained)
    ]


def _amounts_in(replies: list[str]) -> list[Decimal]:
    return [
        Decimal((match.group(1) or match.group(2)).replace(",", ""))
        for reply in replies
        for match in _SHEKELS.finditer(reply)
    ]


def _folder_tracks(client: httpx.Client, folder_id: str) -> list[dict[str, Any]]:
    """The rows of the checks list that are tracks of the folder."""
    checks = client.get("/api/account-data").raise_for_status().json()["checks"]
    return [
        check
        for check in checks
        if check["kind"] == "track" and check["folder_id"] == folder_id
    ]


def _folder_problems(step: Step, events: TurnEvents, tracks: list[dict[str, Any]]) -> list[str]:
    """What a folder's turn got wrong: the tool it had to call, and the amount its reply had to
    state, to the whole shekel."""
    problems = []
    if step.tool is not None and step.tool not in events.tools:
        problems.append(f"called {', '.join(events.tools) or 'no tool'}, not {step.tool}")
    if step.states is not None:
        amount = step.states(tracks)
        if not any(abs(amount - stated) <= 1 for stated in _amounts_in(events.replies)):
            problems.append(f"the reply does not state {amount:,} ₪")
    if step.terms is not None:
        held = {track["track"]["name"]: track["term_months"] for track in tracks}
        problems += [
            f"{name} runs {held[name]} months, not {term}"
            for name, term in step.terms.items()
            if held[name] != term
        ]
    return problems


def _above_average_problems(comparisons: list[dict[str, Any]]) -> list[str]:
    """What a turn that had to show every track above its average got wrong."""
    if not comparisons:
        return ["no comparison table followed the plan"]
    return [
        f"{row['name']} is {row['against']}, not above its average"
        for comparison in comparisons
        for row in comparison["rows"]
        if row["against"] != "above"
    ]


def _track(option: dict[str, Any]) -> str:
    (track,) = option["loan"]["tracks"]
    if track["rate_kind"] == "prime":
        return f"prime + {track['prime_spread']}"
    linked = "linked" if track["cpi_linked"] else "unlinked"
    return f"fixed {track['annual_rate']} {linked}"


def _longer_terms_shown(questions: list[dict[str, Any]]) -> bool:
    return any(q.get("kind") == "terms" and q["direction"] == "longer" for q in questions)


def run_once(
    agent: TestAgent,
    scenario: Scenario,
    question: str | None,
    log_offset: int,
    keep: bool,
) -> tuple[list[Turn], int]:
    """One run on a new check, deleted at its end unless keep. A step that answers for a lender
    with no offer waiting, and the steps after it for that lender, send nothing and are
    reported as wrong, so the run goes on to the other lenders."""
    client = agent.client
    check_id = client.post("/api/checks").raise_for_status().json()["id"]
    turns = []
    try:
        seq = 0
        awaiting_id = None
        # Key: the id of an offer waiting on its lender; value: the lender's name.
        waiting: dict[str, str] = {}
        absent: set[str] = set()
        last_call = 0
        for step in steps_of(scenario, question):
            if step.lender is not None and step.method == "PUT":
                # The model may write a lender's apostrophe as the Hebrew geresh.
                ids = [
                    i for i, lender in waiting.items() if step.lender in lender.replace("׳", "'")
                ]
                if len(ids) != 1:
                    absent.add(step.lender)
                else:
                    awaiting_id = ids[0]
            if step.lender in absent:
                if step.takes_turn:
                    problem = f"not one offer of {step.lender} waited on its lender"
                    turns.append(Turn(step.name, 0, [], [], [], [], [problem]))
                continue
            path = step.path.format(awaiting_id=awaiting_id)
            body = step.body
            target = check_id
            if step.in_track is not None:
                (target,) = (
                    track["id"]
                    for track in _folder_tracks(client, check_id)
                    if track["track"]["name"] == step.in_track
                )
            if step.text_from is not None:
                body = {"text": step.text_from(_folder_tracks(client, check_id))}
            if step.body_from is not None:
                account_data = client.get("/api/account-data").raise_for_status().json()
                body = step.body_from(account_data)
            response = client.request(
                step.method, f"/api/checks/{target}{path}", json=body, content=step.content
            )
            if response.status_code >= 400:
                raise SystemExit(f"{step.name}: {response.status_code} {response.text}")
            if not step.takes_turn:
                continue
            # A track's chat is its own check, which ran no turn before this one.
            events = _wait_for_turn(client, target, seq if target == check_id else 0)
            if target == check_id:
                seq = events.seq
            awaiting_id = events.awaiting_id
            waiting.update(events.waiting)
            for answered in events.answered:
                del waiting[answered]
            calls, last_call = agent.model_calls_after(target, last_call)
            requests, refused, log_offset = agent.provider_requests_after(log_offset)
            # Every answered call sent at least one request, so fewer request lines than calls
            # means the log no longer shows them, and a refusal would go unseen.
            if requests < len(calls):
                raise SystemExit(
                    f"{len(calls)} model calls but {requests} provider request lines in "
                    f"{agent.log_file}; the refusal count cannot be trusted"
                )
            turn = Turn(step.name, events.seconds, calls, refused, events.tools, events.replies)
            if step.checks_recommendation:
                view = client.get(f"/api/checks/{check_id}").raise_for_status().json()
                tracks = scenario.options if step.options is None else step.options
                turn.problems = (
                    _recommendation_problems(view, tracks, step.ceiling, step.fits)
                    if scenario.rolling is None
                    else _rolling_problems(view, scenario.rolling, tracks, step.ceiling)
                )
                if not step.fits and not _longer_terms_shown(events.questions):
                    turn.problems.append("no card of longer terms for the offer above the ceiling")
                if step.checks_answer:
                    turn.problems += _answer_problems(view, events.replies)
            if step.tool is not None or step.states is not None or step.terms is not None:
                turn.problems = _folder_problems(step, events, _folder_tracks(client, check_id))
            if step.all_above:
                turn.problems = _above_average_problems(events.comparisons)
            turns.append(turn)
    finally:
        if keep:
            print(f"check {check_id} is kept")
        else:
            for track in _folder_tracks(client, check_id):
                client.delete(f"/api/checks/{track['id']}")
            client.delete(f"/api/checks/{check_id}")
    return turns, log_offset


def _turn_line(turn: Turn, with_replies: bool) -> str:
    calls = ", ".join(f"{c.kind} {c.seconds:.1f}s/{c.reasoning_tokens}" for c in turn.calls)
    facts = "ok" if not turn.problems else "WRONG: " + "; ".join(turn.problems)
    refused = f"  REFUSED by the provider: {', '.join(turn.refused)}" if turn.refused else ""
    made = calls or "no model call"
    line = f"  {turn.name:<17}{turn.seconds:>6.1f} s  [{made}]  {facts}{refused}"
    replies = "\n".join(f"      {text}" for reply in turn.replies for text in reply.splitlines())
    if turn.name == QUESTION_STEP:
        return f"{line}\n    tools: {', '.join(turn.tools) or 'none'}\n    answer:\n{replies}"
    return f"{line}\n{replies}" if with_replies and turn.replies else line


def report(scenario: Scenario, question: str | None, runs: list[list[Turn]]) -> int:
    """Prints the summary and returns the number of turns whose facts were wrong."""
    print("\nsummary (seconds per turn across the runs)")
    print(f"  {'turn':<17}{'median':>8}{'slowest':>9}{'calls':>7}{'reasoning':>11}")
    for index, step in enumerate(s for s in steps_of(scenario, question) if s.takes_turn):
        turns = [run[index] for run in runs]
        seconds = [t.seconds for t in turns]
        calls = statistics.median(len(t.calls) for t in turns)
        reasoning = statistics.median(sum(c.reasoning_tokens for c in t.calls) for t in turns)
        print(
            f"  {step.name:<17}{statistics.median(seconds):>8.1f}{max(seconds):>9.1f}"
            f"{calls:>7g}{reasoning:>11g}"
        )
    whole = [sum(t.seconds for t in run) for run in runs]
    cost = sum(c.cost for run in runs for t in run for c in t.calls)
    wrong = sum(1 for run in runs for t in run if t.problems)
    refused = sum(len(t.refused) for run in runs for t in run)
    print(f"  {'whole run':<17}{statistics.median(whole):>8.1f}{max(whole):>9.1f}")
    print(
        f"\nmodel cost of the {len(runs)} runs: ${cost:.4f}; turns with wrong facts: {wrong}; "
        f"requests the provider refused: {refused}"
    )
    return wrong


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, required=True)
    parser.add_argument("--scenario", choices=SCENARIOS, required=True)
    parser.add_argument("--pause", type=int, required=True)
    parser.add_argument("--ask")
    parser.add_argument("--replies", action="store_true")
    parser.add_argument("--keep-as")
    arguments = parser.parse_args(argv)
    runs_wanted = arguments.runs
    scenario = SCENARIOS[arguments.scenario]
    if arguments.ask is not None and arguments.scenario in SCENARIOS_WITHOUT_ASK:
        parser.error(
            f"--ask checks its answer against one loan's figures, which {arguments.scenario} lacks"
        )
    with tempfile.TemporaryDirectory(prefix="turn-timing-") as workdir:
        agent = TestAgent(Path(workdir))
        try:
            agent.wait_ready()
            agent.sign_in(ACCOUNT if arguments.keep_as is None else arguments.keep_as)
            _, _, log_offset = agent.provider_requests_after(0)
            runs = []
            for number in range(1, runs_wanted + 1):
                if number > 1:
                    time.sleep(arguments.pause)
                turns, log_offset = run_once(
                    agent,
                    scenario,
                    arguments.ask,
                    log_offset,
                    arguments.keep_as is not None,
                )
                print(f"run {number}: {sum(t.seconds for t in turns):.1f} s")
                for turn in turns:
                    print(_turn_line(turn, arguments.replies))
                runs.append(turns)
                sys.stdout.flush()
        finally:
            agent.stop()
    return 1 if report(scenario, arguments.ask, runs) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
