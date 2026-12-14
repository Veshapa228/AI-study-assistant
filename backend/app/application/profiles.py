"""Public profiles: picture, "about me", the subjects someone is studying and a few stats.

A profile page is open to every signed-in user, or only to friends when its owner chooses so;
the name, username and picture are always shown, since they already appear in friend lists,
messages and competitions. People who blocked each other cannot see each other's profiles.
"""

from __future__ import annotations

import io
import uuid
from dataclasses import dataclass
from datetime import datetime

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.application.progress import ProgressService
from app.application.social import SocialService
from app.data.models.competition import Competition, CompetitionPlayer
from app.data.models.document import Document, Subject
from app.data.models.social import Friendship
from app.data.models.study import FlashcardDeck, Note, Quiz
from app.data.models.user import User
from app.documents.storage import FileStorage, avatar_storage_key
from app.domain.enums import (
    CompetitionPlayerStatus,
    CompetitionStatus,
    FriendshipStatus,
    ProfileVisibility,
)
from app.domain.exceptions import NotFoundError, UnsupportedFileTypeError, ValidationError
from app.domain.word_filter import ensure_clean

AVATAR_MAX_BYTES = 5 * 1024 * 1024
AVATAR_SIZE = 400
# Pillow refuses images above this many pixels (decompression bombs).
AVATAR_MAX_PIXELS = 40_000_000
ALLOWED_AVATAR_FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}
BIO_MAX_CHARS = 300
PROFILE_SUBJECTS_MAX = 12


@dataclass(frozen=True, slots=True)
class ProfileSubject:
    id: uuid.UUID
    name: str
    description: str | None
    document_count: int
    shown: bool


@dataclass(frozen=True, slots=True)
class ProfileStats:
    streak_days: int
    notes: int
    quizzes: int
    decks: int
    competitions_played: int
    competitions_won: int


@dataclass(frozen=True, slots=True)
class ProfileView:
    user: User
    relation: str  # self | friends | request_sent | request_received | none
    friendship_id: uuid.UUID | None
    visible: bool
    subjects: list[ProfileSubject]
    stats: ProfileStats | None
    member_since: datetime | None


def process_avatar(data: bytes) -> bytes:
    """Check an uploaded picture and return it as a square WebP without metadata."""
    Image.MAX_IMAGE_PIXELS = AVATAR_MAX_PIXELS
    try:
        with Image.open(io.BytesIO(data)) as probe:
            image_format = probe.format
            probe.verify()
        if image_format not in ALLOWED_AVATAR_FORMATS:
            raise UnsupportedFileTypeError(
                "Profile pictures must be JPEG, PNG, WebP or GIF images.",
                details={"field": "file"},
            )
        with Image.open(io.BytesIO(data)) as source:
            source.seek(0)  # the first frame of an animated GIF
            image = ImageOps.exif_transpose(source)
            image = image.convert("RGBA" if image.mode in {"RGBA", "LA", "P"} else "RGB")
            image = ImageOps.fit(image, (AVATAR_SIZE, AVATAR_SIZE), method=Image.Resampling.LANCZOS)
            output = io.BytesIO()
            # Saved fresh, so EXIF data such as the camera's GPS position is dropped.
            image.save(output, format="WEBP", quality=85, method=4)
            return output.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise UnsupportedFileTypeError(
            "That file is not an image we can use.", details={"field": "file"}
        ) from exc


