"""Transactional email copy in English and Georgian (FR-I18N-1).

The HTML uses tables and inline styles only: email clients (Gmail, Outlook, Apple Mail) drop
<style> blocks and modern layout unevenly. It loads no remote images, so nothing is blocked or
tracked, and every value from a user or a URL is HTML-escaped.
"""

from __future__ import annotations

import html
from dataclasses import dataclass

from app.domain.enums import UiLanguage

APP_NAME = "AI Study Assistant"

# Fresh Mint palette, matching the web app.
_BRAND = "#047857"
_BRAND_DARK = "#065f46"
_TEXT = "#0f1f1a"
_MUTED = "#4f5d57"
_BORDER = "#e3e9e6"
_PAGE = "#f4f7f5"
_FONT = "'Segoe UI', Roboto, 'Helvetica Neue', Arial, 'Noto Sans Georgian', sans-serif"


@dataclass(frozen=True, slots=True)
class VerificationEmailContent:
    subject: str
    text_body: str
    html_body: str


@dataclass(frozen=True, slots=True)
class _Copy:
    subject: str
    preheader: str
    heading: str
    greeting: str
    intro: str
    button: str
    expiry: str
    fallback: str
    ignore: str
    footer: str


def _hours_text(language: UiLanguage, hours: int) -> str:
    if language is UiLanguage.KA:
        return f"{hours} საათის"
    return "1 hour" if hours == 1 else f"{hours} hours"


def _verification_copy(language: UiLanguage, name: str, hours: int) -> _Copy:
    duration = _hours_text(language, hours)
    if language is UiLanguage.KA:
        return _Copy(
            subject=f"დაადასტურეთ თქვენი ელფოსტა — {APP_NAME}",
            preheader="ერთი დაწკაპუნება და თქვენი ანგარიში მზად იქნება.",
            heading="დაადასტურეთ თქვენი ელფოსტა",
            greeting=f"გამარჯობა, {name}!",
            intro=(
                f"გმადლობთ, რომ შეუერთდით {APP_NAME}-ს. ანგარიშის გასააქტიურებლად "
                "დაადასტურეთ, რომ ეს ელფოსტის მისამართი თქვენია."
            ),
            button="ელფოსტის დადასტურება",
            expiry=f"ბმული მოქმედებს {duration} განმავლობაში.",
            fallback="ღილაკი არ მუშაობს? დააკოპირეთ ეს ბმული ბრაუზერში:",
            ignore=(
                "თუ ანგარიში თქვენ არ შეგიქმნიათ, უბრალოდ დააიგნორეთ ეს წერილი — "
                "ანგარიში არ გააქტიურდება."
            ),
            footer=(
                f"ეს ავტომატური წერილია {APP_NAME}-დან. თქვენ ის მიიღეთ, რადგან ამ მისამართით "
                "ანგარიში დარეგისტრირდა."
            ),
        )
    return _Copy(
        subject=f"Confirm your email address — {APP_NAME}",
        preheader="One click and your account is ready to use.",
        heading="Confirm your email address",
        greeting=f"Hi {name},",
        intro=(
            f"Thanks for signing up for {APP_NAME}. Please confirm that this email address "
            "belongs to you to activate your account."
        ),
        button="Confirm email address",
        expiry=f"This link expires in {duration}.",
        fallback="Button not working? Copy and paste this link into your browser:",
        ignore=(
            "If you didn't create an account, you can safely ignore this email. "
            "The account will not be activated."
        ),
        footer=(
            f"This is an automated message from {APP_NAME}. You received it because this "
            "address was used to sign up."
        ),
    )


def _reset_copy(language: UiLanguage, name: str, hours: int) -> _Copy:
    duration = _hours_text(language, hours)
    if language is UiLanguage.KA:
        return _Copy(
            subject=f"პაროლის აღდგენა — {APP_NAME}",
            preheader="ახალი პაროლის დასაყენებლად გამოიყენეთ ქვემოთ მოცემული ბმული.",
            heading="პაროლის აღდგენა",
            greeting=f"გამარჯობა, {name}!",
            intro=(
                "მივიღეთ მოთხოვნა თქვენი ანგარიშის პაროლის აღდგენაზე. ახალი პაროლის "
                "ასარჩევად დააჭირეთ ქვემოთ მოცემულ ღილაკს."
            ),
            button="ახალი პაროლის არჩევა",
            expiry=f"ბმული მოქმედებს {duration} განმავლობაში და მხოლოდ ერთხელ.",
            fallback="ღილაკი არ მუშაობს? დააკოპირეთ ეს ბმული ბრაუზერში:",
            ignore=(
                "თუ ეს თქვენ არ მოითხოვეთ, უბრალოდ დააიგნორეთ ეს წერილი — "
                "თქვენი პაროლი არ შეიცვლება."
            ),
            footer=(
                f"ეს ავტომატური წერილია {APP_NAME}-დან. თქვენ ის მიიღეთ, რადგან ამ ანგარიშისთვის "
                "პაროლის აღდგენა მოითხოვეს."
            ),
        )
    return _Copy(
        subject=f"Reset your password — {APP_NAME}",
        preheader="Use the link inside to choose a new password.",
        heading="Reset your password",
        greeting=f"Hi {name},",
        intro=(
            "We received a request to reset the password for your account. "
            "Click the button below to choose a new one."
        ),
        button="Choose a new password",
        expiry=f"This link expires in {duration} and can be used once.",
        fallback="Button not working? Copy and paste this link into your browser:",
        ignore=(
            "If you didn't ask to reset your password, you can safely ignore this email. "
            "Your password will not change."
        ),
        footer=(
            f"This is an automated message from {APP_NAME}. You received it because a "
            "password reset was requested for this account."
        ),
    )


