"""Authenticated REST endpoints for Interview lifecycle, LiveKit join, and cleanup."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Body, Header, Query, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from caliber_api.auth import CurrentUserDep
from caliber_api.db import DbSessionDep
from caliber_api.errors import APIError
from caliber_api.models import (
    DebriefStatus,
    DocumentStatus,
    Interview,
    InterviewEvent,
    InterviewReport,
    InterviewStatus,
    JobDescription,
    ReportStatus,
    Resume,
    TranscriptTurn,
    utcnow,
)
from caliber_api.queue import JobQueueDep, QueueUnavailableError
from caliber_api.routes.intake_helpers import (
    StorageDep,
    commit_for_user,
    enforce_active_debrief_limit,
    enforce_active_job_limit,
    enqueue_or_fail_row,
    get_owned_or_404,
)
from caliber_api.services import EventRecord, TurnRecord, check_evaluation_eligibility
from caliber_api.services.livekit_service import LiveKitServiceDep, LiveKitUnavailableError
from caliber_shared.schemas import InterviewBrief, InterviewReportData
from caliber_shared.schemas.common import strip_unsafe_text
from caliber_shared.storage import ObjectNotFoundError, StorageError

logger = logging.getLogger("caliber_api.routes.interviews")

CURRENT_RECORDING_CONSENT_VERSION = "v1"
REPORT_HANDOFF_GRACE_SECONDS = 120
DEBRIEF_RETRY_COOLDOWN_SECONDS = 15
MAX_AUDIO_STREAM_CHUNK_BYTES = 2 * 1024 * 1024
_STREAMING_CHUNK_BYTES = 1024 * 1024
_RANGE_HEADER_RE = re.compile(r"^bytes=(\d{0,18})-(\d{0,18})$")
_MISSING_REPORT_ERROR_MESSAGE = "No transcript or report was saved for this interview."

router = APIRouter(prefix="/api/interviews", tags=["interviews"])


class CreateInterviewRequest(BaseModel):
    """Payload to generate a tailored interview plan from ready Resume + JD records."""

    resume_id: UUID
    job_description_id: UUID
    target_duration_min: int = Field(default=15, ge=5, le=45)


class RetakeInterviewRequest(BaseModel):
    """Optional overrides when starting a follow-up retake round from a completed interview."""

    target_duration_min: int | None = Field(default=None, ge=5, le=45)


class JoinInterviewRequest(BaseModel):
    """Payload sent when entering or rejoining a live interview room."""

    recording_consent_accepted: bool = False
    recording_consent_version: str | None = None


class EndInterviewRequest(BaseModel):
    """Optional payload controlling whether ``/end`` may close an ``in_progress`` call."""

    only_if_ready: bool = False


class JoinInterviewResponse(BaseModel):
    """Short-lived LiveKit credentials returned to the authenticated candidate."""

    server_url: str
    participant_token: str
    room_name: str
    reconnect_grace_seconds: int
    is_rejoin: bool


class InterviewSummaryResponse(BaseModel):
    """Lightweight interview summary returned by list endpoints (blind — omits plan JSON)."""

    id: UUID
    resume_id: UUID | None = None
    job_description_id: UUID | None = None
    parent_interview_id: UUID | None = None
    round_number: int = 1
    role_title: str
    company_name: str | None = None
    target_duration_min: int
    status: str
    error_message: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    report_status: str | None = None
    overall_score: int | None = None
    verdict: str | None = None
    has_audio: bool = False
    created_at: datetime
    updated_at: datetime


class InterviewDetailResponse(InterviewSummaryResponse):
    """Blind candidate-facing interview detail (never exposes interview_plan_json)."""

    recording_consent_accepted_at: datetime | None = None
    recording_consent_version: str | None = None


class InterviewListResponse(BaseModel):
    """Collection envelope for user interviews."""

    items: list[InterviewSummaryResponse]


class TranscriptTurnResponse(BaseModel):
    """Single audio-synced transcript turn returned on the report page."""

    turn_index: int
    speaker: str
    content: str
    start_offset_sec: float
    end_offset_sec: float
    topic_id: str | None = None
    interrupted: bool = False


class InterviewEventResponse(BaseModel):
    """Single phase/topic boundary marker returned on the report page."""

    event_index: int
    event_type: str
    phase: str | None = None
    topic_id: str | None = None
    offset_sec: float
    summary: str | None = None


class InterviewReportResponse(BaseModel):
    """Full post-interview report, audio availability, transcript turns, and topic events."""

    interview_id: UUID
    parent_interview_id: UUID | None = None
    round_number: int = 1
    parent_score: int | None = None
    parent_round_number: int | None = None
    can_retake: bool = False
    role_title: str
    company_name: str | None = None
    target_duration_min: int
    interview_status: str
    started_at: datetime | None = None
    ended_at: datetime | None = None
    report_status: str
    duration_sec: float | None = None
    has_audio: bool = False
    audio_url: str | None = None
    debrief_status: str | None = None
    has_debrief_audio: bool = False
    debrief_audio_url: str | None = None
    debrief_duration_sec: float | None = None
    debrief_error_message: str | None = None
    too_short_reason: str | None = None
    error_message: str | None = None
    can_retry: bool = False
    report: InterviewReportData | None = None
    turns: list[TranscriptTurnResponse] = Field(default_factory=list)
    events: list[InterviewEventResponse] = Field(default_factory=list)


def _extract_role_and_company(extracted_jd: dict[str, Any] | None) -> tuple[str, str | None]:
    raw_role = extracted_jd.get("role_title") if isinstance(extracted_jd, dict) else None
    raw_company = extracted_jd.get("company_name") if isinstance(extracted_jd, dict) else None

    role_title = (
        strip_unsafe_text(raw_role).strip()[:255] if isinstance(raw_role, str) else ""
    ) or "Software Engineer"
    company_name = (
        strip_unsafe_text(raw_company).strip()[:255] if isinstance(raw_company, str) else ""
    ) or None
    return role_title, company_name


def _resolve_effective_report_state(
    *,
    interview_status: str,
    ended_at: datetime | None,
    report_status: str | None,
    report_error: str | None,
) -> tuple[str | None, str | None]:
    """Hide report fields before completion and surface a terminal state for orphaned interviews."""
    if interview_status != InterviewStatus.COMPLETED.value:
        return None, None
    if report_status is not None:
        return report_status, report_error
    if ended_at is None or (utcnow() - ended_at).total_seconds() > REPORT_HANDOFF_GRACE_SECONDS:
        return ReportStatus.FAILED.value, _MISSING_REPORT_ERROR_MESSAGE
    return ReportStatus.PENDING.value, None


def _build_topic_title_map(plan_json: dict[str, Any] | None) -> dict[str, str]:
    """Extract candidate-safe planned topic titles keyed by ``topic_id``."""
    if not isinstance(plan_json, dict):
        return {}
    raw_topics = plan_json.get("topics")
    if not isinstance(raw_topics, list):
        return {}
    titles: dict[str, str] = {}
    for entry in raw_topics:
        if not isinstance(entry, dict):
            continue
        topic_id = entry.get("id")
        title = entry.get("title")
        if isinstance(topic_id, str) and isinstance(title, str):
            clean_id = topic_id.strip()
            clean_title = strip_unsafe_text(title).strip()[:160]
            if clean_id and clean_title:
                titles[clean_id] = clean_title
    return titles


def serialize_interview_detail(
    row: Interview,
    *,
    report: InterviewReport | None = None,
) -> InterviewDetailResponse:
    """Serialize an Interview ORM instance into a blind candidate-safe detail DTO."""
    is_completed = row.status == InterviewStatus.COMPLETED.value
    effective_report_status, _ = _resolve_effective_report_state(
        interview_status=row.status,
        ended_at=row.ended_at,
        report_status=report.status if report is not None else None,
        report_error=report.error_message if report is not None else None,
    )
    return InterviewDetailResponse(
        id=row.id,
        resume_id=row.resume_id,
        job_description_id=row.job_description_id,
        parent_interview_id=row.parent_interview_id,
        round_number=row.round_number,
        role_title=row.role_title,
        company_name=row.company_name,
        target_duration_min=row.target_duration_min,
        status=row.status,
        error_message=row.error_message,
        started_at=row.started_at,
        ended_at=row.ended_at,
        report_status=effective_report_status,
        overall_score=(report.overall_score if (is_completed and report is not None) else None),
        verdict=(report.verdict if (is_completed and report is not None) else None),
        has_audio=bool(is_completed and report and report.audio_object_key),
        recording_consent_accepted_at=row.recording_consent_accepted_at,
        recording_consent_version=row.recording_consent_version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def _get_owned_interview_for_update(
    db: AsyncSession,
    interview_id: UUID,
    user_id: str,
) -> Interview:
    row = await db.scalar(
        select(Interview)
        .where(Interview.id == interview_id, Interview.user_id == user_id)
        .with_for_update()
    )
    if row is None:
        raise APIError(
            status_code=404,
            code="NOT_FOUND",
            message="Interview not found.",
        )
    return row


@router.post("", response_model=InterviewDetailResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_interview(
    payload: CreateInterviewRequest,
    user: CurrentUserDep,
    db: DbSessionDep,
    job_queue: JobQueueDep,
) -> InterviewDetailResponse:
    """Verify ready Resume & JD ownership, commit a queued Interview, and enqueue planning."""
    resume = await get_owned_or_404(db, Resume, payload.resume_id, user.user_id, "Resume")
    jd = await get_owned_or_404(
        db,
        JobDescription,
        payload.job_description_id,
        user.user_id,
        "Job description",
    )

    if resume.status != DocumentStatus.READY.value or not resume.extracted_json:
        raise APIError(
            status_code=409,
            code="RESUME_NOT_READY",
            message=(
                "The selected resume is not ready yet. Please wait for extraction to complete."
            ),
        )
    if jd.status != DocumentStatus.READY.value or not jd.extracted_json:
        raise APIError(
            status_code=409,
            code="JOB_DESCRIPTION_NOT_READY",
            message=(
                "The selected job description is not ready yet. "
                "Please wait for extraction to complete."
            ),
        )

    await enforce_active_job_limit(db, user.user_id, lock=True)

    role_title, company_name = _extract_role_and_company(jd.extracted_json)
    interview_id = uuid4()
    row = Interview(
        id=interview_id,
        user_id=user.user_id,
        resume_id=resume.id,
        job_description_id=jd.id,
        role_title=role_title,
        company_name=company_name,
        target_duration_min=payload.target_duration_min,
        status=InterviewStatus.QUEUED.value,
    )
    db.add(row)
    await commit_for_user(db)

    await enqueue_or_fail_row(
        session=db,
        model_cls=Interview,
        row_id=interview_id,
        enqueue_fn=job_queue.enqueue_generate_interview_plan,
    )
    return serialize_interview_detail(row)


@router.post(
    "/{interview_id}/retake",
    response_model=InterviewDetailResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retake_interview(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
    job_queue: JobQueueDep,
    payload: Annotated[RetakeInterviewRequest | None, Body()] = None,
) -> InterviewDetailResponse:
    """Start Round N+1 from a completed interview's Resume & JD, injecting active memories."""
    parent = await get_owned_or_404(db, Interview, interview_id, user.user_id, "Interview")
    if parent.status != InterviewStatus.COMPLETED.value:
        raise APIError(
            status_code=409,
            code="INTERVIEW_NOT_COMPLETED",
            message="Finish this interview before starting a retake round.",
        )

    if parent.resume_id is None or parent.job_description_id is None:
        raise APIError(
            status_code=409,
            code="SOURCE_DOCUMENTS_UNAVAILABLE",
            message=(
                "The resume or job description from this interview is no longer available. "
                "Start a new interview to pick fresh documents."
            ),
        )

    resume = await db.scalar(
        select(Resume).where(Resume.id == parent.resume_id, Resume.user_id == user.user_id)
    )
    jd = await db.scalar(
        select(JobDescription).where(
            JobDescription.id == parent.job_description_id,
            JobDescription.user_id == user.user_id,
        )
    )
    if (
        resume is None
        or resume.status != DocumentStatus.READY.value
        or not resume.extracted_json
        or jd is None
        or jd.status != DocumentStatus.READY.value
        or not jd.extracted_json
    ):
        raise APIError(
            status_code=409,
            code="SOURCE_DOCUMENTS_UNAVAILABLE",
            message=(
                "The resume or job description from this interview is no longer ready. "
                "Start a new interview to select updated documents."
            ),
        )

    await enforce_active_job_limit(db, user.user_id, lock=True)

    body = payload or RetakeInterviewRequest()
    target_duration_min = body.target_duration_min or parent.target_duration_min
    role_title, company_name = _extract_role_and_company(jd.extracted_json)

    retake_id = uuid4()
    row = Interview(
        id=retake_id,
        user_id=user.user_id,
        resume_id=resume.id,
        job_description_id=jd.id,
        parent_interview_id=parent.id,
        round_number=max(1, parent.round_number) + 1,
        role_title=role_title,
        company_name=company_name,
        target_duration_min=target_duration_min,
        status=InterviewStatus.QUEUED.value,
    )
    db.add(row)
    await commit_for_user(db)

    await enqueue_or_fail_row(
        session=db,
        model_cls=Interview,
        row_id=retake_id,
        enqueue_fn=job_queue.enqueue_generate_interview_plan,
    )
    return serialize_interview_detail(row)


