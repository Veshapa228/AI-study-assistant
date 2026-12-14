"""Public profile request and response bodies."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.social import PublicUserOut


class ProfileSubjectOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    document_count: int
    shown: bool


class ProfileStatsOut(BaseModel):
    streak_days: int
    notes: int
    quizzes: int
    decks: int
    competitions_played: int
    competitions_won: int


class ProfileOut(BaseModel):
    """Someone's profile page. Hidden parts are empty when only friends may see them."""

    user: PublicUserOut
    relation: Literal["self", "friends", "request_sent", "request_received", "none"]
    friendship_id: uuid.UUID | None
    visible: bool
    bio: str | None
    subjects: list[ProfileSubjectOut]
    stats: ProfileStatsOut | None
    member_since: datetime | None


class MyProfileOut(BaseModel):
    """The signed-in person's own profile settings."""

    user: PublicUserOut
    bio: str | None
    visibility: Literal["everyone", "friends"]
    subjects: list[ProfileSubjectOut]


class MyProfileUpdate(BaseModel):
    """Fields that are left out stay unchanged."""

    bio: str | None = Field(default=None, max_length=300)
    visibility: Literal["everyone", "friends"] | None = None
    shown_subject_ids: list[uuid.UUID] | None = Field(default=None, max_length=12)


class NoteLinkOut(BaseModel):
    share_token: str


class PublicNoteOut(BaseModel):
    """A note opened through its public link (no sign-in needed)."""

    title: str
    content: str
    subject_name: str | None
    author: str
    created_at: datetime
    updated_at: datetime
