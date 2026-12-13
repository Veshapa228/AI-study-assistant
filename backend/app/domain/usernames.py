"""Rules for public usernames (used at sign-up and on the Friends page)."""

from __future__ import annotations

import re

from app.domain.exceptions import ValidationError

USERNAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,29}$")
RESERVED_USERNAMES = frozenset(
    {"admin", "administrator", "moderator", "root", "studymint", "support", "system", "staff"}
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
    return username
