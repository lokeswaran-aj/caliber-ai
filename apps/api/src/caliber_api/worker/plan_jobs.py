"""ARQ background job for generating a tailored InterviewBrief via sarvam-105b."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.models import DocumentStatus, Interview, InterviewStatus, JobDescription, Resume
from caliber_api.models.common import utcnow
from caliber_api.services import (
    SarvamExtractor,
    generate_interview_brief,
    load_active_memory_probes,
)
from caliber_api.worker.common import mark_row_failed, run_worker_job
from caliber_shared.schemas import ExtractedJobDescription, ExtractedResume, InterviewBrief

logger = logging.getLogger("caliber_api.worker.plan")


async def generate_interview_plan_job(ctx: dict[str, Any], interview_id_str: str) -> None:
    """Generate a tailored InterviewBrief for an interview from its linked Resume and JD."""
    interview_id = UUID(interview_id_str)
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    extractor: SarvamExtractor = ctx["sarvam_extractor"]

    # Session 1: claim queued/generating_plan row and load linked ready resume + JD.
    async with session_factory() as session:
        result = await session.execute(
            update(Interview)
            .where(
                Interview.id == interview_id,
                Interview.status.in_(
                    [InterviewStatus.QUEUED.value, InterviewStatus.GENERATING_PLAN.value]
                ),
            )
            .values(
                status=InterviewStatus.GENERATING_PLAN.value,
                error_message=None,
                updated_at=utcnow(),
            )
            .returning(
                Interview.user_id,
                Interview.resume_id,
                Interview.job_description_id,
                Interview.target_duration_min,
            )
        )
        claimed = result.first()
        if claimed is None:
            await session.commit()
            logger.info(
                "Skipping generate_interview_plan_job for %s (missing or already terminal).",
                interview_id,
            )
            return

        user_id, resume_id, jd_id, target_duration_min = claimed
        resume_row = await session.get(Resume, resume_id) if resume_id is not None else None
        jd_row = await session.get(JobDescription, jd_id) if jd_id is not None else None
        active_memories = await load_active_memory_probes(session, user_id)
        await session.commit()

    if (
        resume_row is None
        or resume_row.status != DocumentStatus.READY.value
        or not resume_row.extracted_json
    ):
        logger.error("Interview %s failed: linked resume %s not ready.", interview_id, resume_id)
        await mark_row_failed(
            session_factory,
            Interview,
            interview_id,
            "The linked resume is no longer available or ready. Please select a resume and retry.",
        )
        return

    if jd_row is None or jd_row.status != DocumentStatus.READY.value or not jd_row.extracted_json:
        logger.error("Interview %s failed: linked JD %s not ready.", interview_id, jd_id)
        await mark_row_failed(
            session_factory,
            Interview,
            interview_id,
            (
                "The linked job description is no longer available or ready. "
                "Please select a job description and retry."
            ),
        )
        return

    try:
        extracted_resume = ExtractedResume.model_validate(resume_row.extracted_json)
        extracted_jd = ExtractedJobDescription.model_validate(jd_row.extracted_json)
    except Exception:
        logger.exception("Invalid stored extracted_json for interview %s", interview_id)
        await mark_row_failed(
            session_factory,
            Interview,
            interview_id,
            "Stored resume or job description data was invalid. Please re-upload and try again.",
        )
        return

    async def _generate() -> InterviewBrief:
        return await generate_interview_brief(
            extractor=extractor,
            interview_id=interview_id,
            resume=extracted_resume,
            job_description=extracted_jd,
            target_duration_min=target_duration_min,
            active_memories=active_memories,
        )

    async def _persist(brief: InterviewBrief) -> None:
        async with session_factory() as session:
            await session.execute(
                update(Interview)
                .where(Interview.id == interview_id)
                .values(
                    status=InterviewStatus.READY.value,
                    error_message=None,
                    role_title=brief.role_title[:255],
                    interview_plan_json=brief.model_dump(mode="json"),
                    updated_at=utcnow(),
                )
            )
            await session.commit()

    await run_worker_job(
        ctx,
        job_logger=logger,
        job_name="generate_interview_plan_job",
        session_factory=session_factory,
        model_cls=Interview,
        row_id=interview_id,
        work_fn=_generate,
        persist_fn=_persist,
        unexpected_message="Interview plan generation failed unexpectedly. Please try again.",
    )
