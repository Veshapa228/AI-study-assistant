"""Validation of model-generated quiz items and provider token usage."""

from __future__ import annotations

import uuid
from typing import Any

from app.ai.chat import ChatMessage, TokenCounts, estimate_tokens
from app.ai.openai_chat import _token_counts
from app.application.study_tools import OPTION_MAX_LENGTH, OPTIONS_MAX, StudyToolsService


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


def test_provider_usage_is_parsed() -> None:
    assert _token_counts({"prompt_tokens": 120, "completion_tokens": 45}) == TokenCounts(120, 45)
    assert _token_counts(None) is None
    assert _token_counts({"prompt_tokens": "many"}) is None


def test_estimate_is_only_a_fallback() -> None:
    counts = estimate_tokens([ChatMessage(role="user", content="two words")], "one")
    assert counts == TokenCounts(input_tokens=2, output_tokens=1)
