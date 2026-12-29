"""SQLAlchemy ORM model for post-interview recordings and structured AI evaluation reports."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from caliber_api.db import Base
from caliber_api.models.common import utcnow
from caliber_api.models.enums import ReportStatus


class InterviewReport(Base):
    """1-to-1 post-interview artifact holding audio metadata, status, and evaluation JSON."""

    __tablename__ = "interview_reports"
    __table_args__ = (UniqueConstraint("interview_id", name="uq_interview_reports_interview_id"),)

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    interview_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("interviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ReportStatus.PENDING.value,
    )
    overall_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verdict: Mapped[str | None] = mapped_column(String(32), nullable=True)
    total_nudges: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_stuck: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    audio_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    audio_content_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    audio_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    too_short_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    debrief_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    debrief_audio_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    debrief_audio_content_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    debrief_audio_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    debrief_duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    debrief_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    debrief_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )
