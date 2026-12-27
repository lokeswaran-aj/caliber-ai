"""Shared constants, Doc AI retry keys, and unified runner for ARQ background worker jobs."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any
from uuid import UUID

from arq import Retry
from sqlalchemy import update
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.models import (
    DocumentStatus,
    Interview,
    InterviewReport,
    JobDescription,
    Resume,
    utcnow,
)
from caliber_api.services import NonRetryableExtractionError, TransientExtractionError
from caliber_shared.storage import ObjectNotFoundError, StorageError

logger = logging.getLogger("caliber_api.worker")

JOB_TIMEOUT_SECONDS = 180
JOB_INTERNAL_DEADLINE_SECONDS = 150
JOB_MAX_TRIES = 2
STALE_JOB_TIMEOUT_MINUTES = 10
STALE_JOB_ERROR_MESSAGE = "Processing timed out. Please try again."

_DOC_AI_BUMP_TTL_SECONDS = 600


def get_retry_budget(ctx: dict[str, Any]) -> tuple[int, int]:
    """Return ``(job_try, max_tries)`` from the ARQ worker context."""
    job_try = int(ctx.get("job_try", 1))
    max_tries = int(ctx.get("max_tries", JOB_MAX_TRIES))
    return job_try, max_tries


def get_deadline_sec(ctx: dict[str, Any]) -> float:
    """Return the internal asyncio timeout ceiling (always below ARQ job_timeout)."""
    return float(ctx.get("job_deadline_sec", JOB_INTERNAL_DEADLINE_SECONDS))


async def build_doc_ai_idempotency_key(ctx: dict[str, Any], prefix: str, row_id: UUID) -> str:
    """Return a stable key for network/poll retries, or rotate it after a failed Doc AI job."""
    job_try, _ = get_retry_budget(ctx)
    base_key = f"{prefix}-{row_id}"
    if job_try <= 1:
        return base_key

    bump_marker = f"caliber:doc_ai_bump:{base_key}"
    bumped = False
    redis = ctx.get("redis")
    if redis is not None:
        try:
            bumped = bool(await redis.get(bump_marker))
        except Exception:
            logger.debug("Could not read Doc AI retry marker from Redis for %s", base_key)
    if not bumped:
        local_bumps: set[str] = ctx.setdefault("_doc_ai_bump_keys", set())
        bumped = base_key in local_bumps

    return f"{base_key}-try-{job_try}" if bumped else base_key


async def _record_doc_ai_bump(ctx: dict[str, Any], prefix: str | None, row_id: UUID) -> None:
    if not prefix:
        return
    base_key = f"{prefix}-{row_id}"
    local_bumps: set[str] = ctx.setdefault("_doc_ai_bump_keys", set())
    local_bumps.add(base_key)
    redis = ctx.get("redis")
    if redis is not None:
        try:
            await redis.set(f"caliber:doc_ai_bump:{base_key}", "1", ex=_DOC_AI_BUMP_TTL_SECONDS)
        except Exception:
            logger.debug("Could not persist Doc AI retry marker to Redis for %s", base_key)


async def _clear_doc_ai_bump(ctx: dict[str, Any], prefix: str | None, row_id: UUID) -> None:
    if not prefix:
        return
    base_key = f"{prefix}-{row_id}"
    local_bumps: set[str] | None = ctx.get("_doc_ai_bump_keys")
    if local_bumps is not None:
        local_bumps.discard(base_key)
    redis = ctx.get("redis")
    if redis is not None:
        try:
            await redis.delete(f"caliber:doc_ai_bump:{base_key}")
        except Exception:
            pass


async def mark_row_failed(
    session_factory: async_sessionmaker[AsyncSession],
    model_cls: type[Resume] | type[JobDescription] | type[Interview] | type[InterviewReport],
    row_id: UUID,
    error_message: str,
    *,
    expected_status: str | None = None,
    expected_updated_at: datetime | None = None,
) -> None:
    """Conditionally mark a row failed without overwriting newer claims or deleted rows."""
    stmt = update(model_cls).where(model_cls.id == row_id)
    if expected_status is not None:
        stmt = stmt.where(model_cls.status == expected_status)
    if expected_updated_at is not None:
        stmt = stmt.where(model_cls.updated_at == expected_updated_at)
    async with session_factory() as session:
        await session.execute(
            stmt.values(
                status=DocumentStatus.FAILED.value,
                error_message=error_message,
                updated_at=utcnow(),
            )
        )
        await session.commit()


async def handle_retryable_failure(
    ctx: dict[str, Any],
    *,
    session_factory: async_sessionmaker[AsyncSession],
    model_cls: type[Resume] | type[JobDescription] | type[Interview] | type[InterviewReport],
    row_id: UUID,
    user_message: str,
    exc: Exception,
    expected_status: str | None = None,
    expected_updated_at: datetime | None = None,
) -> None:
    """Raise ARQ ``Retry`` if tries remain, else mark the row ``failed``."""
    job_try, max_tries = get_retry_budget(ctx)
    detail = getattr(exc, "detail", str(exc))
    if job_try < max_tries:
        defer_sec = 10 * job_try
        logger.warning(
            "Transient failure on %s %s (try %s/%s): %s; retrying in %ss",
            model_cls.__tablename__,
            row_id,
            job_try,
            max_tries,
            detail,
            defer_sec,
        )
        raise Retry(defer=defer_sec)

    logger.error(
        "Exhausted retries on %s %s (try %s/%s): %s",
        model_cls.__tablename__,
        row_id,
        job_try,
        max_tries,
        detail,
    )
    await mark_row_failed(
        session_factory,
        model_cls,
        row_id,
        user_message,
        expected_status=expected_status,
        expected_updated_at=expected_updated_at,
    )


async def run_worker_job[ResultT](
    ctx: dict[str, Any],
    *,
    job_logger: logging.Logger,
    job_name: str,
    session_factory: async_sessionmaker[AsyncSession],
    model_cls: type[Resume] | type[JobDescription] | type[Interview] | type[InterviewReport],
    row_id: UUID,
    work_fn: Callable[[], Awaitable[ResultT]],
    persist_fn: Callable[[ResultT], Awaitable[None]],
    doc_ai_prefix: str | None = None,
    expected_status: str | None = None,
    expected_updated_at: datetime | None = None,
    not_found_message: str = "The uploaded file could not be found. Please upload it again.",
    storage_retry_message: str = (
        "Temporary storage error while reading your file. Please try again."
    ),
    unexpected_message: str = "Background processing failed unexpectedly. Please try again.",
) -> None:
    """Execute external I/O under a deadline, log outcomes, retry transient errors, and persist."""
    started_at = time.monotonic()
    job_try, max_tries = get_retry_budget(ctx)
    job_logger.info(
        "Starting %s for %s (try %s/%s)",
        job_name,
        row_id,
        job_try,
        max_tries,
    )

    try:
        async with asyncio.timeout(get_deadline_sec(ctx)):
            result = await work_fn()
    except ObjectNotFoundError as exc:
        elapsed = time.monotonic() - started_at
        job_logger.error(
            "%s permanently failed for %s after %.2fs (object missing): %s",
            job_name,
            row_id,
            elapsed,
            exc,
        )
        await mark_row_failed(
            session_factory,
            model_cls,
            row_id,
            not_found_message,
            expected_status=expected_status,
            expected_updated_at=expected_updated_at,
        )
        return
    except NonRetryableExtractionError as exc:
        elapsed = time.monotonic() - started_at
        job_logger.error(
            "%s permanently failed for %s after %.2fs: %s",
            job_name,
            row_id,
            elapsed,
            exc.detail,
        )
        await mark_row_failed(
            session_factory,
            model_cls,
            row_id,
            exc.user_message,
            expected_status=expected_status,
            expected_updated_at=expected_updated_at,
        )
        return
    except TransientExtractionError as exc:
        if exc.bump_idempotency_key:
            await _record_doc_ai_bump(ctx, doc_ai_prefix, row_id)
        await handle_retryable_failure(
            ctx,
            session_factory=session_factory,
            model_cls=model_cls,
            row_id=row_id,
            user_message=exc.user_message,
            exc=exc,
            expected_status=expected_status,
            expected_updated_at=expected_updated_at,
        )
        return
    except (StorageError, TimeoutError) as exc:
        await handle_retryable_failure(
            ctx,
            session_factory=session_factory,
            model_cls=model_cls,
            row_id=row_id,
            user_message=(
                STALE_JOB_ERROR_MESSAGE if isinstance(exc, TimeoutError) else storage_retry_message
            ),
            exc=exc,
            expected_status=expected_status,
            expected_updated_at=expected_updated_at,
        )
        return
    except Exception:
        elapsed = time.monotonic() - started_at
        job_logger.exception(
            "Unexpected failure in %s for %s after %.2fs",
            job_name,
            row_id,
            elapsed,
        )
        await mark_row_failed(
            session_factory,
            model_cls,
            row_id,
            unexpected_message,
            expected_status=expected_status,
            expected_updated_at=expected_updated_at,
        )
        return

    # Persist final ready state; retry on transient DB blips instead of stranding the row.
    try:
        await persist_fn(result)
    except (OperationalError, InterfaceError) as exc:
        await handle_retryable_failure(
            ctx,
            session_factory=session_factory,
            model_cls=model_cls,
            row_id=row_id,
            user_message="Temporary database error while saving results. Please try again.",
            exc=exc,
            expected_status=expected_status,
            expected_updated_at=expected_updated_at,
        )
        return

    await _clear_doc_ai_bump(ctx, doc_ai_prefix, row_id)
    elapsed = time.monotonic() - started_at
    job_logger.info(
        "Completed %s for %s in %.2fs (try %s/%s)",
        job_name,
        row_id,
        elapsed,
        job_try,
        max_tries,
    )
