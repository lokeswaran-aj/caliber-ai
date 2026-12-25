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
    FAILED = "failed"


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