class ProfileService:
    def __init__(self, session: Session) -> None:
        self._session = session

    # --- own profile ---------------------------------------------------------------------

    def subjects_for_editing(self, user: User) -> list[ProfileSubject]:
        return self._subjects(user.id, shown_only=False)

    def update(
        self,
        user: User,
        *,
        bio: str | None = None,
        visibility: ProfileVisibility | None = None,
        shown_subject_ids: list[uuid.UUID] | None = None,
    ) -> User:
        if bio is not None:
            cleaned = bio.strip()
            if len(cleaned) > BIO_MAX_CHARS:
                raise ValidationError(
                    f"About me can be at most {BIO_MAX_CHARS} characters.",
                    details={"field": "bio"},
                )
            ensure_clean(cleaned, field="bio")
            user.bio = cleaned or None
        if visibility is not None:
            user.profile_visibility = visibility.value
        if shown_subject_ids is not None:
            wanted = set(shown_subject_ids)
            if len(wanted) > PROFILE_SUBJECTS_MAX:
                raise ValidationError(
                    f"Show at most {PROFILE_SUBJECTS_MAX} subjects on your profile.",
                    details={"field": "shown_subject_ids"},
                )
            owned = set(self._session.scalars(select(Subject.id).where(Subject.user_id == user.id)))
            if not wanted <= owned:
                raise NotFoundError("Subject not found.")
            self._session.execute(
                update(Subject)
                .where(Subject.user_id == user.id)
                .values(show_on_profile=Subject.id.in_(wanted) if wanted else False)
            )
        self._session.flush()
        return user

    def set_avatar(self, user: User, data: bytes, storage: FileStorage) -> tuple[User, str | None]:
        """Store a new picture; returns the user and the old file's key, to delete after commit."""
        picture = process_avatar(data)
        old_key = avatar_storage_key(user.id, user.avatar_id) if user.avatar_id else None
        avatar_id = uuid.uuid4()
        storage.save_avatar(user_id=user.id, avatar_id=avatar_id, data=picture)
        user.avatar_id = avatar_id
        self._session.flush()
        return user, old_key

    def remove_avatar(self, user: User) -> str | None:
        old_key = avatar_storage_key(user.id, user.avatar_id) if user.avatar_id else None
        user.avatar_id = None
        self._session.flush()
        return old_key

    # --- someone's profile ---------------------------------------------------------------

    def view(self, viewer: User, username: str) -> ProfileView:
        target = self._session.scalar(
            select(User).where(
                User.username == username.strip().lstrip("@").lower(),
                User.is_active.is_(True),
            )
        )
        social = SocialService(self._session)
        if target is None or target.id in social.hidden_user_ids(viewer.id):
            raise NotFoundError("Profile not found.")

        relation, friendship_id = self._relation(viewer, target)
        visible = (
            relation in {"self", "friends"}
            or target.profile_visibility == ProfileVisibility.EVERYONE.value
        )
        return ProfileView(
            user=target,
            relation=relation,
            friendship_id=friendship_id,
            visible=visible,
            subjects=self._subjects(target.id, shown_only=True) if visible else [],
            stats=self._stats(target.id) if visible else None,
            member_since=target.created_at if visible else None,
        )

    def avatar_key(self, viewer: User, user_id: uuid.UUID, avatar_id: uuid.UUID) -> str:
        target = self._session.get(User, user_id)
        if (
            target is None
            or target.avatar_id != avatar_id
            or target.id in SocialService(self._session).hidden_user_ids(viewer.id)
        ):
            raise NotFoundError("Picture not found.")
        return avatar_storage_key(user_id, avatar_id)

    # --- helpers -------------------------------------------------------------------------

    def _relation(self, viewer: User, target: User) -> tuple[str, uuid.UUID | None]:
        if viewer.id == target.id:
            return "self", None
        low, high = sorted((viewer.id, target.id))
        friendship = self._session.scalar(
            select(Friendship).where(Friendship.user_low_id == low, Friendship.user_high_id == high)
        )
        if friendship is None:
            return "none", None
        if friendship.status == FriendshipStatus.ACCEPTED.value:
            return "friends", friendship.id
        if friendship.requester_id == viewer.id:
            return "request_sent", friendship.id
        return "request_received", friendship.id

    def _subjects(self, user_id: uuid.UUID, *, shown_only: bool) -> list[ProfileSubject]:
        document_count = (
            select(func.count(Document.id))
            .where(Document.subject_id == Subject.id)
            .correlate(Subject)
            .scalar_subquery()
        )
        query = (
            select(Subject, document_count)
            .where(Subject.user_id == user_id)
            .order_by(func.lower(Subject.name))
        )
        if shown_only:
            query = query.where(Subject.show_on_profile.is_(True)).limit(PROFILE_SUBJECTS_MAX)
        return [
            ProfileSubject(
                id=subject.id,
                name=subject.name,
                description=subject.description,
                document_count=int(count or 0),
                shown=subject.show_on_profile,
            )
            for subject, count in self._session.execute(query)
        ]

    def _count(
        self, model: type[Note] | type[Quiz] | type[FlashcardDeck], user_id: uuid.UUID
    ) -> int:
        return int(
            self._session.scalar(
                select(func.count()).select_from(model).where(model.user_id == user_id)
            )
            or 0
        )

    def _stats(self, user_id: uuid.UUID) -> ProfileStats:
        played = (
            select(CompetitionPlayer.competition_id, CompetitionPlayer.score)
            .join(Competition, Competition.id == CompetitionPlayer.competition_id)
            .where(
                CompetitionPlayer.user_id == user_id,
                CompetitionPlayer.status != CompetitionPlayerStatus.INVITED.value,
                Competition.status == CompetitionStatus.FINISHED.value,
            )
            .subquery()
        )
        top = (
            select(
                CompetitionPlayer.competition_id,
                func.max(CompetitionPlayer.score).label("top"),
            )
            .where(
                CompetitionPlayer.competition_id.in_(select(played.c.competition_id)),
                CompetitionPlayer.status != CompetitionPlayerStatus.INVITED.value,
            )
            .group_by(CompetitionPlayer.competition_id)
            .subquery()
        )
        played_count, won_count = self._session.execute(
            select(
                func.count(),
                func.count().filter(played.c.score == top.c.top, played.c.score > 0),
            )
            .select_from(played)
            .join(top, top.c.competition_id == played.c.competition_id)
        ).one()
        return ProfileStats(
            streak_days=ProgressService(self._session).streak_days(user_id),
            notes=self._count(Note, user_id),
            quizzes=self._count(Quiz, user_id),
            decks=self._count(FlashcardDeck, user_id),
            competitions_played=int(played_count or 0),
            competitions_won=int(won_count or 0),
        )
