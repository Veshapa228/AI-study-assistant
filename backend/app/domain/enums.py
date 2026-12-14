"""Domain enumerations stored as constrained text in the database."""

from enum import StrEnum


class UserRole(StrEnum):
    """Account privilege level (FR-ADMIN-1, FR-ADMIN-2)."""

    USER = "user"
    ADMIN = "admin"


class UiLanguage(StrEnum):
    """Interface language stored on the account (FR-I18N-1)."""

    EN = "en"
    KA = "ka"


class SecurityTokenPurpose(StrEnum):
    """One-time email-token purposes (FR-AUTH-2, FR-AUTH-4)."""

    VERIFY_EMAIL = "verify_email"
    RESET_PASSWORD = "reset_password"  # noqa: S105  # purpose label, not a secret


class DocumentStatus(StrEnum):
    """Processing state shown to the user (FR-DOC-3)."""

    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class JobStatus(StrEnum):
    """State of a background processing job (ADR 0004)."""

    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class ConversationScope(StrEnum):
    """Which materials a conversation may retrieve from (FR-CHAT-1)."""

    DOCUMENT = "document"
    SUBJECT = "subject"
    ALL = "all"


class MessageRole(StrEnum):
    """Chat message author."""

    USER = "user"
    ASSISTANT = "assistant"


class SourceType(StrEnum):
    """Citation origin (web sources arrive in Phase 7)."""

    DOCUMENT = "document"
    WEB = "web"


class QuestionType(StrEnum):
    """Quiz question format (FR-QUIZ-1)."""

    MCQ = "mcq"
    TRUE_FALSE = "tf"


class FlashcardStatus(StrEnum):
    """Review status shown in the UI (FR-FLASH-1)."""

    LEARNING = "learning"
    KNOWN = "known"


class StudyEventType(StrEnum):
    """Activity used for streaks and Continue studying (FR-PROG-1/2)."""

    NOTE_CREATED = "note_created"
    NOTE_OPENED = "note_opened"
    QUIZ_CREATED = "quiz_created"
    QUIZ_OPENED = "quiz_opened"
    QUIZ_COMPLETED = "quiz_completed"
    DECK_CREATED = "deck_created"
    DECK_OPENED = "deck_opened"
    FLASHCARD_REVIEWED = "flashcard_reviewed"
    SUBJECT_OPENED = "subject_opened"
    DOCUMENT_OPENED = "document_opened"


class NotificationEventType(StrEnum):
    """In-app notification kinds for background and generation work (FR-NOTIF-1)."""

    DOCUMENT_READY = "document_ready"
    DOCUMENT_FAILED = "document_failed"
    NOTE_READY = "note_ready"
    NOTE_FAILED = "note_failed"
    QUIZ_READY = "quiz_ready"
    QUIZ_FAILED = "quiz_failed"
    DECK_READY = "deck_ready"
    DECK_FAILED = "deck_failed"
    FRIEND_REQUEST = "friend_request"
    FRIEND_ACCEPTED = "friend_accepted"
    ITEM_SHARED = "item_shared"
    COMPETITION_INVITE = "competition_invite"
    MESSAGE_RECEIVED = "message_received"


class FriendshipStatus(StrEnum):
    """State of a friendship between two users."""

    PENDING = "pending"
    ACCEPTED = "accepted"


class SharedItemType(StrEnum):
    """Study material that can be sent to a friend as a copy."""

    NOTE = "note"
    QUIZ = "quiz"
    DECK = "deck"


class CompetitionStatus(StrEnum):
    """Lifecycle of a live quiz competition room."""

    LOBBY = "lobby"
    RUNNING = "running"
    FINISHED = "finished"
    CANCELLED = "cancelled"


class CompetitionSource(StrEnum):
    """Where a competition's questions came from."""

    DOCUMENTS = "documents"
    TOPIC = "topic"
    QUIZ = "quiz"


class CompetitionPlayerStatus(StrEnum):
    """A person's place in a competition room."""

    INVITED = "invited"
    JOINED = "joined"
    LEFT = "left"


class ProfileVisibility(StrEnum):
    """Who may open a person's profile page (their name and picture are always shown)."""

    EVERYONE = "everyone"
    FRIENDS = "friends"
