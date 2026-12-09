"""Unit tests for opaque token helpers."""

from app.security.tokens import generate_token, hash_token


def test_generate_token_is_url_safe_and_unique() -> None:
    first = generate_token()
    second = generate_token()
    assert first != second
    assert len(first) >= 40
    assert "/" not in first
    assert "+" not in first


def test_hash_token_is_stable_sha256_hex() -> None:
    raw = "example-raw-token-value"
    digest = hash_token(raw)
    assert digest == hash_token(raw)
    assert len(digest) == 64
    assert digest != raw
    assert digest != hash_token("other-token")
