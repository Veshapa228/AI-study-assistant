"""Direct messages between friends (social, stage 2).

Rules:
- Only friends can start a thread or send. After unfriending, the history stays readable but
  nobody can send; a block hides the thread from both sides.
- Clients poll with ``after`` (the last message id they have); ids only ever increase.
- Senders may delete their own messages (text and file are removed, a placeholder remains).
- A message may answer another one in the same thread and carry one file or photo.
- Anyone in a thread may report the other person's message; administrators review reports.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.application.notifications import NotificationService
from app.application.social import SocialService
from app.data.models.notification import Notification
from app.data.models.social import DirectMessage, DirectThread, MessageReport, UserBlock
from app.data.models.user import User
from app.documents.storage import FileStorage
from app.domain.attachments import clean_attachment_name, detect_attachment
from app.domain.enums import NotificationEventType
from app.domain.exceptions import ConflictError, NotFoundError, RateLimitError, ValidationError

MESSAGE_MAX_LENGTH = 2000
PAGE_SIZE = 50
MAX_PER_MINUTE = 30
MAX_PER_DAY = 1000
REPORT_REASON_MAX_LENGTH = 500
# Keeps one account from filling the server's disk with attachments.
ATTACHMENT_BYTES_PER_DAY = 100 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class AttachmentUpload:
    name: str
    data: bytes


@dataclass(frozen=True, slots=True)
class ThreadSummary:
    thread: DirectThread
    other: User
    last_message: DirectMessage | None
    unread: int
    can_send: bool


def _pair(a: uuid.UUID, b: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    return (a, b) if a < b else (b, a)


def other_id(thread: DirectThread, user_id: uuid.UUID) -> uuid.UUID:
    return thread.user_high_id if thread.user_low_id == user_id else thread.user_low_id


def _read_upto(thread: DirectThread, user_id: uuid.UUID) -> int:
    return (
        thread.low_read_message_id if thread.user_low_id == user_id else thread.high_read_message_id
    )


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
        threads = list(
            self._session.scalars(
                select(DirectThread)
                .where(
                    or_(DirectThread.user_low_id == user.id, DirectThread.user_high_id == user.id),
                    DirectThread.last_message_at.is_not(None),
                )
                .order_by(DirectThread.last_message_at.desc())
                .limit(200)
            )
        )
        if not threads:
            return []
        hidden = self._hidden_ids(user.id)
        friends = self._social.friend_ids(user.id)
        others = {
            u.id: u
            for u in self._session.scalars(
                select(User).where(User.id.in_([other_id(t, user.id) for t in threads]))
            )
        }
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
        unread = self._unread_counts(threads, user.id)
        summaries = []
        for thread in threads:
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
        other = other_id(thread, user.id)
        if not self._social.are_friends(user.id, other):
            raise ConflictError(
                "You can only message your friends.", details={"reason": "not_friends"}
            )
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
        self._notify_recipient(thread, user, other, now)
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
        latest = self._session.scalar(
            select(func.max(DirectMessage.id)).where(DirectMessage.thread_id == thread.id)
        )
        if latest:
            self._mark_read_upto(thread, user.id, int(latest))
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
            existing.resource_title = sender.display_name[:200]
            return
        self._notifications.create(
            recipient_id,
            NotificationEventType.MESSAGE_RECEIVED,
            resource_type="direct_thread",
            resource_id=thread.id,
            resource_title=sender.display_name,
            href=f"/messages.html?thread={thread.id}",
        )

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
        return sum(self._unread_counts(threads, user.id).values())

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
        if thread.user_low_id == user_id:
            thread.low_read_message_id = max(thread.low_read_message_id or 0, message_id)
        else:
            thread.high_read_message_id = max(thread.high_read_message_id or 0, message_id)

    def _unread_counts(
        self, threads: list[DirectThread], user_id: uuid.UUID
    ) -> dict[uuid.UUID, int]:
        """Unread messages per thread for ``user_id``, counted in one query."""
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

    def _unread_in(self, thread: DirectThread, user_id: uuid.UUID) -> int:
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
        thread = self._session.scalar(
            select(DirectThread).where(
                DirectThread.id == thread_id,
                or_(DirectThread.user_low_id == user.id, DirectThread.user_high_id == user.id),
            )
        )
        if thread is None or other_id(thread, user.id) in self._hidden_ids(user.id):
            raise NotFoundError("Conversation not found.")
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
