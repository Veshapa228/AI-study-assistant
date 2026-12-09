"""Split extracted document text into overlapping chunks for embedding and retrieval."""

from __future__ import annotations

import bisect
import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.documents.types import ExtractedSection

_SECTION_SEPARATOR = "\n\n"
# Preferred places to end a chunk, best first: paragraph, line, sentence, word.
_BREAKS = ("\n\n", "\n", ". ", "! ", "? ", " ")
_WHITESPACE = re.compile(r"\s")


@dataclass(frozen=True, slots=True)
class TextChunk:
    """One chunk of document text and the pages or slides it spans (for citations, FR-CHAT-2)."""

    chunk_index: int
    content: str
    page_start: int | None
    page_end: int | None


def chunk_sections(
    sections: Sequence[ExtractedSection],
    *,
    chunk_size: int,
    chunk_overlap: int,
) -> list[TextChunk]:
    """Split document sections into chunks of at most ``chunk_size`` characters.

    Chunks end at the best natural break (paragraph, line, sentence, then word) in the second half
    of the window, so words are only split when a word is longer than half a chunk. Consecutive
    chunks share about ``chunk_overlap`` characters, so a sentence cut at a boundary still appears
    whole in one of them. Chunks may span several pages; ``page_start`` and ``page_end`` record
    the range.
    """
    if chunk_size < 1:
        raise ValueError("chunk_size must be at least 1")
    if not 0 <= chunk_overlap < chunk_size:
        raise ValueError("chunk_overlap must be at least 0 and smaller than chunk_size")

    text, section_starts, page_numbers = _join_sections(sections)

    def page_at(offset: int) -> int | None:
        return page_numbers[bisect.bisect_right(section_starts, offset) - 1]

    chunks: list[TextChunk] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            end = _best_break(text, start, end)

        segment = text[start:end]
        content = segment.strip()
        if content:
            content_start = start + len(segment) - len(segment.lstrip())
            chunks.append(
                TextChunk(
                    chunk_index=len(chunks),
                    content=content,
                    page_start=page_at(content_start),
                    page_end=page_at(content_start + len(content) - 1),
                ),
            )
        if end >= len(text):
            break
        start = _word_start(text, max(end - chunk_overlap, start + 1), limit=end)

    return chunks


def _join_sections(
    sections: Sequence[ExtractedSection],
) -> tuple[str, list[int], list[int | None]]:
    parts: list[str] = []
    starts: list[int] = []
    page_numbers: list[int | None] = []
    offset = 0
    for section in sections:
        if not section.text:
            continue
        if parts:
            parts.append(_SECTION_SEPARATOR)
            offset += len(_SECTION_SEPARATOR)
        starts.append(offset)
        page_numbers.append(section.page_number)
        parts.append(section.text)
        offset += len(section.text)
    return "".join(parts), starts, page_numbers


def _best_break(text: str, start: int, end: int) -> int:
    earliest = start + (end - start) // 2
    for separator in _BREAKS:
        position = text.rfind(separator, earliest, end)
        if position != -1:
            return position + len(separator)
    return end


def _word_start(text: str, position: int, *, limit: int) -> int:
    if text[position - 1].isspace():
        return position
    match = _WHITESPACE.search(text, position, limit)
    return match.end() if match else position
