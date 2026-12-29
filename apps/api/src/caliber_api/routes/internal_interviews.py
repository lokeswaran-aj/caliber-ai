"""Hidden internal endpoints for LiveKit voice agent <-> FastAPI lifecycle coordination."""

from __future__ import annotations

import hmac
import logging
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, BeforeValidator, Field, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from caliber_api.config import get_settings
from caliber_api.db import DbSessionDep
from caliber_api.errors import APIError
from caliber_api.models import (
    Interview,
    InterviewEvent,
    InterviewReport,
    InterviewStatus,
    ReportStatus,
    TranscriptTurn,
    utcnow,
)
from caliber_api.queue import JobQueueDep, QueueUnavailableError
from caliber_api.routes.intake_helpers import StorageDep
from caliber_api.services import EventRecord, TurnRecord, check_evaluation_eligibility
from caliber_shared.schemas import InterviewBrief
from caliber_shared.schemas.common import strip_unsafe_text
from caliber_shared.storage import ObjectNotFoundError, ObjectStorage, StorageError

logger = logging.getLogger("caliber_api.routes.internal_interviews")

MAX_AUDIO_UPLOAD_BYTES = 50 * 1024 * 1024
_ALLOWED_AUDIO_TYPES: dict[str, tuple[str, str]] = {
    "audio/mpeg": ("audio/mpeg", "mp3"),
    "audio/mp3": ("audio/mpeg", "mp3"),
    "audio/ogg": ("audio/ogg", "ogg"),
    "application/ogg": ("audio/ogg", "ogg"),
}


def verify_internal_secret(
    x_internal_secret: str | None = Header(default=None, alias="X-Internal-Secret"),
) -> None:
    """Fail-closed shared-secret verification for internal agent callbacks."""
    expected = (get_settings().internal_api_secret or "").strip()
    if not expected:
        raise APIError(
            status_code=503,
            code="INTERNAL_AUTH_NOT_CONFIGURED",
            message="Internal agent authentication is not configured on this server.",
        )

    provided_bytes = (x_internal_secret or "").encode("utf-8")
    expected_bytes = expected.encode("utf-8")
    if not hmac.compare_digest(provided_bytes, expected_bytes):
        raise APIError(
            status_code=401,
            code="UNAUTHORIZED",
            message="Invalid internal authentication secret.",
        )


router = APIRouter(
    prefix="/internal/interviews",
    tags=["internal"],
    include_in_schema=False,
    dependencies=[Depends(verify_internal_secret)],
)


class InternalInterviewContextResponse(BaseModel):
    """Full interview brief & metadata returned only to the authenticated voice agent."""

    interview_id: UUID
    role_title: str
    company_name: str | None = None
    target_duration_min: int
    livekit_room_name: str
    status: str
    interview_brief: InterviewBrief


class InternalInterviewStartedRequest(BaseModel):
    """Ownership claim sent by the agent after candidate join and before session.start()."""

    room_name: str = Field(min_length=1, max_length=128)
    job_id: str = Field(min_length=1, max_length=64)
    nonce: str = Field(min_length=1, max_length=64)


class InternalInterviewStartedResponse(BaseModel):
    """Confirmation returned after atomically starting or idempotently confirming an interview."""

    interview_id: UUID
    status: str
    started_at: datetime
    livekit_room_name: str
    agent_job_id: str


class InternalInterviewEndedRequest(BaseModel):
    """Completion payload sent by the voice agent when a live interview finishes."""

    reason: str = Field(min_length=1, max_length=128)
    room_name: str | None = Field(default=None, max_length=128)
    duration_sec: float | None = Field(default=None, ge=0)
    final_phase: str | None = Field(default=None, max_length=64)


class InternalInterviewEndedResponse(BaseModel):
    """Idempotent completion response returned to the voice agent."""

    interview_id: UUID
    status: str
    ended_at: datetime | None = None
    updated: bool


def _truncate_str(max_len: int) -> BeforeValidator:
    """Truncate overlong string fields instead of rejecting an entire transcript payload."""

    def _coerce(value: Any) -> Any:
        if isinstance(value, str) and len(value) > max_len:
            return value[:max_len]
        return value

    return BeforeValidator(_coerce)


