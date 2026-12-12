"""Study streak counting (FR-PROG-1)."""

from collections.abc import Iterator
from datetime import date, timedelta

from app.application.progress import count_streak

TODAY = date(2026, 12, 13)


def days_ago(*offsets: int) -> list[date]:
    return [TODAY - timedelta(days=offset) for offset in offsets]


def test_no_activity_is_zero() -> None:
    assert count_streak([], today=TODAY) == 0


def test_consecutive_days_ending_today() -> None:
    assert count_streak(days_ago(0, 1, 2, 3), today=TODAY) == 4


def test_streak_stays_alive_until_today_is_over() -> None:
    """Studied yesterday and the day before, not yet today: the streak is still 2."""
    assert count_streak(days_ago(1, 2), today=TODAY) == 2


def test_missing_yesterday_and_today_resets_to_zero() -> None:
    assert count_streak(days_ago(2, 3, 4), today=TODAY) == 0


def test_counting_stops_at_the_first_gap() -> None:
    assert count_streak(days_ago(0, 1, 3, 4, 5), today=TODAY) == 2


def test_older_days_are_not_read_after_the_gap() -> None:
    """The database cursor is consumed lazily: nothing past the gap is fetched."""
    consumed: list[date] = []

    def newest_first() -> Iterator[date]:
        for day in days_ago(0, 1, 5, 6, 7, 8):
            consumed.append(day)
            yield day

    assert count_streak(newest_first(), today=TODAY) == 2
    assert len(consumed) == 3


def test_future_days_from_clock_skew_are_ignored() -> None:
    assert count_streak([TODAY + timedelta(days=1), *days_ago(0, 1)], today=TODAY) == 2
