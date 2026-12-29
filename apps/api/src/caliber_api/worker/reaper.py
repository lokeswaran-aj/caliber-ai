"""ARQ cron job that fails stale in-progress intake/planning/report records."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.models import (
    DebriefStatus,
    DocumentStatus,
    Interview,
    InterviewReport,
    InterviewStatus,
    JobDescription,
    ReportStatus,
    Resume,
)
from caliber_api.models.common import utcnow
from caliber_api.worker.common import STALE_JOB_ERROR_MESSAGE, STALE_JOB_TIMEOUT_MINUTES

logger = logging.getLogger("caliber_api.worker.reaper")

STALE_IN_PROGRESS_INTERVIEW_HOURS = 2
MISSING_REPORT_ERROR_MESSAGE = (
    "Transcript handoff did not complete after the interview ended, so no report could be built."
)
ABANDONED_INTERVIEW_REPORT_MESSAGE = (
    "This live interview timed out before a transcript could be saved."
)


async def reap_stale_jobs(ctx: dict[str, Any]) -> dict[str, int]:
    """Fail stale intake/planning/report jobs and close abandoned live interviews."""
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
        reaped_in_progress_ids = list(
            (
                await session.execute(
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
                    .returning(Interview.id)
                )
            ).scalars()
        )

        # Ensure reaped live interviews get a terminal failed report row instead of
        # lingering in synthesized "pending" forever (C2).
        missing_reports_created = 0
        if reaped_in_progress_ids:
            insert_reaped = (
                pg_insert(InterviewReport)
                .values(
                    [
                        {
                            "id": uuid4(),
                            "interview_id": iv_id,
                            "status": ReportStatus.FAILED.value,
                            "error_message": ABANDONED_INTERVIEW_REPORT_MESSAGE,
                            "created_at": now,
                            "updated_at": now,
                        }
                        for iv_id in reaped_in_progress_ids
                    ]
                )
                .on_conflict_do_nothing(index_elements=["interview_id"])
                .returning(InterviewReport.id)
            )
            ins_res = await session.execute(insert_reaped)
            missing_reports_created += len(list(ins_res.scalars()))

        # Sweep any completed interview past the handoff grace window that still lacks
        # an InterviewReport row (e.g., agent crash before /complete or pre-Module-5 rows).
        completed_without_report_ids = list(
            (
                await session.scalars(
                    select(Interview.id)
                    .outerjoin(InterviewReport, InterviewReport.interview_id == Interview.id)
                    .where(
                        Interview.status == InterviewStatus.COMPLETED.value,
                        InterviewReport.id.is_(None),
                        func.coalesce(Interview.ended_at, Interview.updated_at) < cutoff,
                    )
                )
            ).all()
        )
        if completed_without_report_ids:
            insert_orphaned = (
                pg_insert(InterviewReport)
                .values(
                    [
                        {
                            "id": uuid4(),
                            "interview_id": iv_id,
                            "status": ReportStatus.FAILED.value,
                            "error_message": MISSING_REPORT_ERROR_MESSAGE,
                            "created_at": now,
                            "updated_at": now,
                        }
                        for iv_id in completed_without_report_ids
                    ]
                )
                .on_conflict_do_nothing(index_elements=["interview_id"])
                .returning(InterviewReport.id)
            )
            ins_orphan_res = await session.execute(insert_orphaned)
            missing_reports_created += len(list(ins_orphan_res.scalars()))

        report_res = await session.execute(
            update(InterviewReport)
            .where(
                InterviewReport.status.in_(
                    [ReportStatus.PENDING.value, ReportStatus.GENERATING.value]
                ),
                InterviewReport.updated_at < cutoff,
            )
            .values(
                status=ReportStatus.FAILED.value,
                error_message=STALE_JOB_ERROR_MESSAGE,
                updated_at=now,
            )
        )
        debrief_res = await session.execute(
            update(InterviewReport)
            .where(
                InterviewReport.debrief_status.in_(
                    [DebriefStatus.PENDING.value, DebriefStatus.GENERATING.value]
                ),
                func.coalesce(InterviewReport.debrief_updated_at, InterviewReport.updated_at)
                < cutoff,
            )
            .values(
                debrief_status=DebriefStatus.FAILED.value,
                debrief_error_message=STALE_JOB_ERROR_MESSAGE,
                debrief_updated_at=now,
            )
        )
        await session.commit()

    counts = {
        "resumes": int(resume_res.rowcount or 0),
        "job_descriptions": int(jd_res.rowcount or 0),
        "interviews": int(interview_res.rowcount or 0),
        "in_progress_interviews": len(reaped_in_progress_ids),
        "interview_reports": int(report_res.rowcount or 0) + missing_reports_created,
        "debriefs": int(debrief_res.rowcount or 0),
    }
    if any(counts.values()):
        logger.warning("Reaped stale background jobs: %s", counts)
    return counts
