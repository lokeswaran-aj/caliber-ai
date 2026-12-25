"""Authenticated REST endpoints for Interview plan creation, polling, listing, and deletion."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from caliber_api.auth import CurrentUserDep
from caliber_api.db import DbSessionDep
from caliber_api.errors import APIError
from caliber_api.models import DocumentStatus, Interview, InterviewStatus, JobDescription, Resume
from caliber_api.queue import JobQueueDep
from caliber_api.routes.intake_helpers import (
    commit_for_user,
    enforce_active_job_limit,
    enqueue_or_fail_row,
    get_owned_or_404,
)
from caliber_shared.schemas.common import strip_unsafe_text

router = APIRouter(prefix="/api/interviews", tags=["interviews"])


class CreateInterviewRequest(BaseModel):
    """Payload to generate a tailored interview plan from ready Resume + JD records."""

    resume_id: UUID
    job_description_id: UUID
    target_duration_min: int = Field(default=15, ge=10, le=45)


class InterviewSummaryResponse(BaseModel):
    """Lightweight interview summary returned by list endpoints (omits interview_plan_json)."""

    id: UUID
    resume_id: UUID | None = None
    job_description_id: UUID | None = None
    role_title: str
    company_name: str | None = None
    target_duration_min: int
    status: str
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class InterviewDetailResponse(InterviewSummaryResponse):
    """Full interview detail including the generated InterviewBrief JSON when ready."""

    interview_plan_json: dict[str, Any] | None = None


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
    """Serialize an Interview ORM instance into a full detail DTO."""
    return InterviewDetailResponse(
        id=row.id,
        resume_id=row.resume_id,
        job_description_id=row.job_description_id,
        role_title=row.role_title,
        company_name=row.company_name,
        target_duration_min=row.target_duration_min,
        status=row.status,
        error_message=row.error_message,
        created_at=row.created_at,
        updated_at=row.updated_at,
        interview_plan_json=row.interview_plan_json,
    )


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
    """Return full status and generated InterviewBrief plan for a user-owned interview."""
    row = await get_owned_or_404(db, Interview, interview_id, user.user_id, "Interview")
    return serialize_interview_detail(row)


@router.delete("/{interview_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_interview(
    interview_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
) -> Response:
    """Delete a user-owned interview record."""
    row = await get_owned_or_404(db, Interview, interview_id, user.user_id, "Interview")
    await db.delete(row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
