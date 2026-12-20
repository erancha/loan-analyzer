"""The admins' reminder goes out on the 2nd, 10th and 20th while the stored average margin on
mortgage prime tracks is older than last month's, once for each of those days, with the stored
margin and the sources of the next one."""

from datetime import date
from decimal import Decimal

import pytest

from fakes import FakeLoanEngine, InMemoryReminderLog, RecordingMailer
from loan_agent.application.prime_average import (
    PRIMARY_SOURCES,
    REMINDER_SUBJECT,
    SECONDARY_SOURCES,
    margin_text,
    remind_if_due,
    reminder_due,
)
from loan_agent.ports.engine import PrimeMargin

ADMINS = ["dana@example.com", "omer@example.com"]
AUGUST = PrimeMargin(Decimal("-0.61"), date(2026, 8, 1))


@pytest.mark.parametrize(
    ("today", "held_month", "last_sent", "due"),
    [
        (date(2026, 12, 1), None, None, False),
        (date(2026, 12, 2), None, None, True),
        (date(2026, 12, 2), date(2026, 10, 1), date(2026, 11, 20), True),
        (date(2026, 12, 5), date(2026, 10, 1), date(2026, 12, 2), False),
        (date(2026, 12, 10), date(2026, 10, 1), date(2026, 12, 2), True),
        (date(2026, 12, 13), date(2026, 10, 1), date(2026, 12, 2), True),
        (date(2026, 12, 13), date(2026, 10, 1), date(2026, 12, 11), False),
        (date(2026, 12, 20), date(2026, 10, 1), date(2026, 12, 10), True),
        (date(2026, 12, 20), date(2026, 11, 1), date(2026, 12, 10), False),
        (date(2027, 1, 2), date(2026, 11, 1), date(2026, 12, 2), True),
        (date(2027, 1, 2), date(2026, 12, 1), date(2026, 12, 2), False),
    ],
)
def test_a_reminder_is_due_from_each_reminder_day_until_last_month_s_margin_is_stored(
    today: date, held_month: date | None, last_sent: date | None, due: bool
) -> None:
    assert reminder_due(today, held_month, last_sent) is due


def test_a_margin_reads_with_its_sign_and_month() -> None:
    assert margin_text(AUGUST) == "פריים -0.61% לחודש 08/2026"
    assert margin_text(PrimeMargin(Decimal("0.2"), date(2026, 8, 1))) == "פריים +0.2% לחודש 08/2026"


async def test_a_due_reminder_emails_the_admins_the_stored_margin_and_its_sources() -> None:
    engine, log, mailer = (
        FakeLoanEngine(prime_margin=AUGUST),
        InMemoryReminderLog(),
        RecordingMailer(),
    )

    sent = await remind_if_due(engine, log, mailer, ADMINS, date(2026, 12, 2))

    assert sent
    (mail,) = mailer.sent
    assert mail.to == tuple(ADMINS)
    assert mail.subject == REMINDER_SUBJECT
    assert "פריים -0.61% לחודש 08/2026" in mail.body
    for source in (*PRIMARY_SOURCES, *SECONDARY_SOURCES):
        assert source in mail.body
    assert log.sent_on == date(2026, 12, 2)


async def test_a_reminder_already_sent_for_the_day_is_not_sent_again() -> None:
    engine, mailer = FakeLoanEngine(prime_margin=AUGUST), RecordingMailer()
    log = InMemoryReminderLog(date(2026, 12, 2))

    assert not await remind_if_due(engine, log, mailer, ADMINS, date(2026, 12, 3))
    assert mailer.sent == []


async def test_a_reminder_the_mail_server_refuses_is_not_recorded_as_sent() -> None:
    engine, log = FakeLoanEngine(), InMemoryReminderLog()
    mailer = RecordingMailer(error=OSError("mail server away"))

    with pytest.raises(OSError):
        await remind_if_due(engine, log, mailer, ADMINS, date(2026, 12, 2))

    assert log.sent_on is None
