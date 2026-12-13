"""Unit tests for the in-memory auth rate limiter."""

import pytest

from app.domain.exceptions import RateLimitError
from app.security.rate_limit import InMemoryRateLimiter, enforce_rate_limit


def test_limiter_allows_under_limit_then_blocks() -> None:
    limiter = InMemoryRateLimiter()
    assert limiter.hit("k", limit=2, window_seconds=60) is None
    assert limiter.hit("k", limit=2, window_seconds=60) is None
    retry = limiter.hit("k", limit=2, window_seconds=60)
    assert retry is not None
    assert retry >= 1


def test_enforce_rate_limit_raises_with_retry_after() -> None:
    limiter = InMemoryRateLimiter()
    enforce_rate_limit(limiter, key="x", limit=1, window_seconds=60)
    try:
        enforce_rate_limit(limiter, key="x", limit=1, window_seconds=60)
        raise AssertionError("expected RateLimitError")
    except RateLimitError as exc:
        assert exc.code == "TOO_MANY_REQUESTS"
        assert isinstance(exc.details["retry_after_seconds"], int)


def test_expired_keys_are_swept_so_memory_stays_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every new IP/e-mail creates a key; old keys must not accumulate forever."""
    clock = [1000.0]
    monkeypatch.setattr("app.security.rate_limit.time.monotonic", lambda: clock[0])
    limiter = InMemoryRateLimiter()

    for index in range(InMemoryRateLimiter.SWEEP_EVERY - 1):
        limiter.hit(f"login:ip:10.0.{index // 256}.{index % 256}", limit=5, window_seconds=60)
    assert len(limiter) == InMemoryRateLimiter.SWEEP_EVERY - 1

    clock[0] += 61  # all windows have passed
    limiter.hit("login:ip:fresh", limit=5, window_seconds=60)

    assert len(limiter) == 1


def test_sweep_keeps_keys_that_are_still_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [1000.0]
    monkeypatch.setattr("app.security.rate_limit.time.monotonic", lambda: clock[0])
    limiter = InMemoryRateLimiter()
    for _ in range(3):
        limiter.hit("login:email:a@example.com", limit=3, window_seconds=600)

    clock[0] += 61
    for index in range(InMemoryRateLimiter.SWEEP_EVERY):
        limiter.hit(f"other:{index}", limit=5, window_seconds=60)

    assert limiter.hit("login:email:a@example.com", limit=3, window_seconds=600) is not None