def _canonical_audio_type(raw_content_type: str | None) -> tuple[str, str]:
    cleaned = (raw_content_type or "audio/mpeg").split(";")[0].strip().lower()
    return _ALLOWED_AUDIO_TYPES.get(cleaned, ("audio/mpeg", "mp3"))


class InternalRecordingUploadUrlRequest(BaseModel):
    """Request to mint a direct GCS upload URL for an interview recording."""

    room_name: str = Field(min_length=1, max_length=128)
    content_type: str = Field(default="audio/mpeg", max_length=64)
    expected_size_bytes: int | None = Field(default=None, ge=1)


class InternalRecordingUploadUrlResponse(BaseModel):
    """Direct object-storage upload target returned to the authenticated voice agent."""

    interview_id: UUID
    object_key: str
    upload_url: str
    upload_method: Literal["PUT", "POST"]
    upload_headers: dict[str, str]
    content_type: str
    max_bytes: int


class InternalRecordingFinalizeRequest(BaseModel):
    """Notification sent after the agent finishes uploading directly to object storage."""

    room_name: str = Field(min_length=1, max_length=128)
    object_key: str = Field(min_length=1, max_length=512)
    content_type: str = Field(default="audio/mpeg", max_length=64)


class InternalRecordingUploadResponse(BaseModel):
    """Confirmation returned after persisting an interview audio recording."""

    interview_id: UUID
    audio_object_key: str
    audio_content_type: str
    audio_size_bytes: int


class InternalCompleteTurnItem(BaseModel):
    """Single spoken turn posted by the voice agent at session end."""

    turn_index: int = Field(ge=0)
    speaker: Literal["candidate", "interviewer"]
    content: Annotated[str, _truncate_str(20_000)] = Field(min_length=1, max_length=20_000)
    start_offset_sec: float = Field(ge=0.0)
    end_offset_sec: float = Field(ge=0.0)
    topic_id: str | None = Field(default=None, max_length=64)
    interrupted: bool = False


class InternalCompleteEventItem(BaseModel):
    """Single phase/topic boundary event posted by the voice agent at session end."""

    event_type: str = Field(min_length=1, max_length=32)
    phase: str | None = Field(default=None, max_length=32)
    topic_id: str | None = Field(default=None, max_length=64)
    offset_sec: float = Field(ge=0.0)
    summary: Annotated[str | None, _truncate_str(2000)] = Field(default=None, max_length=2000)


class InternalInterviewCompleteRequest(BaseModel):
    """Transcript, topic events, and completion metadata posted by the agent."""

    reason: str = Field(default="completed", min_length=1, max_length=128)
    room_name: str = Field(min_length=1, max_length=128)
    duration_sec: float | None = Field(default=None, ge=0.0)
    final_phase: str | None = Field(default=None, max_length=64)
    completed: bool = False
    topic_summaries: dict[str, str] = Field(default_factory=dict)
    events: list[InternalCompleteEventItem] = Field(default_factory=list, max_length=500)
    turns: list[InternalCompleteTurnItem] = Field(default_factory=list, max_length=2000)


class InternalInterviewCompleteResponse(BaseModel):
    """Result returned after persisting turns/events and deciding report eligibility."""

    interview_id: UUID
    interview_status: str
    report_status: str
    enqueued: bool
    turn_count: int
    event_count: int
    too_short_reason: str | None = None


def _evaluate_ownership(
    row: Interview | None,
    *,
    room_name: str,
    job_id: str,
    nonce: str,
) -> Literal["ready", "idempotent_owner"]:
    """Evaluate the deterministic ownership table shared by /context and /started."""
    if row is None:
        raise APIError(
            status_code=404,
            code="NOT_FOUND",
            message="Interview not found.",
        )

    if row.livekit_room_name != room_name:
        raise APIError(
            status_code=409,
            code="NOT_OWNER",
            message="Agent room does not match the active interview attempt.",
        )

    if row.status == InterviewStatus.COMPLETED.value:
        raise APIError(
            status_code=409,
            code="INTERVIEW_ALREADY_COMPLETED",
            message="Interview has already completed.",
        )

    if row.status == InterviewStatus.READY.value:
        if not row.interview_plan_json:
            raise APIError(
                status_code=409,
                code="INTERVIEW_NOT_STARTABLE",
                message="Interview plan is missing and cannot be started.",
            )
        return "ready"

    if row.status == InterviewStatus.IN_PROGRESS.value:
        stored = row.agent_job_id or ""
        stored_job_id, sep, stored_nonce = stored.partition(":")
        if sep and stored_job_id == job_id:
            if stored_nonce == nonce:
                return "idempotent_owner"
            raise APIError(
                status_code=409,
                code="AGENT_RESTARTED",
                message="Agent job restarted mid-interview; interview must close cleanly.",
            )
        raise APIError(
            status_code=409,
            code="NOT_OWNER",
            message="Another agent job already owns this live interview.",
        )

    raise APIError(
        status_code=409,
        code="INTERVIEW_NOT_STARTABLE",
        message=f"Interview in status '{row.status}' cannot be started.",
    )


