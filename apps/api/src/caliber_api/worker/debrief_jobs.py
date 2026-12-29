"""ARQ background job for generating Bulbul v4 Pro spoken coaching debrief audio."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from arq import Retry
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.models import DebriefStatus, Interview, InterviewReport, ReportStatus, utcnow
from caliber_api.services import (
    DebriefScriptRejectedError,
    DebriefSynthesizer,
    NonRetryableExtractionError,
    TransientExtractionError,
    build_debrief_gcs_key,
    build_fallback_debrief_segments,
    resolve_debrief_segments,
)
from caliber_api.worker.common import get_deadline_sec, get_retry_budget
from caliber_shared.schemas import InterviewReportData
from caliber_shared.storage import ObjectStorage, StorageError

logger = logging.getLogger("caliber_api.worker.debrief")


async def _mark_debrief_failed(
    session_factory: async_sessionmaker[AsyncSession],
    report_id: UUID,
    error_message: str,
    *,
    expected_updated_at: datetime,
) -> None:
    async with session_factory() as session:
        await session.execute(
            update(InterviewReport)
            .where(
                InterviewReport.id == report_id,
                InterviewReport.debrief_status == DebriefStatus.GENERATING.value,
                InterviewReport.debrief_updated_at == expected_updated_at,
            )
            .values(
                debrief_status=DebriefStatus.FAILED.value,
                debrief_error_message=error_message,
                debrief_updated_at=utcnow(),
            )
        )
        await session.commit()


async def _cleanup_object_best_effort(storage: ObjectStorage, object_key: str) -> None:
    try:
        await storage.delete_object(object_key)
    except StorageError:
        logger.warning("Best-effort GCS cleanup failed for debrief object %s.", object_key)


async def generate_debrief_audio_job(ctx: dict[str, Any], interview_id_str: str) -> None:
    """Synthesize a Bulbul v4 Pro spoken coaching debrief WAV and store it in GCS."""
    interview_id = UUID(interview_id_str)
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    storage: ObjectStorage = ctx["storage"]
    synthesizer: DebriefSynthesizer = ctx["debrief_synthesizer"]

    claimed_at = utcnow()
    async with session_factory() as session:
        result = await session.execute(
            update(InterviewReport)
            .where(
                InterviewReport.interview_id == interview_id,
                InterviewReport.status == ReportStatus.READY.value,
                InterviewReport.debrief_status.in_(
                    [DebriefStatus.PENDING.value, DebriefStatus.GENERATING.value]
                ),
            )
            .values(
                debrief_status=DebriefStatus.GENERATING.value,
                debrief_error_message=None,
                debrief_updated_at=claimed_at,
            )
            .returning(
                InterviewReport.id,
                InterviewReport.debrief_updated_at,
                InterviewReport.report_json,
            )
        )
        claimed = result.first()
        if claimed is None:
            await session.commit()
            logger.info(
                "Skipping generate_debrief_audio_job for %s "
                "(missing, report not ready, or terminal).",
                interview_id,
            )
            return

        report_id: UUID = claimed[0]
        claim_token: datetime = claimed[1]
        raw_report_json: dict[str, Any] | None = claimed[2]
        interview_row = await session.get(Interview, interview_id)
        await session.commit()

    if interview_row is None or not raw_report_json:
        await _mark_debrief_failed(
            session_factory,
            report_id,
            "Report data is missing, so the spoken debrief could not be generated.",
            expected_updated_at=claim_token,
        )
        return

    try:
        report_data = InterviewReportData.model_validate(raw_report_json)
    except ValidationError:
        logger.exception(
            "Invalid report_json while building debrief for interview %s",
            interview_id,
        )
        await _mark_debrief_failed(
            session_factory,
            report_id,
            "Stored report data was invalid, so the spoken debrief could not be generated.",
            expected_updated_at=claim_token,
        )
        return

    primary_segments = resolve_debrief_segments(
        report_data,
        role_title=interview_row.role_title,
        company_name=interview_row.company_name,
        round_number=interview_row.round_number,
    )
    fallback_segments = build_fallback_debrief_segments(
        report_data,
        role_title=interview_row.role_title,
        company_name=interview_row.company_name,
        round_number=interview_row.round_number,
    )
    if not primary_segments:
        await _mark_debrief_failed(
            session_factory,
            report_id,
            "Could not build a coaching script from this report.",
            expected_updated_at=claim_token,
        )
        return

    # Unique key per claim prevents overlapping jobs from corrupting each other's audio.
    object_key = build_debrief_gcs_key(
        interview_row.user_id,
        interview_id,
        claim_id=uuid4().hex[:12],
    )
    deadline_sec = get_deadline_sec(ctx)
    job_try, max_tries = get_retry_budget(ctx)
    uploaded_key: str | None = None
    previous_object_key: str | None = None
    persisted = False

    try:
        async with asyncio.timeout(deadline_sec):
            try:
                synthesized = await synthesizer.synthesize_segments(primary_segments)
            except DebriefScriptRejectedError as exc:
                if primary_segments == fallback_segments or not fallback_segments:
                    raise
                logger.warning(
                    "Sarvam rejected LLM debrief script for interview %s (%s); "
                    "retrying once with deterministic fallback script.",
                    interview_id,
                    exc.detail,
                )
                synthesized = await synthesizer.synthesize_segments(fallback_segments)

            await storage.upload_bytes(
                object_key,
                synthesized.audio_bytes,
                content_type=synthesized.content_type,
            )
            uploaded_key = object_key

            # Lock Interview + InterviewReport together so a concurrent delete cannot race
            # past the DB commit and leave an orphaned object in GCS.
            async with session_factory() as session:
                parent_exists = await session.scalar(
                    select(Interview.id).where(Interview.id == interview_id).with_for_update()
                )
                report_row = await session.scalar(
                    select(InterviewReport).where(InterviewReport.id == report_id).with_for_update()
                )
                claim_still_valid = (
                    parent_exists is not None
                    and report_row is not None
                    and report_row.status == ReportStatus.READY.value
                    and report_row.debrief_status == DebriefStatus.GENERATING.value
                    and report_row.debrief_updated_at == claim_token
                )
                if not claim_still_valid:
                    await session.rollback()
                    logger.warning(
                        "Discarding stale debrief upload for report %s "
                        "(interview deleted or claim superseded).",
                        report_id,
                    )
                else:
                    assert report_row is not None
                    previous_object_key = report_row.debrief_audio_object_key
                    report_row.debrief_status = DebriefStatus.READY.value
                    report_row.debrief_audio_object_key = object_key
                    report_row.debrief_audio_content_type = synthesized.content_type
                    report_row.debrief_audio_size_bytes = len(synthesized.audio_bytes)
                    report_row.debrief_duration_sec = synthesized.duration_sec
                    report_row.debrief_error_message = None
                    report_row.debrief_updated_at = utcnow()
                    await session.commit()
                    persisted = True
    except NonRetryableExtractionError as exc:
        if uploaded_key and not persisted:
            await _cleanup_object_best_effort(storage, uploaded_key)
        logger.warning(
            "Non-retryable debrief synthesis failure for interview %s: %s",
            interview_id,
            exc.detail,
        )
        await _mark_debrief_failed(
            session_factory,
            report_id,
            exc.user_message,
            expected_updated_at=claim_token,
        )
        return
    except (
        TransientExtractionError,
        StorageError,
        TimeoutError,
        InterfaceError,
        OperationalError,
    ) as exc:
        if uploaded_key and not persisted:
            await _cleanup_object_best_effort(storage, uploaded_key)
        user_msg = (
            exc.user_message
            if isinstance(exc, TransientExtractionError)
            else "Spoken debrief generation timed out or hit a temporary error. Please retry."
        )
        if job_try < max_tries:
            defer_sec = 10 * job_try
            logger.warning(
                "Transient debrief failure for interview %s (try %s/%s): %s; retrying in %ss",
                interview_id,
                job_try,
                max_tries,
                exc,
                defer_sec,
            )
            raise Retry(defer=defer_sec) from exc

        logger.error(
            "Debrief synthesis exhausted %s tries for interview %s: %s",
            max_tries,
            interview_id,
            exc,
        )
        await _mark_debrief_failed(
            session_factory,
            report_id,
            user_msg,
            expected_updated_at=claim_token,
        )
        return
    except Exception:
        if uploaded_key and not persisted:
            await _cleanup_object_best_effort(storage, uploaded_key)
        logger.exception("Unexpected failure in generate_debrief_audio_job for %s", interview_id)
        await _mark_debrief_failed(
            session_factory,
            report_id,
            "Spoken debrief generation failed unexpectedly. Please retry.",
            expected_updated_at=claim_token,
        )
        return

    if not persisted:
        if uploaded_key:
            await _cleanup_object_best_effort(storage, uploaded_key)
        return

    if previous_object_key and previous_object_key != object_key:
        await _cleanup_object_best_effort(storage, previous_object_key)

    logger.info(
        "Generated spoken coaching debrief for interview %s "
        "(speaker=%s, model=%s, duration=%.2fs, bytes=%d).",
        interview_id,
        synthesized.speaker,
        synthesized.model,
        synthesized.duration_sec,
        len(synthesized.audio_bytes),
    )
