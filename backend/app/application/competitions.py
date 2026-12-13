"""Live quiz competitions between friends (social, stage 3).

Everyone in a room sees the same question at the same time. There is no game server process:
the clock is stored on the competition row, and whoever polls next moves the game forward
(``_sync``). Phases, in order, for each question::

    countdown (only before the first question) -> question -> reveal -> next question ...

A question closes when its time runs out or when every joined player has answered.
"""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application.notifications import NotificationService
from app.application.social import SocialService
from app.application.study_tools import StudyToolsService
from app.data.models.competition import (
    Competition,
    CompetitionAnswer,
    CompetitionPlayer,
    CompetitionQuestion,
)
from app.data.models.document import Subject
from app.data.models.study import Quiz, QuizQuestion
from app.data.models.user import User
from app.domain.enums import (
    CompetitionPlayerStatus,
    CompetitionSource,
    CompetitionStatus,
    NotificationEventType,
    QuestionType,
)
from app.domain.exceptions import ConflictError, NotFoundError, ValidationError

QUESTION_COUNT_MIN = 3
QUESTION_COUNT_MAX = 15
QUESTION_SECONDS_CHOICES = (10, 20, 30)
COUNTDOWN_SECONDS = 3
REVEAL_SECONDS = 6
ANSWER_GRACE = timedelta(milliseconds=1500)  # network delay after the visible deadline
MAX_PLAYERS = 20
MAX_OPEN_ROOMS = 3
LOBBY_LIFETIME = timedelta(hours=6)
BASE_POINTS = 500
SPEED_POINTS = 500
TOPIC_MAX = 200
JOIN_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I look-alikes
JOIN_CODE_LENGTH = 6

_OPEN = (CompetitionStatus.LOBBY.value, CompetitionStatus.RUNNING.value)


@dataclass
class Phase:
    """Where a running game is at a given moment."""

    name: str  # lobby | countdown | question | reveal | finished | cancelled
    remaining: timedelta = field(default_factory=timedelta)


@dataclass
class PlayerView:
    player: CompetitionPlayer
    user: User
    answered: bool = False
    last_points: int | None = None
    last_correct: bool | None = None


@dataclass
class CompetitionView:
    """Everything one user may see of a room at one moment."""

    competition: Competition
    host: User
    phase: Phase
    question_count: int
    players: list[PlayerView]
    me: CompetitionPlayer | None
    question: CompetitionQuestion | None = None
    my_answer: CompetitionAnswer | None = None
    answered_count: int = 0
    reveal: bool = False
    questions: list[CompetitionQuestion] = field(default_factory=list)
    rematch_id: uuid.UUID | None = None
    # Who won: shown on their name plate in the finished room and in the next round's lobby.
    champion_ids: list[uuid.UUID] = field(default_factory=list)

    @property
    def is_host(self) -> bool:
        return self.me is not None and self.me.user_id == self.competition.host_id


@dataclass
class CompetitionSummary:
    competition: Competition
    host: User
    my_status: str | None
    player_count: int
    question_count: int


def points_for(*, correct: bool, elapsed: timedelta, seconds: int) -> int:
    """500 for a right answer plus up to 500 more for speed; wrong answers score nothing."""
    if not correct:
        return 0
    used = min(max(elapsed.total_seconds(), 0.0), float(seconds))
    return BASE_POINTS + round(SPEED_POINTS * (1 - used / seconds))


def phase_at(competition: Competition, now: datetime) -> tuple[Phase, bool]:
    """The phase at ``now`` and whether the game should already have moved on."""
    if competition.status == CompetitionStatus.LOBBY.value:
        return Phase("lobby"), False
    if competition.status != CompetitionStatus.RUNNING.value:
        return Phase(competition.status), False
    start = competition.question_started_at
    if start is None:  # pragma: no cover - a running game always has a clock
        return Phase("question"), False
    if now < start:
        return Phase("countdown", start - now), False
    end = _question_end(competition)
    if now < end:
        return Phase("question", end - now), False
    reveal_end = end + timedelta(seconds=REVEAL_SECONDS)
    if now < reveal_end:
        return Phase("reveal", reveal_end - now), False
    return Phase("reveal"), True


