"""Password hashing with Argon2id (ADR 0002, FR-AUTH-1).

Never log passwords or hashes. The hash string includes the algorithm parameters, so a future
parameter change can detect outdated hashes via ``needs_rehash``.
"""

from __future__ import annotations

import re

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.domain.exceptions import ValidationError

# Library defaults: Argon2id, time_cost=3, memory_cost=65536 KiB, parallelism=4.
_HASHER = PasswordHasher()

# Precomputed once at import so login can burn the same verify cost when no user exists.
DUMMY_PASSWORD_HASH = _HASHER.hash("__timing-equalization-dummy-not-a-real-password__")

MIN_PASSWORD_LENGTH = 12

# Small deny-list of common long passwords (SEC-09). Not a substitute for a breach database.
_COMMON_PASSWORDS = frozenset(
    {
        "passwordpassword",
        "123456789012",
        "1234567890123",
        "qwertyuiopas",
        "abcdefghijklmnopqrstuv",
        "letmeinletmein",
        "welcomewelcome",
        "iloveyou1234",
        "adminadmin12",
        "correcthorsebatterystaple",
    }
)


def validate_password_strength(password: str, *, min_length: int = MIN_PASSWORD_LENGTH) -> None:
    """Reject passwords that do not meet the policy (FR-AUTH-1, SEC-09)."""
    if len(password) < min_length:
        raise ValidationError(
            f"Password must be at least {min_length} characters.",
            details={"field": "password", "min_length": min_length},
        )
    if password.casefold() in _COMMON_PASSWORDS:
        raise ValidationError(
            "This password is too common. Choose a different one.",
            details={"field": "password"},
        )
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise ValidationError(
            "Password must include at least one letter and one number.",
            details={"field": "password"},
        )


def hash_password(password: str) -> str:
    """Return an Argon2id hash of ``password``."""
    return _HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Return ``True`` if ``password`` matches ``password_hash``."""
    try:
        return _HASHER.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """Return ``True`` if the hash should be refreshed with current parameters."""
    return _HASHER.check_needs_rehash(password_hash)
