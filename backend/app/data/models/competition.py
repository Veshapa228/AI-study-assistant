"""Live quiz competitions between friends (social, stage 3)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.data.models.base import Base
from app.data.models.mixins import CreatedAtMixin, TimestampMixin
from app.domain.enums import CompetitionPlayerStatus, CompetitionSource, CompetitionStatus


def _values(enum: type[CompetitionStatus | CompetitionSource | CompetitionPlayerStatus]) -> str:
    return ", ".join(f"'{member.value}'" for member in enum)


class Competition(TimestampMixin, Base):
    """A room hosted by one user where friends answer the same questions at the same time.

    The game clock lives in the database: ``question_started_at`` is when the current question
    opens (it may lie a few seconds in the future, for the countdown), and ``question_ended_at``
    is set early when every player has answered. Everything else is computed from those.
    """

    __tablename__ = "competitions"
    __table_args__ = (
        # Indexes on foreign keys keep cascading deletes from scanning the table.
        Index("ix_competitions_rematch_of_id", "rematch_of_id"),
        CheckConstraint(f"status IN ({_values(CompetitionStatus)})", name="competition_status"),
        CheckConstraint(f"source IN ({_values(CompetitionSource)})", name="competition_source"),
        CheckConstraint("question_seconds BETWEEN 5 AND 120", name="competition_question_seconds"),
        Index("ix_competitions_host_id_status", "host_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    host_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    join_code: Mapped[str] = mapped_column(String(12), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    question_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    current_index: Mapped[int] = mapped_column(Integer, nullable=False, server_default="-1")
    question_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    question_ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rematch_of_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("competitions.id", ondelete="SET NULL")
    )


class CompetitionQuestion(Base):
    """A question frozen into a competition, so later edits elsewhere cannot change the game."""

    __tablename__ = "competition_questions"
    __table_args__ = (
        UniqueConstraint("competition_id", "position", name="uq_competition_questions_position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    competition_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("competitions.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    correct_answer: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class CompetitionPlayer(CreatedAtMixin, Base):
    """An invited, joined or departed person in a competition, with their running score."""

    __tablename__ = "competition_players"
    __table_args__ = (
        UniqueConstraint("competition_id", "user_id", name="uq_competition_players_user"),
        CheckConstraint(
            f"status IN ({_values(CompetitionPlayerStatus)})", name="competition_player_status"
        ),
        Index("ix_competition_players_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    competition_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("competitions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CompetitionAnswer(Base):
    """One player's answer to one question; at most one per player and question."""

    __tablename__ = "competition_answers"
    __table_args__ = (
        # Indexes on foreign keys keep cascading deletes from scanning the table.
        Index("ix_competition_answers_user_id", "user_id"),
        UniqueConstraint(
            "competition_id", "position", "user_id", name="uq_competition_answers_once"
        ),
        CheckConstraint("points >= 0", name="competition_answer_points"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    competition_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("competitions.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    points: Mapped[int] = mapped_column(Integer, nullable=False)
    answered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
