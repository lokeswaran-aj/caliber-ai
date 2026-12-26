"""ARQ cron job that fails stale in-progress intake/planning records."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.models import DocumentStatus, Interview, InterviewStatus, JobDescription, Resume
from caliber_api.models.common import utcnow
from caliber_api.worker.common import STALE_JOB_ERROR_MESSAGE, STALE_JOB_TIMEOUT_MINUTES

logger = logging.getLogger("caliber_api.worker.reaper")

STALE_IN_PROGRESS_INTERVIEW_HOURS = 2


async def reap_stale_jobs(ctx: dict[str, Any]) -> dict[str, int]:
    """Fail stale intake/planning jobs and complete abandoned live interviews."""
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    stale_minutes = int(ctx.get("stale_job_timeout_minutes", STALE_JOB_TIMEOUT_MINUTES))
    stale_live_hours = int(
        ctx.get("stale_in_progress_interview_hours", STALE_IN_PROGRESS_INTERVIEW_HOURS)
    )
    now = utcnow()
    cutoff = now - timedelta(minutes=stale_minutes)
    live_cutoff = now - timedelta(hours=stale_live_hours)

    async with session_factory() as session:
        resume_res = await session.execute(
            update(Resume)
            .where(
                Resume.status.in_([DocumentStatus.QUEUED.value, DocumentStatus.PROCESSING.value]),
                Resume.updated_at < cutoff,
            )
            .values(
                status=DocumentStatus.FAILED.value,
                error_message=STALE_JOB_ERROR_MESSAGE,
                updated_at=now,
            )
        )
        jd_res = await session.execute(
            update(JobDescription)
            .where(
                JobDescription.status.in_(
                    [DocumentStatus.QUEUED.value, DocumentStatus.PROCESSING.value]
                ),
                JobDescription.updated_at < cutoff,
            )
            .values(
                status=DocumentStatus.FAILED.value,
                error_message=STALE_JOB_ERROR_MESSAGE,
                updated_at=now,
            )
        )
        interview_res = await session.execute(
            update(Interview)
            .where(
                Interview.status.in_(
                    [InterviewStatus.QUEUED.value, InterviewStatus.GENERATING_PLAN.value]
                ),
                Interview.updated_at < cutoff,
            )
            .values(
                status=InterviewStatus.FAILED.value,
                error_message=STALE_JOB_ERROR_MESSAGE,
                updated_at=now,
            )
        )
        in_progress_res = await session.execute(
            update(Interview)
            .where(
                Interview.status == InterviewStatus.IN_PROGRESS.value,
                func.coalesce(Interview.started_at, Interview.updated_at) < live_cutoff,
            )
            .values(
                status=InterviewStatus.COMPLETED.value,
                ended_at=now,
                updated_at=now,
            )
        )
        await session.commit()

    counts = {
        "resumes": int(resume_res.rowcount or 0),
        "job_descriptions": int(jd_res.rowcount or 0),
        "interviews": int(interview_res.rowcount or 0),
        "in_progress_interviews": int(in_progress_res.rowcount or 0),
    }
    if any(counts.values()):
        logger.warning("Reaped stale background jobs: %s", counts)
    return counts
