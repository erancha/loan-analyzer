"""The Postgres repositories keep each person's rows apart and restore values exactly."""

from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, select

from fakes import (
    InMemoryCheckEventStore,
    InMemoryCheckRepository,
    InMemoryMortgagePlanRepository,
    InMemoryRollingRecommendationRepository,
    folder_of,
    is_folder,
    lender_of,
    loan_of,
    new_check,
    track_seed,
)
from loan_agent.adapters.postgres.orm import (
    CheckRow,
    ModelCallRow,
    MortgagePlanRow,
    MortgageTrackRow,
    RollingCheckRow,
)
from loan_agent.adapters.postgres.repositories import (
    PostgresAwaitingOfferRepository,
    PostgresCheckEventStore,
    PostgresCheckRepository,
    PostgresFinancesRepository,
    PostgresModelCallStore,
    PostgresMortgagePlanRepository,
    PostgresOptionRepository,
    PostgresRecommendationRepository,
    PostgresReminderLog,
    PostgresRollingRecommendationRepository,
    PostgresTakenLoanRepository,
)
from loan_agent.adapters.postgres.sessions import Sessions
from loan_agent.domain.errors import AwaitingOfferNotFoundError, CheckNotFoundError
from loan_agent.domain.models import (
    HELD_TERMS,
    AwaitingOffer,
    Finances,
    LoanCheck,
    LoanRequest,
    MortgageTrack,
    NewCheck,
    OfferRates,
    Option,
    OptionFigures,
    OptionPrice,
    PartChoice,
    PlanTerms,
    Reading,
    Recommendation,
    RollingCheck,
    RollingPlan,
    RollingRecommendation,
    TakenLoan,
)
from loan_agent.platform.db import build_engine, session_factory
from loan_agent.ports.model_calls import ModelCall, Usage
from loan_agent.ports.repositories import (
    CheckRepository,
    MessageSpan,
    MortgagePlanRepository,
    RollingRecommendationRepository,
)

T0 = datetime(2026, 10, 1, 8, 0, tzinfo=UTC)
PERSON = "1001"
OTHER = "1002"


class Clock:
    def __init__(self) -> None:
        self.value = T0

    def __call__(self) -> datetime:
        return self.value


@dataclass
class Repos:
    clock: Clock
    checks: PostgresCheckRepository
    options: PostgresOptionRepository
    recommendations: PostgresRecommendationRepository
    events: PostgresCheckEventStore
    awaiting: PostgresAwaitingOfferRepository


@pytest.fixture
async def sessions(pg_url: str) -> AsyncIterator[Sessions]:
    engine = build_engine(pg_url)
    yield session_factory(engine)
    await engine.dispose()


@pytest.fixture
def repos(sessions: Sessions) -> Repos:
    clock = Clock()
    return Repos(
        clock,
        PostgresCheckRepository(sessions),
        PostgresOptionRepository(sessions),
        PostgresRecommendationRepository(sessions),
        PostgresCheckEventStore(sessions),
        PostgresAwaitingOfferRepository(sessions),
    )


def make_check(check_id: str, user_id: str = PERSON, created_at: datetime = T0) -> NewCheck:
    return new_check(check_id, user_id, created_at)


def make_figures() -> OptionFigures:
    return OptionFigures(
        first_payment=Decimal("1550.00"),
        payment_after_grace=None,
        peak_payment=Decimal("1720.35"),
        worst_peak_payment=Decimal("1990.10"),
        worst_start=date(2029, 3, 1),
        worst_end=date(2031, 3, 1),
        total_paid_low=Decimal("99000.00"),
        total_paid_high=Decimal("104000.00"),
        balloon_due=None,
        total_paid=Decimal("101234.56"),
        rate_as_of=date(2026, 9, 1),
        cpi_as_of=date(2026, 8, 1),
        price=OptionPrice(
            rate_today=Decimal("10.75"),
            against_market="above",
            market_rate=Decimal("7.9"),
            market_rate_month=date(2026, 8, 1),
        ),
        until_change=None,
    )


def make_awaiting(awaiting_id: str, check_id: str, created_at: datetime = T0) -> AwaitingOffer:
    track = {"principal": "45000", "term_months": 60, "rate_kind": "fixed", "cpi_linked": True}
    return AwaitingOffer(
        id=awaiting_id,
        check_id=check_id,
        lender="בנק הפועלים",
        amount=Decimal(45000),
        term_months=60,
        max_term_months=None,
        stated_rate=Decimal("5.83"),
        monthly_payment=Decimal("969.00"),
        payment_rate=Decimal("10.58"),
        type_words=("fixed", "linked"),
        readings=(Reading("fixed_linked", track, Decimal("970.61"), Decimal("10.58"), True),),
        likely="fixed_linked",
        prime=Decimal("4.75"),
        rate_as_of=date(2026, 10, 20),
        created_at=created_at,
    )


async def test_check_of_another_person_is_not_found(repos: Repos) -> None:
    await repos.checks.add(make_check("c-own"))
    assert (await repos.checks.get(PERSON, "c-own")).id == "c-own"
    with pytest.raises(CheckNotFoundError):
        await repos.checks.get(OTHER, "c-own")
    with pytest.raises(CheckNotFoundError):
        await repos.checks.get(PERSON, "c-unknown")


