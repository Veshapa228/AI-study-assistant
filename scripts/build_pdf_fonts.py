"""Build the TTF fonts used for PDF export from the web fonts in frontend/assets/fonts.

The PDF library needs TrueType files, while the site ships WOFF2 variable fonts. This turns
each one into static Regular and Bold TrueType files in backend/app/assets/fonts. The fonts are
under the SIL Open Font License (see frontend/assets/fonts/LICENSE-*.txt).

Run from the project root (fontTools and brotli are only needed for this step):
    uv run --with fonttools --with brotli python scripts/build_pdf_fonts.py
"""

from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "frontend" / "assets" / "fonts"
TARGET = ROOT / "backend" / "app" / "assets" / "fonts"

VARIABLE = {
    "NotoSans": "noto-sans-latin.woff2",
    "NotoSansLatinExt": "noto-sans-latin-ext.woff2",
    "NotoSansGeorgian": "noto-sans-georgian-georgian.woff2",
}
WEIGHTS = {"Regular": 400, "Bold": 700}


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    for family, filename in VARIABLE.items():
        for style, weight in WEIGHTS.items():
            font = TTFont(SOURCE / filename)
            static = instantiateVariableFont(font, {"wght": weight}, updateFontNames=False)
            static.flavor = None
            static.save(TARGET / f"{family}-{style}.ttf")
    code = TTFont(SOURCE / "source-code-pro-latin.woff2")
    code.flavor = None
    code.save(TARGET / "SourceCodePro-Regular.ttf")
    for path in sorted(TARGET.glob("*.ttf")):
        print(f"{path.name}: {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
