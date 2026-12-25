"""ARQ background job for Resume PDF extraction via Sarvam Document AI."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.models import DocumentStatus, Resume, utcnow
from caliber_api.services import SarvamExtractor
from caliber_api.services.sarvam_extract import RESUME_DOC_AI_INSTRUCTIONS
from caliber_api.worker.common import (
    build_doc_ai_idempotency_key,
    mark_row_failed,
    run_worker_job,
)
from caliber_shared.schemas import ExtractedResume
from caliber_shared.storage import ObjectStorage

logger = logging.getLogger("caliber_api.worker.resume")


async def extract_resume_job(ctx: dict[str, Any], resume_id_str: str) -> None:
    """Download a candidate PDF from GCS and extract structured resume JSON via Sarvam Doc AI."""
    resume_id = UUID(resume_id_str)
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    storage: ObjectStorage = ctx["storage"]
    extractor: SarvamExtractor = ctx["sarvam_extractor"]

    # Session 1: atomically claim queued/processing row (retries reclaim 'processing').
    async with session_factory() as session:
        result = await session.execute(
            update(Resume)
            .where(
                Resume.id == resume_id,
                Resume.status.in_([DocumentStatus.QUEUED.value, DocumentStatus.PROCESSING.value]),
            )
            .values(
                status=DocumentStatus.PROCESSING.value,
                error_message=None,
                updated_at=utcnow(),
            )
            .returning(Resume.gcs_key, Resume.original_filename)
        )
        claimed = result.first()
        await session.commit()

    if claimed is None:
        logger.info("Skipping extract_resume_job for %s (missing or already terminal).", resume_id)
        return

    gcs_key, original_filename = claimed
    if not gcs_key:
        logger.error("Resume %s has no gcs_key; marking failed.", resume_id)
        await mark_row_failed(
            session_factory,
            Resume,
            resume_id,
            "Resume PDF file reference is missing. Please upload the PDF again.",
        )
        return

    async def _extract() -> ExtractedResume:
        idempotency_key = await build_doc_ai_idempotency_key(ctx, "resume", resume_id)
        pdf_bytes = await storage.download_bytes(gcs_key)
        return await extractor.extract_pdf_to_model(
            pdf_bytes=pdf_bytes,
            filename=original_filename or "resume.pdf",
            model_cls=ExtractedResume,
            instructions=RESUME_DOC_AI_INSTRUCTIONS,
            idempotency_key=idempotency_key,
            not_usable_message=(
                "We couldn't extract resume sections from this PDF. Please upload a "
                "readable text-based resume PDF."
            ),
        )

    async def _persist(extracted: ExtractedResume) -> None:
        async with session_factory() as session:
            await session.execute(
                update(Resume)
                .where(Resume.id == resume_id)
                .values(
                    status=DocumentStatus.READY.value,
                    error_message=None,
                    extracted_json=extracted.model_dump(mode="json"),
                    updated_at=utcnow(),
                )
            )
            await session.commit()

    await run_worker_job(
        ctx,
        job_logger=logger,
        job_name="extract_resume_job",
        session_factory=session_factory,
        model_cls=Resume,
        row_id=resume_id,
        work_fn=_extract,
        persist_fn=_persist,
        doc_ai_prefix="resume",
        not_found_message="The uploaded resume file could not be found. Please upload it again.",
        storage_retry_message=(
            "Temporary storage error while reading your resume. Please try again."
        ),
        unexpected_message="Resume extraction failed unexpectedly. Please try again.",
    )