async def test_checks_list_newest_first(repos: Repos) -> None:
    older, newer = "list-older", "list-newer"
    await repos.checks.add(make_check(newer, "lister", T0 + timedelta(hours=1)))
    await repos.checks.add(make_check(older, "lister", T0))
    await repos.checks.add(make_check("list-foreign", "someone-else", T0))
    assert [c.id for c in await repos.checks.list("lister")] == [newer, older]


async def test_a_check_round_trips_its_loan_term_and_ceiling(repos: Repos) -> None:
    await repos.checks.add(make_check("c-fields"))
    assert await repos.checks.get(PERSON, "c-fields") == make_check("c-fields")

    await repos.checks.set_loan("c-fields", LoanRequest(None, Decimal("150000.00")))
    await repos.checks.set_term("c-fields", 48)
    await repos.checks.set_ceiling("c-fields", Decimal("2500.50"), "finances")

    check = await repos.checks.get(PERSON, "c-fields")
    assert isinstance(check, LoanCheck)
    assert loan_of(check) == LoanRequest(None, Decimal("150000.00"))
    mortgage = LoanRequest("שיפוץ", Decimal("900000.00"), mortgage=True)
    await repos.checks.set_loan("c-fields", mortgage)
    assert loan_of(await repos.checks.get(PERSON, "c-fields")) == mortgage
    await repos.checks.set_loan("c-fields", check.loan)
    assert str(check.loan.amount if check.loan else None) == "150000.00"
    assert check.term_months == 48
    assert check.payment_ceiling == Decimal("2500.50")
    assert check.ceiling_source == "finances"
    for call in (
        repos.checks.set_loan("c-missing", LoanRequest("רכב", Decimal(1))),
        repos.checks.set_term("c-missing", 12),
        repos.checks.set_ceiling("c-missing", Decimal(1), "stated"),
    ):
        with pytest.raises(CheckNotFoundError):
            await call


async def test_a_check_is_not_a_folder_until_set_one(repos: Repos) -> None:
    await repos.checks.add(make_check("c-folder"))
    assert not is_folder(await repos.checks.get(PERSON, "c-folder"))

    await repos.checks.set_folder("c-folder")

    assert is_folder(await repos.checks.get(PERSON, "c-folder"))
    with pytest.raises(CheckNotFoundError):
        await repos.checks.set_folder("c-missing")


async def test_a_new_check_keeps_its_ceiling_until_it_becomes_a_folder(repos: Repos) -> None:
    await repos.checks.add(make_check("c-ceiling"))
    await repos.checks.set_ceiling("c-ceiling", Decimal("1800.00"), "stated")

    new = await repos.checks.get(PERSON, "c-ceiling")
    assert isinstance(new, NewCheck)
    assert (new.payment_ceiling, new.ceiling_source) == (Decimal("1800.00"), "stated")

    with pytest.raises(AssertionError, match="holds no loan"):
        await repos.checks.set_term("c-ceiling", 48)
    await repos.checks.set_folder("c-ceiling")
    await repos.checks.set_folder("c-ceiling")

    assert await repos.checks.get(PERSON, "c-ceiling") == make_check("c-ceiling").as_folder()


async def test_a_clone_of_a_folder_is_a_folder(repos: Repos) -> None:
    await repos.checks.add(make_check("c-folder-src", "folder-cloner"))
    await repos.checks.set_folder("c-folder-src")
    source = await repos.checks.get("folder-cloner", "c-folder-src")

    await repos.checks.clone("c-folder-src", replace(source, id="c-folder-copy"), ())

    assert is_folder(await repos.checks.get("folder-cloner", "c-folder-copy"))


async def test_a_folder_names_its_lender_and_its_clone_keeps_it(repos: Repos) -> None:
    await repos.checks.add(make_check("c-lender-src", "lender-cloner"))
    await repos.checks.set_folder("c-lender-src")
    assert lender_of(await repos.checks.get("lender-cloner", "c-lender-src")) is None

    await repos.checks.set_folder_lender("c-lender-src", "לאומי")
    source = await repos.checks.get("lender-cloner", "c-lender-src")
    await repos.checks.clone("c-lender-src", replace(source, id="c-lender-copy"), ())

    assert lender_of(source) == "לאומי"
    assert lender_of(await repos.checks.get("lender-cloner", "c-lender-copy")) == "לאומי"


async def test_a_tracks_check_names_its_folder(repos: Repos, sessions: Sessions) -> None:
    await repos.checks.add(make_check("c-holder", "holder"))
    await repos.checks.set_folder("c-holder")
    await repos.checks.add(track_seed("c-track", "holder", T0))
    await PostgresMortgagePlanRepository(sessions).load(
        "c-holder", "p-holder", HELD_TERMS, T0, [("c-track", None)]
    )

    assert folder_of(await repos.checks.get("holder", "c-track")) == "c-holder"
    assert folder_of(await repos.checks.get("holder", "c-holder")) is None


