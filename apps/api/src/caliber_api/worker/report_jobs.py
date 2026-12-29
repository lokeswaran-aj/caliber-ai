"""ARQ background job for evaluating an interview transcript via deepseekv4.1-flash-1214."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.models import (
    DebriefStatus,
    Interview,
    InterviewEvent,
    InterviewReport,
    ReportStatus,
    TranscriptTurn,
)
from caliber_api.models.common import utcnow
from caliber_api.queue import GENERATE_DEBRIEF_JOB_NAME
from caliber_api.services import (
    EventRecord,
    SarvamExtractor,
    TurnRecord,
    evaluate_interview_transcript,
    sync_memories_from_report,
)
from caliber_api.worker.common import mark_row_failed, run_worker_job
from caliber_shared.schemas import InterviewBrief, InterviewReportData

logger = logging.getLogger("caliber_api.worker.report")


async def evaluate_interview_job(ctx: dict[str, Any], interview_id_str: str) -> None:
    """Evaluate stored transcript turns against InterviewBrief and persist InterviewReport."""
    interview_id = UUID(interview_id_str)
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    extractor: SarvamExtractor = ctx["sarvam_extractor"]

    # Session 1: claim pending/generating report row with a monotonic claim timestamp (M4)
    # so a stale attempt can never overwrite a later retry or already-finished report.
    claimed_at = utcnow()
    async with session_factory() as session:
        result = await session.execute(
            update(InterviewReport)
            .where(
                InterviewReport.interview_id == interview_id,
                InterviewReport.status.in_(
                    [ReportStatus.PENDING.value, ReportStatus.GENERATING.value]
                ),
            )
            .values(
                status=ReportStatus.GENERATING.value,
                error_message=None,
                updated_at=claimed_at,
            )
            .returning(InterviewReport.id, InterviewReport.updated_at)
        )
        claimed = result.first()
        if claimed is None:
            await session.commit()
            logger.info(
                "Skipping evaluate_interview_job for %s (missing or already terminal).",
                interview_id,
            )
            return

        report_id: UUID = claimed[0]
        claim_token = claimed[1]
        interview_row = await session.get(Interview, interview_id)
        turn_rows = (
            await session.scalars(
                select(TranscriptTurn)
                .where(TranscriptTurn.interview_id == interview_id)
                .order_by(TranscriptTurn.turn_index.asc())
            )
        ).all()
        event_rows = (
            await session.scalars(
                select(InterviewEvent)
                .where(InterviewEvent.interview_id == interview_id)
                .order_by(InterviewEvent.event_index.asc())
            )
        ).all()
        await session.commit()

    if interview_row is None or not interview_row.interview_plan_json:
        logger.error("Report %s failed: interview %s or plan missing.", report_id, interview_id)
        await mark_row_failed(
            session_factory,
            InterviewReport,
            report_id,
            "Interview plan data is missing, so this session could not be evaluated.",
            expected_status=ReportStatus.GENERATING.value,
            expected_updated_at=claim_token,
        )
        return

    if not turn_rows:
        logger.error("Report %s failed: interview %s has zero turns.", report_id, interview_id)
        await mark_row_failed(
            session_factory,
            InterviewReport,
            report_id,
            "No transcript turns were captured for this interview.",
            expected_status=ReportStatus.GENERATING.value,
            expected_updated_at=claim_token,
        )
        return

    try:
        brief = InterviewBrief.model_validate(interview_row.interview_plan_json)
    except Exception:
        logger.exception("Invalid stored interview_plan_json for interview %s", interview_id)
        await mark_row_failed(
            session_factory,
            InterviewReport,
            report_id,
            "Stored interview plan data was invalid and could not be evaluated.",
            expected_status=ReportStatus.GENERATING.value,
            expected_updated_at=claim_token,
        )
        return

    turns = [
        TurnRecord(
            turn_index=row.turn_index,
            speaker=row.speaker,
            content=row.content,
            start_offset_sec=row.start_offset_sec,
            end_offset_sec=row.end_offset_sec,
            topic_id=row.topic_id,
            interrupted=row.interrupted,
        )
        for row in turn_rows
    ]
    events = [
        EventRecord(
            event_index=row.event_index,
            event_type=row.event_type,
            offset_sec=row.offset_sec,
            phase=row.phase,
            topic_id=row.topic_id,
            summary=row.summary,
        )
        for row in event_rows
    ]

    async def _evaluate() -> InterviewReportData:
        return await evaluate_interview_transcript(
            extractor=extractor,
            brief=brief,
            turns=turns,
            events=events,
        )

    async def _persist(report_data: InterviewReportData) -> None:
        redis_pool = ctx.get("redis")
        synthesizer = ctx.get("debrief_synthesizer")
        should_queue_debrief = bool(
            redis_pool is not None
            and synthesizer is not None
            and getattr(synthesizer, "api_key", "")
        )
        now = utcnow()
        async with session_factory() as session:
            values: dict[str, Any] = {
                "status": ReportStatus.READY.value,
                "overall_score": report_data.overall_score,
                "verdict": report_data.verdict,
                "total_nudges": report_data.total_nudges,
                "total_stuck": report_data.total_stuck,
                "error_message": None,
                "too_short_reason": None,
                "report_json": report_data.model_dump(mode="json"),
                "updated_at": now,
            }
            if should_queue_debrief:
                values["debrief_status"] = DebriefStatus.PENDING.value
                values["debrief_error_message"] = None
                values["debrief_updated_at"] = now

            res = await session.execute(
                update(InterviewReport)
                .where(
                    InterviewReport.id == report_id,
                    InterviewReport.status == ReportStatus.GENERATING.value,
                    InterviewReport.updated_at == claim_token,
                )
                .values(**values)
            )
            if not res.rowcount:
                await session.commit()
                logger.warning(
                    "Skipped stale report write for %s (claim superseded or row removed).",
                    report_id,
                )
                return

            sync_summary = await sync_memories_from_report(
                session,
                user_id=interview_row.user_id,
                interview_id=interview_id,
                report_data=report_data,
            )
            await session.commit()
            if sync_summary.created or sync_summary.reinforced or sync_summary.resolved:
                logger.info(
                    "Synced memories for interview %s (created=%d, reinforced=%d, resolved=%d).",
                    interview_id,
                    sync_summary.created,
                    sync_summary.reinforced,
                    sync_summary.resolved,
                )

        if should_queue_debrief:
            try:
                await redis_pool.enqueue_job(
                    GENERATE_DEBRIEF_JOB_NAME,
                    str(interview_id),
                    _job_id=f"generate-debrief:{interview_id}",
                )
            except Exception:
                logger.exception(
                    "Failed to auto-enqueue spoken debrief for interview %s; report remains ready.",
                    interview_id,
                )
                async with session_factory() as session:
                    await session.execute(
                        update(InterviewReport)
                        .where(
                            InterviewReport.id == report_id,
                            InterviewReport.debrief_status == DebriefStatus.PENDING.value,
                            InterviewReport.debrief_updated_at == now,
                        )
                        .values(
                            debrief_status=DebriefStatus.FAILED.value,
                            debrief_error_message=(
                                "Spoken debrief could not be queued automatically. "
                                "Click Retry to generate it."
                            ),
                            debrief_updated_at=utcnow(),
                        )
                    )
                    await session.commit()

    await run_worker_job(
        ctx,
        job_logger=logger,
        job_name="evaluate_interview_job",
        session_factory=session_factory,
        model_cls=InterviewReport,
        row_id=report_id,
        work_fn=_evaluate,
        persist_fn=_persist,
        expected_status=ReportStatus.GENERATING.value,
        expected_updated_at=claim_token,
        unexpected_message="Interview report generation failed unexpectedly. Please retry.",
    )
