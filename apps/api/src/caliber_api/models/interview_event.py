"""SQLAlchemy ORM model for interview phase and topic boundary events."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from caliber_api.db import Base
from caliber_api.models.common import utcnow


class InterviewEvent(Base):
    """Timestamped phase or topic transition recorded during a live interview."""

    __tablename__ = "interview_events"
    __table_args__ = (
        UniqueConstraint(
            "interview_id",
            "event_index",
            name="uq_interview_events_interview_event_index",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    interview_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("interviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_index: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    phase: Mapped[str | None] = mapped_column(String(32), nullable=True)
    topic_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    offset_sec: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
    )
