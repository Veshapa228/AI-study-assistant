"""Flashcard review updates (FR-FLASH-1, FR-FLASH-2)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request

from app.api.dependencies import CurrentAuthDep, DbSessionDep, SettingsDep
from app.api.routers.decks import _card_out, _service
from app.schemas.study import FlashcardOut, FlashcardReviewIn

router = APIRouter(prefix="/flashcards", tags=["flashcards"])


@router.patch("/{card_id}")
def review_card(
    card_id: uuid.UUID,
    body: FlashcardReviewIn,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> FlashcardOut:
    card = _service(request, session, settings).review_card(auth.user.id, card_id, known=body.known)
    session.commit()
    return _card_out(card)
