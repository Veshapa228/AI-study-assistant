"""The word filter blocks slurs and profanity, including disguised ones, and nothing else."""

from __future__ import annotations

import pytest

from app.domain.exceptions import ValidationError
from app.domain.usernames import normalize_username
from app.domain.word_filter import contains_blocked_words, ensure_clean

BLOCKED = [
    "fuck you",
    "FUUUUCK",
    "f u c k",
    "f.u.c.k",
    "sh1t",
    "you're a b!tch",
    "a$$hole",
    "fuсk",  # Cyrillic с
    "f​uck",  # zero-width space
    "what the fuck",
    "motherfucker",
    "bitches",
    "Bullshit!",
    "kys",
    "მოგიტყნავ",
    "ყლეო",
    "ბოზი ხარ",
    "შე ნაბიჭვარო",
    "ტრაკში",
    "dedamotyneblo",
    "пиздец",
    "сука",
    "блять",
]

ALLOWED = [
    "class",
    "assessment",
    "assignment",
    "Scunthorpe",
    "cocktail",
    "peacock",
    "Hitchcock",
    "Dickens",
    "Moby Dick",
    "summa cum laude",
    "shiitake",
    "Niger",
    "snigger",
    "therapist",
    "retardant",
    "pussycat",
    "grass, mass, bass, embassy, harassment",
    "Section 3.5 and 4.1 at 5:30",
    "A, B and C vitamins",
    "ყველა",
    "ტრაქტორი",
    "ბოზბაში",
    "ისტორიის გამოცდა ხვალ არის",
    "Привет, как дела?",
    "",
]


@pytest.mark.parametrize("text", BLOCKED)
def test_blocks(text: str) -> None:
    assert contains_blocked_words(text)


@pytest.mark.parametrize("text", ALLOWED)
def test_allows(text: str) -> None:
    assert not contains_blocked_words(text)


def test_ensure_clean_names_the_field() -> None:
    with pytest.raises(ValidationError) as caught:
        ensure_clean("shit", field="bio")
    assert caught.value.details == {"field": "bio", "reason": "inappropriate_language"}
    ensure_clean(None, field="bio")


def test_usernames_are_checked() -> None:
    with pytest.raises(ValidationError):
        normalize_username("big_bitch")
    assert normalize_username("@Nino_B") == "nino_b"
