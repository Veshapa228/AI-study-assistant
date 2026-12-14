"""Direct and group messages between friends (social, stage 2).

Rules:
- Only friends can start a one-to-one thread or send in it. After unfriending, the history
  stays readable but nobody can send; a block hides the thread from both sides.
- A group is started by someone with some of their friends. Any member may add their own
  friends; the owner renames the group and removes people; anyone may leave. When the owner
  leaves, the longest-standing member becomes the owner; the last one out deletes the group.
  Removed people lose access to the history.
- Clients poll with ``after`` (the last message id they have); ids only ever increase.
- Senders may delete their own messages (text and file are removed, a placeholder remains).
- A message may answer another one in the same thread and carry one file or photo.
- Anyone in a thread may report another person's message; administrators review reports.
- Messages and group names may not contain slurs or strong profanity (word_filter).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, case, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.application.notifications import NotificationService
from app.application.social import SocialService
from app.data.models.notification import Notification
from app.data.models.social import (
    DirectMessage,
    DirectThread,
    GroupMember,
    MessageReport,
    UserBlock,
)
from app.data.models.user import User
from app.documents.storage import FileStorage
from app.domain.attachments import clean_attachment_name, detect_attachment
from app.domain.enums import NotificationEventType
from app.domain.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    ValidationError,
)
from app.domain.word_filter import ensure_clean

MESSAGE_MAX_LENGTH = 2000
PAGE_SIZE = 50
MAX_PER_MINUTE = 30
MAX_PER_DAY = 1000
REPORT_REASON_MAX_LENGTH = 500
# Keeps one account from filling the server's disk with attachments.
ATTACHMENT_BYTES_PER_DAY = 100 * 1024 * 1024
GROUP_TITLE_MAX_LENGTH = 80
# Everyone in the group, the owner included.
GROUP_MAX_MEMBERS = 50
# How many groups one person may start in a day.
GROUPS_PER_DAY = 20


@dataclass(frozen=True, slots=True)
class AttachmentUpload:
    name: str
    data: bytes


@dataclass(frozen=True, slots=True)
class ThreadSummary:
    thread: DirectThread
    # The other person in a one-to-one thread; None for a group.
    other: User | None
    last_message: DirectMessage | None
    unread: int
    can_send: bool
    # Everyone in a group (you included), oldest member first; empty for one-to-one.
    members: tuple[User, ...] = field(default=())


def _pair(a: uuid.UUID, b: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    return (a, b) if a < b else (b, a)


def other_id(thread: DirectThread, user_id: uuid.UUID) -> uuid.UUID:
    """The other person in a one-to-one thread."""
    other = thread.user_high_id if thread.user_low_id == user_id else thread.user_low_id
    if other is None:  # pragma: no cover - only called for one-to-one threads
        raise ValueError("a group has no single other person")
    return other


def _read_upto(thread: DirectThread, user_id: uuid.UUID) -> int:
    return (
        thread.low_read_message_id if thread.user_low_id == user_id else thread.high_read_message_id
    )


def _clean_title(title: str) -> str:
    cleaned = " ".join(title.split())
    if not cleaned or len(cleaned) > GROUP_TITLE_MAX_LENGTH:
        raise ValidationError(
            f"Group names are 1–{GROUP_TITLE_MAX_LENGTH} characters.",
            details={"field": "title", "reason": "group_title_length"},
        )
    ensure_clean(cleaned, field="title")
    return cleaned


class MessageService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._social = SocialService(session)
        self._notifications = NotificationService(session)

    # --- threads -------------------------------------------------------------------------

    def open_thread(self, user: User, friend_id: uuid.UUID) -> DirectThread:
        """Get or create the thread with a friend."""
        if friend_id == user.id:
            raise ValidationError("You cannot message yourself.", details={"reason": "self_target"})
        if not self._social.are_friends(user.id, friend_id):
            raise NotFoundError("You can only message your friends.")
        low, high = _pair(user.id, friend_id)
        thread = self._thread_for_pair(low, high)
        if thread is not None:
            return thread
        thread = DirectThread(user_low_id=low, user_high_id=high)
        try:
            with self._session.begin_nested():
                self._session.add(thread)
        except IntegrityError:  # the friend opened it at the same moment
            existing = self._thread_for_pair(low, high)
            if existing is None:
                raise
            return existing
        return thread

    def list_threads(self, user: User) -> list[ThreadSummary]:
        member_of = select(GroupMember.thread_id).where(GroupMember.user_id == user.id)
        threads = list(
            self._session.scalars(
                select(DirectThread)
                .where(
                    or_(
                        and_(
                            or_(
                                DirectThread.user_low_id == user.id,
                                DirectThread.user_high_id == user.id,
                            ),
                            DirectThread.last_message_at.is_not(None),
                        ),
                        DirectThread.id.in_(member_of),
                    )
                )
                .order_by(
                    func.coalesce(DirectThread.last_message_at, DirectThread.created_at).desc()
                )
                .limit(200)
            )
        )
        if not threads:
            return []
        direct = [t for t in threads if not t.is_group]
        groups = [t for t in threads if t.is_group]
        hidden = self._hidden_ids(user.id)
        friends = self._social.friend_ids(user.id)
        others = {
            u.id: u
            for u in self._session.scalars(
                select(User).where(User.id.in_([other_id(t, user.id) for t in direct]))
            )
        }
        members = self._members_by_group([t.id for t in groups])
        last_ids = (
            select(func.max(DirectMessage.id))
            .where(DirectMessage.thread_id.in_([t.id for t in threads]))
            .group_by(DirectMessage.thread_id)
        )
        last_by_thread = {
            m.thread_id: m
            for m in self._session.scalars(
                select(DirectMessage).where(DirectMessage.id.in_(last_ids))
            )
        }
        unread = self._unread_counts(direct, user.id) | self._group_unread_counts(
            [t.id for t in groups], user.id
        )
        summaries = []
        for thread in threads:
            if thread.is_group:
                summaries.append(
                    ThreadSummary(
                        thread=thread,
                        other=None,
                        last_message=last_by_thread.get(thread.id),
                        unread=unread.get(thread.id, 0),
                        can_send=user.is_active,
                        members=tuple(members.get(thread.id, ())),
                    )
                )
                continue
            other = others.get(other_id(thread, user.id))
            if other is None or other.id in hidden:
                continue
            summaries.append(
                ThreadSummary(
                    thread=thread,
                    other=other,
                    last_message=last_by_thread.get(thread.id),
                    unread=unread.get(thread.id, 0),
                    can_send=other.id in friends and other.is_active,
                )
            )
        return summaries

    def summary(self, user: User, thread_id: uuid.UUID) -> ThreadSummary:
        thread = self._own_thread(user, thread_id)
        if thread.is_group:
            return ThreadSummary(
                thread=thread,
                other=None,
                last_message=None,
                unread=self._unread_in(thread, user.id),
                can_send=user.is_active,
                members=tuple(self._members_by_group([thread.id]).get(thread.id, ())),
            )
        other = self._session.get(User, other_id(thread, user.id))
        if other is None:
            raise NotFoundError("Conversation not found.")
        return ThreadSummary(
            thread=thread,
            other=other,
            last_message=None,
            unread=self._unread_in(thread, user.id),
            can_send=other.is_active and self._social.are_friends(user.id, other.id),
        )

    # --- groups --------------------------------------------------------------------------

    def create_group(self, user: User, title: str, member_ids: Iterable[uuid.UUID]) -> DirectThread:
        """Start a group with some of your friends; you are its owner."""
        cleaned = _clean_title(title)
        wanted = {member_id for member_id in member_ids if member_id != user.id}
        if not wanted:
            raise ValidationError(
                "Add at least one friend to the group.",
                details={"field": "member_ids", "reason": "group_needs_members"},
            )
        if len(wanted) + 1 > GROUP_MAX_MEMBERS:
            raise ValidationError(
                f"A group can have up to {GROUP_MAX_MEMBERS} people.",
                details={"field": "member_ids", "reason": "group_full"},
            )
        self._check_friends(user, wanted)
        since = datetime.now(UTC) - timedelta(days=1)
        started_today = self._session.scalar(
            select(func.count())
            .select_from(DirectThread)
            .where(
                DirectThread.is_group.is_(True),
                DirectThread.owner_id == user.id,
                DirectThread.created_at >= since,
            )
        )
        if int(started_today or 0) >= GROUPS_PER_DAY:
            raise RateLimitError(
                "You have started a lot of groups today. Please try again tomorrow.",
                details={"reason": "group_rate"},
            )
        now = datetime.now(UTC)
        thread = DirectThread(is_group=True, title=cleaned, owner_id=user.id, last_message_at=now)
        self._session.add(thread)
        self._session.flush()
        self._session.add_all(
            GroupMember(thread_id=thread.id, user_id=member_id)
            for member_id in [user.id, *sorted(wanted)]
        )
        self._session.flush()
        for member_id in wanted:
            self._notify_added(thread, user, member_id)
        return thread

    def rename_group(self, user: User, thread_id: uuid.UUID, title: str) -> DirectThread:
        thread = self._own_group(user, thread_id)
        self._require_owner(thread, user)
        thread.title = _clean_title(title)
        return thread

    def add_members(
        self, user: User, thread_id: uuid.UUID, member_ids: Iterable[uuid.UUID]
    ) -> DirectThread:
        """Any member may add their own friends."""
        thread = self._own_group(user, thread_id)
        current = self._member_ids(thread.id)
        wanted = {member_id for member_id in member_ids if member_id not in current}
        if not wanted:
            return thread
        if len(current) + len(wanted) > GROUP_MAX_MEMBERS:
            raise ValidationError(
                f"A group can have up to {GROUP_MAX_MEMBERS} people.",
                details={"field": "user_ids", "reason": "group_full"},
            )
        self._check_friends(user, wanted)
        # New members start reading from now: they see the history but none of it is unread.
        latest = self._latest_message_id(thread.id)
        self._session.add_all(
            GroupMember(thread_id=thread.id, user_id=member_id, read_message_id=latest)
            for member_id in sorted(wanted)
        )
        self._session.flush()
        for member_id in wanted:
            self._notify_added(thread, user, member_id)
        return thread

    def remove_member(self, user: User, thread_id: uuid.UUID, member_id: uuid.UUID) -> bool:
        """Leave the group (your own id) or, as its owner, remove someone.

        Returns True when the group was deleted because nobody is left.
        """
        thread = self._own_group(user, thread_id)
        if member_id != user.id:
            self._require_owner(thread, user)
        removed = self._session.execute(
            delete(GroupMember).where(
                GroupMember.thread_id == thread.id, GroupMember.user_id == member_id
            )
        )
        if not getattr(removed, "rowcount", 0):
            raise NotFoundError("That person is not in this group.")
        self._clear_notifications(thread.id, member_id)
        remaining = self._session.scalars(
            select(GroupMember.user_id)
            .where(GroupMember.thread_id == thread.id)
            .order_by(GroupMember.created_at, GroupMember.user_id)
        ).all()
        if not remaining:
            self._session.delete(thread)
            return True
        if thread.owner_id == member_id or thread.owner_id is None:
            thread.owner_id = remaining[0]
        return False

    def delete_group(self, user: User, thread_id: uuid.UUID) -> list[str]:
        """The owner deletes the group with all its messages; returns files to remove."""
        thread = self._own_group(user, thread_id)
        self._require_owner(thread, user)
        keys = [
            key
            for key in self._session.scalars(
                select(DirectMessage.attachment_key).where(
                    DirectMessage.thread_id == thread.id,
                    DirectMessage.attachment_key.is_not(None),
                )
            )
            if key
        ]
        for member_id in self._member_ids(thread.id):
            self._clear_notifications(thread.id, member_id)
        self._session.delete(thread)
        return keys

    # --- messages ------------------------------------------------------------------------

    def list_messages(
        self,
        user: User,
        thread_id: uuid.UUID,
        *,
        after: int | None = None,
        before: int | None = None,
    ) -> list[DirectMessage]:
        """Ascending messages: new ones after ``after``, or a page older than ``before``."""
        thread = self._own_thread(user, thread_id)
        query = select(DirectMessage).where(DirectMessage.thread_id == thread.id)
        if after is not None:
            rows = self._session.scalars(
                query.where(DirectMessage.id > after).order_by(DirectMessage.id).limit(PAGE_SIZE)
            )
            return list(rows)
        if before is not None:
            query = query.where(DirectMessage.id < before)
        rows = self._session.scalars(query.order_by(DirectMessage.id.desc()).limit(PAGE_SIZE))
        return list(reversed(list(rows)))

    def send(
        self,
        user: User,
        thread_id: uuid.UUID,
        body: str,
        *,
        reply_to_id: int | None = None,
        attachment: AttachmentUpload | None = None,
        storage: FileStorage | None = None,
    ) -> DirectMessage:
        """Send a message, optionally answering another one and carrying one file or photo."""
        thread = self._own_thread(user, thread_id)
        text = body.strip()
        if not text and attachment is None:
            raise ValidationError("Write a message first.", details={"reason": "empty_message"})
        if len(text) > MESSAGE_MAX_LENGTH:
            raise ValidationError(
                f"Messages can be up to {MESSAGE_MAX_LENGTH} characters.",
                details={"reason": "message_too_long"},
            )
        ensure_clean(text, field="body")
        if reply_to_id is not None:
            original = self._session.get(DirectMessage, reply_to_id)
            if original is None or original.thread_id != thread.id:
                raise NotFoundError("The message you replied to was not found.")
        kind = None
        name = None
        if attachment is not None:
            name = clean_attachment_name(attachment.name)
            kind = detect_attachment(name, attachment.data)
            if storage is None:  # pragma: no cover - routers always pass storage with a file
                raise RuntimeError("storage is required to send an attachment")
            self._check_attachment_quota(user, len(attachment.data))
        if thread.is_group:
            recipients = [m for m in self._member_ids(thread.id) if m != user.id]
        else:
            other = other_id(thread, user.id)
            if not self._social.are_friends(user.id, other):
                raise ConflictError(
                    "You can only message your friends.", details={"reason": "not_friends"}
                )
            recipients = [other]
        self._check_rate(user)
        now = datetime.now(UTC)
        message = DirectMessage(
            thread_id=thread.id, sender_id=user.id, body=text, reply_to_id=reply_to_id
        )
        if attachment is not None and kind is not None and storage is not None:
            message.attachment_key = storage.save_attachment(
                user_id=user.id, attachment_id=uuid.uuid4(), data=attachment.data
            )
            message.attachment_name = name
            message.attachment_type = kind.content_type
            message.attachment_size = len(attachment.data)
        self._session.add(message)
        thread.last_message_at = now
        self._session.flush()
        # Your own message counts as read.
        self._mark_read_upto(thread, user.id, message.id)
        for recipient_id in recipients:
            self._notify_recipient(thread, user, recipient_id, now)
        return message

    def attachment_of(self, user: User, message_id: int) -> DirectMessage:
        """A message whose file the user may download (they are in its conversation)."""
        message = self._session.get(DirectMessage, message_id)
        if message is None or message.deleted_at is not None or not message.attachment_key:
            raise NotFoundError("File not found.")
        self._own_thread(user, message.thread_id)
        return message

    def mark_read(self, user: User, thread_id: uuid.UUID) -> None:
        thread = self._own_thread(user, thread_id)
        latest = self._latest_message_id(thread.id)
        if latest:
            self._mark_read_upto(thread, user.id, latest)
        # Reading the conversation also clears its entry in the notifications bell.
        self._session.execute(
            update(Notification)
            .where(
                Notification.user_id == user.id,
                Notification.event_type == NotificationEventType.MESSAGE_RECEIVED.value,
                Notification.resource_id == thread.id,
                Notification.read_at.is_(None),
            )
            .values(read_at=datetime.now(UTC))
        )

    def _notify_recipient(
        self, thread: DirectThread, sender: User, recipient_id: uuid.UUID, now: datetime
    ) -> None:
        """One bell entry per conversation, counting the messages since it was last read."""
        # In a group the entry names the group; one-to-one it names the sender.
        title = (thread.title or "") if thread.is_group else sender.display_name
        existing = self._session.scalar(
            select(Notification)
            .where(
                Notification.user_id == recipient_id,
                Notification.event_type == NotificationEventType.MESSAGE_RECEIVED.value,
                Notification.resource_id == thread.id,
            )
            .order_by(Notification.created_at.desc())
            .limit(1)
        )
        if existing is not None:
            existing.event_count = existing.event_count + 1 if existing.read_at is None else 1
            existing.read_at = None
            existing.created_at = now
            existing.resource_title = title[:200]
            return
        self._notifications.create(
            recipient_id,
            NotificationEventType.MESSAGE_RECEIVED,
            resource_type="group_thread" if thread.is_group else "direct_thread",
            resource_id=thread.id,
            resource_title=title,
            href=f"/messages.html?thread={thread.id}",
        )

    def _notify_added(self, thread: DirectThread, by: User, member_id: uuid.UUID) -> None:
        """Tell someone they were added to a group (it shows as a message from the group)."""
        self._notify_recipient(thread, by, member_id, datetime.now(UTC))

    def unread_total(self, user: User) -> int:
        hidden = self._hidden_ids(user.id)
        threads = [
            t
            for t in self._session.scalars(
                select(DirectThread).where(
                    or_(DirectThread.user_low_id == user.id, DirectThread.user_high_id == user.id),
                    DirectThread.last_message_at.is_not(None),
                )
            )
            if other_id(t, user.id) not in hidden
        ]
        group_ids = list(
            self._session.scalars(
                select(GroupMember.thread_id).where(GroupMember.user_id == user.id)
            )
        )
        return sum(self._unread_counts(threads, user.id).values()) + sum(
            self._group_unread_counts(group_ids, user.id).values()
        )

    def delete_message(self, user: User, message_id: int) -> DirectMessage:
        message = self._session.scalar(
            select(DirectMessage).where(
                DirectMessage.id == message_id, DirectMessage.sender_id == user.id
            )
        )
        if message is None:
            raise NotFoundError("Message not found.")
        if message.deleted_at is None:
            message.deleted_at = datetime.now(UTC)
            message.body = ""
        return message

    @staticmethod
    def forget_attachment(message: DirectMessage) -> str | None:
        """Clear a deleted message's file details and return the stored file to remove."""
        key = message.attachment_key
        message.attachment_key = None
        message.attachment_name = None
        message.attachment_type = None
        message.attachment_size = None
        return key

    def report(self, user: User, message_id: int, reason: str | None) -> None:
        message = self._session.get(DirectMessage, message_id)
        if message is None or message.sender_id == user.id:
            raise NotFoundError("Message not found.")
        self._own_thread(user, message.thread_id)  # reporter must be in the thread
        exists = self._session.scalar(
            select(MessageReport.id).where(
                MessageReport.message_id == message_id, MessageReport.reporter_id == user.id
            )
        )
        if exists is not None:
            return
        self._session.add(
            MessageReport(
                message_id=message_id,
                reporter_id=user.id,
                reason=(reason or "").strip()[:REPORT_REASON_MAX_LENGTH] or None,
            )
        )
        self._session.flush()

    # --- helpers -------------------------------------------------------------------------

    def _check_friends(self, user: User, ids: set[uuid.UUID]) -> None:
        friends = self._social.friend_ids(user.id)
        if not ids <= friends:
            raise ValidationError(
                "You can only add your friends to a group.",
                details={"field": "member_ids", "reason": "not_friends"},
            )
        active = set(
            self._session.scalars(select(User.id).where(User.id.in_(ids), User.is_active.is_(True)))
        )
        if active != ids:
            raise ValidationError(
                "Some of these people cannot be added right now.",
                details={"field": "member_ids", "reason": "inactive_member"},
            )

    def _require_owner(self, thread: DirectThread, user: User) -> None:
        if thread.owner_id is None:
            # The owner deleted their account: the longest-standing member takes over.
            thread.owner_id = self._session.scalar(
                select(GroupMember.user_id)
                .where(GroupMember.thread_id == thread.id)
                .order_by(GroupMember.created_at, GroupMember.user_id)
                .limit(1)
            )
        if thread.owner_id != user.id:
            raise PermissionDeniedError(
                "Only the group's owner can do that.", details={"reason": "not_group_owner"}
            )

    def _member_ids(self, thread_id: uuid.UUID) -> set[uuid.UUID]:
        return set(
            self._session.scalars(
                select(GroupMember.user_id).where(GroupMember.thread_id == thread_id)
            )
        )

    def _members_by_group(self, thread_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[User]]:
        if not thread_ids:
            return {}
        rows = self._session.execute(
            select(GroupMember.thread_id, User)
            .join(User, User.id == GroupMember.user_id)
            .where(GroupMember.thread_id.in_(thread_ids))
            .order_by(GroupMember.created_at, User.display_name)
        )
        result: dict[uuid.UUID, list[User]] = {}
        for thread_id, member in rows:
            result.setdefault(thread_id, []).append(member)
        return result

    def _latest_message_id(self, thread_id: uuid.UUID) -> int:
        latest = self._session.scalar(
            select(func.max(DirectMessage.id)).where(DirectMessage.thread_id == thread_id)
        )
        return int(latest or 0)

    def _clear_notifications(self, thread_id: uuid.UUID, user_id: uuid.UUID) -> None:
        self._session.execute(
            delete(Notification).where(
                Notification.user_id == user_id,
                Notification.event_type == NotificationEventType.MESSAGE_RECEIVED.value,
                Notification.resource_id == thread_id,
            )
        )

    def _check_attachment_quota(self, user: User, size: int) -> None:
        since = datetime.now(UTC) - timedelta(days=1)
        used = self._session.scalar(
            select(func.coalesce(func.sum(DirectMessage.attachment_size), 0)).where(
                DirectMessage.sender_id == user.id, DirectMessage.created_at >= since
            )
        )
        if int(used or 0) + size > ATTACHMENT_BYTES_PER_DAY:
            raise RateLimitError(
                "You have sent a lot of files today. Please try again tomorrow.",
                details={"reason": "attachment_quota"},
            )

    def _check_rate(self, user: User) -> None:
        now = datetime.now(UTC)
        for window, limit in (
            (timedelta(minutes=1), MAX_PER_MINUTE),
            (timedelta(days=1), MAX_PER_DAY),
        ):
            sent = self._session.scalar(
                select(func.count())
                .select_from(DirectMessage)
                .where(DirectMessage.sender_id == user.id, DirectMessage.created_at >= now - window)
            )
            if int(sent or 0) >= limit:
                raise RateLimitError(
                    "You are sending messages too quickly. Please wait a moment.",
                    details={"reason": "message_rate"},
                )

    def _mark_read_upto(self, thread: DirectThread, user_id: uuid.UUID, message_id: int) -> None:
        if thread.is_group:
            self._session.execute(
                update(GroupMember)
                .where(
                    GroupMember.thread_id == thread.id,
                    GroupMember.user_id == user_id,
                    GroupMember.read_message_id < message_id,
                )
                .values(read_message_id=message_id)
            )
        elif thread.user_low_id == user_id:
            thread.low_read_message_id = max(thread.low_read_message_id or 0, message_id)
        else:
            thread.high_read_message_id = max(thread.high_read_message_id or 0, message_id)

    def _unread_counts(
        self, threads: list[DirectThread], user_id: uuid.UUID
    ) -> dict[uuid.UUID, int]:
        """Unread messages per one-to-one thread for ``user_id``, counted in one query."""
        if not threads:
            return {}
        read_upto = case(
            (DirectThread.user_low_id == user_id, DirectThread.low_read_message_id),
            else_=DirectThread.high_read_message_id,
        )
        rows = self._session.execute(
            select(DirectMessage.thread_id, func.count())
            .join(DirectThread, DirectThread.id == DirectMessage.thread_id)
            .where(
                DirectMessage.thread_id.in_([t.id for t in threads]),
                DirectMessage.sender_id != user_id,
                DirectMessage.id > read_upto,
                DirectMessage.deleted_at.is_(None),
            )
            .group_by(DirectMessage.thread_id)
        )
        return {thread_id: int(count) for thread_id, count in rows}

    def _group_unread_counts(
        self, thread_ids: list[uuid.UUID], user_id: uuid.UUID
    ) -> dict[uuid.UUID, int]:
        """Unread messages per group for ``user_id``, counted in one query."""
        if not thread_ids:
            return {}
        rows = self._session.execute(
            select(DirectMessage.thread_id, func.count())
            .join(
                GroupMember,
                and_(
                    GroupMember.thread_id == DirectMessage.thread_id,
                    GroupMember.user_id == user_id,
                ),
            )
            .where(
                DirectMessage.thread_id.in_(thread_ids),
                DirectMessage.sender_id != user_id,
                DirectMessage.id > GroupMember.read_message_id,
                DirectMessage.deleted_at.is_(None),
            )
            .group_by(DirectMessage.thread_id)
        )
        return {thread_id: int(count) for thread_id, count in rows}

    def _unread_in(self, thread: DirectThread, user_id: uuid.UUID) -> int:
        if thread.is_group:
            return self._group_unread_counts([thread.id], user_id).get(thread.id, 0)
        return int(
            self._session.scalar(
                select(func.count())
                .select_from(DirectMessage)
                .where(
                    DirectMessage.thread_id == thread.id,
                    DirectMessage.sender_id != user_id,
                    DirectMessage.id > _read_upto(thread, user_id),
                    DirectMessage.deleted_at.is_(None),
                )
            )
            or 0
        )

    def _thread_for_pair(self, low: uuid.UUID, high: uuid.UUID) -> DirectThread | None:
        return self._session.scalar(
            select(DirectThread).where(
                DirectThread.user_low_id == low, DirectThread.user_high_id == high
            )
        )

    def _own_thread(self, user: User, thread_id: uuid.UUID) -> DirectThread:
        """A thread the user is in: one of the pair, or a member of the group."""
        thread = self._session.get(DirectThread, thread_id)
        if thread is None:
            raise NotFoundError("Conversation not found.")
        if thread.is_group:
            is_member = self._session.scalar(
                select(GroupMember.user_id).where(
                    GroupMember.thread_id == thread.id, GroupMember.user_id == user.id
                )
            )
            if is_member is None:
                raise NotFoundError("Conversation not found.")
            return thread
        if user.id not in (thread.user_low_id, thread.user_high_id) or other_id(
            thread, user.id
        ) in self._hidden_ids(user.id):
            raise NotFoundError("Conversation not found.")
        return thread

    def _own_group(self, user: User, thread_id: uuid.UUID) -> DirectThread:
        thread = self._own_thread(user, thread_id)
        if not thread.is_group:
            raise NotFoundError("Group not found.")
        return thread

    def _hidden_ids(self, user_id: uuid.UUID) -> set[uuid.UUID]:
        rows = self._session.execute(
            select(UserBlock.blocker_id, UserBlock.blocked_id).where(
                or_(UserBlock.blocker_id == user_id, UserBlock.blocked_id == user_id)
            )
        )
        return {blocked if blocker == user_id else blocker for blocker, blocked in rows}


