"""In-process sliding-window rate limiter for auth abuse controls.

Suitable for a single app process (demo / one uvicorn worker). Multi-worker
deployments should also rate-limit at the reverse proxy.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from app.domain.exceptions import RateLimitError

AUTH_RATE_LIMITED = "Too many requests. Please try again later."


class InMemoryRateLimiter:
    """Thread-safe sliding-window counter keyed by arbitrary strings."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, *, limit: int, window_seconds: int) -> int | None:
        """Record one attempt.

        Returns ``None`` when allowed, or ``retry_after_seconds`` when limited.
        """
        if limit < 1 or window_seconds < 1:
            return None
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if not bucket and key in self._hits:
                # Drop empty buckets so unique-IP abuse cannot grow memory forever.
                del self._hits[key]
                bucket = self._hits[key]
            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                return retry_after
            bucket.append(now)
            return None

    def clear(self) -> None:
        """Drop all buckets (tests only)."""
        with self._lock:
            self._hits.clear()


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
