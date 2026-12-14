"""Render a study note (Markdown) as a PDF file for download.

Supports the same Markdown as the web page (frontend/js/utils/markdown.js): headings, paragraphs,
bullet and numbered lists, fenced code blocks and inline **bold**, *italic* / _italic_ and
`code`. Text is drawn with Noto Sans, with fallbacks for Georgian and extended Latin, so notes in
either interface language come out readable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from fpdf import FPDF

FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
LOGO = Path(__file__).resolve().parents[2].parent / "frontend" / "assets" / "logo-mark.png"

BRAND = (13, 148, 108)  # GiLu green
INK = (24, 33, 30)
MUTED = (102, 112, 109)
RULE = (214, 224, 220)
CODE_BG = (240, 245, 243)

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^\s*[-*+]\s+(.*)$")
_NUMBERED = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")
_INLINE = re.compile(r"(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`|\*[^*\s][^*]*\*|_[^_\s][^_]*_)")


@dataclass(frozen=True, slots=True)
class PdfLabels:
    """Words printed around the note, in the reader's language."""

    subject: str
    created: str
    footer: str
    page: str


def _fonts_available() -> bool:
    return (FONT_DIR / "NotoSans-Regular.ttf").is_file()


class _NotePdf(FPDF):
    def __init__(self, footer_text: str, page_label: str) -> None:
        super().__init__(format="A4")
        self._footer_text = footer_text
        self._page_label = page_label

    def footer(self) -> None:
        self.set_y(-14)
        self.set_draw_color(*RULE)
        self.line(self.l_margin, self.get_y() - 2, self.w - self.r_margin, self.get_y() - 2)
        self.set_font("Body", size=8)
        self.set_text_color(*MUTED)
        self.cell(0, 6, self._footer_text, align="L")
        self.set_x(self.l_margin)
        self.cell(0, 6, f"{self._page_label} {self.page_no()}/{{nb}}", align="R")


def _register_fonts(pdf: FPDF) -> None:
    for family, prefix in (
        ("Body", "NotoSans"),
        ("Georgian", "NotoSansGeorgian"),
        ("LatinExt", "NotoSansLatinExt"),
    ):
        regular = FONT_DIR / f"{prefix}-Regular.ttf"
        bold = FONT_DIR / f"{prefix}-Bold.ttf"
        # There is no italic cut: italic text uses the upright font.
        pdf.add_font(family, "", regular)
        pdf.add_font(family, "I", regular)
        pdf.add_font(family, "B", bold)
        pdf.add_font(family, "BI", bold)
    pdf.add_font("Code", "", FONT_DIR / "SourceCodePro-Regular.ttf")
    pdf.set_fallback_fonts(["Georgian", "LatinExt"], exact_match=False)


def _runs(text: str) -> list[tuple[str, str]]:
    """Split a line into (style, text) runs: "" plain, "B" bold, "I" italic, "C" code."""
    runs: list[tuple[str, str]] = []
    for part in _INLINE.split(text):
        if not part:
            continue
        if (part.startswith("**") and part.endswith("**")) or (
            part.startswith("__") and part.endswith("__")
        ):
            runs.append(("B", part[2:-2]))
        elif part.startswith("`") and part.endswith("`") and len(part) > 1:
            runs.append(("C", part[1:-1]))
        elif len(part) > 2 and part[0] in "*_" and part[-1] == part[0]:
            runs.append(("I", part[1:-1]))
        else:
            runs.append(("", part))
    return runs


def _write_inline(pdf: FPDF, text: str, *, size: float, line_height: float) -> None:
    for style, run in _runs(text):
        if style == "C":
            pdf.set_font("Code", size=size - 1)
        else:
            pdf.set_font("Body", style=style, size=size)
        pdf.write(line_height, run)
    pdf.ln(line_height)


def _paragraph(pdf: FPDF, text: str, *, indent: float = 0.0) -> None:
    left = pdf.l_margin
    pdf.set_left_margin(left + indent)
    pdf.set_x(left + indent)
    pdf.set_text_color(*INK)
    _write_inline(pdf, text, size=10.5, line_height=5.6)
    pdf.set_left_margin(left)


def _list_item(pdf: FPDF, marker: str, text: str) -> None:
    left = pdf.l_margin
    pdf.set_text_color(*BRAND)
    pdf.set_font("Body", style="B", size=10.5)
    pdf.set_x(left + 2)
    pdf.cell(6, 5.6, marker)
    pdf.set_left_margin(left + 8)
    pdf.set_text_color(*INK)
    _write_inline(pdf, text, size=10.5, line_height=5.6)
    pdf.set_left_margin(left)
    pdf.ln(0.8)


