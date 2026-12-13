"""In-process sliding-window rate limiter for auth abuse controls.

Suitable for a single app process (demo / one uvicorn worker). Multi-worker
deployments should also rate-limit at the reverse proxy.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import Request

from app.domain.exceptions import RateLimitError

AUTH_RATE_LIMITED = "Too many requests. Please try again later."


class InMemoryRateLimiter:
    """Thread-safe sliding-window counter keyed by arbitrary strings.

    Keys are client addresses and e-mail addresses, so an attacker can create new keys at will.
    Empty buckets are deleted and the whole table is swept periodically, so memory stays
    proportional to the keys active within the longest window instead of growing forever.
    """

    #: Sweep every N hits; cheap relative to the work each request already does.
    SWEEP_EVERY = 1024

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}
        self._windows: dict[str, int] = {}
        self._since_sweep = 0

    def hit(self, key: str, *, limit: int, window_seconds: int) -> int | None:
        """Record one attempt.

        Returns ``None`` when allowed, or ``retry_after_seconds`` when limited.
        """
        if limit < 1 or window_seconds < 1:
            return None
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            self._since_sweep += 1
            if self._since_sweep >= self.SWEEP_EVERY:
                self._sweep(now)
            bucket = self._hits.get(key)
            if bucket is None:
                bucket = self._hits[key] = deque()
            self._windows[key] = window_seconds
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                return retry_after
            bucket.append(now)
            return None

    def _sweep(self, now: float) -> None:
        """Drop buckets whose newest hit is older than their window (caller holds the lock)."""
        self._since_sweep = 0
        expired = [
            key
            for key, bucket in self._hits.items()
            if not bucket or bucket[-1] <= now - self._windows.get(key, 0)
        ]
        for key in expired:
            del self._hits[key]
            self._windows.pop(key, None)

    def __len__(self) -> int:
        """Number of tracked keys (used by tests to check memory stays bounded)."""
        with self._lock:
            return len(self._hits)

    def clear(self) -> None:
        """Drop all buckets (tests only)."""
        with self._lock:
            self._hits.clear()
            self._windows.clear()
            self._since_sweep = 0


def client_ip(request: Request, *, trust_proxy_headers: bool) -> str:
    """Best-effort client address for abuse throttles."""
    if trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            first = forwarded.split(",", 1)[0].strip()
            if first:
                return first
    if request.client is not None and request.client.host:
        return request.client.host
    return "unknown"


def enforce_rate_limit(
    limiter: InMemoryRateLimiter,
    *,
    key: str,
    limit: int,
    window_seconds: int,
    message: str = AUTH_RATE_LIMITED,
) -> None:
    """Raise ``RateLimitError`` when the key exceeds the allowed hit rate."""
    retry_after = limiter.hit(key, limit=limit, window_seconds=window_seconds)
    if retry_after is not None:
        raise RateLimitError(message, details={"retry_after_seconds": retry_after})
