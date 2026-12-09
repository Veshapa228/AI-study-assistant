"""Tests for text chunking, including Georgian text (NFR-LANG-1) and page ranges (FR-CHAT-2)."""

import pytest

from app.documents.chunking import chunk_sections
from app.documents.types import ExtractedSection

GEORGIAN_SAMPLE = (
    "გამარჯობა! ეს არის სატესტო ტექსტი. "
    "უნივერსიტეტის ლექციის შინაარსი უნდა დაიყოს ნაწილებად "
    "ძიებისა და ციტირებისთვის."
)


def _section(text: str, page_number: int | None = None) -> ExtractedSection:
    return ExtractedSection(text=text, page_number=page_number)


def test_georgian_text_is_split_without_breaking_words() -> None:
    chunks = chunk_sections([_section(GEORGIAN_SAMPLE)], chunk_size=40, chunk_overlap=10)

    assert len(chunks) >= 3
    source_words = set(GEORGIAN_SAMPLE.split())
    for chunk in chunks:
        assert len(chunk.content) <= 40
        assert set(chunk.content.split()) <= source_words
    covered = {word for chunk in chunks for word in chunk.content.split()}
    assert covered == source_words


def test_chunk_indexes_are_consecutive() -> None:
    chunks = chunk_sections([_section(GEORGIAN_SAMPLE)], chunk_size=40, chunk_overlap=10)

    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))


def test_consecutive_chunks_overlap() -> None:
    text = " ".join(f"word{number}" for number in range(60))

    chunks = chunk_sections([_section(text)], chunk_size=60, chunk_overlap=20)

    for previous, current in zip(chunks, chunks[1:], strict=False):
        assert current.content.split()[0] in previous.content.split()


def test_chunks_prefer_paragraph_breaks() -> None:
    text = "First paragraph is here.\n\nSecond paragraph follows it."

    chunks = chunk_sections([_section(text)], chunk_size=40, chunk_overlap=0)

    assert chunks[0].content == "First paragraph is here."


def test_page_ranges_follow_the_source_pages() -> None:
    sections = [_section("Alpha beta gamma.", 1), _section("Delta epsilon zeta.", 2)]

    single = chunk_sections(sections, chunk_size=1000, chunk_overlap=0)
    split = chunk_sections(sections, chunk_size=20, chunk_overlap=0)

    assert [(chunk.page_start, chunk.page_end) for chunk in single] == [(1, 2)]
    assert [(chunk.page_start, chunk.page_end) for chunk in split] == [(1, 1), (2, 2)]


def test_text_without_spaces_is_still_fully_chunked() -> None:
    text = "x" * 250

    chunks = chunk_sections([_section(text)], chunk_size=100, chunk_overlap=10)

    assert all(len(chunk.content) <= 100 for chunk in chunks)
    assert chunks[-1].content.endswith("x")
    assert sum(len(chunk.content) for chunk in chunks) >= len(text)


def test_empty_sections_yield_no_chunks() -> None:
    assert chunk_sections([], chunk_size=100, chunk_overlap=0) == []
    assert chunk_sections([_section("")], chunk_size=100, chunk_overlap=0) == []


@pytest.mark.parametrize(
    ("chunk_size", "chunk_overlap"),
    [(0, 0), (100, 100), (50, -1)],
)
def test_invalid_chunk_parameters_raise(chunk_size: int, chunk_overlap: int) -> None:
    with pytest.raises(ValueError):
        chunk_sections([_section("text")], chunk_size=chunk_size, chunk_overlap=chunk_overlap)
