"""Public profiles: viewing someone's profile and editing your own (picture, about me, subjects)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Response, UploadFile, status

from app.api.dependencies import CurrentAuthDep, DbSessionDep, StorageDep
from app.api.routers.documents import _read_upload_streaming
from app.api.users_http import public_user
from app.application.profiles import (
    AVATAR_MAX_BYTES,
    ProfileService,
    ProfileStats,
    ProfileSubject,
)
from app.data.models.user import User
from app.domain.enums import ProfileVisibility
from app.domain.exceptions import NotFoundError
from app.schemas.profile import (
    MyProfileOut,
    MyProfileUpdate,
    ProfileOut,
    ProfileStatsOut,
    ProfileSubjectOut,
)

router = APIRouter(prefix="/profiles", tags=["profiles"])


def _subject(subject: ProfileSubject) -> ProfileSubjectOut:
    return ProfileSubjectOut(
        id=subject.id,
        name=subject.name,
        description=subject.description,
        document_count=subject.document_count,
        shown=subject.shown,
    )


def _stats(stats: ProfileStats) -> ProfileStatsOut:
    return ProfileStatsOut(
        streak_days=stats.streak_days,
        notes=stats.notes,
        quizzes=stats.quizzes,
        decks=stats.decks,
        competitions_played=stats.competitions_played,
        competitions_won=stats.competitions_won,
    )


def _mine(user: User, service: ProfileService) -> MyProfileOut:
    return MyProfileOut(
        user=public_user(user),
        bio=user.bio,
        visibility=ProfileVisibility(user.profile_visibility).value,
        subjects=[_subject(item) for item in service.subjects_for_editing(user)],
    )


@router.get("/me")
def get_my_profile(auth: CurrentAuthDep, session: DbSessionDep) -> MyProfileOut:
    return _mine(auth.user, ProfileService(session))


@router.patch("/me")
def update_my_profile(
    body: MyProfileUpdate, auth: CurrentAuthDep, session: DbSessionDep
) -> MyProfileOut:
    service = ProfileService(session)
    service.update(
        auth.user,
        bio=body.bio,
        visibility=ProfileVisibility(body.visibility) if body.visibility else None,
        shown_subject_ids=body.shown_subject_ids,
    )
    session.commit()
    return _mine(auth.user, service)


@router.put("/me/avatar")
def upload_avatar(
    file: Annotated[UploadFile, File()],
    auth: CurrentAuthDep,
    session: DbSessionDep,
    storage: StorageDep,
) -> MyProfileOut:
    """Set a new profile picture (JPEG, PNG, WebP or GIF up to 5 MB, cropped to a square)."""
    data = _read_upload_streaming(file, max_bytes=AVATAR_MAX_BYTES)
    service = ProfileService(session)
    user, old_key = service.set_avatar(auth.user, data, storage)
    new_key = f"{user.id}/avatar/{user.avatar_id}.webp"
    try:
        session.commit()
    except Exception:
        storage.delete(new_key)
        raise
    if old_key:
        storage.delete(old_key)
    return _mine(user, service)


@router.delete("/me/avatar")
def delete_avatar(auth: CurrentAuthDep, session: DbSessionDep, storage: StorageDep) -> MyProfileOut:
    service = ProfileService(session)
    old_key = service.remove_avatar(auth.user)
    session.commit()
    if old_key:
        storage.delete(old_key)
    return _mine(auth.user, service)


@router.get("/{user_id}/avatar/{avatar_id}")
def get_avatar(
    user_id: uuid.UUID,
    avatar_id: uuid.UUID,
    auth: CurrentAuthDep,
    session: DbSessionDep,
    storage: StorageDep,
) -> Response:
    """A profile picture. Its address changes with every new picture, so it can be cached."""
    key = ProfileService(session).avatar_key(auth.user, user_id, avatar_id)
    try:
        data = storage.read(key)
    except FileNotFoundError as exc:
        raise NotFoundError("Picture not found.") from exc
    return Response(
        content=data,
        media_type="image/webp",
        headers={
            "Cache-Control": "private, max-age=604800, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{username}", status_code=status.HTTP_200_OK)
def get_profile(username: str, auth: CurrentAuthDep, session: DbSessionDep) -> ProfileOut:
    view = ProfileService(session).view(auth.user, username)
    return ProfileOut(
        user=public_user(view.user),
        relation=view.relation,
        friendship_id=view.friendship_id,
        visible=view.visible,
        bio=view.user.bio if view.visible else None,
        subjects=[_subject(item) for item in view.subjects],
        stats=_stats(view.stats) if view.stats else None,
        member_since=view.member_since,
    )
