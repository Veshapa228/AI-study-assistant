"""Quiz answer comparison helpers (FR-QUIZ-2)."""

from __future__ import annotations


def answers_match(given: str, correct: str) -> bool:
    """Return True when answers match after trim + Unicode case-fold."""
    return given.strip().casefold() == correct.strip().casefold()
