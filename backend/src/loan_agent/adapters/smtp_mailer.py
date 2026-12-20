"""The Mailer port over an SMTP account, with the connection encrypted by STARTTLS."""

import asyncio
import smtplib
from collections.abc import Sequence
from email.message import EmailMessage

_TIMEOUT_SECONDS = 30


class SmtpMailer:
    """Sends from user, the account it signs in to host with."""

    def __init__(self, host: str, port: int, user: str, password: str) -> None:
        self._host = host
        self._port = port
        self._user = user
        self._password = password

    async def send(self, to: Sequence[str], subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self._user
        message["To"] = ", ".join(to)
        message["Subject"] = subject
        message.set_content(body)
        # smtplib blocks, so the send runs off the event loop.
        await asyncio.to_thread(self._deliver, message)

    def _deliver(self, message: EmailMessage) -> None:
        with smtplib.SMTP(self._host, self._port, timeout=_TIMEOUT_SECONDS) as server:
            server.starttls()
            server.login(self._user, self._password)
            server.send_message(message)
