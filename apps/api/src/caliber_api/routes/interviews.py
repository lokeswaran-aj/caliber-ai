"""Authenticated REST endpoints for Interview lifecycle, LiveKit join, and cleanup."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Body, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from caliber_api.auth import CurrentUserDep
from caliber_api.db import DbSessionDep
from caliber_api.errors import APIError
from caliber_api.models import (
    DocumentStatus,
    Interview,
    InterviewStatus,
    JobDescription,
    Resume,
    utcnow,
)
from caliber_api.queue import JobQueueDep
from caliber_api.routes.intake_helpers import (
    commit_for_user,
    enforce_active_job_limit,
    enqueue_or_fail_row,
    get_owned_or_404,
)
from caliber_api.services.livekit_service import LiveKitServiceDep, LiveKitUnavailableError
from caliber_shared.schemas.common import strip_unsafe_text

logger = logging.getLogger("caliber_api.routes.interviews")

CURRENT_RECORDING_CONSENT_VERSION = "v1"

router = APIRouter(prefix="/api/interviews", tags=["interviews"])


class CreateInterviewRequest(BaseModel):
    """Payload to generate a tailored interview plan from ready Resume + JD records."""

    resume_id: UUID
    job_description_id: UUID
    target_duration_min: int = Field(default=15, ge=10, le=45)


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
    role_title: str
    company_name: str | None = None
    target_duration_min: int
    status: str
    error_message: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class InterviewDetailResponse(InterviewSummaryResponse):
    """Blind candidate-facing interview detail (never exposes interview_plan_json)."""

    recording_consent_accepted_at: datetime | None = None
    recording_consent_version: str | None = None


class InterviewListResponse(BaseModel):
    """Collection envelope for user interviews."""

    items: list[InterviewSummaryResponse]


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


def serialize_interview_detail(row: Interview) -> InterviewDetailResponse:
    """Serialize an Interview ORM instance into a blind candidate-safe detail DTO."""
    return InterviewDetailResponse(
        id=row.id,
        resume_id=row.resume_id,
        job_description_id=row.job_description_id,
        role_title=row.role_title,
        company_name=row.company_name,
        target_duration_min=row.target_duration_min,
        status=row.status,
        error_message=row.error_message,
        started_at=row.started_at,
        ended_at=row.ended_at,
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
            Interview.role_title,
            Interview.company_name,
            Interview.target_duration_min,
            Interview.status,
            Interview.error_message,
            Interview.started_at,
            Interview.ended_at,
            Interview.created_at,
            Interview.updated_at,
        )
        .where(Interview.user_id == user.user_id)
        .order_by(Interview.created_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    items = [
        InterviewSummaryResponse(
            id=r.id,
            resume_id=r.resume_id,
            job_description_id=r.job_description_id,
            role_title=r.role_title,
            company_name=r.company_name,
            target_duration_min=r.target_duration_min,
            status=r.status,
            error_message=r.error_message,
            started_at=r.started_at,
            ended_at=r.ended_at,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]
    return InterviewListResponse(items=items)


@router.get("/{interview_id}", response_model=InterviewDetailResponse)
async def get_interview(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
) -> InterviewDetailResponse:
    """Return blind candidate-safe status and metadata for a user-owned interview."""
    row = await get_owned_or_404(db, Interview, interview_id, user.user_id, "Interview")
    return serialize_interview_detail(row)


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


@router.delete("/{interview_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_interview(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
) -> Response:
    """Delete a user-owned interview record unless it is currently in progress."""
    row = await _get_owned_interview_for_update(db, interview_id, user.user_id)
    if row.status == InterviewStatus.IN_PROGRESS.value:
        await db.rollback()
        raise APIError(
            status_code=409,
            code="INTERVIEW_IN_PROGRESS",
            message="Cannot delete an interview while it is in progress. End it first.",
        )
    await db.delete(row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