async def test_a_persons_finances_round_trip_and_replace_the_ones_before(
    sessions: Sessions,
) -> None:
    finances = PostgresFinancesRepository(sessions)
    assert await finances.get("teller") == Finances()

    await finances.set("teller", Finances(Decimal("12500.50"), None))
    assert await finances.get("teller") == Finances(Decimal("12500.50"), None)
    await finances.set("teller", Finances(Decimal("11000.00"), Decimal("4500.00")))

    assert await finances.get("teller") == Finances(Decimal("11000.00"), Decimal("4500.00"))
    assert await finances.get("someone-else") == Finances()


async def test_option_round_trip(repos: Repos) -> None:
    await repos.checks.add(make_check("c-opt"))
    loan = {"principal": "100000.00", "tracks": [{"rate": "4.5", "months": 60}]}
    option = Option(
        "o-1", "c-opt", loan, "offer", "Bank X", date(2026, 10, 2), None, make_figures(), T0
    )
    await repos.options.add(option)
    assert await repos.options.get("c-opt", "o-1") == option
    assert await repos.options.list("c-opt") == [option]
    with pytest.raises(KeyError):
        await repos.options.get("c-opt", "o-missing")
    with pytest.raises(KeyError):
        await repos.options.get("c-other", "o-1")


async def test_an_existing_loan_keeps_its_mark_when_replaced_and_cloned(repos: Repos) -> None:
    await repos.checks.add(make_check("c-mine", "holder"))
    loan = {"tracks": [{"principal": "100000.00", "term_months": 240}]}
    held = Option(
        "o-1", "c-mine", loan, "offer", "Bank X", None, None, make_figures(), T0, existing=True
    )
    await repos.options.add(held)
    assert (await repos.options.get("c-mine", "o-1")).existing

    await repos.options.replace(replace(held, lender="Bank Y"))
    assert (await repos.options.get("c-mine", "o-1")).existing

    source = await repos.checks.get("holder", "c-mine")
    await repos.checks.clone("c-mine", replace(source, id="c-mine-copy"), ())
    assert (await repos.options.get("c-mine-copy", "o-1")).existing


async def test_option_remove_takes_only_the_named_options_of_the_check(repos: Repos) -> None:
    for check_id in ("c-rm", "c-keep"):
        await repos.checks.add(make_check(check_id))
    loan = {"tracks": [{"principal": "100000.00", "term_months": 60}]}

    def option(option_id: str, check_id: str) -> Option:
        return Option(option_id, check_id, loan, "example", None, None, None, make_figures(), T0)

    kept = [option("o-3", "c-rm"), option("o-1", "c-keep")]
    for each in [option("o-1", "c-rm"), option("o-2", "c-rm"), *kept]:
        await repos.options.add(each)

    await repos.options.remove("c-rm", ["o-1", "o-2"])

    assert await repos.options.list("c-rm") == kept[:1]
    assert await repos.options.list("c-keep") == kept[1:]


async def test_an_awaiting_offer_round_trips(repos: Repos) -> None:
    await repos.checks.add(make_check("c-await"))
    offer = make_awaiting("a-1", "c-await")
    bare = replace(
        make_awaiting("a-2", "c-await", T0 + timedelta(hours=1)),
        stated_rate=None,
        payment_rate=None,
        type_words=(),
        likely=None,
    )

    await repos.awaiting.save(offer)
    await repos.awaiting.save(bare)

    assert await repos.awaiting.get("c-await", "a-1") == offer
    assert await repos.awaiting.list("c-await") == [offer, bare]


async def test_saving_an_awaiting_offer_again_replaces_it_in_its_place(repos: Repos) -> None:
    await repos.checks.add(make_check("c-again"))
    first = make_awaiting("a-1", "c-again")
    await repos.awaiting.save(first)
    await repos.awaiting.save(make_awaiting("a-2", "c-again", T0 + timedelta(hours=1)))
    changed = replace(first, lender="מזרחי טפחות", monthly_payment=Decimal("1012.40"))

    await repos.awaiting.save(changed)

    assert [o.id for o in await repos.awaiting.list("c-again")] == ["a-1", "a-2"]
    assert await repos.awaiting.get("c-again", "a-1") == changed


async def test_an_awaiting_offer_saved_again_later_keeps_its_place(repos: Repos) -> None:
    await repos.checks.add(make_check("c-later-save"))
    first = make_awaiting("a-1", "c-later-save")
    await repos.awaiting.save(first)
    await repos.awaiting.save(make_awaiting("a-2", "c-later-save", T0 + timedelta(hours=1)))

    await repos.awaiting.save(replace(first, created_at=T0 + timedelta(hours=2)))

    assert [o.id for o in await repos.awaiting.list("c-later-save")] == ["a-1", "a-2"]


async def test_an_awaiting_offer_the_check_does_not_hold_is_not_found(repos: Repos) -> None:
    await repos.checks.add(make_check("c-held"))
    await repos.checks.add(make_check("c-other-held"))
    await repos.awaiting.save(make_awaiting("a-1", "c-other-held"))

    with pytest.raises(AwaitingOfferNotFoundError):
        await repos.awaiting.get("c-held", "a-1")
    with pytest.raises(AwaitingOfferNotFoundError):
        await repos.awaiting.get("c-held", "a-unknown")


