"""Blocks slurs and strong profanity in things people write to each other.

Used for direct and group messages, group names, display names, usernames and profile bios.
It is a word list, not an AI judgement: it catches the common words in English, Georgian
(also written in Latin letters) and Russian, plus the usual disguises:

- letters swapped for digits or symbols (``sh1t``, ``@ss``, ``$lut``),
- letters repeated (``fuuuuck``) or spaced/dotted out (``f u c k``, ``f.u.c.k``),
- Cyrillic or Greek letters that look like Latin ones (``fuсk`` with a Cyrillic ``с``),
- accents and invisible characters.

To avoid blocking innocent words (``class``, ``Scunthorpe``, ``cocktail``, ``ტრაქტორი``),
most entries match only a whole word or the start of a word; only a few unmistakable roots
match anywhere inside a word.
"""

from __future__ import annotations

import re
import unicodedata

from app.domain.exceptions import ValidationError

# Match anywhere inside a word: roots that never occur in ordinary words.
_ANYWHERE = (
    "fuck",
    "nigger",
    "nigga",
    "faggot",
    "motherfuck",
    "cocksuck",
    "ტყნ",  # Georgian root of the f-word (მოგიტყნავ, დედამოტყნული...)
    "хуй",
    "пизд",
    "блят",
    "ебан",
    "ебат",
    "dedamotyn",
    "dedamovtyn",
)

# Match at the start of a word (so endings and plurals are caught).
_PREFIXES = (
    "shit",
    "bullshit",
    "cunt",
    "bitch",
    "bastard",
    "asshole",
    "arsehole",
    "dickhead",
    "fagot",
    "retard",
    "whore",
    "slut",
    "wank",
    "twat",
    "pussy",
    "kike",
    "wetback",
    "tranny",
    "dyke",
    "porn",
    "jizz",
    "pidaras",
    "pidoras",
    "pidor",
    "nabichvar",
    "nabiwvar",
    "mutel",
    "mogityn",
    "motyn",
    "tynav",
    # Georgian
    "ყლე",
    "ყლიან",
    "მუტელ",
    "ბოზ",
    "პიდარ",
    "პიდორ",
    "ნაბიჭვარ",
    "ტრაკ",
    # Russian
    "хуе",
    "хуя",
    "бля",
    "сука",
    "суки",
    "сучк",
    "пидор",
    "пидар",
    "мудак",
    "мудил",
    "шлюх",
    "еб",
    "заеб",
    "уеб",
    "выеб",
    "долбоеб",
    "blyat",
    "pizd",
    "nahui",
    "nahuy",
    "mudak",
    "eban",
)

# Match only as a whole word: short words that are parts of ordinary words.
_WHOLE_WORDS = frozenset(
    {
        "ass",
        "asses",
        "arse",
        "fag",
        "fags",
        "tits",
        "titties",
        "coon",
        "coons",
        "spic",
        "spics",
        "gook",
        "gooks",
        "paki",
        "kys",
        "yle",
        "yleo",
        "ylea",
        "yles",
        "bozi",
        "bozo",
        "boz",
        "suka",
        "pidr",
        "chink",
        "chinks",
    }
)

# Ordinary words that start with one of the prefixes above.
_ALLOWED = frozenset(
    {
        "retardant",
        "retardants",
        "retardation",
        "pussycat",
        "pussycats",
        "pussywillow",
        "shitake",
        "snigger",
        "sniggers",
        "sniggered",
        "sniggering",
        "ბოზბაში",
        "ბოზბაშის",
        "ბოზბაშით",
        "ბოზბაშს",
    }
)

# Digits and symbols used in place of letters.
_LEET = str.maketrans(
    {
        "0": "o",
        "1": "i",
        "3": "e",
        "4": "a",
        "5": "s",
        "7": "t",
        "8": "b",
        "@": "a",
        "$": "s",
        "!": "i",
        "|": "i",
        "€": "e",
    }
)

# Cyrillic and Greek letters that look like Latin ones (only used for a Latin reading).
_LOOKALIKES = str.maketrans(
    {
        "а": "a",
        "в": "b",
        "е": "e",
        "ё": "e",
        "к": "k",
        "м": "m",
        "н": "h",
        "о": "o",
        "р": "p",
        "с": "c",
        "т": "t",
        "у": "y",
        "х": "x",
        "і": "i",
        "ј": "j",
        "ѕ": "s",
        "α": "a",
        "β": "b",
        "ε": "e",
        "ι": "i",
        "κ": "k",
        "ν": "v",
        "ο": "o",
        "ρ": "p",
        "τ": "t",
        "υ": "u",
        "χ": "x",
    }
)

_INVISIBLE = re.compile(
    "[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u2060-\u2064\ufeff]"
)
# Letters (any alphabet) after the replacements above; everything else separates words.
_WORD = re.compile(r"[^\W\d_]+")
_RUN_OF_THREE = re.compile(r"(.)\1{2,}")
_RUN_OF_TWO = re.compile(r"(.)\1+")

# The client and the API show this text; the reason lets the UI translate it.
BLOCKED_MESSAGE = "Please keep it friendly: that contains words that are not allowed here."


def _fold(text: str) -> str:
    """Lowercase, drop accents and invisible characters, undo digit/symbol swaps."""
    text = unicodedata.normalize("NFKC", text)
    text = _INVISIBLE.sub("", text).casefold()
    decomposed = unicodedata.normalize("NFD", text)
    # Strip accents (é -> e); this also folds Cyrillic ё -> е and й -> и.
    text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    text = unicodedata.normalize("NFC", text)
    return text.translate(_LEET)


def _words(text: str) -> list[str]:
    """The words of the text, with spaced-out letters (``f u c k``) joined back up."""
    words: list[str] = []
    letters: list[str] = []
    for word in _WORD.findall(text):
        if len(word) == 1:
            letters.append(word)
            continue
        if len(letters) >= 2:
            words.append("".join(letters))
        letters = []
        words.append(word)
    if len(letters) >= 2:
        words.append("".join(letters))
    return words


def _spellings(word: str) -> set[str]:
    """The word as written, with long letter runs shortened, and read as Latin."""
    variants = {word, _RUN_OF_THREE.sub(r"\1", word), _RUN_OF_THREE.sub(r"\1\1", word)}
    variants |= {_RUN_OF_TWO.sub(r"\1", v) for v in variants if _RUN_OF_THREE.search(word)}
    latin = {v.translate(_LOOKALIKES) for v in variants}
    return variants | latin


def _word_is_blocked(word: str) -> bool:
    for spelling in _spellings(word):
        if spelling in _ALLOWED:
            return False
        if spelling in _WHOLE_WORDS:
            return True
        if any(spelling.startswith(prefix) for prefix in _PREFIXES):
            return True
        if any(root in spelling for root in _ANYWHERE):
            return True
    return False


def contains_blocked_words(text: str | None) -> bool:
    """True when the text contains a slur or strong profanity."""
    if not text:
        return False
    folded = _fold(text)
    # Also read dotted/dashed words as one ("f.u.c.k", "s-h-i-t").
    joined = re.sub(r"(?<=\w)[.\-_*'·•]+(?=\w)", "", folded)
    for source in {folded, joined}:
        if any(_word_is_blocked(word) for word in _words(source)):
            return True
    return False


def ensure_clean(text: str | None, *, field: str) -> None:
    """Reject text with blocked words; ``field`` tells the client which input to mark."""
    if contains_blocked_words(text):
        raise ValidationError(
            BLOCKED_MESSAGE,
            details={"field": field, "reason": "inappropriate_language"},
        )
