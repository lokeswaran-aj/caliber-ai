"""SQLAlchemy ORM model for audio-synced interview transcript turns."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from caliber_api.db import Base
from caliber_api.models.common import utcnow


class TranscriptTurn(Base):
    """Single spoken turn from a completed interview synced to call audio offsets."""

    __tablename__ = "transcript_turns"
    __table_args__ = (
        UniqueConstraint(
            "interview_id",
            "turn_index",
            name="uq_transcript_turns_interview_turn_index",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    interview_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("interviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    start_offset_sec: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    end_offset_sec: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    topic_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    interrupted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
    )