async def test_remove_drops_only_that_awaiting_offer(repos: Repos) -> None:
    await repos.checks.add(make_check("c-remove"))
    await repos.awaiting.save(make_awaiting("a-1", "c-remove"))
    kept = make_awaiting("a-2", "c-remove", T0 + timedelta(hours=1))
    await repos.awaiting.save(kept)

    await repos.awaiting.remove("c-remove", "a-1")

    assert await repos.awaiting.list("c-remove") == [kept]


async def test_recommendation_replaced_per_check(repos: Repos) -> None:
    await repos.checks.add(make_check("c-rec"))
    assert await repos.recommendations.latest("c-rec") is None

    def rec(preferred: str, reasoning: str, person_choice: str | None) -> Recommendation:
        return Recommendation(
            "c-rec",
            preferred,
            None,
            reasoning,
            Decimal("90000.00"),
            Decimal("2000.00"),
            T0,
            person_choice,
        )

    await repos.recommendations.save(rec("o-1", "first", None))
    second = rec("o-2", "second", "אני רוצה את הקבוע")
    await repos.recommendations.save(second)
    assert await repos.recommendations.latest("c-rec") == second

    await repos.recommendations.remove("c-rec")
    assert await repos.recommendations.latest("c-rec") is None
    await repos.recommendations.remove("c-rec")


async def test_event_seq_is_per_check_and_gapless(repos: Repos) -> None:
    await repos.checks.add(make_check("c-ev-a"))
    await repos.checks.add(make_check("c-ev-b"))
    assert (await repos.events.append("c-ev-a", "message.user", {"text": "a"})).seq == 1
    assert (await repos.events.append("c-ev-b", "message.user", {"text": "b"})).seq == 1
    appended = await repos.events.append("c-ev-a", "message.assistant", {"text": "c"})
    assert appended.seq == 2
    events = await repos.events.list("c-ev-a", 0)
    assert appended == events[-1]
    assert [(e.seq, e.type, dict(e.data)) for e in events] == [
        (1, "message.user", {"text": "a"}),
        (2, "message.assistant", {"text": "c"}),
    ]
    assert [e.seq for e in await repos.events.list("c-ev-a", 1)] == [2]
    with pytest.raises(CheckNotFoundError):
        await repos.events.append("c-ev-missing", "message.user", {})


async def test_count_since_counts_one_persons_messages_across_checks(repos: Repos) -> None:
    for check_id, user in (
        ("c-cnt-1", "counter"),
        ("c-cnt-2", "counter"),
        ("c-cnt-x", "bystander"),
    ):
        await repos.checks.add(make_check(check_id, user))
    before = datetime.now(UTC)
    await repos.events.append("c-cnt-1", "message.user", {})
    await repos.events.append("c-cnt-1", "message.assistant", {})
    await repos.events.append("c-cnt-2", "message.user", {})
    await repos.events.append("c-cnt-x", "message.user", {})
    count, times = await repos.events.count_since("counter", "message.user", before)
    assert count == 2
    assert times == sorted(times)
    assert all(t > before for t in times)
    assert await repos.events.count_since("counter", "message.user", times[0]) == (1, times[1:])
    future = datetime.now(UTC) + timedelta(hours=1)
    assert await repos.events.count_since("counter", "message.user", future) == (0, [])


async def test_delete_removes_the_check_and_everything_it_produced(repos: Repos) -> None:
    await repos.checks.add(make_check("c-del"))
    option = Option(
        "o-del", "c-del", {}, "offer", "Bank X", date(2026, 10, 2), None, make_figures(), T0
    )
    await repos.options.add(option)
    await repos.recommendations.save(
        Recommendation(
            "c-del",
            "o-del",
            None,
            "why",
            Decimal("90000.00"),
            Decimal("2000.00"),
            T0,
        )
    )
    await repos.events.append("c-del", "message.user", {"text": "a"})
    await repos.awaiting.save(make_awaiting("a-del", "c-del"))

    await repos.checks.delete("c-del", "message.user", T0)

    with pytest.raises(CheckNotFoundError):
        await repos.checks.get(PERSON, "c-del")
    assert await repos.options.list("c-del") == []
    assert await repos.recommendations.latest("c-del") is None
    assert await repos.events.list("c-del", 0) == []
    assert await repos.awaiting.list("c-del") == []


async def test_delete_keeps_the_recent_times_of_one_event_type_until_they_expire(
    repos: Repos,
) -> None:
    for check_id in ("c-kept", "c-live", "c-later"):
        await repos.checks.add(make_check(check_id, "keeper"))
    before = datetime.now(UTC)
    await repos.events.append("c-kept", "message.user", {})
    await repos.events.append("c-kept", "message.assistant", {})
    await repos.events.append("c-live", "message.user", {})

    await repos.checks.delete("c-kept", "message.user", before)

    count, times = await repos.events.count_since("keeper", "message.user", before)
    assert count == 2
    assert times == sorted(times)
    assert await repos.events.count_since("keeper", "message.assistant", before) == (0, [])

    await repos.checks.delete("c-later", "message.user", datetime.now(UTC) + timedelta(hours=1))

    assert (await repos.events.count_since("keeper", "message.user", before))[0] == 1


