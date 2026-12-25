"""ARQ background job for Job Description extraction (URL, PDF, or pasted text)."""

from __future__ import annotations

import asyncio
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
    TransientExtractionError,
)
from caliber_api.services.sarvam_extract import JD_DOC_AI_INSTRUCTIONS, JD_TEXT_SYSTEM_PROMPT
from caliber_api.worker.common import (
    STALE_JOB_ERROR_MESSAGE,
    get_deadline_sec,
    handle_retryable_failure,
    mark_row_failed,
)
from caliber_shared.schemas import ExtractedJobDescription
from caliber_shared.storage import ObjectNotFoundError, ObjectStorage, StorageError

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
    scraped_markdown: str | None = None

    # External I/O outside any DB session.
    try:
        async with asyncio.timeout(get_deadline_sec(ctx)):
            if source_type == JobDescriptionSourceType.PDF.value:
                if not gcs_key:
                    raise NonRetryableExtractionError(
                        "Job description PDF file reference is missing. Please upload it again."
                    )
                pdf_bytes = await storage.download_bytes(gcs_key)
                extracted = await extractor.extract_pdf_to_model(
                    pdf_bytes=pdf_bytes,
                    filename=original_filename or "job-description.pdf",
                    model_cls=ExtractedJobDescription,
                    instructions=JD_DOC_AI_INSTRUCTIONS,
                    idempotency_key=f"jd-{jd_id}",
                    not_usable_message=(
                        "We couldn't extract job description details from this PDF. "
                        "Please upload a readable job description PDF or paste the text."
                    ),
                )
            elif source_type == JobDescriptionSourceType.URL.value:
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
            elif source_type == JobDescriptionSourceType.TEXT.value:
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
            else:
                raise NonRetryableExtractionError(
                    f"Unsupported job description source type: {source_type}."
                )
    except ObjectNotFoundError:
        await mark_row_failed(
            session_factory,
            JobDescription,
            jd_id,
            "The uploaded job description PDF could not be found. Please upload it again.",
        )
        return
    except NonRetryableExtractionError as exc:
        await mark_row_failed(session_factory, JobDescription, jd_id, exc.user_message)
        return
    except TransientExtractionError as exc:
        await handle_retryable_failure(
            ctx,
            session_factory=session_factory,
            model_cls=JobDescription,
            row_id=jd_id,
            user_message=exc.user_message,
            exc=exc,
        )
        return
    except (StorageError, TimeoutError) as exc:
        await handle_retryable_failure(
            ctx,
            session_factory=session_factory,
            model_cls=JobDescription,
            row_id=jd_id,
            user_message=STALE_JOB_ERROR_MESSAGE
            if isinstance(exc, TimeoutError)
            else "Temporary error while reading your job description. Please try again.",
            exc=exc,
        )
        return
    except Exception:
        logger.exception("Unexpected failure in extract_job_description_job for %s", jd_id)
        await mark_row_failed(
            session_factory,
            JobDescription,
            jd_id,
            "Job description extraction failed unexpectedly. Please try again.",
        )
        return

    # Session 2: conditional UPDATE safely no-ops if deleted mid-job.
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
