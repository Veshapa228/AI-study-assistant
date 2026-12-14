"""Text extraction from supported document formats, one section per page or slide."""

from __future__ import annotations

import io
import logging
from collections.abc import Callable, Iterable, Iterator

from docx import Document
from docx.table import Table
from pptx import Presentation
from pptx.shapes.autoshape import Shape
from pptx.shapes.base import BaseShape
from pptx.shapes.graphfrm import GraphicFrame
from pptx.shapes.group import GroupShape
from pypdf import PasswordType, PdfReader

from app.documents.omml import paragraph_text
from app.documents.preprocessing import preprocess_text
from app.documents.types import DocumentFormat, ExtractedDocument, ExtractedSection
from app.domain.exceptions import EmptyDocumentError, UnreadableDocumentError

logger = logging.getLogger(__name__)

_UNREADABLE_MESSAGE = "This file could not be read. It may be damaged; try saving it again."


def extract_sections(data: bytes, document_format: DocumentFormat) -> list[ExtractedSection]:
    """Return only the sections of :func:`extract_document`."""
    return extract_document(data, document_format).sections


def extract_document(data: bytes, document_format: DocumentFormat) -> ExtractedDocument:
    """Extract cleaned text from a validated upload (FR-DOC-4).

    Returns one section per PDF page or PPTX slide (numbered from 1, for citations) and a single
    unnumbered section for DOCX files. Pages without text are omitted from the sections but
    still counted in ``page_count``.

    Raises:
        UnreadableDocumentError: The file is damaged or password-protected.
        EmptyDocumentError: The file contains no extractable text (e.g. a scanned document).
    """
    extractor = _EXTRACTORS[document_format]
    try:
        raw_sections = extractor(data)
    except UnreadableDocumentError:
        raise
    except Exception as exc:
        # Uploaded files are untrusted, and the parsers raise many different exception types
        # on malformed input. Only the type is logged: messages can contain file contents.
        logger.warning("Text extraction failed: %s", type(exc).__name__)
        raise UnreadableDocumentError(_UNREADABLE_MESSAGE) from exc

    sections = [
        ExtractedSection(text=cleaned, page_number=section.page_number)
        for section in raw_sections
        if (cleaned := preprocess_text(section.text))
    ]
    if not sections:
        raise EmptyDocumentError(
            "No extractable text was found in this file. "
            "Scanned or image-only documents are not supported.",
        )
    unpaged = (DocumentFormat.DOCX, DocumentFormat.MD)
    page_count = None if document_format in unpaged else len(raw_sections)
    return ExtractedDocument(sections=sections, page_count=page_count)


def _extract_pdf(data: bytes) -> list[ExtractedSection]:
    reader = PdfReader(io.BytesIO(data))
    # Many PDFs are encrypted only to restrict printing or copying and open with an empty password.
    if reader.is_encrypted and reader.decrypt("") == PasswordType.NOT_DECRYPTED:
        raise UnreadableDocumentError(
            "This PDF is password-protected. Remove the password and upload it again.",
        )
    return [
        ExtractedSection(text=page.extract_text() or "", page_number=number)
        for number, page in enumerate(reader.pages, start=1)
    ]


def _extract_docx(data: bytes) -> list[ExtractedSection]:
    document = Document(io.BytesIO(data))
    blocks: list[str] = []
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            blocks.extend(
                _table_rows(
                    "\n".join(paragraph_text(p._p) for p in cell.paragraphs) for cell in row.cells
                )
                for row in block.rows
            )
        else:
            # paragraph.text would drop equations; paragraph_text keeps them as LaTeX.
            blocks.append(paragraph_text(block._p))
    return [ExtractedSection(text="\n\n".join(blocks), page_number=None)]


def _extract_pptx(data: bytes) -> list[ExtractedSection]:
    presentation = Presentation(io.BytesIO(data))
    return [
        ExtractedSection(text="\n".join(_shape_texts(slide.shapes)), page_number=number)
        for number, slide in enumerate(presentation.slides, start=1)
    ]


def _shape_texts(shapes: Iterable[BaseShape]) -> Iterator[str]:
    for shape in shapes:
        if isinstance(shape, GroupShape):
            yield from _shape_texts(shape.shapes)
        elif isinstance(shape, GraphicFrame) and shape.has_table:
            for row in shape.table.rows:
                yield _table_rows(cell.text for cell in row.cells)
        elif isinstance(shape, Shape) and shape.has_text_frame:
            yield shape.text_frame.text


def _table_rows(cells: Iterable[str]) -> str:
    return " | ".join(cell.strip() for cell in cells if cell.strip())


def _extract_markdown(data: bytes) -> list[ExtractedSection]:
    # Text GiLu wrote itself: UTF-8 without NUL bytes, otherwise the file is damaged.
    if b"\x00" in data:
        raise ValueError("binary data in a text document")
    return [ExtractedSection(text=data.decode("utf-8"), page_number=None)]


_EXTRACTORS: dict[DocumentFormat, Callable[[bytes], list[ExtractedSection]]] = {
    DocumentFormat.PDF: _extract_pdf,
    DocumentFormat.DOCX: _extract_docx,
    DocumentFormat.PPTX: _extract_pptx,
    DocumentFormat.MD: _extract_markdown,
}
