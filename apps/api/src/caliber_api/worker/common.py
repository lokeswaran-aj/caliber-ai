"""Shared constants and DB/retry helpers for ARQ background worker jobs."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from arq import Retry
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.models import DocumentStatus, Interview, JobDescription, Resume, utcnow

logger = logging.getLogger("caliber_api.worker")

JOB_TIMEOUT_SECONDS = 180
JOB_INTERNAL_DEADLINE_SECONDS = 150
JOB_MAX_TRIES = 2
STALE_JOB_TIMEOUT_MINUTES = 10
STALE_JOB_ERROR_MESSAGE = "Processing timed out. Please try again."


def get_retry_budget(ctx: dict[str, Any]) -> tuple[int, int]:
    """Return ``(job_try, max_tries)`` from the ARQ worker context."""
    job_try = int(ctx.get("job_try", 1))
    max_tries = int(ctx.get("max_tries", JOB_MAX_TRIES))
    return job_try, max_tries


def get_deadline_sec(ctx: dict[str, Any]) -> float:
    """Return the internal asyncio timeout ceiling (always below ARQ job_timeout)."""
    return float(ctx.get("job_deadline_sec", JOB_INTERNAL_DEADLINE_SECONDS))


async def mark_row_failed(
    session_factory: async_sessionmaker[AsyncSession],
    model_cls: type[Resume] | type[JobDescription] | type[Interview],
    row_id: UUID,
    error_message: str,
) -> None:
    """Conditionally mark a row failed without raising if the row was deleted mid-job."""
    async with session_factory() as session:
        await session.execute(
            update(model_cls)
            .where(model_cls.id == row_id)
            .values(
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
    model_cls: type[Resume] | type[JobDescription] | type[Interview],
    row_id: UUID,
    user_message: str,
    exc: Exception,
) -> None:
    """Raise ARQ ``Retry`` if tries remain, else mark the row ``failed``."""
    job_try, max_tries = get_retry_budget(ctx)
    if job_try < max_tries:
        defer_sec = 10 * job_try
        logger.warning(
            "Transient failure on %s %s (try %s/%s): %s; retrying in %ss",
            model_cls.__tablename__,
            row_id,
            job_try,
            max_tries,
            exc,
            defer_sec,
        )
        raise Retry(defer=defer_sec)

    logger.error(
        "Exhausted retries on %s %s (try %s/%s): %s",
        model_cls.__tablename__,
        row_id,
        job_try,
        max_tries,
        exc,
    )
    await mark_row_failed(session_factory, model_cls, row_id, user_message)
