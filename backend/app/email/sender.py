"""Email sender interface and SMTP / in-memory implementations."""

from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage as StdlibEmailMessage
from typing import Protocol

from app.config.settings import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EmailMessage:
    to_address: str
    subject: str
    text_body: str
    html_body: str | None = None


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None:
        """Deliver ``message`` or raise ``OSError`` / ``smtplib.SMTPException`` on failure."""


@dataclass
class MemoryEmailSender:
    """Stores messages in memory for tests (never opens a network connection)."""

    messages: list[EmailMessage] = field(default_factory=list)

    def send(self, message: EmailMessage) -> None:
        self.messages.append(message)


class SmtpEmailSender:
    """Sends mail through an SMTP server (Mailpit in development)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send(self, message: EmailMessage) -> None:
        email = StdlibEmailMessage()
        email["From"] = self._settings.email_from
        email["To"] = message.to_address
        email["Subject"] = message.subject
        email.set_content(message.text_body)
        if message.html_body is not None:
            email.add_alternative(message.html_body, subtype="html")

        with smtplib.SMTP(
            self._settings.smtp_host,
            self._settings.smtp_port,
            timeout=self._settings.smtp_timeout_seconds,
        ) as smtp:
            if self._settings.smtp_use_tls:
                smtp.starttls()
            username = self._settings.smtp_username
            password = self._settings.smtp_password
            if username and password is not None:
                smtp.login(username, password.get_secret_value())
            smtp.send_message(email)
        logger.info("Sent email to %s (%s)", message.to_address, message.subject)