def _text_body(copy: _Copy, url: str) -> str:
    return (
        f"{copy.heading}\n"
        f"{'=' * len(copy.heading)}\n\n"
        f"{copy.greeting}\n\n"
        f"{copy.intro}\n\n"
        f"{copy.button}:\n{url}\n\n"
        f"{copy.expiry}\n\n"
        f"{copy.ignore}\n\n"
        f"--\n{copy.footer}\n"
    )


def _html_body(copy: _Copy, url: str, language: UiLanguage) -> str:
    e = html.escape
    href = e(url, quote=True)
    lang = "ka" if language is UiLanguage.KA else "en"
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>{e(copy.subject)}</title>
</head>
<body style="margin:0;padding:0;background:{_PAGE};">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{e(copy.preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" \
style="background:{_PAGE};">
<tr><td align="center" style="padding:32px 16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" \
style="max-width:560px;background:#ffffff;border:1px solid {_BORDER};border-radius:16px;\
overflow:hidden;font-family:{_FONT};">
<tr><td style="background:{_BRAND};padding:20px 32px;">
<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
<td style="width:32px;height:32px;background:{_BRAND_DARK};border-radius:8px;text-align:center;\
vertical-align:middle;color:#ffffff;font-size:16px;font-weight:700;font-family:{_FONT};">AI</td>
<td style="padding-left:12px;color:#ffffff;font-size:17px;font-weight:600;\
font-family:{_FONT};">{e(APP_NAME)}</td>
</tr></table>
</td></tr>
<tr><td style="padding:32px 32px 8px;">
<h1 style="margin:0 0 16px;font-size:22px;line-height:1.3;color:{_TEXT};font-weight:700;\
font-family:{_FONT};">{e(copy.heading)}</h1>
<p style="margin:0 0 12px;font-size:15px;line-height:1.6;color:{_TEXT};">{e(copy.greeting)}</p>
<p style="margin:0 0 24px;font-size:15px;line-height:1.6;color:{_TEXT};">{e(copy.intro)}</p>
<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 16px;">
<tr><td style="border-radius:999px;background:{_BRAND};">
<a href="{href}" target="_blank" style="display:inline-block;padding:13px 28px;font-size:15px;\
font-weight:600;color:#ffffff;text-decoration:none;border-radius:999px;\
font-family:{_FONT};">{e(copy.button)}</a>
</td></tr></table>
<p style="margin:0 0 24px;font-size:13px;line-height:1.5;color:{_MUTED};">{e(copy.expiry)}</p>
<p style="margin:0 0 6px;font-size:13px;line-height:1.5;color:{_MUTED};">{e(copy.fallback)}</p>
<p style="margin:0 0 24px;font-size:13px;line-height:1.5;word-break:break-all;">\
<a href="{href}" target="_blank" style="color:{_BRAND};">{href}</a></p>
<p style="margin:0 0 24px;padding:12px 16px;background:{_PAGE};border-radius:10px;font-size:13px;\
line-height:1.5;color:{_MUTED};">{e(copy.ignore)}</p>
</td></tr>
<tr><td style="padding:16px 32px 24px;border-top:1px solid {_BORDER};font-size:12px;\
line-height:1.5;color:{_MUTED};">{e(copy.footer)}</td></tr>
</table>
</td></tr>
</table>
</body>
</html>
"""


def _render(copy: _Copy, url: str, language: UiLanguage) -> VerificationEmailContent:
    return VerificationEmailContent(
        subject=copy.subject,
        text_body=_text_body(copy, url),
        html_body=_html_body(copy, url, language),
    )


def verification_email(
    *, language: UiLanguage, display_name: str, verify_url: str, expires_hours: int = 24
) -> VerificationEmailContent:
    copy = _verification_copy(language, display_name, expires_hours)
    return _render(copy, verify_url, language)


def password_reset_email(
    *, language: UiLanguage, display_name: str, reset_url: str, expires_hours: int = 24
) -> VerificationEmailContent:
    copy = _reset_copy(language, display_name, expires_hours)
    return _render(copy, reset_url, language)