@router.get("/{interview_id}/context", response_model=InternalInterviewContextResponse)
async def get_internal_interview_context(
    interview_id: UUID,
    db: DbSessionDep,
    room_name: str = Query(min_length=1, max_length=128),
    job_id: str = Query(min_length=1, max_length=64),
    nonce: str = Query(min_length=1, max_length=64),
) -> InternalInterviewContextResponse:
    """Validate ownership and return the validated InterviewBrief for the voice agent."""
    result = await db.execute(select(Interview).where(Interview.id == interview_id))
    row = result.scalar_one_or_none()
    _evaluate_ownership(row, room_name=room_name, job_id=job_id, nonce=nonce)
    assert row is not None and row.livekit_room_name is not None

    try:
        brief = InterviewBrief.model_validate(row.interview_plan_json)
    except ValidationError as exc:
        raise APIError(
            status_code=409,
            code="INTERVIEW_NOT_STARTABLE",
            message="Stored interview plan is invalid.",
        ) from exc

    return InternalInterviewContextResponse(
        interview_id=row.id,
        role_title=row.role_title,
        company_name=row.company_name,
        target_duration_min=row.target_duration_min,
        livekit_room_name=row.livekit_room_name,
        status=row.status,
        interview_brief=brief,
    )


@router.post("/{interview_id}/started", response_model=InternalInterviewStartedResponse)
async def mark_internal_interview_started(
    interview_id: UUID,
    payload: InternalInterviewStartedRequest,
    db: DbSessionDep,
) -> InternalInterviewStartedResponse:
    """Atomically claim ownership and transition ``ready`` -> ``in_progress``."""
    result = await db.execute(
        select(Interview).where(Interview.id == interview_id).with_for_update()
    )
    row = result.scalar_one_or_none()
    outcome = _evaluate_ownership(
        row,
        room_name=payload.room_name,
        job_id=payload.job_id,
        nonce=payload.nonce,
    )
    assert row is not None and row.livekit_room_name is not None

    if outcome == "ready":
        now = utcnow()
        row.status = InterviewStatus.IN_PROGRESS.value
        row.started_at = now
        row.agent_job_id = f"{payload.job_id}:{payload.nonce}"
        row.updated_at = now
        await db.commit()

    assert row.started_at is not None and row.agent_job_id is not None
    return InternalInterviewStartedResponse(
        interview_id=row.id,
        status=row.status,
        started_at=row.started_at,
        livekit_room_name=row.livekit_room_name,
        agent_job_id=row.agent_job_id,
    )


@router.post("/{interview_id}/ended", response_model=InternalInterviewEndedResponse)
async def mark_internal_interview_ended(
    interview_id: UUID,
    payload: InternalInterviewEndedRequest,
    db: DbSessionDep,
) -> InternalInterviewEndedResponse:
    """Idempotently transition an active ``in_progress`` interview to ``completed``."""
    now = utcnow()
    stmt = update(Interview).where(
        Interview.id == interview_id,
        Interview.status == InterviewStatus.IN_PROGRESS.value,
    )
    if payload.room_name is not None:
        stmt = stmt.where(Interview.livekit_room_name == payload.room_name)
    stmt = stmt.values(
        status=InterviewStatus.COMPLETED.value,
        ended_at=now,
        updated_at=now,
    )
    res = await db.execute(stmt)
    await db.commit()

    row = await db.get(Interview, interview_id)
    if row is None:
        raise APIError(
            status_code=404,
            code="NOT_FOUND",
            message="Interview not found.",
        )

    return InternalInterviewEndedResponse(
        interview_id=row.id,
        status=row.status,
        ended_at=row.ended_at,
        updated=bool(res.rowcount and res.rowcount > 0),
    )


