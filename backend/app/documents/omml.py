"""Read Word paragraphs with their equations, turning Office Math (OMML) into LaTeX.

python-docx's ``paragraph.text`` skips equations written with Word's equation editor, so
formulas silently disappeared from uploaded documents. Here each paragraph is read in order:
ordinary text as it is, an inline equation as ``$...$`` and a display equation (its own line)
as ``$$...$$``, which the chat, notes and flashcards then draw as real math.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"


# python-docx hands out lxml elements; they are typed loosely here (lxml ships no type hints).
Element = Any


def _name(element: Element) -> tuple[str, str]:
    """(namespace, local name) of an element's "{namespace}local" tag."""
    namespace, _, local = str(element.tag)[1:].partition("}")
    return namespace, local


def _q(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


# Unicode symbols Word uses inside equations, and their LaTeX commands.
SYMBOLS: dict[str, str] = {
    "≤": r"\le ",
    "≥": r"\ge ",
    "≠": r"\ne ",
    "≈": r"\approx ",
    "≡": r"\equiv ",
    "∝": r"\propto ",
    "∼": r"\sim ",
    "±": r"\pm ",
    "∓": r"\mp ",
    "×": r"\times ",
    "·": r"\cdot ",
    "⋅": r"\cdot ",
    "÷": r"\div ",
    "∞": r"\infty ",
    "→": r"\to ",
    "←": r"\leftarrow ",
    "⇒": r"\Rightarrow ",
    "⇔": r"\Leftrightarrow ",
    "∈": r"\in ",
    "∉": r"\notin ",
    "⊂": r"\subset ",
    "⊆": r"\subseteq ",
    "∪": r"\cup ",
    "∩": r"\cap ",
    "∅": r"\emptyset ",
    "∀": r"\forall ",
    "∃": r"\exists ",
    "∂": r"\partial ",
    "∇": r"\nabla ",
    "…": r"\ldots ",
    "⋯": r"\cdots ",
    "⋮": r"\vdots ",
    "⋱": r"\ddots ",
    "∑": r"\sum ",
    "∏": r"\prod ",
    "∫": r"\int ",
    "∬": r"\iint ",
    "∮": r"\oint ",
    "√": r"\sqrt ",
    "‖": r"\| ",
    "−": "-",
    "α": r"\alpha ",
    "β": r"\beta ",
    "γ": r"\gamma ",
    "δ": r"\delta ",
    "ε": r"\varepsilon ",
    "ϵ": r"\epsilon ",
    "ζ": r"\zeta ",
    "η": r"\eta ",
    "θ": r"\theta ",
    "ι": r"\iota ",
    "κ": r"\kappa ",
    "λ": r"\lambda ",
    "μ": r"\mu ",
    "ν": r"\nu ",
    "ξ": r"\xi ",
    "π": r"\pi ",
    "ρ": r"\rho ",
    "σ": r"\sigma ",
    "τ": r"\tau ",
    "φ": r"\varphi ",
    "ϕ": r"\phi ",
    "χ": r"\chi ",
    "ψ": r"\psi ",
    "ω": r"\omega ",
    "Γ": r"\Gamma ",
    "Δ": r"\Delta ",
    "Θ": r"\Theta ",
    "Λ": r"\Lambda ",
    "Ξ": r"\Xi ",
    "Π": r"\Pi ",
    "Σ": r"\Sigma ",
    "Φ": r"\Phi ",
    "Ψ": r"\Psi ",
    "Ω": r"\Omega ",
    "{": r"\{",
    "}": r"\}",
    "%": r"\%",
    "#": r"\#",
    "&": r"\&",
}

# Word's accent characters (m:acc) and the matching LaTeX accents.
ACCENTS = {
    "̂": r"\hat",
    "̃": r"\tilde",
    "̄": r"\bar",
    "̅": r"\overline",
    "̇": r"\dot",
    "̈": r"\ddot",
    "⃗": r"\vec",
    "→": r"\vec",
}

# Large operators (m:nary); Word stores the character, and an integral is the default.
NARY = {"∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∬": r"\iint", "∭": r"\iiint", "∮": r"\oint",
        "⋃": r"\bigcup", "⋂": r"\bigcap"}  # fmt: skip

DELIMITERS = {
    "(": "(",
    ")": ")",
    "[": "[",
    "]": "]",
    "{": r"\{",
    "}": r"\}",
    "|": "|",
    "‖": r"\|",
    "⟨": r"\langle",
    "⟩": r"\rangle",
    "⌊": r"\lfloor",
    "⌋": r"\rfloor",
    "⌈": r"\lceil",
    "⌉": r"\rceil",
    "": ".",
}

FUNCTIONS = {"sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "lg", "exp", "lim", "max",
             "min", "sup", "inf", "det", "arg", "deg", "dim", "sinh", "cosh", "tanh", "arcsin",
             "arccos", "arctan", "gcd", "ker", "Pr"}  # fmt: skip


def _val(element: Element | None, tag: str) -> str | None:
    """The m:val of a property child such as m:begChr (None when the child is missing)."""
    if element is None:
        return None
    child = element.find(_q(M, tag))
    if child is None:
        return None
    value = child.get(_q(M, "val"))
    return value if value is not None else ""


def _text(value: str) -> str:
    return "".join(SYMBOLS.get(char, char) for char in value)


def _group(latex: str) -> str:
    latex = latex.strip()
    return latex if len(latex) == 1 else "{" + latex + "}"


def _children(element: Element | None) -> str:
    if element is None:
        return ""
    return "".join(_convert(child) for child in element)


def _part(element: Element, tag: str) -> str:
    return _children(element.find(_q(M, tag)))


def _run(element: Element) -> str:
    text = "".join(t.text or "" for t in element.iter(_q(M, "t")))
    if not text:
        return ""
    stripped = text.strip()
    if stripped in FUNCTIONS:
        return f"\\{stripped} "
    properties = element.find(_q(M, "rPr"))
    is_plain = properties is not None and properties.find(_q(M, "nor")) is not None
    if is_plain and any(char.isalpha() for char in text) and len(stripped) > 1:
        return r"\text{" + text.replace("{", r"\{").replace("}", r"\}") + "}"
    return _text(text)


def _delimiter(element: Element) -> str:
    properties = element.find(_q(M, "dPr"))
    begin = _val(properties, "begChr")
    end = _val(properties, "endChr")
    separator = _val(properties, "sepChr")
    begin = "(" if begin is None else begin
    end = ")" if end is None else end
    separator = "|" if separator is None else separator
    parts = [_children(item) for item in element.findall(_q(M, "e"))]
    inner = f" {DELIMITERS.get(separator, separator)} ".join(parts)
    left = DELIMITERS.get(begin, begin)
    right = DELIMITERS.get(end, end)
    return f"\\left{left} {inner} \\right{right}"


def _nary(element: Element) -> str:
    properties = element.find(_q(M, "naryPr"))
    char = _val(properties, "chr") or "∫"
    operator = NARY.get(char, _text(char).strip() or r"\int")
    lower = _part(element, "sub")
    upper = _part(element, "sup")
    latex = operator
    if lower:
        latex += "_" + _group(lower)
    if upper:
        latex += "^" + _group(upper)
    return f"{latex} {_part(element, 'e')}"


def _matrix(element: Element) -> str:
    rows = [
        " & ".join(_children(cell) for cell in row.findall(_q(M, "e")))
        for row in element.findall(_q(M, "mr"))
    ]
    return r"\begin{matrix}" + r" \\ ".join(rows) + r"\end{matrix}"


def _convert(element: Element) -> str:  # noqa: PLR0911, PLR0912, C901 - one case per element
    if not isinstance(element.tag, str):
        return ""
    namespace, tag = _name(element)
    if namespace == W:
        if tag == "t":
            return _text(element.text or "")
        return _children(element) if tag in {"r", "hyperlink", "ins", "smartTag"} else ""
    if namespace != M or tag.endswith("Pr"):
        return ""
    if tag == "r":
        return _run(element)
    if tag == "f":
        kind = _val(element.find(_q(M, "fPr")), "type")
        num, den = _part(element, "num"), _part(element, "den")
        if kind == "lin":
            return f"{_group(num)}/{_group(den)}"
        if kind == "noBar":
            return rf"\genfrac{{}}{{}}{{0pt}}{{}}{{{num}}}{{{den}}}"
        return rf"\frac{{{num}}}{{{den}}}"
    if tag == "sSub":
        return f"{_group(_part(element, 'e'))}_{_group(_part(element, 'sub'))}"
    if tag == "sSup":
        return f"{_group(_part(element, 'e'))}^{_group(_part(element, 'sup'))}"
    if tag == "sSubSup":
        base = _group(_part(element, "e"))
        return f"{base}_{_group(_part(element, 'sub'))}^{_group(_part(element, 'sup'))}"
    if tag == "sPre":
        sub, sup = _part(element, "sub"), _part(element, "sup")
        return f"{{}}_{_group(sub)}^{_group(sup)}{_group(_part(element, 'e'))}"
    if tag == "rad":
        degree = _part(element, "deg")
        body = _part(element, "e")
        return rf"\sqrt[{degree}]{{{body}}}" if degree.strip() else rf"\sqrt{{{body}}}"
    if tag == "d":
        return _delimiter(element)
    if tag == "nary":
        return _nary(element)
    if tag == "func":
        name = _part(element, "fName").strip()
        return f"{name} {_group(_part(element, 'e'))}"
    if tag in {"limLow", "limUpp"}:
        base = _part(element, "e").strip()
        limit = _part(element, "lim")
        mark = "_" if tag == "limLow" else "^"
        if base.startswith("\\"):
            return f"{base}{mark}{_group(limit)} "
        return rf"\operatorname{{{base}}}{mark}{_group(limit)} "
    if tag == "acc":
        char = _val(element.find(_q(M, "accPr")), "chr") or "̂"
        accent = ACCENTS.get(char, r"\hat")
        return f"{accent}{{{_part(element, 'e')}}}"
    if tag == "bar":
        position = _val(element.find(_q(M, "barPr")), "pos")
        command = r"\underline" if position == "bot" else r"\overline"
        return f"{command}{{{_part(element, 'e')}}}"
    if tag == "groupChr":
        position = _val(element.find(_q(M, "groupChrPr")), "pos")
        command = r"\overbrace" if position == "top" else r"\underbrace"
        return f"{command}{{{_part(element, 'e')}}}"
    if tag == "eqArr":
        rows = [_children(item) for item in element.findall(_q(M, "e"))]
        return r"\begin{matrix}" + r" \\ ".join(rows) + r"\end{matrix}"
    if tag == "m":
        return _matrix(element)
    if tag in {"box", "borderBox", "phant", "e", "num", "den", "sub", "sup", "lim", "fName"}:
        return _children(element)
    if tag in {"oMath", "oMathPara"}:
        return _children(element)
    return _children(element)


def omml_to_latex(math: Element) -> str:
    """LaTeX for one m:oMath element."""
    return " ".join(_convert(math).split())


def _paragraph_parts(element: Element) -> Iterable[str]:
    for child in element:
        if not isinstance(child.tag, str):
            continue
        namespace, local = _name(child)
        if namespace == M and local == "oMathPara":
            for math in child.iter(_q(M, "oMath")):
                latex = omml_to_latex(math)
                if latex:
                    yield f"\n$${latex}$$\n"
        elif namespace == M and local == "oMath":
            latex = omml_to_latex(child)
            if latex:
                yield f"${latex}$"
        elif namespace == W and local == "t":
            yield child.text or ""
        elif namespace == W and local == "tab":
            yield "\t"
        elif namespace == W and local in {"br", "cr"}:
            yield "\n"
        elif namespace == W and local in {"del", "rPr", "pPr", "instrText"}:
            continue
        else:
            yield from _paragraph_parts(child)


def paragraph_text(paragraph_element: Element) -> str:
    """The paragraph's text with its equations written as $...$ (inline) or $$...$$ (display)."""
    text = "".join(_paragraph_parts(paragraph_element))
    has_text = any((node.text or "").strip() for node in paragraph_element.iter(_q(W, "t")))
    # A paragraph that is only one equation is shown on its own line, like Word does.
    if not has_text and text.startswith("$") and not text.startswith("$$") and text.count("$") == 2:
        return f"$${text[1:-1]}$$"
    return text.strip()