def _question_end(competition: Competition) -> datetime:
    assert competition.question_started_at is not None  # noqa: S101 - checked by callers
    deadline = competition.question_started_at + timedelta(seconds=competition.question_seconds)
    if competition.question_ended_at is not None:
        return min(deadline, competition.question_ended_at)
    return deadline


class CompetitionService:
    def __init__(self, session: Session, *, now: Callable[[], datetime] | None = None) -> None:
        self._session = session
        self._now = now or (lambda: datetime.now(UTC))
        self._social = SocialService(session)
        self._notifications = NotificationService(session)

    # --- creating ------------------------------------------------------------------------

    def create(
        self,
        host: User,
        *,
        source: CompetitionSource,
        question_count: int,
        question_seconds: int,
        study_tools: StudyToolsService | None = None,
        subject_id: uuid.UUID | None = None,
        document_id: uuid.UUID | None = None,
        topic: str | None = None,
        quiz_id: uuid.UUID | None = None,
        language_hint: str = "English",
    ) -> Competition:
        if not QUESTION_COUNT_MIN <= question_count <= QUESTION_COUNT_MAX:
            raise ValidationError(
                f"Choose between {QUESTION_COUNT_MIN} and {QUESTION_COUNT_MAX} questions.",
                details={"field": "question_count"},
            )
        if question_seconds not in QUESTION_SECONDS_CHOICES:
            raise ValidationError(
                "Choose 10, 20 or 30 seconds per question.",
                details={"field": "question_seconds"},
            )
        self._expire_old_lobbies(host.id)
        open_rooms = self._session.scalar(
            select(func.count())
            .select_from(Competition)
            .where(Competition.host_id == host.id, Competition.status.in_(_OPEN))
        )
        if (open_rooms or 0) >= MAX_OPEN_ROOMS:
            raise ConflictError(
                "Finish or cancel one of your open competitions first.",
                details={"reason": "too_many_rooms"},
            )

        items: list[dict[str, Any]]
        if source is CompetitionSource.QUIZ:
            if quiz_id is None:
                raise ValidationError("Choose a quiz.", details={"field": "quiz_id"})
            title, items = self._items_from_quiz(host.id, quiz_id, question_count)
        else:
            if study_tools is None:  # pragma: no cover - the router always passes it
                raise ValidationError("Question generation is not available.")
            if source is CompetitionSource.DOCUMENTS:
                if subject_id is None:
                    raise ValidationError("Choose a subject.", details={"field": "subject_id"})
                subject = self._session.get(Subject, subject_id)
                title = subject.name if subject and subject.user_id == host.id else ""
                topic = None
            else:
                topic = (topic or "").strip()[:TOPIC_MAX]
                if not topic:
                    raise ValidationError(
                        "Describe a topic for the quiz.", details={"field": "topic"}
                    )
                title = topic
                subject_id = document_id = None
            items = study_tools.generate_competition_questions(
                host.id,
                subject_id=subject_id,
                document_id=document_id,
                topic=topic,
                question_count=question_count,
                language_hint=language_hint,
            )

        competition = self._insert_competition(
            host_id=host.id,
            title=(title or "Quiz competition")[:200],
            source=source.value,
            question_seconds=question_seconds,
        )
        for position, item in enumerate(items):
            self._session.add(
                CompetitionQuestion(
                    competition_id=competition.id,
                    position=position,
                    question_text=item["question_text"],
                    options=list(item["options"]),
                    correct_answer=item["correct_answer"],
                    explanation=item.get("explanation") or "",
                )
            )
        self._add_player(competition.id, host.id, CompetitionPlayerStatus.JOINED)
        self._session.flush()
        return competition

    def rematch(self, host: User, competition_id: uuid.UUID) -> Competition:
        old = self._hosted(host, competition_id)
        if old.status != CompetitionStatus.FINISHED.value:
            raise ConflictError(
                "A rematch can start once the game is over.",
                details={"reason": "competition_not_finished"},
            )
        existing = self._rematch_of(old.id)
        if existing is not None:
            return existing
        competition = self._insert_competition(
            host_id=host.id,
            title=old.title,
            source=old.source,
            question_seconds=old.question_seconds,
            rematch_of_id=old.id,
        )
        for question in self._questions(old.id):
            options = list(question.options)
            secrets.SystemRandom().shuffle(options)  # same questions, fresh option order
            self._session.add(
                CompetitionQuestion(
                    competition_id=competition.id,
                    position=question.position,
                    question_text=question.question_text,
                    options=options,
                    correct_answer=question.correct_answer,
                    explanation=question.explanation,
                )
            )
        self._add_player(competition.id, host.id, CompetitionPlayerStatus.JOINED)
        self._session.flush()
        friends = self._social.friend_ids(host.id)
        others = [
            p.user_id
            for p in self._players(old.id)
            if p.user_id != host.id
            and p.status != CompetitionPlayerStatus.INVITED.value
            and p.user_id in friends
        ]
        self._invite_users(host, competition, others)
        return competition

    # --- lobby ---------------------------------------------------------------------------

    def invite(self, host: User, competition_id: uuid.UUID, user_ids: list[uuid.UUID]) -> int:
        competition = self._hosted(host, competition_id)
        self._require_lobby(competition)
        friends = self._social.friend_ids(host.id)
        targets = [uid for uid in dict.fromkeys(user_ids) if uid in friends]
        if not targets:
            raise ValidationError(
                "Choose at least one friend.", details={"reason": "no_recipients"}
            )
        return self._invite_users(host, competition, targets)

    def find_by_code(self, user: User, code: str) -> CompetitionSummary:
        competition = self._session.scalar(
            select(Competition).where(Competition.join_code == code.strip().upper())
        )
        if competition is None or not self._may_see(user, competition):
            raise NotFoundError("Competition not found.")
        return self._summaries([competition], user.id)[0]

    def join(self, user: User, competition_id: uuid.UUID) -> None:
        competition = self._session.get(Competition, competition_id)
        if competition is None or not self._may_see(user, competition):
            raise NotFoundError("Competition not found.")
        self._sync(competition)
        player = self._player(competition.id, user.id)
        if player is not None and player.status == CompetitionPlayerStatus.JOINED.value:
            return
        self._require_lobby(competition)
        joined = self._session.scalar(
            select(func.count())
            .select_from(CompetitionPlayer)
            .where(
                CompetitionPlayer.competition_id == competition.id,
                CompetitionPlayer.status == CompetitionPlayerStatus.JOINED.value,
            )
        )
        if (joined or 0) >= MAX_PLAYERS:
            raise ConflictError("This room is full.", details={"reason": "room_full"})
        if player is None:
            self._add_player(competition.id, user.id, CompetitionPlayerStatus.JOINED)
        else:
            player.status = CompetitionPlayerStatus.JOINED.value
            player.joined_at = self._now()

    def leave(self, user: User, competition_id: uuid.UUID) -> None:
        competition = self._visible(user, competition_id)
        if competition.host_id == user.id:
            if competition.status in _OPEN:
                self._cancel(competition)
            return
        player = self._player(competition.id, user.id)
        if player is not None and player.status != CompetitionPlayerStatus.LEFT.value:
            player.status = CompetitionPlayerStatus.LEFT.value
            self._session.flush()
            if competition.status == CompetitionStatus.RUNNING.value:
                self._close_if_everyone_answered(competition)

    def cancel(self, host: User, competition_id: uuid.UUID) -> None:
        competition = self._hosted(host, competition_id)
        if competition.status in _OPEN:
            self._cancel(competition)

    def remove_question(self, host: User, competition_id: uuid.UUID, position: int) -> None:
        competition = self._hosted(host, competition_id)
        self._require_lobby(competition)
        questions = self._questions(competition.id)
        if len(questions) <= 1:
            raise ConflictError(
                "A competition needs at least one question.",
                details={"reason": "last_question"},
            )
        target = next((q for q in questions if q.position == position), None)
        if target is None:
            raise NotFoundError("Question not found.")
        self._session.delete(target)
        self._session.flush()
        remaining = [q for q in questions if q is not target]
        # Renumber in two steps so no update ever collides with the unique (room, position).
        for index, question in enumerate(remaining):
            question.position = -1 - index
        self._session.flush()
        for index, question in enumerate(remaining):
            question.position = index
        self._session.flush()

    def start(self, host: User, competition_id: uuid.UUID) -> None:
        competition = self._hosted(host, competition_id, lock=True)
        self._require_lobby(competition)
        joined = [
            p
            for p in self._players(competition.id)
            if p.status == CompetitionPlayerStatus.JOINED.value
        ]
        if len(joined) < 2:
            raise ConflictError(
                "Wait until at least one friend has joined.",
                details={"reason": "not_enough_players"},
            )
        now = self._now()
        competition.status = CompetitionStatus.RUNNING.value
        competition.started_at = now
        competition.current_index = 0
        competition.question_started_at = now + timedelta(seconds=COUNTDOWN_SECONDS)
        competition.question_ended_at = None

    # --- playing -------------------------------------------------------------------------

    def answer(
        self, user: User, competition_id: uuid.UUID, *, position: int, answer: str
    ) -> CompetitionAnswer:
        competition = self._visible(user, competition_id)
        self._sync(competition)
        player = self._player(competition.id, user.id)
        if player is None or player.status != CompetitionPlayerStatus.JOINED.value:
            raise ConflictError(
                "You are not playing in this competition.", details={"reason": "not_playing"}
            )
        now = self._now()
        phase, _ = phase_at(competition, now)
        late = (
            phase.name == "reveal"
            and competition.question_started_at is not None
            and now <= _question_end(competition) + ANSWER_GRACE
        )
        if (
            competition.status != CompetitionStatus.RUNNING.value
            or position != competition.current_index
            or (phase.name != "question" and not late)
        ):
            raise ConflictError("This question is closed.", details={"reason": "question_closed"})
        question = self._question(competition.id, position)
        if answer not in question.options:
            raise ValidationError("Choose one of the options.", details={"field": "answer"})
        assert competition.question_started_at is not None  # noqa: S101 - running game
        correct = answer == question.correct_answer
        points = points_for(
            correct=correct,
            elapsed=now - competition.question_started_at,
            seconds=competition.question_seconds,
        )
        row = CompetitionAnswer(
            competition_id=competition.id,
            position=position,
            user_id=user.id,
            answer=answer,
            is_correct=correct,
            points=points,
            answered_at=now,
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
        except IntegrityError as exc:
            raise ConflictError(
                "You already answered this question.", details={"reason": "already_answered"}
            ) from exc
        self._session.execute(
            update(CompetitionPlayer)
            .where(CompetitionPlayer.id == player.id)
            .values(
                score=CompetitionPlayer.score + points,
                correct_count=CompetitionPlayer.correct_count + (1 if correct else 0),
            )
        )
        self._close_if_everyone_answered(competition)
        return row

    def view(self, user: User, competition_id: uuid.UUID) -> CompetitionView:
        competition = self._visible(user, competition_id)
        self._sync(competition)
        now = self._now()
        phase, _ = phase_at(competition, now)
        if competition.status == CompetitionStatus.LOBBY.value:
            phase = Phase("lobby")
        players = self._players(competition.id)
        users = {
            u.id: u
            for u in self._session.scalars(
                select(User).where(User.id.in_([p.user_id for p in players] or [uuid.uuid4()]))
            )
        }
        host = users.get(competition.host_id) or self._session.get(User, competition.host_id)
        assert host is not None  # noqa: S101 - host row is cascaded with the competition
        me = next((p for p in players if p.user_id == user.id), None)
        questions = self._questions(competition.id)
        view = CompetitionView(
            competition=competition,
            host=host,
            phase=phase,
            question_count=len(questions),
            players=[],
            me=me,
        )
        current_answers: dict[uuid.UUID, CompetitionAnswer] = {}
        if phase.name in {"question", "reveal"} and 0 <= competition.current_index < len(questions):
            view.question = questions[competition.current_index]
            current_answers = {
                a.user_id: a
                for a in self._session.scalars(
                    select(CompetitionAnswer).where(
                        CompetitionAnswer.competition_id == competition.id,
                        CompetitionAnswer.position == competition.current_index,
                    )
                )
            }
            view.my_answer = current_answers.get(user.id)
            view.answered_count = len(current_answers)
            view.reveal = phase.name == "reveal"
        for p in players:
            if p.user_id not in users:
                continue
            if competition.status != CompetitionStatus.LOBBY.value and (
                p.status == CompetitionPlayerStatus.INVITED.value
            ):
                continue  # invitations that were never accepted no longer matter
            answer_row = current_answers.get(p.user_id)
            view.players.append(
                PlayerView(
                    player=p,
                    user=users[p.user_id],
                    answered=answer_row is not None,
                    last_points=answer_row.points if (view.reveal and answer_row) else None,
                    last_correct=answer_row.is_correct if (view.reveal and answer_row) else None,
                )
            )
        if competition.status == CompetitionStatus.LOBBY.value:
            view.players.sort(key=lambda v: (v.player.status != "joined", v.player.created_at))
        else:
            view.players.sort(key=lambda v: (-v.player.score, v.user.display_name.lower()))
        # The host previews the questions in the lobby; everyone can review them at the end.
        if (competition.status == CompetitionStatus.LOBBY.value and view.is_host) or (
            competition.status == CompetitionStatus.FINISHED.value
        ):
            view.questions = questions
        if competition.status == CompetitionStatus.FINISHED.value:
            view.champion_ids = self._winner_ids(competition.id)
        elif competition.status == CompetitionStatus.LOBBY.value and competition.rematch_of_id:
            view.champion_ids = self._winner_ids(competition.rematch_of_id)
        if competition.status == CompetitionStatus.FINISHED.value:
            rematch = self._rematch_of(competition.id)
            if rematch is not None and (
                rematch.host_id == user.id or self._player(rematch.id, user.id) is not None
            ):
                view.rematch_id = rematch.id
        return view

    def list_for_user(self, user: User) -> list[CompetitionSummary]:
        self._expire_old_lobbies(user.id)
        rows = list(
            self._session.scalars(
                select(Competition)
                .join(CompetitionPlayer, CompetitionPlayer.competition_id == Competition.id)
                .where(
                    CompetitionPlayer.user_id == user.id,
                    CompetitionPlayer.status != CompetitionPlayerStatus.LEFT.value,
                    Competition.status != CompetitionStatus.CANCELLED.value,
                )
                .order_by(Competition.created_at.desc())
                .limit(30)
            )
        )
        visible = []
        for competition in rows:
            self._sync(competition)
            if competition.status == CompetitionStatus.CANCELLED.value:
                continue
            player = self._player(competition.id, user.id)
            # A lapsed invitation to a game that already started is just noise.
            if (
                player is not None
                and player.status == CompetitionPlayerStatus.INVITED.value
                and competition.status != CompetitionStatus.LOBBY.value
            ):
                continue
            visible.append(competition)
        return self._summaries(visible, user.id)

    # --- internals -----------------------------------------------------------------------

    def _sync(self, competition: Competition) -> None:
        """Move a running game forward to where the clock says it should be."""
        now = self._now()
        if (
            competition.status == CompetitionStatus.LOBBY.value
            and competition.created_at is not None
            and competition.created_at < now - LOBBY_LIFETIME
        ):
            self._cancel(competition)
            return
        _, due = phase_at(competition, now)
        if not due:
            return
        locked = self._session.get(
            Competition, competition.id, with_for_update=True, populate_existing=True
        )
        assert locked is not None  # noqa: S101 - the row was just read
        total = len(self._questions(locked.id))
        while True:
            _, due = phase_at(locked, now)
            if not due:
                break
            reveal_end = _question_end(locked) + timedelta(seconds=REVEAL_SECONDS)
            if locked.current_index + 1 >= total:
                locked.status = CompetitionStatus.FINISHED.value
                locked.finished_at = reveal_end
                break
            locked.current_index += 1
            locked.question_started_at = reveal_end
            locked.question_ended_at = None
        self._session.flush()

    def _close_if_everyone_answered(self, competition: Competition) -> None:
        if competition.status != CompetitionStatus.RUNNING.value:
            return
        joined = self._session.scalar(
            select(func.count())
            .select_from(CompetitionPlayer)
            .where(
                CompetitionPlayer.competition_id == competition.id,
                CompetitionPlayer.status == CompetitionPlayerStatus.JOINED.value,
            )
        )
        answered = self._session.scalar(
            select(func.count())
            .select_from(CompetitionAnswer)
            .join(
                CompetitionPlayer,
                (CompetitionPlayer.competition_id == CompetitionAnswer.competition_id)
                & (CompetitionPlayer.user_id == CompetitionAnswer.user_id),
            )
            .where(
                CompetitionAnswer.competition_id == competition.id,
                CompetitionAnswer.position == competition.current_index,
                CompetitionPlayer.status == CompetitionPlayerStatus.JOINED.value,
            )
        )
        if (answered or 0) < (joined or 0):
            return
        locked = self._session.get(
            Competition, competition.id, with_for_update=True, populate_existing=True
        )
        now = self._now()
        if (
            locked is not None
            and locked.status == CompetitionStatus.RUNNING.value
            and locked.question_ended_at is None
            and locked.question_started_at is not None
            and now >= locked.question_started_at
        ):
            locked.question_ended_at = now

    def _invite_users(self, host: User, competition: Competition, user_ids: list[uuid.UUID]) -> int:
        invited = 0
        for user_id in user_ids:
            if user_id == host.id:
                continue
            player = self._player(competition.id, user_id)
            if player is None:
                self._add_player(competition.id, user_id, CompetitionPlayerStatus.INVITED)
            elif player.status == CompetitionPlayerStatus.LEFT.value:
                player.status = CompetitionPlayerStatus.INVITED.value
            else:
                continue
            self._notifications.create(
                user_id,
                NotificationEventType.COMPETITION_INVITE,
                resource_type="competition",
                resource_id=competition.id,
                resource_title=host.display_name,
                href=f"/competitions.html?room={competition.id}",
            )
            invited += 1
        self._session.flush()
        return invited

    def _insert_competition(self, **values: Any) -> Competition:
        for _ in range(8):
            code = "".join(secrets.choice(JOIN_CODE_ALPHABET) for _ in range(JOIN_CODE_LENGTH))
            competition = Competition(
                join_code=code,
                status=CompetitionStatus.LOBBY.value,
                current_index=-1,
                **values,
            )
            try:
                with self._session.begin_nested():
                    self._session.add(competition)
                return competition
            except IntegrityError:
                continue
        raise ConflictError("Could not create a room. Please try again.")  # pragma: no cover

    def _items_from_quiz(
        self, user_id: uuid.UUID, quiz_id: uuid.UUID, question_count: int
    ) -> tuple[str, list[dict[str, Any]]]:
        quiz = self._session.get(Quiz, quiz_id)
        if quiz is None or quiz.user_id != user_id:
            raise NotFoundError("Quiz not found.")
        questions = list(
            self._session.scalars(
                select(QuizQuestion)
                .where(QuizQuestion.quiz_id == quiz.id)
                .order_by(QuizQuestion.position)
            )
        )
        items = [
            {
                "question_text": q.question_text,
                "options": list(q.options),
                "correct_answer": q.correct_answer,
                "explanation": q.explanation or "",
            }
            for q in questions
            if q.question_type in {QuestionType.MCQ.value, QuestionType.TRUE_FALSE.value}
            and isinstance(q.options, list)
            and len(q.options) >= 2
            and q.correct_answer in q.options
        ][:question_count]
        if not items:
            raise ValidationError(
                "That quiz has no multiple-choice questions to play.",
                details={"reason": "quiz_unplayable"},
            )
        return quiz.title, items

    def _summaries(
        self, competitions: list[Competition], user_id: uuid.UUID
    ) -> list[CompetitionSummary]:
        if not competitions:
            return []
        ids = [c.id for c in competitions]
        joined_counts = dict(
            self._session.execute(
                select(CompetitionPlayer.competition_id, func.count())
                .where(
                    CompetitionPlayer.competition_id.in_(ids),
                    CompetitionPlayer.status == CompetitionPlayerStatus.JOINED.value,
                )
                .group_by(CompetitionPlayer.competition_id)
            ).all()
        )
        question_counts = dict(
            self._session.execute(
                select(CompetitionQuestion.competition_id, func.count())
                .where(CompetitionQuestion.competition_id.in_(ids))
                .group_by(CompetitionQuestion.competition_id)
            ).all()
        )
        my_status = dict(
            self._session.execute(
                select(CompetitionPlayer.competition_id, CompetitionPlayer.status).where(
                    CompetitionPlayer.competition_id.in_(ids),
                    CompetitionPlayer.user_id == user_id,
                )
            ).all()
        )
        hosts = {
            u.id: u
            for u in self._session.scalars(
                select(User).where(User.id.in_({c.host_id for c in competitions}))
            )
        }
        return [
            CompetitionSummary(
                competition=c,
                host=hosts[c.host_id],
                my_status=my_status.get(c.id),
                player_count=joined_counts.get(c.id, 0),
                question_count=question_counts.get(c.id, 0),
            )
            for c in competitions
            if c.host_id in hosts
        ]

    def _may_see(self, user: User, competition: Competition) -> bool:
        if competition.host_id == user.id or self._player(competition.id, user.id) is not None:
            return True
        return self._social.are_friends(user.id, competition.host_id)

    def _visible(self, user: User, competition_id: uuid.UUID) -> Competition:
        competition = self._session.get(Competition, competition_id)
        if competition is None or not self._may_see(user, competition):
            raise NotFoundError("Competition not found.")
        return competition

    def _hosted(self, host: User, competition_id: uuid.UUID, *, lock: bool = False) -> Competition:
        competition = self._session.get(
            Competition, competition_id, with_for_update=lock or None, populate_existing=lock
        )
        if competition is None or not self._may_see(host, competition):
            raise NotFoundError("Competition not found.")
        if competition.host_id != host.id:
            raise ConflictError("Only the host can do that.", details={"reason": "not_host"})
        self._sync(competition)
        return competition

    def _require_lobby(self, competition: Competition) -> None:
        if competition.status != CompetitionStatus.LOBBY.value:
            raise ConflictError(
                "This competition has already started or ended.",
                details={"reason": "competition_closed"},
            )

    def _cancel(self, competition: Competition) -> None:
        competition.status = CompetitionStatus.CANCELLED.value
        competition.finished_at = self._now()
        self._session.flush()

    def _expire_old_lobbies(self, user_id: uuid.UUID) -> None:
        self._session.execute(
            update(Competition)
            .where(
                Competition.host_id == user_id,
                Competition.status == CompetitionStatus.LOBBY.value,
                Competition.created_at < self._now() - LOBBY_LIFETIME,
            )
            .values(status=CompetitionStatus.CANCELLED.value, finished_at=self._now())
            .execution_options(synchronize_session="fetch")
        )

    def _add_player(
        self, competition_id: uuid.UUID, user_id: uuid.UUID, status: CompetitionPlayerStatus
    ) -> CompetitionPlayer:
        player = CompetitionPlayer(
            competition_id=competition_id,
            user_id=user_id,
            status=status.value,
            score=0,
            correct_count=0,
            joined_at=self._now() if status is CompetitionPlayerStatus.JOINED else None,
        )
        self._session.add(player)
        self._session.flush()
        return player

    def _player(self, competition_id: uuid.UUID, user_id: uuid.UUID) -> CompetitionPlayer | None:
        return self._session.scalar(
            select(CompetitionPlayer).where(
                CompetitionPlayer.competition_id == competition_id,
                CompetitionPlayer.user_id == user_id,
            )
        )

    def _players(self, competition_id: uuid.UUID) -> list[CompetitionPlayer]:
        return list(
            self._session.scalars(
                select(CompetitionPlayer)
                .where(CompetitionPlayer.competition_id == competition_id)
                .order_by(CompetitionPlayer.created_at)
                .execution_options(populate_existing=True)
            )
        )

    def _questions(self, competition_id: uuid.UUID) -> list[CompetitionQuestion]:
        return list(
            self._session.scalars(
                select(CompetitionQuestion)
                .where(CompetitionQuestion.competition_id == competition_id)
                .order_by(CompetitionQuestion.position)
            )
        )

    def _question(self, competition_id: uuid.UUID, position: int) -> CompetitionQuestion:
        question = self._session.scalar(
            select(CompetitionQuestion).where(
                CompetitionQuestion.competition_id == competition_id,
                CompetitionQuestion.position == position,
            )
        )
        if question is None:
            raise NotFoundError("Question not found.")
        return question

    def _winner_ids(self, competition_id: uuid.UUID) -> list[uuid.UUID]:
        """Everyone on the top score (a tie has several winners); none if nobody scored."""
        rows = list(
            self._session.execute(
                select(CompetitionPlayer.user_id, CompetitionPlayer.score).where(
                    CompetitionPlayer.competition_id == competition_id,
                    CompetitionPlayer.status != CompetitionPlayerStatus.INVITED.value,
                )
            )
        )
        top = max((score for _, score in rows), default=0)
        if top <= 0:
            return []
        return [user_id for user_id, score in rows if score == top]

    def _rematch_of(self, competition_id: uuid.UUID) -> Competition | None:
        return self._session.scalar(
            select(Competition).where(
                Competition.rematch_of_id == competition_id,
                Competition.status != CompetitionStatus.CANCELLED.value,
            )
        )
