"""Shared FastAPI dependencies and operational helpers for intake REST routes."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request, UploadFile
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from caliber_api.config import get_settings
from caliber_api.errors import APIError
from caliber_api.models import (
    DebriefStatus,
    DocumentStatus,
    Interview,
    InterviewReport,
    InterviewStatus,
    JobDescription,
    ReportStatus,
    Resume,
    utcnow,
)
from caliber_api.queue import QueueUnavailableError
from caliber_api.services import ValidatedPdfUpload, validate_pdf_upload
from caliber_shared.storage import ObjectStorage, StorageError

logger = logging.getLogger("caliber_api.routes.intake")

QUEUE_UNAVAILABLE_MESSAGE = (
    "Background processing service is temporarily unavailable. Please try again."
)
DEFAULT_CONSENT_VERSION = "2026-01"


def get_storage(request: Request) -> ObjectStorage:
    """FastAPI dependency returning the app-lifespan ``ObjectStorage``."""
    return request.app.state.storage


StorageDep = Annotated[ObjectStorage, Depends(get_storage)]


def resolve_consent(
    *,
    consent_accepted: bool = True,
    consent_version: str | None = None,
) -> tuple[datetime, str]:
    """Validate explicit processing consent and return ``(accepted_at, version)``."""
    if not consent_accepted:
        raise APIError(
            status_code=422,
            code="CONSENT_REQUIRED",
            message="Please confirm processing consent before submitting this document.",
        )
    cleaned_version = (consent_version or "").strip()[:32] or DEFAULT_CONSENT_VERSION
    return utcnow(), cleaned_version


def _is_missing_user_fk_error(exc: IntegrityError) -> bool:
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate != "23503":
        return False
    diag = getattr(orig, "diag", None)
    constraint_name = str(getattr(diag, "constraint_name", "") or "").lower()
    if "user_id" in constraint_name:
        return True
    return "user_id" in str(orig).lower() and '"user"' in str(orig).lower()


async def handle_user_integrity_error(session: AsyncSession, exc: IntegrityError) -> None:
    """Roll back and translate deleted-user FK violations into 401 UNAUTHORIZED."""
    await session.rollback()
    if _is_missing_user_fk_error(exc):
        raise APIError(
            status_code=401,
            code="UNAUTHORIZED",
            message="Your account session is no longer valid. Please sign in again.",
        ) from exc
    raise exc


async def commit_for_user(session: AsyncSession) -> None:
    """Commit the session, converting deleted-user FK violations into 401 UNAUTHORIZED."""
    try:
        await session.commit()
    except IntegrityError as exc:
        await handle_user_integrity_error(session, exc)


async def enforce_active_job_limit(
    session: AsyncSession,
    user_id: str,
    *,
    max_active_jobs: int | None = None,
    lock: bool = True,
) -> None:
    """Reject new background jobs with 429 if user already has too many in-progress jobs.

    When ``lock=True``, acquires a transaction-scoped per-user PostgreSQL advisory lock so
    concurrent requests from the same user cannot race past the concurrency cap.
    """
    if lock:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": f"caliber-active-jobs:{user_id}"},
        )

    limit = (
        max_active_jobs if max_active_jobs is not None else get_settings().max_active_jobs_per_user
    )

    resume_count_sq = (
        select(func.count())
        .select_from(Resume)
        .where(
            Resume.user_id == user_id,
            Resume.status.in_([DocumentStatus.QUEUED.value, DocumentStatus.PROCESSING.value]),
        )
        .scalar_subquery()
    )
    jd_count_sq = (
        select(func.count())
        .select_from(JobDescription)
        .where(
            JobDescription.user_id == user_id,
            JobDescription.status.in_(
                [DocumentStatus.QUEUED.value, DocumentStatus.PROCESSING.value]
            ),
        )
        .scalar_subquery()
    )
    interview_count_sq = (
        select(func.count())
        .select_from(Interview)
        .where(
            Interview.user_id == user_id,
            Interview.status.in_(
                [InterviewStatus.QUEUED.value, InterviewStatus.GENERATING_PLAN.value]
            ),
        )
        .scalar_subquery()
    )
    report_count_sq = (
        select(func.count())
        .select_from(InterviewReport)
        .join(Interview, Interview.id == InterviewReport.interview_id)
        .where(
            Interview.user_id == user_id,
            InterviewReport.status.in_([ReportStatus.PENDING.value, ReportStatus.GENERATING.value]),
        )
        .scalar_subquery()
    )

    total_active = await session.scalar(
        select(resume_count_sq + jd_count_sq + interview_count_sq + report_count_sq)
    )
    if int(total_active or 0) >= limit:
        raise APIError(
            status_code=429,
            code="TOO_MANY_REQUESTS",
            message=(
                f"You already have {limit} background jobs in progress. "
                "Please wait for one to finish before starting another."
            ),
        )


async def enforce_active_debrief_limit(
    session: AsyncSession,
    user_id: str,
    *,
    max_active_debriefs: int | None = None,
    lock: bool = True,
) -> None:
    """Reject new debrief jobs with 429 if user already has too many active debriefs."""
    if lock:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": f"caliber-active-debriefs:{user_id}"},
        )

    limit = (
        max_active_debriefs
        if max_active_debriefs is not None
        else get_settings().max_active_jobs_per_user
    )
    active_count = await session.scalar(
        select(func.count())
        .select_from(InterviewReport)
        .join(Interview, Interview.id == InterviewReport.interview_id)
        .where(
            Interview.user_id == user_id,
            InterviewReport.debrief_status.in_(
                [DebriefStatus.PENDING.value, DebriefStatus.GENERATING.value]
            ),
        )
    )
    if int(active_count or 0) >= limit:
        raise APIError(
            status_code=429,
            code="TOO_MANY_REQUESTS",
            message=(
                f"You already have {limit} spoken debriefs generating. "
                "Please wait for one to finish before starting another."
            ),
        )


async def get_owned_or_404[ModelT: (Resume, JobDescription, Interview)](
    session: AsyncSession,
    model_cls: type[ModelT],
    row_id: UUID,
    user_id: str,
    resource_name: str,
) -> ModelT:
    """Return a user-owned record or raise a uniform 404 (never leaking other users' IDs)."""
    row = await session.scalar(
        select(model_cls).where(model_cls.id == row_id, model_cls.user_id == user_id)
    )
    if row is None:
        raise APIError(
            status_code=404,
            code="NOT_FOUND",
            message=f"{resource_name} not found.",
        )
    return row


async def read_pdf_upload(
    file: UploadFile,
    *,
    max_bytes: int | None = None,
) -> ValidatedPdfUpload:
    """Read bounded bytes from an uploaded file and validate PDF structure & size."""
    limit = max_bytes if max_bytes is not None else get_settings().max_pdf_upload_bytes
    try:
        # Read at most limit + 1 bytes so oversized uploads fail without unbounded buffering.
        data = await file.read(limit + 1)
    finally:
        await file.close()

    return validate_pdf_upload(
        filename=file.filename,
        content_type=file.content_type,
        data=data,
        max_bytes=limit,
    )


async def upload_pdf_and_commit_row(
    *,
    session: AsyncSession,
    storage: ObjectStorage,
    row: Resume | JobDescription,
    gcs_key: str,
    pdf: ValidatedPdfUpload,
) -> None:
    """Upload PDF to GCS, then atomically check active-job cap & commit; clean up on error."""
    # Fast pre-check before uploading bytes to GCS to avoid wasted storage writes when full.
    await enforce_active_job_limit(session, row.user_id, lock=False)

    try:
        await storage.upload_bytes(gcs_key, pdf.data, content_type=pdf.content_type)
    except StorageError as exc:
        logger.warning("Failed to upload PDF %s to object storage: %s", gcs_key, exc)
        raise APIError(
            status_code=503,
            code="STORAGE_UNAVAILABLE",
            message="File storage is temporarily unavailable. Please try again.",
        ) from exc

    try:
        # Re-check under per-user advisory lock in the same transaction as the INSERT.
        await enforce_active_job_limit(session, row.user_id, lock=True)
        session.add(row)
        await commit_for_user(session)
    except Exception:
        await session.rollback()
        try:
            await storage.delete_object(gcs_key)
        except StorageError:
            logger.warning("Failed to clean up orphaned GCS object %s after DB error.", gcs_key)
        raise


async def enqueue_or_fail_row(
    *,
    session: AsyncSession,
    model_cls: type[Resume] | type[JobDescription] | type[Interview],
    row_id: UUID,
    enqueue_fn: Callable[[UUID], Awaitable[str]],
) -> None:
    """Enqueue an ARQ job after commit; on Redis failure, mark row failed and return 503."""
    try:
        await enqueue_fn(row_id)
    except QueueUnavailableError as exc:
        logger.warning(
            "Failed to enqueue %s job for %s: %s",
            model_cls.__tablename__,
            row_id,
            exc,
        )
        await session.execute(
            update(model_cls)
            .where(model_cls.id == row_id)
            .values(
                status=DocumentStatus.FAILED.value,
                error_message=QUEUE_UNAVAILABLE_MESSAGE,
                updated_at=utcnow(),
            )
        )
        await session.commit()
        raise APIError(
            status_code=503,
            code="QUEUE_UNAVAILABLE",
            message=QUEUE_UNAVAILABLE_MESSAGE,
        ) from exc


async def delete_row_gcs_first(
    *,
    session: AsyncSession,
    storage: ObjectStorage,
    row: Resume | JobDescription,
    gcs_key: str | None,
) -> None:
    """Delete GCS object first (ignoring 404); keep DB row and return 503 if GCS delete fails."""
    if gcs_key:
        try:
            await storage.delete_object(gcs_key)
        except StorageError as exc:
            logger.warning("GCS delete failed for %s: %s", gcs_key, exc)
            raise APIError(
                status_code=503,
                code="STORAGE_UNAVAILABLE",
                message="Could not delete stored file right now. Please try again.",
            ) from exc

    await session.delete(row)
    await session.commit()
