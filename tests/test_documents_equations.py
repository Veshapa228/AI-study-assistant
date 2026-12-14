"""Word equations (Office Math) are kept as LaTeX when a document is read."""

from __future__ import annotations

import io

from docx import Document
from docx.oxml import parse_xml

from app.documents.extractors import extract_document
from app.documents.omml import omml_to_latex
from app.documents.types import DocumentFormat

M_NS = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'


def _math(body: str) -> str:
    return f"<m:oMath {M_NS}>{body}</m:oMath>"


def _r(text: str) -> str:
    return f"<m:r><m:t>{text}</m:t></m:r>"


def _latex(body: str) -> str:
    return omml_to_latex(parse_xml(_math(body)))


def test_fractions_scripts_roots_and_symbols() -> None:
    fraction = f"<m:f><m:num>{_r('a')}</m:num><m:den>{_r('b')}</m:den></m:f>"
    assert _latex(fraction) == r"\frac{a}{b}"
    sub_sup = (
        f"<m:sSubSup><m:e>{_r('x')}</m:e><m:sub>{_r('i')}</m:sub>"
        f"<m:sup>{_r('k+1')}</m:sup></m:sSubSup>"
    )
    assert _latex(sub_sup) == "x_i^{k+1}"
    assert _latex(f"<m:rad><m:deg/><m:e>{_r('2')}</m:e></m:rad>") == r"\sqrt{2}"
    assert _latex(_r("a≤b≠c")) == r"a\le b\ne c"


def test_sums_delimiters_and_limits() -> None:
    nary = (
        '<m:nary><m:naryPr><m:chr m:val="∑"/></m:naryPr>'
        f"<m:sub>{_r('j=1')}</m:sub><m:sup>{_r('n')}</m:sup><m:e>{_r('a')}</m:e></m:nary>"
    )
    assert _latex(nary) == r"\sum_{j=1}^n a"
    bars = (
        f'<m:d><m:dPr><m:begChr m:val="|"/><m:endChr m:val="|"/></m:dPr><m:e>{_r("x")}</m:e></m:d>'
    )
    assert _latex(bars) == r"\left| x \right|"
    limit = (
        f"<m:func><m:fName><m:limLow><m:e>{_r('lim')}</m:e><m:lim>{_r('k→∞')}</m:lim>"
        f"</m:limLow></m:fName><m:e>{_r('x')}</m:e></m:func>"
    )
    assert _latex(limit) == r"\lim_{k\to \infty} x"


def test_docx_keeps_inline_and_display_equations() -> None:
    document = Document()
    paragraph = document.add_paragraph("Each step uses ")
    paragraph._p.append(
        parse_xml(_math(f"<m:sSup><m:e>{_r('x')}</m:e><m:sup>{_r('(k)')}</m:sup></m:sSup>"))
    )
    paragraph.add_run(" as input.")
    alone = document.add_paragraph()
    alone._p.append(
        parse_xml(_math(f"<m:f><m:num>{_r('1')}</m:num><m:den>{_r('2')}</m:den></m:f>"))
    )
    buffer = io.BytesIO()
    document.save(buffer)

    text = extract_document(buffer.getvalue(), DocumentFormat.DOCX).sections[0].text

    assert "Each step uses $x^{(k)}$ as input." in text
    assert r"$$\frac{1}{2}$$" in text