@dataclass(frozen=True, slots=True)
class OpenReport:
    report: MessageReport
    message: DirectMessage
    sender: User
    reporter: User
    report_count: int


class MessageModerationService:
    """Administrator review of reported messages."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def open_reports(self, *, limit: int = 100) -> list[OpenReport]:
        sender = aliased(User)
        reporter = aliased(User)
        rows = self._session.execute(
            select(MessageReport, DirectMessage, sender, reporter)
            .join(DirectMessage, DirectMessage.id == MessageReport.message_id)
            .join(sender, sender.id == DirectMessage.sender_id)
            .join(reporter, reporter.id == MessageReport.reporter_id)
            .where(MessageReport.resolved_at.is_(None))
            .order_by(MessageReport.created_at)
            .limit(limit)
        ).all()
        counts = dict(
            self._session.execute(
                select(MessageReport.message_id, func.count())
                .where(MessageReport.resolved_at.is_(None))
                .group_by(MessageReport.message_id)
            ).all()
        )
        return [
            OpenReport(report, message, s, r, int(counts.get(message.id, 1)))
            for report, message, s, r in rows
        ]

    def open_count(self) -> int:
        return int(
            self._session.scalar(
                select(func.count())
                .select_from(MessageReport)
                .where(MessageReport.resolved_at.is_(None))
            )
            or 0
        )

    def sender_id(self, report_id: uuid.UUID) -> uuid.UUID:
        """Who wrote the reported message."""
        report = self._session.get(MessageReport, report_id)
        if report is None or report.resolved_at is not None:
            raise NotFoundError("Report not found.")
        message = self._session.get(DirectMessage, report.message_id)
        if message is None:
            raise NotFoundError("Report not found.")
        return message.sender_id

    def resolve(
        self, report_id: uuid.UUID, *, delete_message: bool, resolution: str | None = None
    ) -> None:
        report = self._session.get(MessageReport, report_id)
        if report is None or report.resolved_at is not None:
            raise NotFoundError("Report not found.")
        now = datetime.now(UTC)
        resolution = resolution or ("deleted" if delete_message else "dismissed")
        if delete_message:
            message = self._session.get(DirectMessage, report.message_id)
            if message is not None and message.deleted_at is None:
                message.deleted_at = now
                message.body = ""
        # One decision closes every open report about the same message.
        for other in self._session.scalars(
            select(MessageReport).where(
                MessageReport.message_id == report.message_id,
                MessageReport.resolved_at.is_(None),
            )
        ):
            other.resolved_at = now
            other.resolution = resolution
