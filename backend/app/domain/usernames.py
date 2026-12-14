"""Rules for public usernames (used at sign-up and on the Friends page)."""

from __future__ import annotations

import re

from app.domain.exceptions import ValidationError
from app.domain.word_filter import ensure_clean

USERNAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,29}$")
RESERVED_USERNAMES = frozenset(
    {
        "admin",
        "administrator",
        "moderator",
        "root",
        "studymint",
        "gilu",
        "support",
        "system",
        "staff",
    }
)


def normalize_username(raw: str) -> str:
    """Lowercase, drop a leading @ and check the allowed format."""
    username = raw.strip().lstrip("@").lower()
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValidationError(
            "Usernames are 3–30 characters: letters, numbers and underscores, "
            "starting with a letter.",
            details={"field": "username", "reason": "username_format"},
        )
    if username in RESERVED_USERNAMES:
        raise ValidationError(
            "That username is reserved.",
            details={"field": "username", "reason": "username_reserved"},
        )
    ensure_clean(username.replace("_", " "), field="username")
    return username


def username_base(display_name: str, email: str = "") -> str:
    """A valid starting point for a generated username (before checking it is free).

    Tries the display name, then the part of the email before the @; names written in
    other alphabets (for example Georgian) fall back to ``student``.
    """
    for source in (display_name, email.split("@", 1)[0]):
        slug = re.sub(r"[^a-z0-9]+", "_", source.lower()).strip("_")
        slug = re.sub(r"^[^a-z]+", "", slug)[:24].rstrip("_")
        if len(slug) >= 3 and slug not in RESERVED_USERNAMES:
            return slug
    return "student"