async def test_message_spans_date_the_persons_checks_that_hold_a_message_of_theirs(
    repos: Repos,
) -> None:
    for check_id, user_id in (("c-with-a", "with"), ("c-with-b", "with"), ("c-with-o", "other")):
        await repos.checks.add(make_check(check_id, user_id=user_id))
    first = await repos.events.append("c-with-a", "message.user", {"text": "a"})
    await repos.events.append("c-with-a", "message.user", {"text": "b"})
    last = await repos.events.append("c-with-a", "message.assistant", {"text": "c"})
    await repos.events.append("c-with-a", "turn.status", {"status": "idle"})
    await repos.events.append("c-with-b", "message.assistant", {"text": "d"})
    await repos.events.append("c-with-o", "message.user", {"text": "e"})

    assert await repos.events.message_spans("with") == {
        "c-with-a": MessageSpan(first.created_at, last.created_at)
    }


async def test_checks_whose_latest_matches_the_latest_event_of_that_type(repos: Repos) -> None:
    running = {"status": "running"}
    for check_id in ("c-end-running", "c-end-idle", "c-end-other", "c-end-empty"):
        await repos.checks.add(make_check(check_id, user_id=check_id))
    await repos.events.append("c-end-running", "message.user", {"text": "a"})
    await repos.events.append("c-end-running", "turn.status", running)
    await repos.events.append("c-end-idle", "turn.status", running)
    await repos.events.append("c-end-idle", "turn.status", {"status": "idle"})
    await repos.events.append("c-end-other", "turn.status", running)
    await repos.events.append("c-end-other", "message.assistant", running)

    ending = await repos.events.checks_whose_latest("turn.status", running)

    assert [check_id for check_id in ending if check_id.startswith("c-end-")] == [
        "c-end-other",
        "c-end-running",
    ]


async def test_archive_stamps_the_check_and_restore_clears_it(repos: Repos) -> None:
    await repos.checks.add(make_check("c-arch"))

    await repos.checks.archive("c-arch", T0 + timedelta(hours=1))

    assert (await repos.checks.get(PERSON, "c-arch")).archived_at == T0 + timedelta(hours=1)
    with pytest.raises(CheckNotFoundError):
        await repos.checks.archive("c-missing", T0)

    await repos.checks.restore("c-arch")

    assert (await repos.checks.get(PERSON, "c-arch")).archived_at is None


async def test_clone_copies_the_loan_term_ceiling_options_recommendation_and_events(
    repos: Repos,
) -> None:
    await repos.checks.add(make_check("c-src", "cloner"))
    await repos.checks.set_loan("c-src", LoanRequest("רכב", Decimal("150000.00")))
    await repos.checks.set_term("c-src", 60)
    await repos.checks.set_ceiling("c-src", Decimal("2500.50"), "stated")
    option = Option(
        "o-1", "c-src", {}, "offer", "Bank X", date(2026, 10, 2), None, make_figures(), T0
    )
    await repos.options.add(option)
    recommendation = Recommendation(
        "c-src",
        "o-1",
        None,
        "why",
        Decimal("90000.00"),
        Decimal("2000.00"),
        T0,
    )
    await repos.recommendations.save(recommendation)
    awaiting = make_awaiting("a-1", "c-src")
    await repos.awaiting.save(awaiting)
    before = datetime.now(UTC)
    await repos.events.append("c-src", "message.user", {"text": "a"})
    await repos.events.append("c-src", "check.archived", {})
    await repos.events.append("c-src", "message.assistant", {"text": "b"})
    source = await repos.checks.get("cloner", "c-src")
    clone = replace(source, id="c-copy", created_at=T0 + timedelta(hours=1))

    await repos.checks.clone("c-src", clone, ("check.archived",))

    stored = await repos.checks.get("cloner", "c-copy")
    assert stored == clone
    assert loan_of(stored) == LoanRequest("רכב", Decimal("150000.00"))
    assert (stored.term_months, stored.payment_ceiling, stored.ceiling_source) == (
        60,
        Decimal("2500.50"),
        "stated",
    )
    assert await repos.options.list("c-copy") == [replace(option, check_id="c-copy")]
    assert await repos.recommendations.latest("c-copy") == replace(
        recommendation, check_id="c-copy"
    )
    assert await repos.awaiting.list("c-copy") == [replace(awaiting, check_id="c-copy")]
    copied = await repos.events.list("c-copy", 0)
    assert [(e.seq, e.type, dict(e.data)) for e in copied] == [
        (1, "message.user", {"text": "a"}),
        (2, "message.assistant", {"text": "b"}),
    ]
    assert (await repos.events.count_since("cloner", "message.user", before))[0] == 1


async def test_the_reminder_log_keeps_the_latest_day_recorded(
    sessions: Sessions,
) -> None:
    log = PostgresReminderLog(sessions)
    assert await log.last_sent() is None

    await log.record(date(2026, 12, 2))
    await log.record(date(2026, 12, 10))

    assert await log.last_sent() == date(2026, 12, 10)


