"""The reminder the agent emails its admins, as the application sees it.

- Mailer: sends one plain-text email
- ReminderLog: the day the last prime average reminder went out, so a restart neither repeats
  one nor skips one
"""

from collections.abc import Sequence
from datetime import date
from typing import Protocol


class Mailer(Protocol):
    async def send(self, to: Sequence[str], subject: str, body: str) -> None:
        """Raises when the mail server refuses the message or cannot be reached."""
        ...


class ReminderLog(Protocol):
    async def last_sent(self) -> date | None:
        """None when no reminder went out yet."""
        ...

    async def record(self, day: date) -> None: ...
