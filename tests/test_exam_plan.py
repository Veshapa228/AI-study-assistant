"""Today's plan for an exam (rules only, no AI)."""

from __future__ import annotations

from app.application.exams import daily_plan, mock_interval_days


def kinds(**kwargs: object) -> list[str]:
    defaults: dict[str, object] = {
        "days_left": 20,
        "days_since_mock": None,
        "has_documents": True,
        "weak_topics": [],
        "unlearned_cards": 0,
    }
    defaults.update(kwargs)
    return [item.kind for item in daily_plan(**defaults)]  # type: ignore[arg-type]


def test_mock_exams_get_more_frequent_near_the_exam() -> None:
    assert mock_interval_days(60) == 7
    assert mock_interval_days(20) == 3
    assert mock_interval_days(5) == 1


def test_plan_suggests_a_mock_exam_when_due() -> None:
    assert kinds(days_since_mock=None)[0] == "mock_exam"
    assert "mock_exam" not in kinds(days_since_mock=1)
    assert "mock_exam" in kinds(days_left=5, days_since_mock=1)


def test_plan_covers_materials_weak_topics_cards_and_rest() -> None:
    plan = kinds(
        has_documents=False,
        days_since_mock=0,
        weak_topics=["Cells", "Enzymes", "DNA"],
        unlearned_cards=50,
    )
    assert plan == ["add_material", "weak_topic", "weak_topic", "flashcards"]
    assert kinds(days_left=1, days_since_mock=0)[-1] == "rest"
    assert kinds(days_since_mock=0) == ["on_track"]


def test_exam_day_and_after() -> None:
    assert kinds(days_left=0) == ["exam_today"]
    assert kinds(days_left=-3) == ["exam_over"]
