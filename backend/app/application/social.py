"""Friends, invite links, blocking and sharing study material as copies (social, stage 1).

Privacy rules:
- People are found only by their chosen @username or a personal invite link, never by email.
- A block hides both users from each other: no search results, requests, shares or invites,
  and the blocked user is not told (they just see "not found").
- Shared material is a snapshot. Accepting it saves the recipient's own copy into a
  "Shared with me" subject; nothing links back to the sender's documents.
"""

from __future__ import annotations

import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application.notifications import NotificationService
from app.data.models.document import Subject
from app.data.models.social import Friendship, SharedItem, UserBlock
from app.data.models.study import Flashcard, FlashcardDeck, Note, Quiz, QuizQuestion
from app.data.models.user import User
from app.domain.enums import (
    FlashcardStatus,
    FriendshipStatus,
    NotificationEventType,
    SharedItemType,
    UiLanguage,
)
from app.domain.exceptions import ConflictError, NotFoundError, RateLimitError, ValidationError

USERNAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,29}$")
RESERVED_USERNAMES = frozenset(
    {"admin", "administrator", "moderator", "root", "studymint", "support", "system", "staff"}
)
SEARCH_MIN_LENGTH = 2
SEARCH_LIMIT = 10
MAX_FRIENDS = 500
MAX_PENDING_OUTGOING = 50
MAX_SHARE_RECIPIENTS = 20
MAX_SHARES_PER_DAY = 100
SHARE_MESSAGE_MAX_LENGTH = 500
SHARED_SUBJECT_NAMES = {UiLanguage.EN: "Shared with me", UiLanguage.KA: "გაზიარებული"}
_CITATION = re.compile(r"\s?\[\d+(?:\s*,\s*\d+)*\]")


@dataclass(frozen=True, slots=True)
class FriendEntry:
    friendship_id: uuid.UUID
    user: User
    since: datetime


@dataclass(frozen=True, slots=True)
class FriendLists:
    friends: list[FriendEntry]
    incoming: list[FriendEntry]
    outgoing: list[FriendEntry]


@dataclass(frozen=True, slots=True)
class InviteInfo:
    user: User
    relation: str  # self | friends | pending | none


@dataclass(frozen=True, slots=True)
class SavedCopy:
    item_type: str
    item_id: uuid.UUID
    href: str


def normalize_username(raw: str) -> str:
    """Lowercase, drop a leading @ and check the allowed format."""
    username = raw.strip().lstrip("@").lower()
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValidationError(
            "Usernames are 3–30 characters: letters, numbers and underscores, "
            "starting with a letter.",
            details={"reason": "username_format"},
        )
    if username in RESERVED_USERNAMES:
        raise ValidationError("That username is reserved.", details={"reason": "username_reserved"})
    return username