def _heading(pdf: FPDF, level: int, text: str) -> None:
    size = {1: 16.0, 2: 14.0, 3: 12.0}.get(level, 11.0)
    pdf.ln(3 if level > 2 else 4)
    pdf.set_text_color(*(BRAND if level <= 2 else INK))
    pdf.set_font("Body", style="B", size=size)
    pdf.multi_cell(0, size * 0.5, text.replace("**", "").replace("`", ""))
    if level <= 2:
        y = pdf.get_y() + 0.6
        pdf.set_draw_color(*RULE)
        pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
        pdf.ln(2.2)
    else:
        pdf.ln(1)


def _code_block(pdf: FPDF, lines: list[str]) -> None:
    pdf.ln(1)
    pdf.set_fill_color(*CODE_BG)
    pdf.set_text_color(*INK)
    pdf.set_font("Code", size=9)
    pdf.multi_cell(0, 4.6, "\n".join(lines) or " ", fill=True, padding=(3, 3))
    pdf.ln(2)


def _body(pdf: FPDF, content: str, title: str) -> None:
    lines = content.replace("\r\n", "\n").split("\n")
    paragraph: list[str] = []
    skipped_title = False

    def flush() -> None:
        if paragraph:
            _paragraph(pdf, " ".join(part.strip() for part in paragraph))
            pdf.ln(2)
            paragraph.clear()

    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush()
            block: list[str] = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                block.append(lines[index])
                index += 1
            _code_block(pdf, block)
        elif not stripped:
            flush()
        elif heading := _HEADING.match(stripped):
            flush()
            text = heading.group(2).strip()
            # The note's own title is already printed at the top of the page.
            if not skipped_title and text.lower() == title.strip().lower():
                skipped_title = True
            else:
                _heading(pdf, len(heading.group(1)), text)
        elif bullet := _BULLET.match(line):
            flush()
            _list_item(pdf, "•", bullet.group(1))
        elif numbered := _NUMBERED.match(line):
            flush()
            _list_item(pdf, f"{numbered.group(1)}.", numbered.group(2))
        else:
            paragraph.append(stripped)
        index += 1
    flush()


def render_note_pdf(
    *,
    title: str,
    content: str,
    subject_name: str | None,
    created_at: datetime | None,
    author: str | None,
    labels: PdfLabels,
) -> bytes:
    """Return the note as PDF bytes."""
    if not _fonts_available():  # pragma: no cover - the fonts ship with the application
        raise RuntimeError("PDF fonts are missing; run scripts/build_pdf_fonts.py")
    pdf = _NotePdf(labels.footer, labels.page)
    pdf.set_title(title)
    if author:
        pdf.set_author(author)
    pdf.set_creator("GiLu")
    pdf.set_margins(20, 18, 20)
    pdf.set_auto_page_break(True, margin=20)
    _register_fonts(pdf)
    pdf.add_page()

    # Header: logo, brand and a thin green rule.
    if LOGO.is_file():
        pdf.image(str(LOGO), x=pdf.l_margin, y=15, h=9)
        pdf.set_xy(pdf.l_margin + 11, 16)
    pdf.set_font("Body", style="B", size=13)
    pdf.set_text_color(*BRAND)
    pdf.cell(0, 7, "GiLu")
    pdf.set_y(27)
    pdf.set_draw_color(*BRAND)
    pdf.set_line_width(0.6)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.set_line_width(0.2)
    pdf.ln(6)

    pdf.set_font("Body", style="B", size=20)
    pdf.set_text_color(*INK)
    pdf.multi_cell(0, 9, title)
    meta: list[str] = []
    if subject_name:
        meta.append(f"{labels.subject}: {subject_name}")
    if created_at is not None:
        meta.append(f"{labels.created}: {created_at:%Y-%m-%d}")
    if author:
        meta.append(author)
    if meta:
        pdf.ln(1)
        pdf.set_font("Body", size=9.5)
        pdf.set_text_color(*MUTED)
        pdf.multi_cell(0, 5, "  ·  ".join(meta))
    pdf.ln(4)

    _body(pdf, content, title)
    return bytes(pdf.output())


@lru_cache(maxsize=2)
def pdf_labels(language: str) -> PdfLabels:
    if language == "ka":
        return PdfLabels(
            subject="საგანი",
            created="შექმნილია",
            footer="შექმნილია GiLu-ში · gilu.duckdns.org",
            page="გვერდი",
        )
    return PdfLabels(
        subject="Subject",
        created="Created",
        footer="Made with GiLu · gilu.duckdns.org",
        page="Page",
    )


def pdf_filename(title: str) -> str:
    """A safe ASCII file name for the Content-Disposition header (the full title is in the PDF)."""
    slug = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower()[:60]
    return f"{slug or 'note'}.pdf"
