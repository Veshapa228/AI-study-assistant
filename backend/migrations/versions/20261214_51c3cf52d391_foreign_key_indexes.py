"""foreign key indexes

Indexes every foreign key column that had none, so deleting a user, document, subject,
chunk or message no longer scans the tables that point at it, and drops three single-column
indexes that a composite index starting with the same column already covers.

Revision ID: 51c3cf52d391
Revises: 8091a2b3c4d5
Create Date: 2026-12-14 00:00:00.782135

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "51c3cf52d391"
down_revision: str | Sequence[str] | None = "8091a2b3c4d5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index(
        "ix_competition_answers_user_id", "competition_answers", ["user_id"], unique=False
    )
    op.create_index(
        "ix_competitions_rematch_of_id", "competitions", ["rematch_of_id"], unique=False
    )
    op.create_index(
        "ix_conversations_scope_document_id", "conversations", ["scope_document_id"], unique=False
    )
    op.create_index(
        "ix_conversations_scope_subject_id", "conversations", ["scope_subject_id"], unique=False
    )
    op.create_index(
        "ix_direct_messages_reply_to_id", "direct_messages", ["reply_to_id"], unique=False
    )
    op.create_index(
        "ix_flashcard_decks_document_id", "flashcard_decks", ["document_id"], unique=False
    )
    op.create_index(
        "ix_flashcard_decks_subject_id", "flashcard_decks", ["subject_id"], unique=False
    )
    op.create_index(
        "ix_message_reports_reporter_id", "message_reports", ["reporter_id"], unique=False
    )
    op.create_index("ix_message_sources_chunk_id", "message_sources", ["chunk_id"], unique=False)
    op.create_index("ix_notes_document_id", "notes", ["document_id"], unique=False)
    op.create_index("ix_notes_subject_id", "notes", ["subject_id"], unique=False)
    op.drop_index(op.f("ix_notifications_user_id"), table_name="notifications")
    op.drop_index(op.f("ix_quiz_answers_attempt_id"), table_name="quiz_answers")
    op.create_index("ix_quiz_answers_question_id", "quiz_answers", ["question_id"], unique=False)
    op.create_index(
        "ix_quiz_questions_source_chunk_id", "quiz_questions", ["source_chunk_id"], unique=False
    )
    op.create_index("ix_quizzes_document_id", "quizzes", ["document_id"], unique=False)
    op.create_index("ix_quizzes_subject_id", "quizzes", ["subject_id"], unique=False)
    op.drop_index(op.f("ix_study_events_user_id"), table_name="study_events")
    op.create_index("ix_study_events_subject_id", "study_events", ["subject_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_study_events_subject_id", table_name="study_events")
    op.create_index(op.f("ix_study_events_user_id"), "study_events", ["user_id"], unique=False)
    op.drop_index("ix_quizzes_subject_id", table_name="quizzes")
    op.drop_index("ix_quizzes_document_id", table_name="quizzes")
    op.drop_index("ix_quiz_questions_source_chunk_id", table_name="quiz_questions")
    op.drop_index("ix_quiz_answers_question_id", table_name="quiz_answers")
    op.create_index(
        op.f("ix_quiz_answers_attempt_id"), "quiz_answers", ["attempt_id"], unique=False
    )
    op.create_index(op.f("ix_notifications_user_id"), "notifications", ["user_id"], unique=False)
    op.drop_index("ix_notes_subject_id", table_name="notes")
    op.drop_index("ix_notes_document_id", table_name="notes")
    op.drop_index("ix_message_sources_chunk_id", table_name="message_sources")
    op.drop_index("ix_message_reports_reporter_id", table_name="message_reports")
    op.drop_index("ix_flashcard_decks_subject_id", table_name="flashcard_decks")
    op.drop_index("ix_flashcard_decks_document_id", table_name="flashcard_decks")
    op.drop_index("ix_direct_messages_reply_to_id", table_name="direct_messages")
    op.drop_index("ix_conversations_scope_subject_id", table_name="conversations")
    op.drop_index("ix_conversations_scope_document_id", table_name="conversations")
    op.drop_index("ix_competitions_rematch_of_id", table_name="competitions")
    op.drop_index("ix_competition_answers_user_id", table_name="competition_answers")
