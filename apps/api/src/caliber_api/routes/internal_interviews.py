"""Hidden internal endpoints for LiveKit voice agent <-> FastAPI lifecycle coordination."""

from __future__ import annotations

import hmac
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select, update

from caliber_api.config import get_settings
from caliber_api.db import DbSessionDep
from caliber_api.errors import APIError
from caliber_api.models import Interview, InterviewStatus, utcnow
from caliber_shared.schemas import InterviewBrief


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