def _validate_handoff_interview(row: Interview | None, *, room_name: str) -> Interview:
    """Ensure internal recording/completion calls match an active or completed interview room."""
    if row is None:
        raise APIError(
            status_code=404,
            code="NOT_FOUND",
            message="Interview not found.",
        )
    if row.status not in (InterviewStatus.IN_PROGRESS.value, InterviewStatus.COMPLETED.value):
        raise APIError(
            status_code=409,
            code="INVALID_INTERVIEW_STATE",
            message=f"Interview in status '{row.status}' cannot accept post-call handoff.",
        )
    if not row.livekit_room_name or row.livekit_room_name != room_name:
        raise APIError(
            status_code=409,
            code="NOT_OWNER",
            message="Room does not match this interview.",
        )
    return row


async def _cleanup_orphaned_recording(
    storage: ObjectStorage,
    object_key: str,
    interview_id: UUID,
) -> None:
    """Best-effort deletion of an uploaded recording when DB handoff fails or interview vanished."""
    try:
        await storage.delete_object(object_key)
    except StorageError as exc:
        logger.warning(
            "Failed to clean up orphaned recording %s for interview %s: %s",
            object_key,
            interview_id,
            exc,
        )


async def _upsert_recording_metadata(
    db: AsyncSession,
    *,
    interview_id: UUID,
    stored_key: str,
    content_type: str,
    size_bytes: int,
    now: datetime,
) -> None:
    """Atomically insert or update audio metadata on ``interview_reports`` without lock races."""
    stmt = pg_insert(InterviewReport).values(
        interview_id=interview_id,
        status=ReportStatus.PENDING.value,
        audio_object_key=stored_key,
        audio_content_type=content_type,
        audio_size_bytes=size_bytes,
        created_at=now,
        updated_at=now,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[InterviewReport.interview_id],
        # Intentionally do NOT bump ``updated_at`` on conflict: ``evaluate_interview_job`` uses
        # ``InterviewReport.updated_at`` as its optimistic concurrency claim token, and recording
        # finalization routinely arrives while evaluation is already in flight.
        set_={
            "audio_object_key": stored_key,
            "audio_content_type": content_type,
            "audio_size_bytes": size_bytes,
        },
    )
    await db.execute(stmt)


@router.post(
    "/{interview_id}/recording/upload-url",
    response_model=InternalRecordingUploadUrlResponse,
)
async def create_internal_recording_upload_url(
    interview_id: UUID,
    payload: InternalRecordingUploadUrlRequest,
    db: DbSessionDep,
    storage: StorageDep,
) -> InternalRecordingUploadUrlResponse:
    """Mint a direct GCS signed upload URL so recordings bypass API/Cloud Run body size limits."""
    row = await db.get(Interview, interview_id)
    valid_row = _validate_handoff_interview(row, room_name=payload.room_name)

    if (
        payload.expected_size_bytes is not None
        and payload.expected_size_bytes > MAX_AUDIO_UPLOAD_BYTES
    ):
        raise APIError(
            status_code=413,
            code="RECORDING_TOO_LARGE",
            message="Recording exceeds the 50 MB upload limit.",
        )

    content_type, ext = _canonical_audio_type(payload.content_type)
    object_key = f"recordings/{valid_row.user_id}/{valid_row.id}/recording.{ext}"
    try:
        target = await storage.create_signed_upload_url(
            object_key,
            content_type=content_type,
            expiration_sec=900,
        )
    except StorageError as exc:
        logger.error("Failed to sign recording upload URL for interview %s: %s", interview_id, exc)
        raise APIError(
            status_code=503,
            code="STORAGE_UNAVAILABLE",
            message="Unable to prepare recording upload right now.",
        ) from exc

    return InternalRecordingUploadUrlResponse(
        interview_id=interview_id,
        object_key=target.object_key,
        upload_url=target.url,
        upload_method=target.method,
        upload_headers=target.headers,
        content_type=content_type,
        max_bytes=MAX_AUDIO_UPLOAD_BYTES,
    )


