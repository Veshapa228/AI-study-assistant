"""Flashcard decks and review sessions (FR-FLASH-1, FR-FLASH-2)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy.orm import Session

from app.ai.study_prompts import language_name
from app.api.dependencies import CurrentAuthDep, DbSessionDep, SettingsDep
from app.application.study_tools import StudyToolsService
from app.data.models.study import Flashcard, FlashcardDeck
from app.domain.enums import FlashcardStatus
from app.schemas.study import DeckCreate, DeckDetailOut, DeckListOut, DeckOut, FlashcardOut

router = APIRouter(prefix="/decks", tags=["flashcards"])


def _service(request: Request, session: Session, settings: SettingsDep) -> StudyToolsService:
    return StudyToolsService(
        session, settings, request.app.state.embeddings, request.app.state.chat
    )


def _card_out(card: Flashcard) -> FlashcardOut:
    return FlashcardOut(
        id=card.id,
        front=card.front,
        back=card.back,
        topic=card.topic,
        status=card.status,
        review_count=card.review_count,
        last_reviewed_at=card.last_reviewed_at,
    )


def _deck_out(deck: FlashcardDeck, *, card_count: int, unlearned_count: int) -> DeckOut:
    return DeckOut(
        id=deck.id,
        subject_id=deck.subject_id,
        document_id=deck.document_id,
        title=deck.title,
        card_count=card_count,
        unlearned_count=unlearned_count,
        created_at=deck.created_at,
        updated_at=deck.updated_at,
    )


@router.get("")
def list_decks(
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DeckListOut:
    service = _service(request, session, settings)
    items, total = service.list_decks(auth.user.id, limit=limit, offset=offset)
    counts = service.deck_card_counts([item.id for item in items])
    return DeckListOut(
        items=[
            _deck_out(
                item,
                card_count=counts.get(item.id, (0, 0))[0],
                unlearned_count=counts.get(item.id, (0, 0))[1],
            )
            for item in items
        ],
        total=total,
    )


@router.post("", status_code=201)
def create_deck(
    body: DeckCreate,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> DeckDetailOut:
    language = language_name(body.language or auth.user.ui_language)
    deck, cards = _service(request, session, settings).generate_deck(
        auth.user.id,
        subject_id=body.subject_id,
        document_id=body.document_id,
        card_count=body.card_count,
        language_hint=language,
    )
    session.commit()
    return DeckDetailOut(
        **_deck_out(deck, card_count=len(cards), unlearned_count=len(cards)).model_dump(),
        cards=[_card_out(card) for card in cards],
    )


@router.get("/{deck_id}")
def get_deck(
    deck_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> DeckDetailOut:
    service = _service(request, session, settings)
    deck = service.get_deck(auth.user.id, deck_id, record_open=True)
    cards = service.deck_cards(deck.id)
    session.commit()
    return DeckDetailOut(
        **_deck_out(
            deck,
            card_count=len(cards),
            unlearned_count=sum(card.status != FlashcardStatus.KNOWN.value for card in cards),
        ).model_dump(),
        cards=[_card_out(card) for card in cards],
    )


@router.delete("/{deck_id}", status_code=204)
def delete_deck(
    deck_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> None:
    _service(request, session, settings).delete_deck(auth.user.id, deck_id)
    session.commit()


@router.get("/{deck_id}/review")
def review_session(
    deck_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
    only_unlearned: Annotated[bool, Query()] = False,
) -> list[FlashcardOut]:
    cards = _service(request, session, settings).review_session(
        auth.user.id, deck_id, only_unlearned=only_unlearned
    )
    session.commit()
    return [_card_out(card) for card in cards]
