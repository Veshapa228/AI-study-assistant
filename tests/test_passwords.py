"""Unit tests for Argon2 password hashing (ADR 0002, FR-AUTH-1)."""

import pytest

from app.domain.exceptions import ValidationError
from app.security.passwords import (
    MIN_PASSWORD_LENGTH,
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)


def test_hash_and_verify_round_trip() -> None:
    password = "correct-horse-battery"
    password_hash = hash_password(password)

    assert password_hash.startswith("$argon2id$")
    assert password not in password_hash
    assert verify_password(password_hash, password) is True
    assert verify_password(password_hash, "wrong-password!!") is False


def test_verify_rejects_garbage_hash() -> None:
    assert verify_password("not-a-valid-hash", "anything-long") is False


def test_needs_rehash_false_for_fresh_hash() -> None:
    password_hash = hash_password("fresh-password-ok")
    assert needs_rehash(password_hash) is False


def test_validate_password_strength_rejects_short() -> None:
    with pytest.raises(ValidationError) as exc_info:
        validate_password_strength("short")
    assert exc_info.value.details["min_length"] == MIN_PASSWORD_LENGTH


def test_validate_password_strength_accepts_minimum() -> None:
    validate_password_strength("a" * (MIN_PASSWORD_LENGTH - 1) + "1")


def test_validate_password_strength_rejects_common_and_letter_only() -> None:
    with pytest.raises(ValidationError):
        validate_password_strength("correcthorsebatterystaple")
    with pytest.raises(ValidationError):
        validate_password_strength("a" * MIN_PASSWORD_LENGTH)