async def test_a_model_call_is_kept_with_its_tokens_and_exact_dollars(
    sessions: Sessions,
) -> None:
    cost = Decimal("0.0001675")
    await PostgresModelCallStore(sessions).add(
        ModelCall(
            "c-1", PERSON, "turn", "openai:gpt-5-mini", Usage(200, 50, 800, 0, 30), 1.234, cost
        )
    )

    async with sessions() as session:
        [row] = (await session.scalars(select(ModelCallRow))).all()
    assert (row.check_id, row.user_id, row.kind, row.model) == (
        "c-1",
        PERSON,
        "turn",
        "openai:gpt-5-mini",
    )
    assert (
        row.input_tokens,
        row.output_tokens,
        row.cache_read_tokens,
        row.cache_write_tokens,
        row.reasoning_tokens,
    ) == (200, 50, 800, 0, 30)
    assert (row.seconds, row.cost) == (1.23, cost)
    assert row.created_at is not None


@dataclass
class PlanWorld:
    """A folder "f" of PERSON's, with the repositories a mortgage plan lives in."""

    checks: CheckRepository
    plans: MortgagePlanRepository

    async def load(self, plan_id: str, terms: PlanTerms, names: dict[str, str | None]) -> None:
        """Adds a track's check per name and loads them into the folder as one message."""
        for check_id in names:
            await self.checks.add(track_seed(check_id, PERSON, T0))
        await self.plans.load("f", plan_id, terms, T0, list(names.items()))

    async def remove(self, check_id: str) -> None:
        await self.checks.delete(check_id, "message.user", T0)


@pytest.fixture(params=["postgres", "memory"])
async def world(request: pytest.FixtureRequest, sessions: Sessions) -> AsyncIterator[PlanWorld]:
    if request.param == "postgres":
        made = PlanWorld(
            PostgresCheckRepository(sessions), PostgresMortgagePlanRepository(sessions)
        )
    else:
        checks = InMemoryCheckRepository()
        InMemoryCheckEventStore(checks, lambda: T0)
        made = PlanWorld(checks, InMemoryMortgagePlanRepository(checks))
    await made.checks.add(make_check("f").as_folder())
    yield made
    # The world's ids are the same in every test, so the database is left without them.
    async with sessions.begin() as session:
        await session.execute(delete(MortgageTrackRow))
        await session.execute(delete(MortgagePlanRow))
        await session.execute(
            delete(CheckRow).where(CheckRow.user_id == PERSON, CheckRow.id.in_(WORLD_IDS))
        )


WORLD_IDS = ("f", "t0", "t1", "t2", "t3", "t8", "t9")


OFFERED = PlanTerms(
    "offered",
    Decimal(1_000_000),
    Decimal(7_500),
    186,
    OfferRates(Decimal("4.92"), Decimal("-0.29"), Decimal("3.59")),
)


async def test_a_first_load_makes_the_plan_with_its_tracks_in_position_order(
    world: PlanWorld,
) -> None:
    assert await world.plans.of_folder("f") is None
    await world.load("p1", OFFERED, {"t2": "מסלול 2", "t0": None, "t1": "מסלול 1"})
    plan = await world.plans.of_folder("f")
    assert plan is not None
    assert (plan.id, plan.folder_id, plan.terms, plan.created_at) == ("p1", "f", OFFERED, T0)
    assert plan.tracks == (
        MortgageTrack("t1", 1, "מסלול 1"),
        MortgageTrack("t2", 2, "מסלול 2"),
        MortgageTrack("t0", 3, None),
    )
    assert await world.plans.track("t2") == MortgageTrack("t2", 2, "מסלול 2")


async def test_a_later_load_joins_the_plan_and_keeps_its_terms(world: PlanWorld) -> None:
    await world.load("p1", OFFERED, {"t1": "מסלול 1", "t2": "מסלול 2"})
    await world.load("p2", HELD_TERMS, {"t9": "מסלול 1", "t8": None})
    plan = await world.plans.of_folder("f")
    assert plan is not None
    assert (plan.id, plan.terms) == ("p1", OFFERED)
    assert [(track.check_id, track.position) for track in plan.tracks] == [
        ("t1", 1),
        ("t2", 2),
        ("t9", 3),
        ("t8", 4),
    ]


async def test_a_stated_ceiling_replaces_the_plan_s_and_keeps_its_other_terms(
    world: PlanWorld,
) -> None:
    await world.load("p1", OFFERED, {"t1": "מסלול 1"})

    await world.plans.set_ceiling("f", Decimal(9_000))

    plan = await world.plans.of_folder("f")
    assert plan is not None
    assert plan.terms == replace(OFFERED, payment_ceiling=Decimal(9_000))
    assert plan.tracks == (MortgageTrack("t1", 1, "מסלול 1"),)


async def test_a_load_into_a_plan_left_with_no_track_replaces_it(world: PlanWorld) -> None:
    await world.load("p1", OFFERED, {"t1": "מסלול 1"})
    await world.remove("t1")
    left = await world.plans.of_folder("f")
    assert left is not None and left.tracks == ()
    await world.load("p2", HELD_TERMS, {"t2": "מסלול 1"})
    plan = await world.plans.of_folder("f")
    assert plan is not None
    assert (plan.id, plan.terms) == ("p2", HELD_TERMS)
    assert plan.tracks == (MortgageTrack("t2", 1, "מסלול 1"),)


