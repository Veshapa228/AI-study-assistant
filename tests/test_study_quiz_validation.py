"""Validation of model-generated quiz items."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.application.study_tools import OPTION_MAX_LENGTH, OPTIONS_MAX, StudyToolsService
from app.domain.exceptions import ValidationError


def _validate(items: list[Any]) -> list[dict[str, Any]]:
    # The validator only uses its arguments; no database or clients are needed.
    service = StudyToolsService.__new__(StudyToolsService)
    return service._validate_quiz_items(items, [uuid.uuid4()], expected=10)


def _mcq(options: list[str], correct: str) -> dict[str, Any]:
    return {
        "question_type": "mcq",
        "question_text": "Which one?",
        "options": options,
        "correct_answer": correct,
    }


def test_question_whose_answer_would_be_cut_off_is_dropped() -> None:
    options = [f"Option {n}" for n in range(1, OPTIONS_MAX + 2)]
    kept = _mcq(options, "Option 2")
    lost = _mcq(options, options[-1])  # beyond the option limit
    result = _validate([lost, kept])
    assert len(result) == 1
    assert result[0]["correct_answer"] == "Option 2"
    assert len(result[0]["options"]) == OPTIONS_MAX
    assert result[0]["correct_answer"] in result[0]["options"]


def test_long_answer_matches_its_truncated_option() -> None:
    long_answer = "x" * (OPTION_MAX_LENGTH + 50)
    result = _validate([_mcq([long_answer, "short"], long_answer)])
    assert result[0]["correct_answer"] == "x" * OPTION_MAX_LENGTH
    assert result[0]["correct_answer"] in result[0]["options"]


def test_duplicate_options_are_removed() -> None:
    result = _validate([_mcq(["Yes", "Yes", "No"], "Yes")])
    assert result[0]["options"] == ["Yes", "No"]


def test_true_false_answer_is_case_insensitive() -> None:
    item = {
        "question_type": "tf",
        "question_text": "The sky is blue.",
        "options": ["true", "false"],
        "correct_answer": "true",
    }
    result = _validate([item])
    assert result[0]["options"] == ["True", "False"]
    assert result[0]["correct_answer"] == "True"


def test_georgian_true_false_uses_georgian_labels() -> None:
    service = StudyToolsService.__new__(StudyToolsService)
    item = {
        "question_type": "tf",
        "question_text": "ცა ლურჯია.",
        "options": ["მართალია", "მცდარია"],
        "correct_answer": "მცდარი",
    }
    result = service._validate_quiz_items(
        [item, {**item, "correct_answer": "True"}],
        [uuid.uuid4()],
        expected=10,
        language_hint="Georgian",
    )
    assert [row["options"] for row in result] == [["მართალია", "მცდარია"]] * 2
    assert [row["correct_answer"] for row in result] == ["მცდარია", "მართალია"]


def test_english_true_false_accepts_a_georgian_answer() -> None:
    item = {
        "question_type": "tf",
        "question_text": "The sky is blue.",
        "options": ["True", "False"],
        "correct_answer": "მართალია",
    }
    result = _validate([item])
    assert result[0]["correct_answer"] == "True"


def _parse(raw: str) -> list[Any]:
    service = StudyToolsService.__new__(StudyToolsService)
    return service._parse_json_array(raw)


def test_answer_cut_off_mid_card_keeps_the_whole_cards() -> None:
    raw = (
        '```json\n[{"front": "Euler step", "back": "$y_{n+1} = y_n + h f(x_n, y_n)$"},\n'
        ' {"front": "Error order", "back": "Local $O(h^2)$"},\n {"front": "Newton\'s me'
    )
    assert [card["front"] for card in _parse(raw)] == ["Euler step", "Error order"]


def test_answer_with_no_whole_card_is_still_an_error() -> None:
    with pytest.raises(ValidationError):
        _parse('[{"front": "Newton\'s me')
