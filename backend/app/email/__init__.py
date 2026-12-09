"""Outbound email abstractions."""

from app.email.sender import EmailMessage, EmailSender, MemoryEmailSender, SmtpEmailSender

__all__ = ["EmailMessage", "EmailSender", "MemoryEmailSender", "SmtpEmailSender"]