async def test_deleting_a_track_check_removes_its_row_and_leaves_a_gap(world: PlanWorld) -> None:
    await world.load("p1", HELD_TERMS, {"t1": "מסלול 1", "t2": "מסלול 2", "t3": "מסלול 3"})
    await world.remove("t2")
    plan = await world.plans.of_folder("f")
    assert plan is not None
    assert [(track.check_id, track.position) for track in plan.tracks] == [("t1", 1), ("t3", 3)]
    assert await world.plans.track("t2") is None


async def test_deleting_a_folder_removes_its_plan(world: PlanWorld) -> None:
    await world.load("p1", HELD_TERMS, {"t1": "מסלול 1"})
    await world.remove("t1")
    await world.remove("f")
    assert await world.plans.of_folder("f") is None


async def test_a_check_that_is_no_track_has_no_track_row(world: PlanWorld) -> None:
    assert await world.plans.track("f") is None


@dataclass
class RollingWorld:
    """The repositories a rolling check lives in."""

    checks: CheckRepository
    recommendations: RollingRecommendationRepository


@pytest.fixture(params=["postgres", "memory"])
def rolling(request: pytest.FixtureRequest, sessions: Sessions) -> RollingWorld:
    if request.param == "postgres":
        return RollingWorld(
            PostgresCheckRepository(sessions), PostgresRollingRecommendationRepository(sessions)
        )
    checks = InMemoryCheckRepository()
    InMemoryCheckEventStore(checks, lambda: T0)
    return RollingWorld(checks, InMemoryRollingRecommendationRepository())


ROLLING_PLAN = RollingPlan(
    price=Decimal("150000.00"),
    own_capital=Decimal(50000),
    sale_price=Decimal(90000),
    months=48,
)


def rolling_recommendation(check_id: str) -> RollingRecommendation:
    return RollingRecommendation(
        check_id=check_id,
        regular=PartChoice(preferred="o-1", alternative="o-2", person_choice=None),
        balloon=PartChoice(preferred=None, alternative=None, person_choice=None),
        payment_ceiling=Decimal("1500.00"),
        ceiling_source="stated",
        payment_together=Decimal("1582.40"),
        example_parts=("balloon",),
        reasoning="why",
    )


async def test_a_new_check_set_rolling_reads_back_with_its_plan_and_goal(
    rolling: RollingWorld,
) -> None:
    await rolling.checks.add(make_check("r-set"))

    await rolling.checks.set_rolling("r-set", ROLLING_PLAN, "רכב")

    stored = await rolling.checks.get(PERSON, "r-set")
    assert stored == make_check("r-set").as_rolling(ROLLING_PLAN, "רכב")
    with pytest.raises(CheckNotFoundError):
        await rolling.checks.set_rolling("r-missing", ROLLING_PLAN, None)


async def test_a_rolling_check_keeps_the_ceiling_it_had_when_new_and_takes_a_later_one(
    rolling: RollingWorld,
) -> None:
    await rolling.checks.add(make_check("r-ceiling"))
    await rolling.checks.set_ceiling("r-ceiling", Decimal("1500.50"), "finances")
    await rolling.checks.set_rolling("r-ceiling", ROLLING_PLAN, None)

    kept = await rolling.checks.get(PERSON, "r-ceiling")
    await rolling.checks.set_ceiling("r-ceiling", Decimal("1800.00"), "stated")
    later = await rolling.checks.get(PERSON, "r-ceiling")

    assert isinstance(kept, RollingCheck)
    assert (kept.payment_ceiling, kept.ceiling_source) == (Decimal("1500.50"), "finances")
    assert later == replace(kept, payment_ceiling=Decimal("1800.00"), ceiling_source="stated")


async def test_a_changed_plan_replaces_the_one_before_and_keeps_the_ceiling(
    rolling: RollingWorld,
) -> None:
    await rolling.checks.add(make_check("r-change"))
    await rolling.checks.set_rolling("r-change", ROLLING_PLAN, "רכב")
    await rolling.checks.set_ceiling("r-change", Decimal(1500), "stated")
    before = await rolling.checks.get(PERSON, "r-change")
    assert isinstance(before, RollingCheck)
    changed = replace(ROLLING_PLAN, sale_price=Decimal(80000), months=36)

    await rolling.checks.set_rolling("r-change", changed, "רכב")

    assert await rolling.checks.get(PERSON, "r-change") == replace(before, plan=changed)


async def test_a_check_that_holds_a_loan_or_is_a_folder_is_not_set_rolling(
    rolling: RollingWorld,
) -> None:
    await rolling.checks.add(make_check("r-loan"))
    await rolling.checks.set_loan("r-loan", LoanRequest(None, Decimal(50000)))
    await rolling.checks.add(make_check("r-folder").as_folder())

    for check_id in ("r-loan", "r-folder"):
        before = await rolling.checks.get(PERSON, check_id)
        with pytest.raises(AssertionError, match="is not new"):
            await rolling.checks.set_rolling(check_id, ROLLING_PLAN, None)
        assert await rolling.checks.get(PERSON, check_id) == before


