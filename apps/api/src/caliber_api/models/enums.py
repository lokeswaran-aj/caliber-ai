"""Shared SQLAlchemy enums for Caliber AI models."""

from __future__ import annotations

from enum import StrEnum


class DocumentStatus(StrEnum):
    """Lifecycle status shared by Resume and JobDescription intake rows."""

    QUEUED = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class InterviewStatus(StrEnum):
    """Lifecycle status for an Interview plan / session row."""

    QUEUED = "queued"
    GENERATING_PLAN = "generating_plan"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class ReportStatus(StrEnum):
    """Lifecycle status for a post-interview recording & evaluation report row."""

    PENDING = "pending"
    GENERATING = "generating"
    READY = "ready"
    TOO_SHORT = "too_short"
    FAILED = "failed"


class DebriefStatus(StrEnum):
    """Lifecycle status for an async Bulbul v4 Pro spoken coaching debrief."""

    PENDING = "pending"
    GENERATING = "generating"
    READY = "ready"
    FAILED = "failed"


class MemoryStatus(StrEnum):
    """Lifecycle status for a cross-session technical weakness memory."""

    ACTIVE = "active"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class ResumeSourceType(StrEnum):
    """Origin of a stored resume row."""

    PDF = "pdf"
    DEMO = "demo"


class JobDescriptionSourceType(StrEnum):
    """Origin of a stored job description row."""

    URL = "url"
    PDF = "pdf"
    TEXT = "text"
    DEMO = "demo"
