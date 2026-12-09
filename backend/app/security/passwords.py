"""Password hashing with Argon2id (ADR 0002, FR-AUTH-1).

Never log passwords or hashes. The hash string includes the algorithm parameters, so a future
parameter change can detect outdated hashes via ``needs_rehash``.
"""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.domain.exceptions import ValidationError

# Library defaults: Argon2id, time_cost=3, memory_cost=65536 KiB, parallelism=4.
_HASHER = PasswordHasher()

# Precomputed once at import so login can burn the same verify cost when no user exists.
DUMMY_PASSWORD_HASH = _HASHER.hash("__timing-equalization-dummy-not-a-real-password__")

MIN_PASSWORD_LENGTH = 12


def validate_password_strength(password: str, *, min_length: int = MIN_PASSWORD_LENGTH) -> None:
    """Reject passwords that do not meet the policy (FR-AUTH-1)."""
    if len(password) < min_length:
        raise ValidationError(
            f"Password must be at least {min_length} characters.",
            details={"field": "password", "min_length": min_length},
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
