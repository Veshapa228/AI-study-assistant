"""Exam prep (exams, timed mock exams) and Markdown documents read from photos.

Revision ID: 30ee611dbe2a
Revises: d4e2f9a1b7c3
Create Date: 2026-12-15 03:34:50.542355

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "30ee611dbe2a"
down_revision: str | Sequence[str] | None = "d4e2f9a1b7c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Documents GiLu writes itself (photos read by the AI) are stored as Markdown.
    op.drop_constraint(op.f("ck_documents_file_type_values"), "documents", type_="check")
    op.create_check_constraint(
        op.f("ck_documents_file_type_values"),
        "documents",
        "file_type IN ('pdf', 'docx', 'pptx', 'md')",
    )
    op.create_table(
        "exams",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("exam_date", sa.Date(), nullable=False),
        sa.Column("topics", sa.String(length=500), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["subject_id", "user_id"],
            ["subjects.id", "subjects.user_id"],
            name="fk_exams_subject_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_exams_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_exams")),
    )
    op.create_index("ix_exams_subject_id", "exams", ["subject_id"], unique=False)
    op.create_index(op.f("ix_exams_user_id"), "exams", ["user_id"], unique=False)
    op.add_column("quizzes", sa.Column("exam_id", sa.Uuid(), nullable=True))
    op.add_column("quizzes", sa.Column("time_limit_minutes", sa.Integer(), nullable=True))
    op.create_index(op.f("ix_quizzes_exam_id"), "quizzes", ["exam_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_quizzes_exam_id_exams"),
        "quizzes",
        "exams",
        ["exam_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("fk_quizzes_exam_id_exams"), "quizzes", type_="foreignkey")
    op.drop_index(op.f("ix_quizzes_exam_id"), table_name="quizzes")
    op.drop_column("quizzes", "time_limit_minutes")
    op.drop_column("quizzes", "exam_id")
    op.drop_index(op.f("ix_exams_user_id"), table_name="exams")
    op.drop_index("ix_exams_subject_id", table_name="exams")
    op.drop_table("exams")
    # Documents read from photos cannot exist without the 'md' type.
    op.execute("DELETE FROM documents WHERE file_type = 'md'")
    op.drop_constraint(op.f("ck_documents_file_type_values"), "documents", type_="check")
    op.create_check_constraint(
        op.f("ck_documents_file_type_values"),
        "documents",
        "file_type IN ('pdf', 'docx', 'pptx')",
    )
