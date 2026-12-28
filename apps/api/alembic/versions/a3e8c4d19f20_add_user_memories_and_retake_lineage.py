"""add_user_memories_and_retake_lineage

Revision ID: a3e8c4d19f20
Revises: 9c4f1e2a7b08
Create Date: 2026-12-28 19:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a3e8c4d19f20"
down_revision: str | Sequence[str] | None = "9c4f1e2a7b08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create user_memories table and add retake lineage columns to interviews."""
    op.create_table(
        "user_memories",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("source_interview_id", sa.UUID(), nullable=True),
        sa.Column("resolved_interview_id", sa.UUID(), nullable=True),
        sa.Column("last_seen_interview_id", sa.UUID(), nullable=True),
        sa.Column("topic", sa.String(length=160), nullable=False),
        sa.Column("normalized_topic", sa.String(length=160), nullable=False),
        sa.Column("past_mistake", sa.Text(), nullable=False),
        sa.Column("expected_mastery", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_interview_id"], ["interviews.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["resolved_interview_id"], ["interviews.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["last_seen_interview_id"], ["interviews.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_user_memories_user_status_updated",
        "user_memories",
        ["user_id", "status", sa.literal_column("updated_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_user_memories_source_interview_id",
        "user_memories",
        ["source_interview_id"],
        unique=False,
    )
    op.create_index(
        "ix_user_memories_resolved_interview_id",
        "user_memories",
        ["resolved_interview_id"],
        unique=False,
    )

    op.add_column("interviews", sa.Column("parent_interview_id", sa.UUID(), nullable=True))
    op.add_column(
        "interviews",
        sa.Column("round_number", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )
    op.create_foreign_key(
        "fk_interviews_parent_interview_id",
        "interviews",
        "interviews",
        ["parent_interview_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_interviews_parent_interview_id",
        "interviews",
        ["parent_interview_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop retake lineage columns from interviews and drop user_memories table."""
    op.drop_index("ix_interviews_parent_interview_id", table_name="interviews")
    op.drop_constraint("fk_interviews_parent_interview_id", "interviews", type_="foreignkey")
    op.drop_column("interviews", "round_number")
    op.drop_column("interviews", "parent_interview_id")

    op.drop_index("ix_user_memories_resolved_interview_id", table_name="user_memories")
    op.drop_index("ix_user_memories_source_interview_id", table_name="user_memories")
    op.drop_index("ix_user_memories_user_status_updated", table_name="user_memories")
    op.drop_table("user_memories")
