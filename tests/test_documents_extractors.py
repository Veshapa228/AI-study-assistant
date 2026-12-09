"""Tests for text extraction from PDF, DOCX, and PPTX files (FR-DOC-3, FR-DOC-4)."""

import io

import pytest
from pypdf import PdfReader, PdfWriter

from app.documents.extractors import extract_document, extract_sections
from app.documents.types import DocumentFormat, ExtractedSection
from app.domain.exceptions import EmptyDocumentError, UnreadableDocumentError
from tests.document_samples import build_docx, build_pdf, build_pptx


def _encrypt_pdf(data: bytes, *, user_password: str) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    writer.encrypt(user_password=user_password, owner_password="owner", algorithm="RC4-128")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_pdf_keeps_page_numbers() -> None:
    sections = extract_sections(build_pdf("First page", "Second page"), DocumentFormat.PDF)

    assert sections == [
        ExtractedSection(text="First page", page_number=1),
        ExtractedSection(text="Second page", page_number=2),
    ]


def test_pdf_with_only_restrictions_is_read() -> None:
    data = _encrypt_pdf(build_pdf("Restricted but readable"), user_password="")

    sections = extract_sections(data, DocumentFormat.PDF)

    assert sections[0].text == "Restricted but readable"


def test_password_protected_pdf_is_unreadable() -> None:
    data = _encrypt_pdf(build_pdf("Secret"), user_password="secret")

    with pytest.raises(UnreadableDocumentError, match="password"):
        extract_sections(data, DocumentFormat.PDF)


def test_docx_georgian_paragraphs_and_tables() -> None:
    data = build_docx(
        "პირველი აბზაცი",
        "მეორე აბზაცი",
        table=[["ტერმინი", "განმარტება"], ["ალგორითმი", "ნაბიჯების მიმდევრობა"]],
    )

    [section] = extract_sections(data, DocumentFormat.DOCX)

    assert section.page_number is None
    assert "პირველი აბზაცი" in section.text
    assert "მეორე აბზაცი" in section.text
    assert "ალგორითმი | ნაბიჯების მიმდევრობა" in section.text


def test_pptx_keeps_slide_numbers_and_skips_empty_slides() -> None:
    data = build_pptx("Introduction", None, "Summary", table=[["Term", "Meaning"]])

    sections = extract_sections(data, DocumentFormat.PPTX)

    assert [section.page_number for section in sections] == [1, 3]
    assert sections[0].text == "Introduction"
    assert "Summary" in sections[1].text
    assert "Term | Meaning" in sections[1].text


def test_page_count_includes_pages_without_text() -> None:
    pdf = extract_document(build_pdf("First", "", "Third"), DocumentFormat.PDF)
    pptx = extract_document(build_pptx("Intro", None), DocumentFormat.PPTX)
    docx = extract_document(build_docx("Text"), DocumentFormat.DOCX)

    assert (pdf.page_count, len(pdf.sections)) == (3, 2)
    assert (pptx.page_count, len(pptx.sections)) == (2, 1)
    assert docx.page_count is None


def test_empty_docx_raises_empty_document() -> None:
    with pytest.raises(EmptyDocumentError) as exc_info:
        extract_sections(build_docx(""), DocumentFormat.DOCX)

    assert exc_info.value.code == "EMPTY_DOCUMENT"


@pytest.mark.parametrize("document_format", list(DocumentFormat))
def test_damaged_files_are_unreadable(document_format: DocumentFormat) -> None:
    if document_format is DocumentFormat.PDF:
        damaged = b"%PDF-1.7 \x00\xff"
    else:
        damaged = b"PK\x03\x04" + b"\x00" * 100

    with pytest.raises(UnreadableDocumentError) as exc_info:
        extract_sections(damaged, document_format)

    assert exc_info.value.code == "UNREADABLE_DOCUMENT"
