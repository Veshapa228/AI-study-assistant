"""SQLAlchemy ORM models.

Every model module must be imported here so that ``Base.metadata`` knows all tables;
Alembic's autogenerate compares that metadata with the database.
"""

from app.data.models.base import Base
from app.data.models.conversation import Conversation, Message, MessageSource
from app.data.models.document import Document, DocumentChunk, ProcessingJob, Subject
from app.data.models.notification import Notification
from app.data.models.study import (
    Flashcard,
    FlashcardDeck,
    Note,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    QuizQuestion,
    StudyEvent,
)
from app.data.models.usage import LlmUsage
from app.data.models.user import (
    AdminRoleChange,
    LoginAttempt,
    SecurityToken,
    User,
    UserSession,
)

__all__ = [
    "AdminRoleChange",
    "Base",
    "Conversation",
    "Document",
    "DocumentChunk",
    "Flashcard",
    "FlashcardDeck",
    "LlmUsage",
    "LoginAttempt",
    "Message",
    "MessageSource",
    "Note",
    "Notification",
    "ProcessingJob",
    "Quiz",
    "QuizAnswer",
    "QuizAttempt",
    "QuizQuestion",
    "SecurityToken",
    "StudyEvent",
    "Subject",
    "User",
    "UserSession",
]
