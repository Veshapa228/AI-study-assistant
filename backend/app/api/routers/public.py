"""Pages anyone with the link may open, without signing in: shared notes."""

from __future__ import annotations

from fastapi import APIRouter, Path, Response
from sqlalchemy import select

from app.api.dependencies import DbSessionDep
from app.api.routers.notes import note_pdf_response
from app.data.models.document import Subject
from app.data.models.study import Note
from app.data.models.user import User
from app.domain.exceptions import NotFoundError
from app.schemas.profile import PublicNoteOut

router = APIRouter(prefix="/public", tags=["public"])

TokenPath = Path(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def _shared_note(session: DbSessionDep, token: str) -> tuple[Note, User]:
    row = session.execute(
        select(Note, User)
        .join(User, User.id == Note.user_id)
        .where(Note.share_token == token, User.is_active.is_(True))
    ).first()
    if row is None:
        raise NotFoundError("This link does not work any more.")
    return row[0], row[1]


@router.get("/notes/{token}")
def get_shared_note(session: DbSessionDep, token: str = TokenPath) -> PublicNoteOut:
    note, author = _shared_note(session, token)
    subject = session.get(Subject, note.subject_id)
    return PublicNoteOut(
        title=note.title,
        content=note.content,
        subject_name=subject.name if subject else None,
        author=author.display_name,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


@router.get("/notes/{token}/pdf")
def download_shared_note_pdf(
    session: DbSessionDep, token: str = TokenPath, lang: str = "en"
) -> Response:
    note, author = _shared_note(session, token)
    return note_pdf_response(
        session, note, language="ka" if lang == "ka" else "en", author=author.display_name
    )