@router.post(
    "/{interview_id}/recording/finalize",
    response_model=InternalRecordingUploadResponse,
)
async def finalize_internal_recording_upload(
    interview_id: UUID,
    payload: InternalRecordingFinalizeRequest,
    db: DbSessionDep,
    storage: StorageDep,
) -> InternalRecordingUploadResponse:
    """Verify a directly uploaded GCS recording and persist its metadata under row lock."""
    content_type, ext = _canonical_audio_type(payload.content_type)
    normalized_key = payload.object_key.strip().lstrip("/")
    key_belongs_to_interview = normalized_key.startswith("recordings/") and (
        f"/{interview_id}/" in normalized_key
    )

    try:
        actual_size = await storage.get_object_size(normalized_key)
    except ObjectNotFoundError as exc:
        raise APIError(
            status_code=404,
            code="RECORDING_NOT_FOUND",
            message="Uploaded recording object was not found in storage.",
        ) from exc
    except StorageError as exc:
        logger.error("Failed to verify uploaded recording for %s: %s", interview_id, exc)
        raise APIError(
            status_code=503,
            code="STORAGE_UNAVAILABLE",
            message="Unable to verify uploaded recording right now.",
        ) from exc

    if actual_size <= 0:
        if key_belongs_to_interview:
            await _cleanup_orphaned_recording(storage, normalized_key, interview_id)
        raise APIError(
            status_code=400,
            code="EMPTY_RECORDING",
            message="Uploaded recording object is empty.",
        )
    if actual_size > MAX_AUDIO_UPLOAD_BYTES:
        if key_belongs_to_interview:
            await _cleanup_orphaned_recording(storage, normalized_key, interview_id)
        raise APIError(
            status_code=413,
            code="RECORDING_TOO_LARGE",
            message="Recording exceeds the 50 MB upload limit.",
        )

    row = await db.scalar(select(Interview).where(Interview.id == interview_id).with_for_update())
    if row is None:
        await db.rollback()
        if key_belongs_to_interview:
            await _cleanup_orphaned_recording(storage, normalized_key, interview_id)
        raise APIError(
            status_code=404,
            code="NOT_FOUND",
            message="Interview not found.",
        )

    try:
        valid_row = _validate_handoff_interview(row, room_name=payload.room_name)
    except APIError:
        await db.rollback()
        raise

    expected_key = f"recordings/{valid_row.user_id}/{valid_row.id}/recording.{ext}"
    if normalized_key != expected_key:
        await db.rollback()
        raise APIError(
            status_code=400,
            code="INVALID_OBJECT_KEY",
            message="Recording object key does not match this interview.",
        )

    try:
        await _upsert_recording_metadata(
            db,
            interview_id=interview_id,
            stored_key=normalized_key,
            content_type=content_type,
            size_bytes=actual_size,
            now=utcnow(),
        )
        await db.commit()
    except Exception:
        await db.rollback()
        await _cleanup_orphaned_recording(storage, normalized_key, interview_id)
        raise

    return InternalRecordingUploadResponse(
        interview_id=interview_id,
        audio_object_key=normalized_key,
        audio_content_type=content_type,
        audio_size_bytes=actual_size,
    )


@router.post("/{interview_id}/recording", response_model=InternalRecordingUploadResponse)
async def upload_internal_interview_recording(
    interview_id: UUID,
    request: Request,
    db: DbSessionDep,
    storage: StorageDep,
    room_name: str = Query(min_length=1, max_length=128),
) -> InternalRecordingUploadResponse:
    """Persist call audio uploaded directly to FastAPI (kept for small payloads / compatibility)."""
    pre_row = await db.get(Interview, interview_id)
    valid_pre_row = _validate_handoff_interview(pre_row, room_name=room_name)

    content_type, ext = _canonical_audio_type(request.headers.get("content-type"))

    body = await request.body()
    if not body:
        raise APIError(
            status_code=400,
            code="EMPTY_RECORDING",
            message="Recording audio payload is empty.",
        )
    if len(body) > MAX_AUDIO_UPLOAD_BYTES:
        raise APIError(
            status_code=413,
            code="RECORDING_TOO_LARGE",
            message="Recording exceeds the 50 MB upload limit.",
        )

    object_key = f"recordings/{valid_pre_row.user_id}/{valid_pre_row.id}/recording.{ext}"
    try:
        stored_key = await storage.upload_bytes(object_key, body, content_type=content_type)
    except StorageError as exc:
        logger.error("Failed to upload recording for interview %s: %s", interview_id, exc)
        raise APIError(
            status_code=503,
            code="STORAGE_UNAVAILABLE",
            message="Unable to persist interview recording right now.",
        ) from exc

    # Lock the Interview row before mutating InterviewReport so concurrent /complete or DELETE
    # cannot deadlock, violate uniqueness, or orphan the uploaded voice PII in GCS.
    row = await db.scalar(select(Interview).where(Interview.id == interview_id).with_for_update())
    if row is None:
        await db.rollback()
        await _cleanup_orphaned_recording(storage, stored_key, interview_id)
        raise APIError(
            status_code=404,
            code="NOT_FOUND",
            message="Interview not found.",
        )
    try:
        _validate_handoff_interview(row, room_name=room_name)
    except APIError:
        await db.rollback()
        await _cleanup_orphaned_recording(storage, stored_key, interview_id)
        raise

    try:
        await _upsert_recording_metadata(
            db,
            interview_id=interview_id,
            stored_key=stored_key,
            content_type=content_type,
            size_bytes=len(body),
            now=utcnow(),
        )
        await db.commit()
    except Exception:
        await db.rollback()
        await _cleanup_orphaned_recording(storage, stored_key, interview_id)
        raise

    return InternalRecordingUploadResponse(
        interview_id=interview_id,
        audio_object_key=stored_key,
        audio_content_type=content_type,
        audio_size_bytes=len(body),
    )


