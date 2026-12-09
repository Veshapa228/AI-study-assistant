"""Tests for cleaning uploaded file names before they are stored for display."""

import pytest

from app.application.documents import FILENAME_MAX_LENGTH, clean_filename


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("lecture-01.pdf", "lecture-01.pdf"),
        ("ლექცია 1.docx", "ლექცია 1.docx"),
        ("C:\\Users\\student\\notes.pptx", "notes.pptx"),
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("bad\x00name\r\n.pdf", "badname.pdf"),
        ("  spaced.pdf  ", "spaced.pdf"),
    ],
)
def test_clean_filename(filename: str, expected: str) -> None:
    assert clean_filename(filename, fallback="document.pdf") == expected


@pytest.mark.parametrize("filename", [None, "", "   ", "folder/", "\x00\x01"])
def test_missing_names_use_the_fallback(filename: str | None) -> None:
    assert clean_filename(filename, fallback="document.pdf") == "document.pdf"


def test_long_names_are_shortened_but_keep_the_extension() -> None:
    cleaned = clean_filename("a" * 400 + ".docx", fallback="document.docx")

    assert len(cleaned) == FILENAME_MAX_LENGTH
    assert cleaned.endswith("a.docx")
