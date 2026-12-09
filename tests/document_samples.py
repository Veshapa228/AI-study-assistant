"""Builders for small, valid PDF, DOCX, and PPTX files used by the document tests."""

import io

from docx import Document
from pptx import Presentation
from pptx.util import Inches

_PPTX_TITLE_ONLY_LAYOUT = 5
_PPTX_BLANK_LAYOUT = 6


def build_pdf(*page_texts: str) -> bytes:
    """Return a PDF with one page per text (ASCII only: the built-in Helvetica font)."""
    page_ids = [4 + 2 * index for index in range(len(page_texts))]
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_texts)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for page_id, text in zip(page_ids, page_texts, strict=True):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>".encode()
        )
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
        objects.append(b"<< /Length %d >>\nstream\n%b\nendstream" % (len(stream), stream))

    output = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += b"%d 0 obj\n%b\nendobj\n" % (number, body)
    xref_offset = len(output)
    output += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        output += b"%010d 00000 n \n" % offset
    output += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref_offset,
    )
    return bytes(output)


def build_docx(*paragraphs: str, table: list[list[str]] | None = None) -> bytes:
    """Return a Word document with the given paragraphs, optionally followed by a table."""
    document = Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    if table:
        word_table = document.add_table(rows=len(table), cols=len(table[0]))
        for row, values in zip(word_table.rows, table, strict=True):
            for cell, value in zip(row.cells, values, strict=True):
                cell.text = value
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_pptx(*slide_titles: str | None, table: list[list[str]] | None = None) -> bytes:
    """Return a presentation with one slide per title; ``None`` adds a slide without text.

    ``table`` is added to the last slide.
    """
    presentation = Presentation()
    slide = None
    for title in slide_titles:
        if title is None:
            slide = presentation.slides.add_slide(presentation.slide_layouts[_PPTX_BLANK_LAYOUT])
            continue
        slide = presentation.slides.add_slide(presentation.slide_layouts[_PPTX_TITLE_ONLY_LAYOUT])
        title_shape = slide.shapes.title
        assert title_shape is not None
        title_shape.text = title
    if table and slide is not None:
        shape = slide.shapes.add_table(
            len(table), len(table[0]), Inches(1), Inches(2), Inches(6), Inches(2)
        )
        for row_index, values in enumerate(table):
            for column_index, value in enumerate(values):
                shape.table.cell(row_index, column_index).text = value
    buffer = io.BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()