@router.post("/{interview_id}/complete", response_model=InternalInterviewCompleteResponse)
async def complete_internal_interview(
    interview_id: UUID,
    payload: InternalInterviewCompleteRequest,
    db: DbSessionDep,
    job_queue: JobQueueDep,
) -> InternalInterviewCompleteResponse:
    """Persist transcript turns/events, check >=50% eligibility, and enqueue evaluation."""
    row = await db.scalar(select(Interview).where(Interview.id == interview_id).with_for_update())
    try:
        valid_row = _validate_handoff_interview(row, room_name=payload.room_name)
    except APIError:
        await db.rollback()
        raise

    now = utcnow()
    if valid_row.status == InterviewStatus.IN_PROGRESS.value:
        valid_row.status = InterviewStatus.COMPLETED.value
        valid_row.ended_at = valid_row.ended_at or now
        valid_row.updated_at = now
    elif valid_row.status == InterviewStatus.COMPLETED.value and valid_row.ended_at is None:
        valid_row.ended_at = now
        valid_row.updated_at = now

    existing_turn_count = int(
        (
            await db.scalar(
                select(func.count(TranscriptTurn.id)).where(
                    TranscriptTurn.interview_id == interview_id
                )
            )
        )
        or 0
    )
    if existing_turn_count == 0 and payload.turns:
        turn_values: list[dict[str, Any]] = []
        for idx, item in enumerate(payload.turns):
            cleaned_content = strip_unsafe_text(item.content).strip()
            if not cleaned_content:
                continue
            turn_values.append(
                {
                    "interview_id": interview_id,
                    "turn_index": idx,
                    "speaker": item.speaker,
                    "content": cleaned_content,
                    "start_offset_sec": round(max(0.0, item.start_offset_sec), 3),
                    "end_offset_sec": round(max(item.start_offset_sec, item.end_offset_sec), 3),
                    "topic_id": item.topic_id,
                    "interrupted": item.interrupted,
                    "created_at": now,
                }
            )
        if turn_values:
            await db.execute(
                pg_insert(TranscriptTurn)
                .values(turn_values)
                .on_conflict_do_nothing(
                    index_elements=[TranscriptTurn.interview_id, TranscriptTurn.turn_index]
                )
            )

    existing_event_count = int(
        (
            await db.scalar(
                select(func.count(InterviewEvent.id)).where(
                    InterviewEvent.interview_id == interview_id
                )
            )
        )
        or 0
    )
    if existing_event_count == 0 and payload.events:
        event_values: list[dict[str, Any]] = []
        for idx, ev in enumerate(payload.events):
            cleaned_summary = (
                strip_unsafe_text(ev.summary).strip() if ev.summary is not None else None
            ) or None
            event_values.append(
                {
                    "interview_id": interview_id,
                    "event_index": idx,
                    "event_type": ev.event_type,
                    "phase": ev.phase,
                    "topic_id": ev.topic_id,
                    "offset_sec": round(max(0.0, ev.offset_sec), 3),
                    "summary": cleaned_summary,
                    "created_at": now,
                }
            )
        if event_values:
            await db.execute(
                pg_insert(InterviewEvent)
                .values(event_values)
                .on_conflict_do_nothing(
                    index_elements=[InterviewEvent.interview_id, InterviewEvent.event_index]
                )
            )

    await db.flush()

    stored_turns = (
        await db.scalars(
            select(TranscriptTurn)
            .where(TranscriptTurn.interview_id == interview_id)
            .order_by(TranscriptTurn.turn_index.asc())
        )
    ).all()
    stored_events = (
        await db.scalars(
            select(InterviewEvent)
            .where(InterviewEvent.interview_id == interview_id)
            .order_by(InterviewEvent.event_index.asc())
        )
    ).all()

    report_row = await db.scalar(
        select(InterviewReport)
        .where(InterviewReport.interview_id == interview_id)
        .with_for_update()
    )
    already_completed_once = existing_turn_count > 0
    if report_row is not None and report_row.status in (
        ReportStatus.READY.value,
        ReportStatus.GENERATING.value,
        ReportStatus.TOO_SHORT.value,
    ):
        await db.commit()
        return InternalInterviewCompleteResponse(
            interview_id=interview_id,
            interview_status=valid_row.status,
            report_status=report_row.status,
            enqueued=False,
            turn_count=len(stored_turns),
            event_count=len(stored_events),
            too_short_reason=report_row.too_short_reason,
        )

    # Repeating /complete while the report is still pending re-enqueues the deterministic ARQ job
    # so a previous crash between DB commit and Redis enqueue does not strand the report.
    if (
        already_completed_once
        and report_row is not None
        and (report_row.status == ReportStatus.PENDING.value)
    ):
        await db.commit()
        enqueued = False
        next_status = ReportStatus.PENDING.value
        try:
            await job_queue.enqueue_evaluate_interview(interview_id)
            enqueued = True
        except QueueUnavailableError as exc:
            logger.error(
                "Failed to re-enqueue evaluate_interview_job for %s: %s", interview_id, exc
            )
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
            next_status = ReportStatus.FAILED.value
        return InternalInterviewCompleteResponse(
            interview_id=interview_id,
            interview_status=valid_row.status,
            report_status=next_status,
            enqueued=enqueued,
            turn_count=len(stored_turns),
            event_count=len(stored_events),
            too_short_reason=report_row.too_short_reason,
        )

    eligible = False
    too_short_reason: str | None = "Session was too short — no report generated."
    if valid_row.interview_plan_json:
        try:
            brief = InterviewBrief.model_validate(valid_row.interview_plan_json)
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
                    for t in stored_turns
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
                    for e in stored_events
                ],
                duration_sec=payload.duration_sec,
                final_phase=payload.final_phase,
                target_duration_min=valid_row.target_duration_min,
            )
        except ValidationError:
            eligible = False
            too_short_reason = "Interview plan data was unavailable for evaluation."

    next_report_status = ReportStatus.PENDING.value if eligible else ReportStatus.TOO_SHORT.value
    update_fields: dict[str, Any] = {
        "status": next_report_status,
        "too_short_reason": None if eligible else too_short_reason,
        "error_message": None,
        "updated_at": now,
    }
    if payload.duration_sec is not None:
        update_fields["duration_sec"] = payload.duration_sec

    report_upsert = pg_insert(InterviewReport).values(
        interview_id=interview_id,
        status=next_report_status,
        duration_sec=payload.duration_sec,
        too_short_reason=None if eligible else too_short_reason,
        error_message=None,
        created_at=now,
        updated_at=now,
    )
    await db.execute(
        report_upsert.on_conflict_do_update(
            index_elements=[InterviewReport.interview_id],
            set_=update_fields,
        )
    )
    await db.commit()

    enqueued = False
    if eligible:
        try:
            await job_queue.enqueue_evaluate_interview(interview_id)
            enqueued = True
        except QueueUnavailableError as exc:
            logger.error("Failed to enqueue evaluate_interview_job for %s: %s", interview_id, exc)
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
            next_report_status = ReportStatus.FAILED.value

    return InternalInterviewCompleteResponse(
        interview_id=interview_id,
        interview_status=valid_row.status,
        report_status=next_report_status,
        enqueued=enqueued,
        turn_count=len(stored_turns),
        event_count=len(stored_events),
        too_short_reason=None if eligible else too_short_reason,
    )