async def test_a_rolling_check_is_given_no_loan_and_made_no_folder(rolling: RollingWorld) -> None:
    await rolling.checks.add(make_check("r-only").as_rolling(ROLLING_PLAN, None))
    before = await rolling.checks.get(PERSON, "r-only")

    with pytest.raises(AssertionError):
        await rolling.checks.set_loan("r-only", LoanRequest(None, Decimal(50000)))
    with pytest.raises(AssertionError):
        await rolling.checks.set_folder("r-only")

    assert await rolling.checks.get(PERSON, "r-only") == before


async def test_a_rolling_check_and_a_loan_check_list_side_by_side(rolling: RollingWorld) -> None:
    person = "rolling-lister"
    whole = replace(
        make_check("r-whole", person, T0 + timedelta(hours=1)).as_rolling(ROLLING_PLAN, "רכב"),
        payment_ceiling=Decimal(1500),
        ceiling_source="stated",
    )
    loan = make_check("r-other", person).with_loan(LoanRequest("רכב", Decimal(50000)))
    for check in (whole, loan):
        await rolling.checks.add(check)

    assert await rolling.checks.list(person) == [whole, loan]


async def test_a_rolling_check_is_not_cloned(rolling: RollingWorld) -> None:
    await rolling.checks.add(make_check("r-src", "rolling-cloner").as_rolling(ROLLING_PLAN, None))
    source = await rolling.checks.get("rolling-cloner", "r-src")

    with pytest.raises(NotImplementedError):
        await rolling.checks.clone("r-src", replace(source, id="r-copy"), ())

    assert await rolling.checks.list("rolling-cloner") == [source]


async def test_a_rolling_recommendation_is_replaced_per_check(rolling: RollingWorld) -> None:
    await rolling.checks.add(make_check("r-rec").as_rolling(ROLLING_PLAN, None))
    assert await rolling.recommendations.latest("r-rec") is None

    first = rolling_recommendation("r-rec")
    await rolling.recommendations.save(first)
    assert await rolling.recommendations.latest("r-rec") == first
    second = replace(first, payment_ceiling=None, ceiling_source=None, example_parts=())
    await rolling.recommendations.save(second)
    assert await rolling.recommendations.latest("r-rec") == second

    await rolling.recommendations.remove("r-rec")
    assert await rolling.recommendations.latest("r-rec") is None
    await rolling.recommendations.remove("r-rec")


async def test_deleting_a_rolling_check_removes_its_plan_and_recommendation(
    sessions: Sessions,
) -> None:
    checks = PostgresCheckRepository(sessions)
    recommendations = PostgresRollingRecommendationRepository(sessions)
    await checks.add(make_check("r-del").as_rolling(ROLLING_PLAN, None))
    await recommendations.save(rolling_recommendation("r-del"))

    await checks.delete("r-del", "message.user", T0)

    with pytest.raises(CheckNotFoundError):
        await checks.get(PERSON, "r-del")
    assert await recommendations.latest("r-del") is None
    async with sessions() as session:
        assert await session.get(RollingCheckRow, "r-del") is None


def make_taken(check_id: str, started_on: date | None) -> TakenLoan:
    return TakenLoan(
        check_id,
        "o-1",
        "Bank X",
        {"tracks": [{"principal": "150000", "term_months": 2}]},
        make_figures(),
        (Decimal("75200.10"), Decimal("0.00")),
        True,
        started_on,
        T0,
    )


async def test_a_check_keeps_one_taken_loan_and_lists_it_once_confirmed(
    repos: Repos, sessions: Sessions
) -> None:
    taken_loans = PostgresTakenLoanRepository(sessions)
    await repos.checks.add(make_check("c-taken"))
    await repos.checks.add(make_check("c-other"))
    reported = make_taken("c-taken", None)

    await taken_loans.save(reported)

    assert await taken_loans.of_check("c-taken") == reported
    assert await taken_loans.of_check("c-other") is None
    assert await taken_loans.confirmed(["c-taken", "c-other"]) == {}
    # A loan confirmed with no payout day holds none.
    confirmed = replace(reported, started_on=date(2026, 11, 1))
    await taken_loans.save(confirmed)
    assert await taken_loans.confirmed(["c-taken", "c-other"]) == {"c-taken": confirmed}
    paid_out = replace(confirmed, paid_out_on=date(2026, 10, 7))
    await taken_loans.save(paid_out)
    assert await taken_loans.of_check("c-taken") == paid_out
    await taken_loans.remove("c-taken")
    await taken_loans.remove("c-taken")
    assert await taken_loans.of_check("c-taken") is None


async def test_a_taken_loan_goes_with_its_check_and_a_clone_starts_without_one(
    repos: Repos, sessions: Sessions
) -> None:
    taken_loans = PostgresTakenLoanRepository(sessions)
    await repos.checks.add(make_check("c-gone", "taker"))
    await repos.checks.set_loan("c-gone", LoanRequest("רכב", Decimal("150000.00")))
    await taken_loans.save(make_taken("c-gone", date(2026, 11, 1)))
    source = await repos.checks.get("taker", "c-gone")
    clone = replace(source, id="c-gone-copy", created_at=T0 + timedelta(hours=1))

    await repos.checks.clone("c-gone", clone, ())
    assert await taken_loans.of_check("c-gone-copy") is None
    await repos.checks.delete("c-gone", "message.user", T0)

    assert await taken_loans.of_check("c-gone") is None
