"""Interface translations (FR-I18N-1): both languages define the same keys, and every key used
in the frontend exists."""

import re
from pathlib import Path

FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
I18N_DIR = FRONTEND_DIR / "js" / "i18n"

DICTIONARY_KEY = re.compile(r"^\s*'([\w.-]+)':", re.MULTILINE)
# data-i18n="key", data-i18n-attr="attr:key;attr:key", 'data-i18n': 'key', t('key')
HTML_KEY = re.compile(r'data-i18n="([\w.-]+)"')
HTML_ATTR_KEYS = re.compile(r'data-i18n-attr="([^"]+)"')
JS_ATTR_KEY = re.compile(r"'data-i18n(?:-attr)?':\s*(['`])(.*?)\1")
JS_T_CALL = re.compile(r"\bt\('([\w.-]+)'")
# Comments contain usage examples such as t('key'), which are not real keys.
COMMENT_LINE = re.compile(r"^\s*(//|/?\*).*$", re.MULTILINE)
NAV_ITEMS_BLOCK = re.compile(
    r"const NAV_ITEMS = \[(.*?)\];.*?const SETTINGS_ITEM = (\{.*?\});", re.DOTALL
)


def dictionary_keys(language: str) -> set[str]:
    return set(DICTIONARY_KEY.findall((I18N_DIR / f"{language}.js").read_text(encoding="utf-8")))


def used_keys() -> set[str]:
    keys: set[str] = set()
    for path in FRONTEND_DIR.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        keys.update(HTML_KEY.findall(text))
        for attrs in HTML_ATTR_KEYS.findall(text):
            keys.update(pair.split(":")[1].strip() for pair in attrs.split(";"))
    for path in (FRONTEND_DIR / "js").rglob("*.js"):
        text = COMMENT_LINE.sub("", path.read_text(encoding="utf-8"))
        keys.update(JS_T_CALL.findall(text))
        for _quote, value in JS_ATTR_KEY.findall(text):
            # Keys built with ${...} are dynamic and checked by their prefix elsewhere.
            if "${" not in value:
                keys.update(pair.split(":")[-1].strip() for pair in value.split(";"))
    return keys


def test_english_and_georgian_have_the_same_keys() -> None:
    english, georgian = dictionary_keys("en"), dictionary_keys("ka")

    assert english, "no keys found in en.js"
    assert english - georgian == set(), "missing in ka.js"
    assert georgian - english == set(), "missing in en.js"


def test_every_used_key_is_defined() -> None:
    assert used_keys() - dictionary_keys("en") == set()


def test_navigation_items_have_translations() -> None:
    """Navigation labels are built dynamically as nav.<id>."""
    shell = (FRONTEND_DIR / "js" / "components" / "app-shell.js").read_text(encoding="utf-8")
    blocks = NAV_ITEMS_BLOCK.search(shell)
    assert blocks is not None, "NAV_ITEMS / SETTINGS_ITEM not found in app-shell.js"
    nav_ids = set(re.findall(r"\bid: '([\w-]+)'", blocks.group(1) + blocks.group(2)))

    assert nav_ids
    assert {f"nav.{nav_id}" for nav_id in nav_ids} - dictionary_keys("en") == set()
