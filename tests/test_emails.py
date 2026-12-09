"""Unit tests for email normalisation."""

from app.security.emails import normalize_email


def test_normalize_email_strips_and_lowercases() -> None:
    assert normalize_email("  User@Example.COM ") == "user@example.com"