def _pair(a: uuid.UUID, b: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    return (a, b) if a < b else (b, a)


def _other(friendship: Friendship, user_id: uuid.UUID) -> uuid.UUID:
    return friendship.user_high_id if friendship.user_low_id == user_id else friendship.user_low_id


class SocialService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._notifications = NotificationService(session)

    # --- profile -------------------------------------------------------------------------

    def ensure_invite_code(self, user: User) -> str:
        if not user.invite_code:
            user.invite_code = secrets.token_urlsafe(9)
            self._session.flush()
        return user.invite_code

    def reset_invite_code(self, user: User) -> str:
        user.invite_code = secrets.token_urlsafe(9)
        self._session.flush()
        return user.invite_code

    def set_username(self, user: User, raw: str) -> str:
        username = normalize_username(raw)
        if username == user.username:
            return username
        taken = self._session.scalar(
            select(User.id).where(User.username == username, User.id != user.id)
        )
        if taken is not None:
            raise ConflictError(
                "That username is already taken.", details={"reason": "username_taken"}
            )
        try:
            with self._session.begin_nested():
                user.username = username
        except IntegrityError as exc:  # lost a race for the same name
            raise ConflictError(
                "That username is already taken.", details={"reason": "username_taken"}
            ) from exc
        return username

    # --- finding people ------------------------------------------------------------------

    def search(self, user: User, query: str) -> list[User]:
        term = query.strip().lstrip("@").lower()
        if len(term) < SEARCH_MIN_LENGTH or not re.fullmatch(r"[a-z0-9_]+", term):
            return []
        hidden = self._hidden_user_ids(user.id)
        rows = self._session.scalars(
            select(User)
            .where(
                User.username.is_not(None),
                User.username.startswith(term, autoescape=True),
                User.is_active.is_(True),
                User.id != user.id,
                User.id.not_in(hidden) if hidden else true(),
            )
            .order_by(func.length(User.username), User.username)
            .limit(SEARCH_LIMIT)
        )
        return list(rows)

    def invite_info(self, user: User, code: str) -> InviteInfo:
        inviter = self._user_by_invite(user, code)
        if inviter.id == user.id:
            return InviteInfo(user=inviter, relation="self")
        friendship = self._friendship(user.id, inviter.id)
        if friendship is None:
            relation = "none"
        elif friendship.status == FriendshipStatus.ACCEPTED.value:
            relation = "friends"
        else:
            relation = "pending"
        return InviteInfo(user=inviter, relation=relation)

    def accept_invite(self, user: User, code: str) -> FriendEntry:
        """Opening someone's invite link and accepting makes you friends at once."""
        inviter = self._user_by_invite(user, code)
        if inviter.id == user.id:
            raise ValidationError("This is your own invite link.", details={"reason": "own_invite"})
        friendship = self._friendship(user.id, inviter.id)
        now = datetime.now(UTC)
        if friendship is None:
            self._check_friend_limit(user)
            self._check_friend_limit(inviter)
            low, high = _pair(user.id, inviter.id)
            friendship = self._insert_friendship(
                Friendship(
                    user_low_id=low,
                    user_high_id=high,
                    requester_id=inviter.id,
                    status=FriendshipStatus.ACCEPTED.value,
                    accepted_at=now,
                )
            )
            self._notify(inviter.id, NotificationEventType.FRIEND_ACCEPTED, user)
        elif friendship.status == FriendshipStatus.PENDING.value:
            friendship.status = FriendshipStatus.ACCEPTED.value
            friendship.accepted_at = now
            self._notify(inviter.id, NotificationEventType.FRIEND_ACCEPTED, user)
        return FriendEntry(friendship.id, inviter, friendship.accepted_at or now)

    # --- friend requests -----------------------------------------------------------------

    def send_request(self, user: User, username: str) -> FriendEntry:
        target = self._session.scalar(
            select(User).where(
                User.username == username.strip().lstrip("@").lower(),
                User.is_active.is_(True),
            )
        )
        if target is None or target.id in self._hidden_user_ids(user.id):
            raise NotFoundError("No user with that username.")
        if target.id == user.id:
            raise ValidationError("You cannot add yourself.", details={"reason": "self_target"})
        friendship = self._friendship(user.id, target.id)
        if friendship is not None:
            if friendship.status == FriendshipStatus.ACCEPTED.value:
                raise ConflictError(
                    "You are already friends.", details={"reason": "already_friends"}
                )
            if friendship.requester_id == user.id:
                raise ConflictError(
                    "Friend request already sent.", details={"reason": "request_pending"}
                )
            # They already asked us: sending a request back accepts theirs.
            return self.accept_request(user, friendship.id)

        self._check_friend_limit(user)
        pending = self._session.scalar(
            select(func.count())
            .select_from(Friendship)
            .where(
                Friendship.requester_id == user.id,
                Friendship.status == FriendshipStatus.PENDING.value,
            )
        )
        if int(pending or 0) >= MAX_PENDING_OUTGOING:
            raise RateLimitError(
                "You have too many unanswered friend requests.",
                details={"reason": "too_many_pending"},
            )
        low, high = _pair(user.id, target.id)
        friendship = self._insert_friendship(
            Friendship(
                user_low_id=low,
                user_high_id=high,
                requester_id=user.id,
                status=FriendshipStatus.PENDING.value,
            )
        )
        self._notify(target.id, NotificationEventType.FRIEND_REQUEST, user)
        return FriendEntry(friendship.id, target, friendship.created_at or datetime.now(UTC))

    def accept_request(self, user: User, friendship_id: uuid.UUID) -> FriendEntry:
        friendship = self._own_friendship(user, friendship_id)
        if (
            friendship.status != FriendshipStatus.PENDING.value
            or friendship.requester_id == user.id
        ):
            raise NotFoundError("Friend request not found.")
        self._check_friend_limit(user)
        friendship.status = FriendshipStatus.ACCEPTED.value
        friendship.accepted_at = datetime.now(UTC)
        self._notify(friendship.requester_id, NotificationEventType.FRIEND_ACCEPTED, user)
        other = self._session.get(User, friendship.requester_id)
        if other is None:
            raise NotFoundError("Friend request not found.")
        return FriendEntry(friendship.id, other, friendship.accepted_at)

    def remove_friendship(self, user: User, friendship_id: uuid.UUID) -> None:
        """Decline or cancel a request, or unfriend."""
        friendship = self._own_friendship(user, friendship_id)
        self._session.delete(friendship)

    def list_friends(self, user: User) -> FriendLists:
        rows = list(
            self._session.scalars(
                select(Friendship)
                .where(or_(Friendship.user_low_id == user.id, Friendship.user_high_id == user.id))
                .order_by(Friendship.created_at.desc())
            )
        )
        others = (
            {
                row.id: row
                for row in self._session.scalars(
                    select(User).where(User.id.in_([_other(f, user.id) for f in rows]))
                )
            }
            if rows
            else {}
        )
        friends: list[FriendEntry] = []
        incoming: list[FriendEntry] = []
        outgoing: list[FriendEntry] = []
        for row in rows:
            other = others.get(_other(row, user.id))
            if other is None or not other.is_active:
                continue
            if row.status == FriendshipStatus.ACCEPTED.value:
                friends.append(FriendEntry(row.id, other, row.accepted_at or row.created_at))
            elif row.requester_id == user.id:
                outgoing.append(FriendEntry(row.id, other, row.created_at))
            else:
                incoming.append(FriendEntry(row.id, other, row.created_at))
        friends.sort(key=lambda entry: entry.user.display_name.lower())
        return FriendLists(friends=friends, incoming=incoming, outgoing=outgoing)

    def friend_ids(self, user_id: uuid.UUID) -> set[uuid.UUID]:
        rows = self._session.execute(
            select(Friendship.user_low_id, Friendship.user_high_id).where(
                Friendship.status == FriendshipStatus.ACCEPTED.value,
                or_(Friendship.user_low_id == user_id, Friendship.user_high_id == user_id),
            )
        )
        return {high if low == user_id else low for low, high in rows}

    def are_friends(self, a: uuid.UUID, b: uuid.UUID) -> bool:
        friendship = self._friendship(a, b)
        return friendship is not None and friendship.status == FriendshipStatus.ACCEPTED.value

    # --- blocking ------------------------------------------------------------------------

    def block(self, user: User, target_id: uuid.UUID) -> User:
        if target_id == user.id:
            raise ValidationError("You cannot block yourself.", details={"reason": "self_target"})
        target = self._session.get(User, target_id)
        if target is None:
            raise NotFoundError("User not found.")
        exists = self._session.scalar(
            select(UserBlock.id).where(
                UserBlock.blocker_id == user.id, UserBlock.blocked_id == target_id
            )
        )
        if exists is None:
            self._session.add(UserBlock(blocker_id=user.id, blocked_id=target_id))
        low, high = _pair(user.id, target_id)
        self._session.execute(
            delete(Friendship).where(Friendship.user_low_id == low, Friendship.user_high_id == high)
        )
        self._session.execute(
            delete(SharedItem).where(
                or_(
                    and_(SharedItem.sender_id == user.id, SharedItem.recipient_id == target_id),
                    and_(SharedItem.sender_id == target_id, SharedItem.recipient_id == user.id),
                )
            )
        )
        self._session.flush()
        return target

    def unblock(self, user: User, target_id: uuid.UUID) -> None:
        self._session.execute(
            delete(UserBlock).where(
                UserBlock.blocker_id == user.id, UserBlock.blocked_id == target_id
            )
        )

    def list_blocked(self, user: User) -> list[User]:
        return list(
            self._session.scalars(
                select(User)
                .join(UserBlock, UserBlock.blocked_id == User.id)
                .where(UserBlock.blocker_id == user.id)
                .order_by(UserBlock.created_at.desc())
            )
        )

    # --- sharing -------------------------------------------------------------------------

    def share(
        self,
        user: User,
        *,
        item_type: SharedItemType,
        item_id: uuid.UUID,
        recipient_ids: list[uuid.UUID],
        message: str | None,
    ) -> int:
        recipients = list(dict.fromkeys(recipient_ids))
        if not recipients:
            raise ValidationError(
                "Choose at least one friend.", details={"reason": "no_recipients"}
            )
        if len(recipients) > MAX_SHARE_RECIPIENTS:
            raise ValidationError(
                f"You can share with up to {MAX_SHARE_RECIPIENTS} friends at once.",
                details={"reason": "too_many_recipients"},
            )
        friends = self.friend_ids(user.id)
        if any(recipient not in friends for recipient in recipients):
            raise NotFoundError("You can only share with your friends.")
        since = datetime.now(UTC) - timedelta(days=1)
        sent_today = int(
            self._session.scalar(
                select(func.count())
                .select_from(SharedItem)
                .where(SharedItem.sender_id == user.id, SharedItem.created_at >= since)
            )
            or 0
        )
        if sent_today + len(recipients) > MAX_SHARES_PER_DAY:
            raise RateLimitError(
                "You have shared a lot today. Please try again tomorrow.",
                details={"reason": "share_limit"},
            )
        title, payload = self._snapshot(user, item_type, item_id)
        note = (message or "").strip()[:SHARE_MESSAGE_MAX_LENGTH] or None
        for recipient in recipients:
            self._session.add(
                SharedItem(
                    sender_id=user.id,
                    recipient_id=recipient,
                    item_type=item_type.value,
                    title=title,
                    message=note,
                    payload=payload,
                )
            )
            self._notify(recipient, NotificationEventType.ITEM_SHARED, user)
        self._session.flush()
        return len(recipients)

    def inbox(self, user: User) -> list[tuple[SharedItem, User]]:
        rows = self._session.execute(
            select(SharedItem, User)
            .join(User, User.id == SharedItem.sender_id)
            .where(SharedItem.recipient_id == user.id)
            .order_by(SharedItem.created_at.desc())
            .limit(100)
        )
        return [(item, sender) for item, sender in rows]

    def accept_share(self, user: User, share_id: uuid.UUID) -> SavedCopy:
        item = self._own_share(user, share_id)
        subject = self._shared_subject(user)
        payload = item.payload
        title = item.title[:200]
        saved: SavedCopy
        if item.item_type == SharedItemType.NOTE.value:
            note = Note(
                user_id=user.id,
                subject_id=subject.id,
                title=title,
                content=_CITATION.sub("", str(payload.get("content", ""))),
            )
            self._session.add(note)
            self._session.flush()
            saved = SavedCopy("note", note.id, f"/notes.html?id={note.id}")
        elif item.item_type == SharedItemType.QUIZ.value:
            quiz = Quiz(user_id=user.id, subject_id=subject.id, title=title)
            self._session.add(quiz)
            self._session.flush()
            for position, question in enumerate(payload.get("questions", [])):
                self._session.add(
                    QuizQuestion(
                        quiz_id=quiz.id,
                        question_type=question["question_type"],
                        question_text=question["question_text"],
                        options=question.get("options"),
                        correct_answer=question["correct_answer"],
                        explanation=question.get("explanation") or "",
                        topic=question.get("topic"),
                        position=position,
                    )
                )
            saved = SavedCopy("quiz", quiz.id, f"/quizzes.html?id={quiz.id}")
        else:
            deck = FlashcardDeck(user_id=user.id, subject_id=subject.id, title=title)
            self._session.add(deck)
            self._session.flush()
            now = datetime.now(UTC)
            for card in payload.get("cards", []):
                self._session.add(
                    Flashcard(
                        deck_id=deck.id,
                        front=card["front"],
                        back=card["back"],
                        topic=card.get("topic"),
                        status=FlashcardStatus.LEARNING.value,
                        leitner_box=1,
                        due_at=now,
                    )
                )
            saved = SavedCopy("deck", deck.id, f"/flashcards.html?id={deck.id}")
        self._session.delete(item)
        self._session.flush()
        return saved

    def dismiss_share(self, user: User, share_id: uuid.UUID) -> None:
        self._session.delete(self._own_share(user, share_id))

    # --- helpers -------------------------------------------------------------------------

    def _snapshot(
        self, user: User, item_type: SharedItemType, item_id: uuid.UUID
    ) -> tuple[str, dict[str, Any]]:
        if item_type is SharedItemType.NOTE:
            note = self._session.scalar(
                select(Note).where(Note.id == item_id, Note.user_id == user.id)
            )
            if note is None:
                raise NotFoundError("Note not found.")
            return note.title, {"content": note.content}
        if item_type is SharedItemType.QUIZ:
            quiz = self._session.scalar(
                select(Quiz).where(Quiz.id == item_id, Quiz.user_id == user.id)
            )
            if quiz is None:
                raise NotFoundError("Quiz not found.")
            questions = self._session.scalars(
                select(QuizQuestion)
                .where(QuizQuestion.quiz_id == quiz.id)
                .order_by(QuizQuestion.position, QuizQuestion.created_at)
            )
            return quiz.title, {
                "questions": [
                    {
                        "question_type": q.question_type,
                        "question_text": q.question_text,
                        "options": q.options,
                        "correct_answer": q.correct_answer,
                        "explanation": q.explanation,
                        "topic": q.topic,
                    }
                    for q in questions
                ]
            }
        deck = self._session.scalar(
            select(FlashcardDeck).where(
                FlashcardDeck.id == item_id, FlashcardDeck.user_id == user.id
            )
        )
        if deck is None:
            raise NotFoundError("Flashcard deck not found.")
        cards = self._session.scalars(
            select(Flashcard).where(Flashcard.deck_id == deck.id).order_by(Flashcard.created_at)
        )
        return deck.title, {
            "cards": [{"front": c.front, "back": c.back, "topic": c.topic} for c in cards]
        }

    def _shared_subject(self, user: User) -> Subject:
        try:
            language = UiLanguage(user.ui_language)
        except ValueError:
            language = UiLanguage.EN
        name = SHARED_SUBJECT_NAMES[language]
        subject = self._session.scalar(
            select(Subject).where(
                Subject.user_id == user.id, func.lower(Subject.name) == name.lower()
            )
        )
        if subject is None:
            subject = Subject(user_id=user.id, name=name)
            self._session.add(subject)
            self._session.flush()
        return subject

    def _hidden_user_ids(self, user_id: uuid.UUID) -> set[uuid.UUID]:
        """Users this user blocked or was blocked by."""
        rows = self._session.execute(
            select(UserBlock.blocker_id, UserBlock.blocked_id).where(
                or_(UserBlock.blocker_id == user_id, UserBlock.blocked_id == user_id)
            )
        )
        return {blocked if blocker == user_id else blocker for blocker, blocked in rows}

    def _user_by_invite(self, user: User, code: str) -> User:
        inviter = (
            self._session.scalar(
                select(User).where(User.invite_code == code.strip(), User.is_active.is_(True))
            )
            if code.strip()
            else None
        )
        if inviter is None or inviter.id in self._hidden_user_ids(user.id):
            raise NotFoundError("This invite link is not valid.")
        return inviter

    def _friendship(self, a: uuid.UUID, b: uuid.UUID) -> Friendship | None:
        low, high = _pair(a, b)
        return self._session.scalar(
            select(Friendship).where(Friendship.user_low_id == low, Friendship.user_high_id == high)
        )

    def _own_friendship(self, user: User, friendship_id: uuid.UUID) -> Friendship:
        friendship = self._session.scalar(
            select(Friendship).where(
                Friendship.id == friendship_id,
                or_(Friendship.user_low_id == user.id, Friendship.user_high_id == user.id),
            )
        )
        if friendship is None:
            raise NotFoundError("Friend not found.")
        return friendship

    def _own_share(self, user: User, share_id: uuid.UUID) -> SharedItem:
        item = self._session.scalar(
            select(SharedItem).where(SharedItem.id == share_id, SharedItem.recipient_id == user.id)
        )
        if item is None:
            raise NotFoundError("Shared item not found.")
        return item

    def _check_friend_limit(self, user: User) -> None:
        if len(self.friend_ids(user.id)) >= MAX_FRIENDS:
            raise ConflictError(
                f"Friend lists are limited to {MAX_FRIENDS} people.",
                details={"reason": "friend_limit"},
            )

    def _insert_friendship(self, friendship: Friendship) -> Friendship:
        try:
            with self._session.begin_nested():
                self._session.add(friendship)
        except IntegrityError as exc:  # both users acted at the same moment
            raise ConflictError(
                "Friend request already exists.", details={"reason": "request_pending"}
            ) from exc
        return friendship

    def _notify(self, user_id: uuid.UUID, event: NotificationEventType, actor: User) -> None:
        href = (
            "/friends.html#shared"
            if event is NotificationEventType.ITEM_SHARED
            else ("/friends.html")
        )
        self._notifications.create(
            user_id,
            event,
            resource_type="user",
            resource_id=actor.id,
            resource_title=actor.display_name,
            href=href,
        )
