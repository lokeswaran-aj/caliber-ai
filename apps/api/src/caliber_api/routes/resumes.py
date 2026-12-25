"""Authenticated REST endpoints for candidate Resume intake and status polling."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select

from caliber_api.auth import CurrentUserDep
from caliber_api.db import DbSessionDep
from caliber_api.models import DocumentStatus, Resume, ResumeSourceType
from caliber_api.queue import JobQueueDep
from caliber_api.routes.intake_helpers import (
    DEFAULT_CONSENT_VERSION,
    StorageDep,
    delete_row_gcs_first,
    enqueue_or_fail_row,
    get_owned_or_404,
    read_pdf_upload,
    resolve_consent,
    upload_pdf_and_commit_row,
)
from caliber_api.services import build_document_gcs_key

router = APIRouter(prefix="/api/resumes", tags=["resumes"])


class ResumeSummaryResponse(BaseModel):
    """Lightweight resume representation returned by list endpoints (omits extracted_json)."""

    id: UUID
    source_type: str
    demo_preset_id: str | None = None
    original_filename: str | None = None
    file_size_bytes: int | None = None
    status: str
    error_message: str | None = None
    candidate_name: str | None = None
    headline: str | None = None
    created_at: datetime
    updated_at: datetime


class ResumeDetailResponse(ResumeSummaryResponse):
    """Full resume detail returned by GET /api/resumes/{id} and POST responses."""

    extracted_json: dict[str, Any] | None = None


class ResumeListResponse(BaseModel):
    """Collection envelope for user resumes."""

    items: list[ResumeSummaryResponse]


def _extract_resume_basics_meta(
    extracted_json: dict[str, Any] | None,
) -> tuple[str | None, str | None]:
    if not isinstance(extracted_json, dict):
        return None, None
    basics = extracted_json.get("basics")
    if not isinstance(basics, dict):
        return None, None
    full_name = basics.get("full_name")
    headline = basics.get("headline")
    return (
        full_name if isinstance(full_name, str) and full_name.strip() else None,
        headline if isinstance(headline, str) and headline.strip() else None,
    )


def serialize_resume_detail(row: Resume) -> ResumeDetailResponse:
    """Serialize a Resume ORM instance into a full detail DTO."""
    candidate_name, headline = _extract_resume_basics_meta(row.extracted_json)
    return ResumeDetailResponse(
        id=row.id,
        source_type=row.source_type,
        demo_preset_id=row.demo_preset_id,
        original_filename=row.original_filename,
        file_size_bytes=row.file_size_bytes,
        status=row.status,
        error_message=row.error_message,
        candidate_name=candidate_name,
        headline=headline,
        created_at=row.created_at,
        updated_at=row.updated_at,
        extracted_json=row.extracted_json,
    )


@router.post("", response_model=ResumeDetailResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_resume(
    file: Annotated[UploadFile, File(...)],
    user: CurrentUserDep,
    db: DbSessionDep,
    storage: StorageDep,
    job_queue: JobQueueDep,
    consent_accepted: Annotated[bool, Form()] = True,
    consent_version: Annotated[str, Form()] = DEFAULT_CONSENT_VERSION,
) -> ResumeDetailResponse:
    """Validate and store a Resume PDF, commit a queued row, and enqueue Sarvam extraction."""
    consent_at, resolved_version = resolve_consent(
        consent_accepted=consent_accepted,
        consent_version=consent_version,
    )
    pdf = await read_pdf_upload(file)

    resume_id = uuid4()
    gcs_key = build_document_gcs_key("resumes", user.user_id, resume_id)
    row = Resume(
        id=resume_id,
        user_id=user.user_id,
        source_type=ResumeSourceType.PDF.value,
        original_filename=pdf.filename,
        gcs_key=gcs_key,
        file_size_bytes=pdf.size_bytes,
        status=DocumentStatus.QUEUED.value,
        consent_accepted_at=consent_at,
        consent_version=resolved_version,
    )
    await upload_pdf_and_commit_row(
        session=db,
        storage=storage,
        row=row,
        gcs_key=gcs_key,
        pdf=pdf,
    )
    await enqueue_or_fail_row(
        session=db,
        model_cls=Resume,
        row_id=resume_id,
        enqueue_fn=job_queue.enqueue_extract_resume,
    )
    return serialize_resume_detail(row)


@router.get("", response_model=ResumeListResponse)
async def list_resumes(
    user: CurrentUserDep,
    db: DbSessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ResumeListResponse:
    """List lightweight summaries of the signed-in user's resumes (newest first)."""
    stmt = (
        select(
            Resume.id,
            Resume.source_type,
            Resume.demo_preset_id,
            Resume.original_filename,
            Resume.file_size_bytes,
            Resume.status,
            Resume.error_message,
            Resume.extracted_json["basics"]["full_name"].astext.label("candidate_name"),
            Resume.extracted_json["basics"]["headline"].astext.label("headline"),
            Resume.created_at,
            Resume.updated_at,
        )
        .where(Resume.user_id == user.user_id)
        .order_by(Resume.created_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    items = [
        ResumeSummaryResponse(
            id=r.id,
            source_type=r.source_type,
            demo_preset_id=r.demo_preset_id,
            original_filename=r.original_filename,
            file_size_bytes=r.file_size_bytes,
            status=r.status,
            error_message=r.error_message,
            candidate_name=r.candidate_name or None,
            headline=r.headline or None,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]
    return ResumeListResponse(items=items)


@router.get("/{resume_id}", response_model=ResumeDetailResponse)
async def get_resume(
    resume_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
) -> ResumeDetailResponse:
    """Return full status and extracted JSON for a user-owned resume."""
    row = await get_owned_or_404(db, Resume, resume_id, user.user_id, "Resume")
    return serialize_resume_detail(row)


@router.delete("/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_resume(
    resume_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
    storage: StorageDep,
) -> Response:
    """Delete a user-owned resume (deleting the GCS PDF object first)."""
    row = await get_owned_or_404(db, Resume, resume_id, user.user_id, "Resume")
    await delete_row_gcs_first(session=db, storage=storage, row=row, gcs_key=row.gcs_key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
