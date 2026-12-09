"""Opaque token generation and hashing for sessions and email links (ADR 0002).

Only the SHA-256 hash is stored. A database leak therefore does not yield usable tokens.
"""

import hashlib
import secrets

# 32 bytes → 256 bits of entropy; url-safe so tokens fit in cookies and email links.
_TOKEN_BYTES = 32


def generate_token() -> str:
    """Return a new high-entropy url-safe token (raw value; send to the client once)."""
    return secrets.token_urlsafe(_TOKEN_BYTES)


def hash_token(raw_token: str) -> str:
    """Return the hex SHA-256 digest of ``raw_token`` for storage and lookup."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
