"""Normalize extracted text before chunking."""

from __future__ import annotations

import re

# PostgreSQL text columns reject NUL characters, and PDF extraction sometimes produces them
# along with other invisible control characters. Tab and newline are kept.
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_NEWLINE = re.compile(r"\n{3,}")
_MULTI_SPACE = re.compile(r"[ \t]{2,}")
_TRAILING_SPACE = re.compile(r"[ \t]+\n")


def preprocess_text(text: str) -> str:
    """Remove control characters and collapse excess whitespace, keeping paragraph breaks."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = _CONTROL_CHARACTERS.sub("", normalized)
    normalized = _MULTI_SPACE.sub(" ", normalized)
    normalized = _TRAILING_SPACE.sub("\n", normalized)
    normalized = _MULTI_NEWLINE.sub("\n\n", normalized)
    return normalized.strip()
