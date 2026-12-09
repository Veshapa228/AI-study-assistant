"""Notes generation and CRUD (FR-NOTE-1)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentAuthDep, DbSessionDep, SettingsDep
from app.application.study_tools import StudyToolsService
from app.data.models.study import Note
from app.schemas.study import NoteCreate, NoteListOut, NoteOut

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
    language = "Georgian" if auth.user.ui_language == "ka" else "English"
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
