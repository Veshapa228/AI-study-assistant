"""Photo → study set: read photos of pages with the AI and keep the text as a document.

The text is saved as a Markdown document of the subject and processed like any upload, so the
usual notes, quizzes, flashcards and chat answers can use it. The photos themselves are not kept.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.ai.chat import ChatClient, ChatImage, ChatMessage
from app.ai.study_prompts import NO_STUDY_TEXT, build_photo_transcription_prompt
from app.application.documents import DocumentService
from app.application.usage_quotas import UsageQuotaService
from app.config.settings import Settings
from app.data.models.document import Document
from app.data.models.usage import LlmUsage
from app.data.models.user import User
from app.domain.attachments import clean_attachment_name, detect_attachment
from app.domain.exceptions import ServiceUnavailableError, ValidationError

logger = logging.getLogger(__name__)

PHOTOS_MAX = 6
PHOTO_MAX_BYTES = 10 * 1024 * 1024
TITLE_MAX = 120


@dataclass(frozen=True, slots=True)
class PhotoUpload:
    name: str | None
    data: bytes


class PhotoStudyService:
    def __init__(
        self, session: Session, settings: Settings, chat: ChatClient, documents: DocumentService
    ) -> None:
        self._session = session
        self._settings = settings
        self._chat = chat
        self._documents = documents
        self._quotas = UsageQuotaService(session, settings)

    def create_document(
        self, user: User, *, subject_id: uuid.UUID, photos: list[PhotoUpload], title: str = ""
    ) -> Document:
        """Read the photos into Markdown and queue it as a new document of the subject.

        Raises:
            ValidationError: No photos, too many, not pictures, or nothing to study on them.
        """
        if not photos:
            raise ValidationError("Add at least one photo.", details={"field": "files"})
        if len(photos) > PHOTOS_MAX:
            raise ValidationError(
                f"Add up to {PHOTOS_MAX} photos at a time.",
                details={"field": "files", "reason": "too_many_photos", "max": PHOTOS_MAX},
            )
        images: list[ChatImage] = []
        for photo in photos:
            kind = detect_attachment(clean_attachment_name(photo.name), photo.data)
            if not kind.is_image:
                raise ValidationError(
                    "Only photos (PNG, JPEG, GIF or WebP) can be read.",
                    details={"field": "files", "reason": "not_a_photo"},
                )
            images.append(ChatImage(content_type=kind.content_type, data=photo.data))

        self._quotas.ensure_chat_quota(user.id)
        self._quotas.ensure_embedding_quota(user.id)
        try:
            text, usage = self._chat.complete(
                [
                    ChatMessage(role="system", content=build_photo_transcription_prompt()),
                    ChatMessage(
                        role="user",
                        content=f"Here are {len(images)} photo(s). Copy their study content.",
                        images=tuple(images),
                    ),
                ],
                max_completion_tokens=self._settings.notes_max_completion_tokens,
            )
        except ServiceUnavailableError:
            raise
        except Exception as exc:
            logger.exception("Reading photos failed")
            raise ServiceUnavailableError(
                "The study assistant is temporarily unavailable. Please try again later."
            ) from exc
        self._session.add(
            LlmUsage(
                user_id=user.id,
                operation="photo_transcription",
                provider=usage.provider,
                model=usage.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
            )
        )
        markdown = text.strip()
        if not markdown or markdown == NO_STUDY_TEXT or len(markdown) < 20:
            raise ValidationError(
                "No study text was found on these photos. Try sharper photos of the page.",
                details={"field": "files", "reason": "no_study_text"},
            )
        clean_title = " ".join(title.split())[:TITLE_MAX] or _title_from(markdown)
        return self._documents.add_text_document(
            user, subject_id=subject_id, filename=f"{clean_title}.md", text=markdown
        )


def _title_from(markdown: str) -> str:
    """The first heading of the text, or a generic name."""
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            heading = stripped.lstrip("#").strip()
            if heading:
                return heading[:TITLE_MAX]
    return "Photo notes"
