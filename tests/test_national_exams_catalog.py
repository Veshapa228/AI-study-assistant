"""The national exams list: two years, unique ids, links only to naec.ge."""

from __future__ import annotations

from collections import Counter

from app.application.national_exams import PAST_EXAMS, SUBJECTS, file_url


def test_catalog_has_the_last_two_years_and_unique_ids() -> None:
    assert {exam.year for exam in PAST_EXAMS} == {2025, 2026}
    ids = Counter(exam.id for exam in PAST_EXAMS)
    assert [exam_id for exam_id, count in ids.items() if count > 1] == []
    assert {exam.subject for exam in PAST_EXAMS} <= set(SUBJECTS)


def test_every_file_is_a_naec_link() -> None:
    for exam in PAST_EXAMS:
        assert exam.test.endswith(".pdf")
        for path in (exam.test, exam.key, exam.audio):
            if path:
                assert file_url(path).startswith("https://naec.ge/uploads/postData/")
                assert " " not in file_url(path)