@router.get("", response_model=InterviewListResponse)
async def list_interviews(
    user: CurrentUserDep,
    db: DbSessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> InterviewListResponse:
    """List lightweight summaries of the signed-in user's interviews (newest first)."""
    stmt = (
        select(
            Interview.id,
            Interview.resume_id,
            Interview.job_description_id,
            Interview.parent_interview_id,
            Interview.round_number,
            Interview.role_title,
            Interview.company_name,
            Interview.target_duration_min,
            Interview.status,
            Interview.error_message,
            Interview.started_at,
            Interview.ended_at,
            Interview.created_at,
            Interview.updated_at,
            InterviewReport.status.label("report_status"),
            InterviewReport.overall_score.label("overall_score"),
            InterviewReport.verdict.label("verdict"),
            InterviewReport.audio_object_key.label("audio_object_key"),
        )
        .outerjoin(InterviewReport, InterviewReport.interview_id == Interview.id)
        .where(Interview.user_id == user.user_id)
        .order_by(Interview.created_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    items: list[InterviewSummaryResponse] = []
    for r in rows:
        is_completed = r.status == InterviewStatus.COMPLETED.value
        effective_report_status, _ = _resolve_effective_report_state(
            interview_status=r.status,
            ended_at=r.ended_at,
            report_status=r.report_status,
            report_error=None,
        )
        items.append(
            InterviewSummaryResponse(
                id=r.id,
                resume_id=r.resume_id,
                job_description_id=r.job_description_id,
                parent_interview_id=r.parent_interview_id,
                round_number=r.round_number,
                role_title=r.role_title,
                company_name=r.company_name,
                target_duration_min=r.target_duration_min,
                status=r.status,
                error_message=r.error_message,
                started_at=r.started_at,
                ended_at=r.ended_at,
                report_status=effective_report_status,
                overall_score=r.overall_score if is_completed else None,
                verdict=r.verdict if is_completed else None,
                has_audio=bool(is_completed and r.audio_object_key),
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return InterviewListResponse(items=items)


@router.get("/{interview_id}", response_model=InterviewDetailResponse)
async def get_interview(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
) -> InterviewDetailResponse:
    """Return blind candidate-safe status and metadata for a user-owned interview."""
    row = await get_owned_or_404(db, Interview, interview_id, user.user_id, "Interview")
    report = await db.scalar(
        select(InterviewReport).where(InterviewReport.interview_id == interview_id)
    )
    return serialize_interview_detail(row, report=report)


@router.post("/{interview_id}/join", response_model=JoinInterviewResponse)
async def join_interview(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
    livekit_service: LiveKitServiceDep,
    payload: Annotated[JoinInterviewRequest | None, Body()] = None,
) -> JoinInterviewResponse:
    """Mint a short-lived LiveKit token to start or rejoin a candidate's live interview."""
    server_url = livekit_service.server_url
    body = payload or JoinInterviewRequest()

    row = await _get_owned_interview_for_update(db, interview_id, user.user_id)

    if row.status == InterviewStatus.COMPLETED.value:
        await db.rollback()
        raise APIError(
            status_code=409,
            code="INTERVIEW_ALREADY_COMPLETED",
            message="This interview has already been completed.",
        )

    if (
        row.status not in (InterviewStatus.READY.value, InterviewStatus.IN_PROGRESS.value)
        or not row.interview_plan_json
    ):
        await db.rollback()
        raise APIError(
            status_code=409,
            code="INTERVIEW_NOT_READY",
            message="This interview is not ready to join yet.",
        )

    display_name = (user.name or "").strip() or "Candidate"

    if row.status == InterviewStatus.READY.value:
        if body.recording_consent_accepted:
            presented_version = (
                body.recording_consent_version or CURRENT_RECORDING_CONSENT_VERSION
            ).strip()
            if presented_version != CURRENT_RECORDING_CONSENT_VERSION:
                await db.rollback()
                raise APIError(
                    status_code=422,
                    code="RECORDING_CONSENT_VERSION_MISMATCH",
                    message=(
                        "The recording consent notice has been updated. Please refresh and "
                        "review the latest disclosure before joining."
                    ),
                )
            now = utcnow()
            row.recording_consent_accepted_at = now
            row.recording_consent_version = presented_version
            row.updated_at = now

        if not row.livekit_room_name:
            row.livekit_room_name = f"interview-{row.id}-{uuid4().hex[:8]}"
            row.updated_at = utcnow()

        room_name = row.livekit_room_name
        await db.commit()

        token = livekit_service.mint_interview_token(
            room_name=room_name,
            user_id=user.user_id,
            user_name=display_name,
            interview_id=str(row.id),
            agent_name=livekit_service.agent_name,
            agent_deployment=livekit_service.agent_deployment,
            reconnect_grace_seconds=livekit_service.reconnect_grace_seconds,
        )
        return JoinInterviewResponse(
            server_url=server_url,
            participant_token=token,
            room_name=room_name,
            reconnect_grace_seconds=livekit_service.reconnect_grace_seconds,
            is_rejoin=False,
        )

    # status == "in_progress": capture room_name and release the DB lock BEFORE LiveKit I/O.
    room_name = row.livekit_room_name
    await db.commit()

    if not room_name:
        now = utcnow()
        await db.execute(
            update(Interview)
            .where(
                Interview.id == interview_id,
                Interview.status == InterviewStatus.IN_PROGRESS.value,
                Interview.livekit_room_name.is_(None),
            )
            .values(
                status=InterviewStatus.COMPLETED.value,
                ended_at=now,
                updated_at=now,
            )
        )
        await db.commit()
        raise APIError(
            status_code=409,
            code="INTERVIEW_ALREADY_COMPLETED",
            message="This interview session has already ended.",
        )

    # Raises LiveKitUnavailableError (503) on transient errors without mutating DB state.
    room_active = await livekit_service.is_room_active(room_name)
    if room_active:
        token = livekit_service.mint_interview_token(
            room_name=room_name,
            user_id=user.user_id,
            user_name=display_name,
        )
        return JoinInterviewResponse(
            server_url=server_url,
            participant_token=token,
            room_name=room_name,
            reconnect_grace_seconds=livekit_service.reconnect_grace_seconds,
            is_rejoin=True,
        )

    now = utcnow()
    await db.execute(
        update(Interview)
        .where(
            Interview.id == interview_id,
            Interview.status == InterviewStatus.IN_PROGRESS.value,
            Interview.livekit_room_name == room_name,
        )
        .values(
            status=InterviewStatus.COMPLETED.value,
            ended_at=now,
            updated_at=now,
        )
    )
    await db.commit()
    raise APIError(
        status_code=409,
        code="INTERVIEW_ALREADY_COMPLETED",
        message="This interview session has already ended.",
    )


@router.post("/{interview_id}/end", response_model=InterviewDetailResponse)
async def end_interview(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
    livekit_service: LiveKitServiceDep,
    payload: Annotated[EndInterviewRequest | None, Body()] = None,
) -> InterviewDetailResponse:
    """Cancel an unstarted room attempt (keeping status ``ready``) or end a live interview."""
    body = payload or EndInterviewRequest()
    row = await _get_owned_interview_for_update(db, interview_id, user.user_id)
    room_to_delete: str | None = None

    if row.status == InterviewStatus.READY.value:
        room_to_delete = row.livekit_room_name
        row.livekit_room_name = None
        row.updated_at = utcnow()
        await db.commit()
    elif row.status == InterviewStatus.IN_PROGRESS.value:
        if body.only_if_ready:
            await db.rollback()
            raise APIError(
                status_code=409,
                code="INTERVIEW_IN_PROGRESS",
                message="Interview is already in progress.",
            )
        room_to_delete = row.livekit_room_name
        now = utcnow()
        row.status = InterviewStatus.COMPLETED.value
        row.ended_at = now
        row.updated_at = now
        await db.commit()
    elif row.status == InterviewStatus.COMPLETED.value:
        await db.commit()
    else:
        await db.rollback()
        raise APIError(
            status_code=409,
            code="INVALID_INTERVIEW_STATE",
            message=f"Cannot end an interview in '{row.status}' state.",
        )

    if room_to_delete and livekit_service.is_configured:
        try:
            await livekit_service.delete_room(room_to_delete)
        except (LiveKitUnavailableError, APIError) as exc:
            logger.warning(
                "Best-effort LiveKit delete_room failed for interview %s room %s: %s",
                interview_id,
                room_to_delete,
                exc,
            )

    return serialize_interview_detail(row)


def _should_apply_range_header(range_header: str | None) -> bool:
    """Return True only for single-range ``bytes=`` headers; ignore unknown units & multi-range."""
    if not range_header:
        return False
    stripped = range_header.strip()
    if not stripped.startswith("bytes=") or "," in stripped:
        return False
    return True


def _parse_byte_range(
    range_header: str,
    total_size: int,
    *,
    max_chunk_bytes: int = MAX_AUDIO_STREAM_CHUNK_BYTES,
) -> tuple[int, int] | None:
    """Parse a single RFC 7233 ``bytes=start-end`` range header; cap chunk length in memory."""
    match = _RANGE_HEADER_RE.match(range_header.strip())
    if match is None or total_size <= 0:
        return None
    raw_start, raw_end = match.groups()
    if not raw_start and not raw_end:
        return None
    if not raw_start:
        suffix_len = int(raw_end)
        if suffix_len <= 0:
            return None
        start = max(0, total_size - suffix_len)
        end = min(total_size - 1, start + max_chunk_bytes - 1)
        return start, end
    start = int(raw_start)
    end = int(raw_end) if raw_end else total_size - 1
    if start >= total_size or end < start:
        return None
    capped_end = min(end, total_size - 1, start + max_chunk_bytes - 1)
    return start, capped_end


@router.get("/{interview_id}/report", response_model=InterviewReportResponse)
async def get_interview_report(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
) -> InterviewReportResponse:
    """Return the post-interview report, synced transcript turns, and topic events."""
    row = await get_owned_or_404(db, Interview, interview_id, user.user_id, "Interview")
    if row.status != InterviewStatus.COMPLETED.value:
        raise APIError(
            status_code=409,
            code="INTERVIEW_NOT_COMPLETED",
            message="The report is only available after the interview has completed.",
        )

    report_row = await db.scalar(
        select(InterviewReport).where(InterviewReport.interview_id == interview_id)
    )
    turn_rows = (
        await db.scalars(
            select(TranscriptTurn)
            .where(TranscriptTurn.interview_id == interview_id)
            .order_by(TranscriptTurn.turn_index.asc())
        )
    ).all()
    event_rows = (
        await db.scalars(
            select(InterviewEvent)
            .where(InterviewEvent.interview_id == interview_id)
            .order_by(InterviewEvent.event_index.asc())
        )
    ).all()

    parsed_report: InterviewReportData | None = None
    if report_row is not None and report_row.report_json is not None:
        try:
            parsed_report = InterviewReportData.model_validate(report_row.report_json)
        except ValidationError:
            logger.warning("Stored report_json failed validation for interview %s", interview_id)

    has_valid_plan = False
    if row.interview_plan_json:
        try:
            InterviewBrief.model_validate(row.interview_plan_json)
            has_valid_plan = True
        except ValidationError:
            has_valid_plan = False

    has_audio = bool(report_row and report_row.audio_object_key)
    has_debrief_audio = bool(
        report_row
        and report_row.debrief_status == DebriefStatus.READY.value
        and report_row.debrief_audio_object_key
    )
    effective_report_status, effective_error_message = _resolve_effective_report_state(
        interview_status=row.status,
        ended_at=row.ended_at,
        report_status=report_row.status if report_row is not None else None,
        report_error=report_row.error_message if report_row is not None else None,
    )
    report_status = effective_report_status or ReportStatus.FAILED.value
    report_is_corrupt_ready = (
        report_row is not None
        and report_row.status == ReportStatus.READY.value
        and parsed_report is None
    )
    can_retry = bool(
        report_row is not None
        and has_valid_plan
        and len(turn_rows) > 0
        and (report_row.status == ReportStatus.FAILED.value or report_is_corrupt_ready)
    )

    duration_sec = report_row.duration_sec if report_row is not None else None
    if duration_sec is None and row.started_at and row.ended_at:
        duration_sec = max(0.0, (row.ended_at - row.started_at).total_seconds())

    topic_titles = _build_topic_title_map(row.interview_plan_json)
    if parsed_report is not None:
        for topic in parsed_report.topics:
            topic_titles.setdefault(topic.topic_id, topic.title)

    can_retake = False
    if row.resume_id is not None and row.job_description_id is not None:
        resume_ready = await db.scalar(
            select(Resume.id).where(
                Resume.id == row.resume_id,
                Resume.user_id == user.user_id,
                Resume.status == DocumentStatus.READY.value,
                Resume.extracted_json.is_not(None),
            )
        )
        jd_ready = await db.scalar(
            select(JobDescription.id).where(
                JobDescription.id == row.job_description_id,
                JobDescription.user_id == user.user_id,
                JobDescription.status == DocumentStatus.READY.value,
                JobDescription.extracted_json.is_not(None),
            )
        )
        can_retake = resume_ready is not None and jd_ready is not None

    parent_score: int | None = None
    parent_round_number: int | None = None
    if row.parent_interview_id is not None:
        parent_info = (
            await db.execute(
                select(Interview.round_number, InterviewReport.overall_score)
                .outerjoin(InterviewReport, InterviewReport.interview_id == Interview.id)
                .where(
                    Interview.id == row.parent_interview_id,
                    Interview.user_id == user.user_id,
                )
            )
        ).first()
        if parent_info is not None:
            parent_round_number = parent_info[0]
            parent_score = parent_info[1]

    return InterviewReportResponse(
        interview_id=row.id,
        parent_interview_id=row.parent_interview_id,
        round_number=row.round_number,
        parent_score=parent_score,
        parent_round_number=parent_round_number,
        can_retake=can_retake,
        role_title=row.role_title,
        company_name=row.company_name,
        target_duration_min=row.target_duration_min,
        interview_status=row.status,
        started_at=row.started_at,
        ended_at=row.ended_at,
        report_status=report_status,
        duration_sec=duration_sec,
        has_audio=has_audio,
        audio_url=f"/api/interviews/{row.id}/audio" if has_audio else None,
        debrief_status=report_row.debrief_status if report_row is not None else None,
        has_debrief_audio=has_debrief_audio,
        debrief_audio_url=f"/api/interviews/{row.id}/debrief/audio" if has_debrief_audio else None,
        debrief_duration_sec=(
            report_row.debrief_duration_sec
            if (report_row is not None and has_debrief_audio)
            else None
        ),
        debrief_error_message=(
            report_row.debrief_error_message
            if (report_row is not None and report_row.debrief_status == DebriefStatus.FAILED.value)
            else None
        ),
        too_short_reason=report_row.too_short_reason if report_row is not None else None,
        error_message=effective_error_message,
        can_retry=can_retry,
        report=parsed_report,
        turns=[
            TranscriptTurnResponse(
                turn_index=t.turn_index,
                speaker=t.speaker,
                content=t.content,
                start_offset_sec=t.start_offset_sec,
                end_offset_sec=t.end_offset_sec,
                topic_id=t.topic_id,
                interrupted=t.interrupted,
            )
            for t in turn_rows
        ],
        events=[
            InterviewEventResponse(
                event_index=e.event_index,
                event_type=e.event_type,
                phase=e.phase,
                topic_id=e.topic_id,
                offset_sec=e.offset_sec,
                # Never expose raw private agent assessment text to the browser;
                # resolve only the candidate-safe planned topic title when available.
                summary=topic_titles.get(e.topic_id) if e.topic_id else None,
            )
            for e in event_rows
        ],
    )


@router.post("/{interview_id}/report/retry", response_model=InterviewReportResponse)
async def retry_interview_report(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
    job_queue: JobQueueDep,
    storage: StorageDep,
) -> InterviewReportResponse:
    """Re-enqueue evaluation for a failed or unreadable completed interview report."""
    row = await _get_owned_interview_for_update(db, interview_id, user.user_id)
    if row.status != InterviewStatus.COMPLETED.value:
        await db.rollback()
        raise APIError(
            status_code=409,
            code="INTERVIEW_NOT_COMPLETED",
            message="Only completed interviews can be evaluated.",
        )

    report_row = await db.scalar(
        select(InterviewReport)
        .where(InterviewReport.interview_id == interview_id)
        .with_for_update()
    )
    is_corrupt_ready = False
    if report_row is not None and report_row.status == ReportStatus.READY.value:
        if report_row.report_json is None:
            is_corrupt_ready = True
        else:
            try:
                InterviewReportData.model_validate(report_row.report_json)
            except ValidationError:
                is_corrupt_ready = True

    if report_row is None or (
        report_row.status != ReportStatus.FAILED.value and not is_corrupt_ready
    ):
        await db.rollback()
        raise APIError(
            status_code=409,
            code="REPORT_NOT_RETRYABLE",
            message="Only failed or unreadable reports can be retried.",
        )

    turn_rows = (
        await db.scalars(
            select(TranscriptTurn)
            .where(TranscriptTurn.interview_id == interview_id)
            .order_by(TranscriptTurn.turn_index.asc())
        )
    ).all()
    event_rows = (
        await db.scalars(
            select(InterviewEvent)
            .where(InterviewEvent.interview_id == interview_id)
            .order_by(InterviewEvent.event_index.asc())
        )
    ).all()

    if not row.interview_plan_json or not turn_rows:
        await db.rollback()
        raise APIError(
            status_code=409,
            code="TRANSCRIPT_UNAVAILABLE",
            message="No transcript is available to re-evaluate for this interview.",
        )

    try:
        brief = InterviewBrief.model_validate(row.interview_plan_json)
    except ValidationError as exc:
        await db.rollback()
        raise APIError(
            status_code=409,
            code="INVALID_INTERVIEW_PLAN",
            message="The stored interview plan is invalid and cannot be re-evaluated.",
        ) from exc

    eligible, too_short_reason = check_evaluation_eligibility(
        brief=brief,
        turns=[
            TurnRecord(
                turn_index=t.turn_index,
                speaker=t.speaker,
                content=t.content,
                start_offset_sec=t.start_offset_sec,
                end_offset_sec=t.end_offset_sec,
                topic_id=t.topic_id,
                interrupted=t.interrupted,
            )
            for t in turn_rows
        ],
        events=[
            EventRecord(
                event_index=e.event_index,
                event_type=e.event_type,
                offset_sec=e.offset_sec,
                phase=e.phase,
                topic_id=e.topic_id,
                summary=e.summary,
            )
            for e in event_rows
        ],
        duration_sec=report_row.duration_sec,
        final_phase=None,
        target_duration_min=row.target_duration_min,
    )
    old_debrief_key = report_row.debrief_audio_object_key

    if not eligible:
        report_row.status = ReportStatus.TOO_SHORT.value
        report_row.too_short_reason = too_short_reason
        report_row.error_message = None
        report_row.report_json = None
        report_row.overall_score = None
        report_row.verdict = None
        report_row.debrief_status = None
        report_row.debrief_audio_object_key = None
        report_row.debrief_audio_content_type = None
        report_row.debrief_audio_size_bytes = None
        report_row.debrief_duration_sec = None
        report_row.debrief_error_message = None
        report_row.debrief_updated_at = None
        report_row.updated_at = utcnow()
        await db.commit()
        if old_debrief_key:
            try:
                await storage.delete_object(old_debrief_key)
            except StorageError:
                logger.warning("Best-effort cleanup failed for stale debrief %s", old_debrief_key)
        return await get_interview_report(interview_id, user, db)

    await enforce_active_job_limit(db, user.user_id, lock=True)

    report_row.status = ReportStatus.PENDING.value
    report_row.error_message = None
    report_row.report_json = None
    report_row.overall_score = None
    report_row.verdict = None
    report_row.debrief_status = None
    report_row.debrief_audio_object_key = None
    report_row.debrief_audio_content_type = None
    report_row.debrief_audio_size_bytes = None
    report_row.debrief_duration_sec = None
    report_row.debrief_error_message = None
    report_row.debrief_updated_at = None
    report_row.updated_at = utcnow()
    await db.commit()
    if old_debrief_key:
        try:
            await storage.delete_object(old_debrief_key)
        except StorageError:
            logger.warning("Best-effort cleanup failed for stale debrief %s", old_debrief_key)

    try:
        await job_queue.enqueue_evaluate_interview(interview_id, unique_retry=True)
    except QueueUnavailableError as exc:
        await db.execute(
            update(InterviewReport)
            .where(
                InterviewReport.interview_id == interview_id,
                InterviewReport.status == ReportStatus.PENDING.value,
            )
            .values(
                status=ReportStatus.FAILED.value,
                error_message="Evaluation queue was temporarily unavailable. Please retry.",
                updated_at=utcnow(),
            )
        )
        await db.commit()
        raise APIError(
            status_code=503,
            code="QUEUE_UNAVAILABLE",
            message="Evaluation queue is temporarily unavailable. Please try again shortly.",
        ) from exc

    return await get_interview_report(interview_id, user, db)


async def _stream_private_audio_object(
    *,
    storage: Any,
    object_key: str,
    content_type: str,
    known_size: int | None,
    range_header: str | None,
    not_found_code: str,
    not_found_message: str,
) -> Response:
    """Stream a private audio object from GCS with bounded-memory HTTP 206 range support."""
    if not known_size or known_size <= 0:
        try:
            known_size = await storage.get_object_size(object_key)
        except ObjectNotFoundError as exc:
            raise APIError(
                status_code=404,
                code=not_found_code,
                message=not_found_message,
            ) from exc
        except StorageError as exc:
            raise APIError(
                status_code=503,
                code="STORAGE_UNAVAILABLE",
                message="Unable to load audio right now.",
            ) from exc

    if known_size <= 0:
        raise APIError(
            status_code=404,
            code=not_found_code,
            message=not_found_message,
        )

    if _should_apply_range_header(range_header):
        assert range_header is not None
        parsed = _parse_byte_range(range_header, known_size)
        if parsed is None:
            return Response(
                status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
                headers={"Content-Range": f"bytes */{known_size}"},
            )
        start, end = parsed
        try:
            chunk = await storage.download_range(
                object_key,
                start=start,
                end=end,
            )
        except ObjectNotFoundError as exc:
            raise APIError(
                status_code=404,
                code=not_found_code,
                message=not_found_message,
            ) from exc
        except StorageError as exc:
            raise APIError(
                status_code=503,
                code="STORAGE_UNAVAILABLE",
                message="Unable to load audio right now.",
            ) from exc

        return Response(
            content=chunk,
            status_code=status.HTTP_206_PARTIAL_CONTENT,
            media_type=content_type,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Range": f"bytes {start}-{start + len(chunk) - 1}/{known_size}",
                "Content-Length": str(len(chunk)),
                "Cache-Control": "private, no-store",
            },
        )

    first_end = min(known_size - 1, _STREAMING_CHUNK_BYTES - 1)
    try:
        first_chunk = await storage.download_range(
            object_key,
            start=0,
            end=first_end,
        )
    except ObjectNotFoundError as exc:
        raise APIError(
            status_code=404,
            code=not_found_code,
            message=not_found_message,
        ) from exc
    except StorageError as exc:
        raise APIError(
            status_code=503,
            code="STORAGE_UNAVAILABLE",
            message="Unable to load audio right now.",
        ) from exc

    if known_size <= _STREAMING_CHUNK_BYTES:
        return Response(
            content=first_chunk,
            status_code=status.HTTP_200_OK,
            media_type=content_type,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Length": str(len(first_chunk)),
                "Cache-Control": "private, no-store",
            },
        )

    async def _stream_audio() -> AsyncIterator[bytes]:
        yield first_chunk
        offset = len(first_chunk)
        while offset < known_size:
            chunk_end = min(known_size - 1, offset + _STREAMING_CHUNK_BYTES - 1)
            next_chunk = await storage.download_range(
                object_key,
                start=offset,
                end=chunk_end,
            )
            if not next_chunk:
                break
            yield next_chunk
            offset += len(next_chunk)

    return StreamingResponse(
        _stream_audio(),
        status_code=status.HTTP_200_OK,
        media_type=content_type,
        headers={
            "Accept-Ranges": "bytes",
            "Content-Length": str(known_size),
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/{interview_id}/debrief/generate", response_model=InterviewReportResponse)
async def generate_interview_debrief(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
    job_queue: JobQueueDep,
    storage: StorageDep,
) -> InterviewReportResponse:
    """Enqueue Bulbul v4 Pro spoken coaching debrief synthesis for a ready report."""
    # Check whether an already-ready debrief object still exists in GCS before acquiring
    # any row locks, so we never hold a FOR UPDATE lock across a storage network call.
    missing_ready_object_key: str | None = None
    existing_ready_key = await db.scalar(
        select(InterviewReport.debrief_audio_object_key)
        .join(Interview, Interview.id == InterviewReport.interview_id)
        .where(
            Interview.id == interview_id,
            Interview.user_id == user.user_id,
            Interview.status == InterviewStatus.COMPLETED.value,
            InterviewReport.status == ReportStatus.READY.value,
            InterviewReport.debrief_status == DebriefStatus.READY.value,
            InterviewReport.debrief_audio_object_key.is_not(None),
        )
    )
    if existing_ready_key:
        await db.rollback()
        try:
            existing_size = await storage.get_object_size(existing_ready_key)
        except ObjectNotFoundError:
            missing_ready_object_key = existing_ready_key
        except StorageError as exc:
            logger.warning(
                "Failed to verify debrief audio %s in storage for interview %s: %s",
                existing_ready_key,
                interview_id,
                exc,
            )
            raise APIError(
                status_code=503,
                code="STORAGE_UNAVAILABLE",
                message="Audio storage is temporarily unavailable. Please try again.",
            ) from exc
        else:
            if existing_size > 0:
                return await get_interview_report(interview_id, user, db)
            missing_ready_object_key = existing_ready_key

    row = await _get_owned_interview_for_update(db, interview_id, user.user_id)
    if row.status != InterviewStatus.COMPLETED.value:
        await db.rollback()
        raise APIError(
            status_code=409,
            code="INTERVIEW_NOT_COMPLETED",
            message="Spoken debriefs are only available after the interview completes.",
        )

    report_row = await db.scalar(
        select(InterviewReport)
        .where(InterviewReport.interview_id == interview_id)
        .with_for_update()
    )
    if (
        report_row is None
        or report_row.status != ReportStatus.READY.value
        or report_row.report_json is None
    ):
        await db.rollback()
        raise APIError(
            status_code=409,
            code="REPORT_NOT_READY",
            message="Wait until the written evaluation report is ready before generating audio.",
        )

    try:
        InterviewReportData.model_validate(report_row.report_json)
    except ValidationError as exc:
        await db.rollback()
        raise APIError(
            status_code=409,
            code="REPORT_NOT_READY",
            message="Stored report data is invalid. Retry the report evaluation first.",
        ) from exc

    if report_row.debrief_status in (
        DebriefStatus.PENDING.value,
        DebriefStatus.GENERATING.value,
    ):
        await db.rollback()
        return await get_interview_report(interview_id, user, db)

    if (
        report_row.debrief_status == DebriefStatus.READY.value
        and report_row.debrief_audio_object_key
        and report_row.debrief_audio_object_key != missing_ready_object_key
    ):
        await db.rollback()
        return await get_interview_report(interview_id, user, db)

    now = utcnow()
    if (
        report_row.debrief_status == DebriefStatus.FAILED.value
        and report_row.debrief_updated_at is not None
    ):
        elapsed_sec = (now - report_row.debrief_updated_at).total_seconds()
        if elapsed_sec < DEBRIEF_RETRY_COOLDOWN_SECONDS:
            retry_after = max(1, int(DEBRIEF_RETRY_COOLDOWN_SECONDS - elapsed_sec + 0.999))
            await db.rollback()
            raise APIError(
                status_code=429,
                code="DEBRIEF_RETRY_COOLDOWN",
                message=(f"Please wait {retry_after} seconds before retrying the spoken debrief."),
            )

    await enforce_active_debrief_limit(db, user.user_id, lock=True)

    if missing_ready_object_key is not None:
        report_row.debrief_audio_object_key = None
        report_row.debrief_audio_content_type = None
        report_row.debrief_audio_size_bytes = None
        report_row.debrief_duration_sec = None

    report_row.debrief_status = DebriefStatus.PENDING.value
    report_row.debrief_error_message = None
    report_row.debrief_updated_at = now
    await db.commit()

    try:
        await job_queue.enqueue_generate_debrief_audio(interview_id, unique_retry=True)
    except QueueUnavailableError as exc:
        await db.execute(
            update(InterviewReport)
            .where(
                InterviewReport.interview_id == interview_id,
                InterviewReport.debrief_status == DebriefStatus.PENDING.value,
                InterviewReport.debrief_updated_at == now,
            )
            .values(
                debrief_status=DebriefStatus.FAILED.value,
                debrief_error_message=(
                    "Spoken debrief queue was temporarily unavailable. Please try again."
                ),
                debrief_updated_at=utcnow(),
            )
        )
        await db.commit()
        raise APIError(
            status_code=503,
            code="QUEUE_UNAVAILABLE",
            message="Spoken debrief queue is temporarily unavailable. Please try again shortly.",
        ) from exc

    return await get_interview_report(interview_id, user, db)


@router.get("/{interview_id}/debrief/audio")
async def get_interview_debrief_audio(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
    storage: StorageDep,
    range_header: str | None = Header(default=None, alias="Range"),
) -> Response:
    """Stream private Bulbul v4 Pro spoken coaching debrief audio with HTTP 206 range support."""
    row = await get_owned_or_404(db, Interview, interview_id, user.user_id, "Interview")
    if row.status != InterviewStatus.COMPLETED.value:
        raise APIError(
            status_code=409,
            code="INTERVIEW_NOT_COMPLETED",
            message="Spoken debrief playback is available once the interview completes.",
        )

    report_row = await db.scalar(
        select(InterviewReport).where(InterviewReport.interview_id == interview_id)
    )
    if (
        report_row is None
        or report_row.debrief_status != DebriefStatus.READY.value
        or not report_row.debrief_audio_object_key
    ):
        raise APIError(
            status_code=404,
            code="DEBRIEF_NOT_FOUND",
            message="No spoken coaching debrief is available for this interview yet.",
        )

    debrief_object_key = report_row.debrief_audio_object_key
    content_type = report_row.debrief_audio_content_type or "audio/wav"
    known_size = report_row.debrief_audio_size_bytes

    # Release the DB connection back to the pool BEFORE reading from object storage.
    await db.close()

    return await _stream_private_audio_object(
        storage=storage,
        object_key=debrief_object_key,
        content_type=content_type,
        known_size=known_size,
        range_header=range_header,
        not_found_code="DEBRIEF_NOT_FOUND",
        not_found_message="Spoken coaching debrief audio could not be found in storage.",
    )


@router.get("/{interview_id}/audio")
async def get_interview_audio(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
    storage: StorageDep,
    range_header: str | None = Header(default=None, alias="Range"),
) -> Response:
    """Stream private interview call audio with bounded-memory HTTP 206 range support."""
    row = await get_owned_or_404(db, Interview, interview_id, user.user_id, "Interview")
    if row.status != InterviewStatus.COMPLETED.value:
        raise APIError(
            status_code=409,
            code="INTERVIEW_NOT_COMPLETED",
            message="Audio playback is available once the interview completes.",
        )

    report_row = await db.scalar(
        select(InterviewReport).where(InterviewReport.interview_id == interview_id)
    )
    if report_row is None or not report_row.audio_object_key:
        raise APIError(
            status_code=404,
            code="RECORDING_NOT_FOUND",
            message="No audio recording is available for this interview.",
        )

    audio_object_key = report_row.audio_object_key
    content_type = report_row.audio_content_type or "audio/mpeg"
    known_size = report_row.audio_size_bytes

    # Release the DB connection back to the pool BEFORE reading from object storage.
    await db.close()

    return await _stream_private_audio_object(
        storage=storage,
        object_key=audio_object_key,
        content_type=content_type,
        known_size=known_size,
        range_header=range_header,
        not_found_code="RECORDING_NOT_FOUND",
        not_found_message="Audio recording file could not be found in storage.",
    )


@router.delete("/{interview_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_interview(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
    storage: StorageDep,
) -> Response:
    """Delete stored recording & debrief audio from GCS first, then delete the DB row."""
    row = await _get_owned_interview_for_update(db, interview_id, user.user_id)
    if row.status == InterviewStatus.IN_PROGRESS.value:
        await db.rollback()
        raise APIError(
            status_code=409,
            code="INTERVIEW_IN_PROGRESS",
            message="Cannot delete an interview while it is in progress. End it first.",
        )

    audio_keys_row = (
        await db.execute(
            select(
                InterviewReport.audio_object_key,
                InterviewReport.debrief_audio_object_key,
            ).where(InterviewReport.interview_id == interview_id)
        )
    ).first()
    keys_to_delete = [key for key in (audio_keys_row or ()) if isinstance(key, str) and key.strip()]
    for obj_key in keys_to_delete:
        try:
            await storage.delete_object(obj_key)
        except StorageError as exc:
            await db.rollback()
            logger.error(
                "Failed to delete stored audio %s from storage for interview %s: %s",
                obj_key,
                interview_id,
                exc,
            )
            raise APIError(
                status_code=503,
                code="STORAGE_UNAVAILABLE",
                message="Unable to delete stored interview audio right now. Please try again.",
            ) from exc

    await db.delete(row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
