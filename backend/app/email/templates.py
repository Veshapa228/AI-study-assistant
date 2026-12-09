"""Transactional email copy in English and Georgian (FR-I18N-1)."""

from __future__ import annotations

import html
from dataclasses import dataclass

from app.domain.enums import UiLanguage


@dataclass(frozen=True, slots=True)
class VerificationEmailContent:
    subject: str
    text_body: str
    html_body: str


def _html_link(url: str) -> str:
    safe = html.escape(url, quote=True)
    return f'<a href="{safe}">{safe}</a>'


def verification_email(
    *, language: UiLanguage, display_name: str, verify_url: str
) -> VerificationEmailContent:
    if language is UiLanguage.KA:
        subject = "დაადასტურეთ თქვენი ელფოსტა — AI Study Assistant"
        greeting = f"გამარჯობა, {display_name}."
        html_greeting = f"გამარჯობა, {html.escape(display_name)}."
        body = (
            "გმადლობთ რეგისტრაციისთვის. ანგარიშის გასააქტიურებლად გახსენით ქვემოთ მოცემული ბმული "
            "(ის მოქმედებს შეზღუდული დროით):"
        )
        ignore = "თუ თქვენ არ დაგირეგისტრირებიათ, უბრალოდ დააიგნორეთ ეს წერილი."
    else:
        subject = "Verify your email — AI Study Assistant"
        greeting = f"Hello, {display_name}."
        html_greeting = f"Hello, {html.escape(display_name)}."
        body = (
            "Thanks for registering. Open the link below to activate your account "
            "(it expires after a limited time):"
        )
        ignore = "If you did not create an account, you can ignore this email."

    text_body = f"{greeting}\n\n{body}\n\n{verify_url}\n\n{ignore}\n"
    html_body = (
        f"<p>{html_greeting}</p>"
        f"<p>{html.escape(body)}</p>"
        f"<p>{_html_link(verify_url)}</p>"
        f"<p>{html.escape(ignore)}</p>"
    )
    return VerificationEmailContent(subject=subject, text_body=text_body, html_body=html_body)


def password_reset_email(
    *, language: UiLanguage, display_name: str, reset_url: str
) -> VerificationEmailContent:
    if language is UiLanguage.KA:
        subject = "პაროლის აღდგენა — AI Study Assistant"
        greeting = f"გამარჯობა, {display_name}."
        html_greeting = f"გამარჯობა, {html.escape(display_name)}."
        body = "პაროლის შესაცვლელად გახსენით ქვემოთ მოცემული ბმული (ის მოქმედებს შეზღუდული დროით):"
        ignore = "თუ თქვენ არ მოითხოვეთ პაროლის აღდგენა, უბრალოდ დააიგნორეთ ეს წერილი."
    else:
        subject = "Reset your password — AI Study Assistant"
        greeting = f"Hello, {display_name}."
        html_greeting = f"Hello, {html.escape(display_name)}."
        body = "Open the link below to choose a new password (it expires after a limited time):"
        ignore = "If you did not request a password reset, you can ignore this email."

    text_body = f"{greeting}\n\n{body}\n\n{reset_url}\n\n{ignore}\n"
    html_body = (
        f"<p>{html_greeting}</p>"
        f"<p>{html.escape(body)}</p>"
        f"<p>{_html_link(reset_url)}</p>"
        f"<p>{html.escape(ignore)}</p>"
    )
    return VerificationEmailContent(subject=subject, text_body=text_body, html_body=html_body)
