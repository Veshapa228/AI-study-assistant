"""Supported document formats, content sniffing, and shared document types."""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from enum import StrEnum


class DocumentFormat(StrEnum):
    """Formats accepted for upload (FR-DOC-1)."""

    PDF = "pdf"
    DOCX = "docx"
    PPTX = "pptx"
    # Text GiLu wrote itself, such as photos of pages read by the AI; never accepted as upload.
    MD = "md"


@dataclass(frozen=True, slots=True)
class ExtractedSection:
    """Text of one page (PDF) or slide (PPTX).

    Word files have no fixed pages, so their single section has ``page_number=None``.
    """

    text: str
    page_number: int | None


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    """Cleaned text sections plus the total number of pages or slides (``None`` for DOCX)."""

    sections: list[ExtractedSection]
    page_count: int | None


_PDF_SIGNATURE = b"%PDF-"
_ZIP_SIGNATURE = b"PK\x03\x04"
_OFFICE_CONTENT_TYPES = "[Content_Types].xml"
_OFFICE_MAIN_PARTS = {
    "word/document.xml": DocumentFormat.DOCX,
    "ppt/presentation.xml": DocumentFormat.PPTX,
}


def detect_document_format(data: bytes) -> DocumentFormat | None:
    """Identify the format from the file content, never from its name or extension (FR-DOC-2).

    Returns ``None`` for anything that is not a PDF, DOCX, or PPTX file, including renamed
    executables and ZIP archives that are not Office documents.
    """
    if data.startswith(_PDF_SIGNATURE):
        return DocumentFormat.PDF
    if not data.startswith(_ZIP_SIGNATURE):
        return None

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile:
        return None

    if _OFFICE_CONTENT_TYPES not in names:
        return None
    for part, document_format in _OFFICE_MAIN_PARTS.items():
        if part in names:
            return document_format
    return None
