"""Notes generation and CRUD (FR-NOTE-1)."""

from __future__ import annotations

import secrets
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy.orm import Session

from app.ai.study_prompts import language_name
from app.api.dependencies import CurrentAuthDep, DbSessionDep, SettingsDep
from app.application.note_pdf import pdf_filename, pdf_labels, render_note_pdf
from app.application.study_tools import StudyToolsService
from app.data.models.document import Subject
from app.data.models.study import Note
from app.domain.exceptions import ServiceUnavailableError
from app.schemas.profile import NoteLinkOut
from app.schemas.study import (
    NoteCreate,
    NoteListOut,
    NoteOut,
    NoteTranslate,
    NoteTranslationOut,
)

router = APIRouter(prefix="/notes", tags=["notes"])


def _service(request: Request, session: Session, settings: SettingsDep) -> StudyToolsService:
    return StudyToolsService(
        session, settings, request.app.state.embeddings, request.app.state.chat
    )


def _note_out(note: Note) -> NoteOut:
    return NoteOut(
        id=note.id,
        subject_id=note.subject_id,
        document_id=note.document_id,
        title=note.title,
        content=note.content,
        created_at=note.created_at,
        updated_at=note.updated_at,
        share_token=note.share_token,
    )


def note_pdf_response(
    session: Session, note: Note, *, language: str, author: str | None
) -> Response:
    """The note as a PDF download (shared by the owner's and the public link's endpoints)."""
    subject = session.get(Subject, note.subject_id)
    data = render_note_pdf(
        title=note.title,
        content=note.content,
        subject_name=subject.name if subject else None,
        created_at=note.created_at,
        author=author,
        labels=pdf_labels(language),
    )
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{pdf_filename(note.title)}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("")
def list_notes(
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NoteListOut:
    items, total = _service(request, session, settings).list_notes(
        auth.user.id, limit=limit, offset=offset
    )
    return NoteListOut(items=[_note_out(item) for item in items], total=total)


@router.post("", status_code=201)
def create_note(
    body: NoteCreate,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> NoteOut:
    language = language_name(body.language or auth.user.ui_language)
    note = _service(request, session, settings).generate_note(
        auth.user.id,
        subject_id=body.subject_id,
        document_id=body.document_id,
        language_hint=language,
    )
    session.commit()
    return _note_out(note)


@router.get("/{note_id}")
def get_note(
    note_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> NoteOut:
    note = _service(request, session, settings).get_note(auth.user.id, note_id, record_open=True)
    session.commit()
    return _note_out(note)


@router.post("/{note_id}/translate")
def translate_note(
    note_id: uuid.UUID,
    body: NoteTranslate,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> NoteTranslationOut:
    """The note translated into English or Georgian (made once, then served from the note)."""
    service = _service(request, session, settings)
    try:
        content = service.translate_note(auth.user.id, note_id, language=body.language)
    except ServiceUnavailableError:
        # The model's tokens may have been spent on an unusable answer: keep the usage row.
        session.commit()
        raise
    session.commit()
    return NoteTranslationOut(note_id=note_id, language=body.language, content=content)


@router.delete("/{note_id}", status_code=204)
def delete_note(
    note_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> None:
    _service(request, session, settings).delete_note(auth.user.id, note_id)
    session.commit()


@router.get("/{note_id}/pdf")
def download_note_pdf(
    note_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> Response:
    note = _service(request, session, settings).get_note(auth.user.id, note_id)
    return note_pdf_response(
        session, note, language=auth.user.ui_language, author=auth.user.display_name
    )


@router.post("/{note_id}/link")
def create_note_link(
    note_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> NoteLinkOut:
    """Turn on the note's read-only public link (the same link is kept while it is on)."""
    note = _service(request, session, settings).get_note(auth.user.id, note_id)
    if note.share_token is None:
        note.share_token = secrets.token_urlsafe(24)
        session.commit()
    return NoteLinkOut(share_token=note.share_token)


@router.delete("/{note_id}/link", status_code=204)
def delete_note_link(
    note_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> None:
    """Turn the public link off; the old link stops working."""
    note = _service(request, session, settings).get_note(auth.user.id, note_id)
    note.share_token = None
    session.commit()
