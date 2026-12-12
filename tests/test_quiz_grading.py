"""Unit tests for quiz answer normalization (FR-QUIZ-2)."""

from app.domain.quiz_grading import answers_match


def test_answers_match_trims_and_casefolds() -> None:
    assert answers_match("  Atp  ", "ATP") is True
    assert answers_match("mitochondria", "Mitochondria") is True
    assert answers_match("true", "True") is True


def test_answers_match_rejects_different_answers() -> None:
    assert answers_match("ATP", "NADH") is False
    assert answers_match("", "ATP") is False
