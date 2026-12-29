"""add_debrief_audio_columns

Revision ID: c7e4b91a2d50
Revises: a3e8c4d19f20
Create Date: 2026-12-29 11:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7e4b91a2d50"
down_revision: str | Sequence[str] | None = "a3e8c4d19f20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add Bulbul v4 Pro spoken coaching debrief columns to interview_reports."""
    op.add_column(
        "interview_reports",
        sa.Column("debrief_status", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "interview_reports",
        sa.Column("debrief_audio_object_key", sa.String(length=512), nullable=True),
    )
    op.add_column(
        "interview_reports",
        sa.Column("debrief_audio_content_type", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "interview_reports",
        sa.Column("debrief_audio_size_bytes", sa.Integer(), nullable=True),
    )
    op.add_column(
        "interview_reports",
        sa.Column("debrief_duration_sec", sa.Float(), nullable=True),
    )
    op.add_column(
        "interview_reports",
        sa.Column("debrief_error_message", sa.Text(), nullable=True),
    )
    op.add_column(
        "interview_reports",
        sa.Column("debrief_updated_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Drop Bulbul v4 Pro spoken coaching debrief columns from interview_reports."""
    op.drop_column("interview_reports", "debrief_updated_at")
    op.drop_column("interview_reports", "debrief_error_message")
    op.drop_column("interview_reports", "debrief_duration_sec")
    op.drop_column("interview_reports", "debrief_audio_size_bytes")
    op.drop_column("interview_reports", "debrief_audio_content_type")
    op.drop_column("interview_reports", "debrief_audio_object_key")
    op.drop_column("interview_reports", "debrief_status")
