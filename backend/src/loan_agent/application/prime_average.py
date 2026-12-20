"""The average margin on mortgage prime tracks, which no fetched series holds: how it reads, and
the email that reminds the admins to enter the month's figure.

- margin_text(): a margin and its month as a person reads them
- reminder_due(): whether a reminder goes out today
- remind_if_due(): sends the admins the stored margin and where the Bank of Israel publishes the
  next one, and records the day
"""

from collections.abc import Sequence
from datetime import date

from loan_agent.ports.engine import LoanEngine, PrimeMargin
from loan_agent.ports.reminders import Mailer, ReminderLog

# The days of a month a reminder goes out on. The Bank of Israel names no day for its monthly
# report, so the reminder repeats until the admin has entered last month's figure.
REMINDER_DAYS = (2, 10, 20)

# Where the Bank of Israel publishes the margin: its monthly report on housing loans, and its
# page of mortgage interest rates.
PRIMARY_SOURCES = (
    "https://www.boi.org.il/roles/statistics/banking/housing_cred/monthly-report-on-housing-loans/",
    "https://www.boi.org.il/information/interestrates/mortgage",
)
# Sites that quote the report's figure each month, to check a reading of the report against.
SECONDARY_SOURCES = (
    "https://www.yesharim-ins.com/blog-post/ribit-mashkanta-memutzat",
    "https://www.mashkanto.com/guides",
)

REMINDER_SUBJECT = "ניתוח הלוואות: עדכון ממוצע המרווח מהפריים במשכנתאות"
REMINDER_HELD = "הממוצע השמור באפליקציה למסלולי פריים במשכנתאות: {margin}."
REMINDER_NONE_HELD = "באפליקציה עדיין לא נשמר ממוצע למסלולי פריים במשכנתאות."
# Each paragraph is one line: a mail reader wraps it to its own width.
REMINDER_BODY = (
    "{held}\n\n"
    "מדובר במשכנתאות בלבד, לא בהלוואות צרכניות. הערך המעודכן מתפרסם בדוח החודשי של בנק ישראל על "
    "הלוואות לדיור: לוח 877-2, ריבית משתנה לא צמודה שמשתנה עד חודש, עמודת המרווח.\n"
    "{primary}\n\n"
    "מקורות משניים, להשוואה:\n"
    "{secondary}\n\n"
    'לעדכון: כתבו "קבע מרווח ממוצע למשכנתאות פריים" בכל שיחה באפליקציה ומלאו את הטופס.\n'
)


def margin_text(held: PrimeMargin) -> str:
    """The margin with its sign after the word prime, and its month as MM/YYYY."""
    sign = "+" if held.margin >= 0 else "-"
    return f"פריים {sign}{abs(held.margin)}% לחודש {held.month:%m/%Y}"


def reminder_due(today: date, held_month: date | None, last_sent: date | None) -> bool:
    """A reminder is due from each of REMINDER_DAYS until one goes out, so a day the agent was
    down on is made up the next day it runs, and only while the stored margin is older than
    last month's, the latest the Bank of Israel can have published."""
    passed = [day for day in REMINDER_DAYS if day <= today.day]
    if not passed:
        return False
    if last_sent is not None and last_sent >= today.replace(day=max(passed)):
        return False
    return held_month is None or held_month < _previous_month(today)


def _previous_month(day: date) -> date:
    index = day.year * 12 + day.month - 2
    return date(index // 12, index % 12 + 1, 1)


def reminder_body(held: PrimeMargin | None) -> str:
    return REMINDER_BODY.format(
        held=REMINDER_NONE_HELD if held is None else REMINDER_HELD.format(margin=margin_text(held)),
        primary="\n".join(PRIMARY_SOURCES),
        secondary="\n".join(SECONDARY_SOURCES),
    )


async def remind_if_due(
    engine: LoanEngine, log: ReminderLog, mailer: Mailer, admins: Sequence[str], today: date
) -> bool:
    """Emails the admins when a reminder is due, then records today; returns whether it did. A
    send that raises records nothing, so the next check sends it."""
    held = (await engine.market_series(1)).mortgage_prime_margin
    if not reminder_due(today, None if held is None else held.month, await log.last_sent()):
        return False
    await mailer.send(admins, REMINDER_SUBJECT, reminder_body(held))
    await log.record(today)
    return True
