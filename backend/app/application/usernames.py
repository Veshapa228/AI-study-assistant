"""Picking a free username for an account that did not choose one."""

from __future__ import annotations

import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data.models.user import User
from app.domain.usernames import username_base


def is_username_taken(session: Session, username: str) -> bool:
    return session.scalar(select(User.id).where(User.username == username)) is not None


def pick_free_username(session: Session, display_name: str, email: str = "") -> str:
    """The base name if it is free, otherwise the base with a short number added."""
    base = username_base(display_name, email)
    if not is_username_taken(session, base):
        return base
    for _ in range(20):
        candidate = f"{base[:24]}_{secrets.randbelow(10_000):04d}"
        if not is_username_taken(session, candidate):
            return candidate
    return f"{base[:20]}_{secrets.token_hex(4)}"  # practically never reached
