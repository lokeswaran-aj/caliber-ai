"""ARQ background job for Job Description extraction (URL, PDF, or pasted text)."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.models import DocumentStatus, JobDescription, JobDescriptionSourceType, utcnow
from caliber_api.services import (
    FirecrawlScraper,
    NonRetryableExtractionError,
    SarvamExtractor,
)
from caliber_api.services.sarvam_extract import JD_DOC_AI_INSTRUCTIONS, JD_TEXT_SYSTEM_PROMPT
from caliber_api.worker.common import build_doc_ai_idempotency_key, run_worker_job
from caliber_shared.schemas import ExtractedJobDescription
from caliber_shared.storage import ObjectStorage

logger = logging.getLogger("caliber_api.worker.jd")


async def extract_job_description_job(ctx: dict[str, Any], jd_id_str: str) -> None:
    """Extract structured job description JSON from URL (Firecrawl), PDF (Doc AI), or text."""
    jd_id = UUID(jd_id_str)
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    storage: ObjectStorage = ctx["storage"]
    extractor: SarvamExtractor = ctx["sarvam_extractor"]
    scraper: FirecrawlScraper = ctx["firecrawl_scraper"]

    # Session 1: atomically claim queued/processing row.
    async with session_factory() as session:
        result = await session.execute(
            update(JobDescription)
            .where(
                JobDescription.id == jd_id,
                JobDescription.status.in_(
                    [DocumentStatus.QUEUED.value, DocumentStatus.PROCESSING.value]
                ),
            )
            .values(
                status=DocumentStatus.PROCESSING.value,
                error_message=None,
                updated_at=utcnow(),
            )
            .returning(
                JobDescription.source_type,
                JobDescription.source_url,
                JobDescription.raw_text,
                JobDescription.gcs_key,
                JobDescription.original_filename,
            )
        )
        claimed = result.first()
        await session.commit()

    if claimed is None:
        logger.info(
            "Skipping extract_job_description_job for %s (missing or already terminal).",
            jd_id,
        )
        return

    source_type, source_url, raw_text, gcs_key, original_filename = claimed

    async def _extract() -> tuple[ExtractedJobDescription, str | None]:
        if source_type == JobDescriptionSourceType.PDF.value:
            if not gcs_key:
                raise NonRetryableExtractionError(
                    "Job description PDF file reference is missing. Please upload it again."
                )
            idempotency_key = await build_doc_ai_idempotency_key(ctx, "jd", jd_id)
            pdf_bytes = await storage.download_bytes(gcs_key)
            extracted = await extractor.extract_pdf_to_model(
                pdf_bytes=pdf_bytes,
                filename=original_filename or "job-description.pdf",
                model_cls=ExtractedJobDescription,
                instructions=JD_DOC_AI_INSTRUCTIONS,
                idempotency_key=idempotency_key,
                not_usable_message=(
                    "We couldn't extract job description details from this PDF. "
                    "Please upload a readable job description PDF or paste the text."
                ),
            )
            return extracted, None

        if source_type == JobDescriptionSourceType.URL.value:
            if not source_url:
                raise NonRetryableExtractionError("Job posting URL is missing.")
            scraped_markdown = await scraper.scrape_jd_markdown(source_url)
            extracted = await extractor.extract_text_to_model(
                text=scraped_markdown,
                model_cls=ExtractedJobDescription,
                system_prompt=JD_TEXT_SYSTEM_PROMPT,
                input_tag="job_description",
                not_usable_message=(
                    "That page didn't contain enough job description details. "
                    "Please copy-paste the job description text or upload a PDF."
                ),
            )
            return extracted, scraped_markdown

        if source_type == JobDescriptionSourceType.TEXT.value:
            if not raw_text:
                raise NonRetryableExtractionError("Job description text is missing.")
            extracted = await extractor.extract_text_to_model(
                text=raw_text,
                model_cls=ExtractedJobDescription,
                system_prompt=JD_TEXT_SYSTEM_PROMPT,
                input_tag="job_description",
                not_usable_message=(
                    "We couldn't extract enough job description details from that text. "
                    "Please paste the full role description and requirements."
                ),
            )
            return extracted, None

        raise NonRetryableExtractionError(
            f"Unsupported job description source type: {source_type}."
        )

    async def _persist(outcome: tuple[ExtractedJobDescription, str | None]) -> None:
        extracted, scraped_markdown = outcome
        update_values: dict[str, Any] = {
            "status": DocumentStatus.READY.value,
            "error_message": None,
            "extracted_json": extracted.model_dump(mode="json"),
            "updated_at": utcnow(),
        }
        if scraped_markdown is not None:
            update_values["raw_text"] = scraped_markdown

        async with session_factory() as session:
            await session.execute(
                update(JobDescription).where(JobDescription.id == jd_id).values(**update_values)
            )
            await session.commit()

    await run_worker_job(
        ctx,
        job_logger=logger,
        job_name="extract_job_description_job",
        session_factory=session_factory,
        model_cls=JobDescription,
        row_id=jd_id,
        work_fn=_extract,
        persist_fn=_persist,
        doc_ai_prefix="jd" if source_type == JobDescriptionSourceType.PDF.value else None,
        not_found_message=(
            "The uploaded job description PDF could not be found. Please upload it again."
        ),
        storage_retry_message=(
            "Temporary error while reading your job description. Please try again."
        ),
        unexpected_message="Job description extraction failed unexpectedly. Please try again.",
    )
