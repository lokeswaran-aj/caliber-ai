"""Authenticated REST endpoints for Job Description intake (URL, PDF, pasted text)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select

from caliber_api.auth import CurrentUserDep
from caliber_api.db import DbSessionDep
from caliber_api.errors import APIError
from caliber_api.models import DocumentStatus, JobDescription, JobDescriptionSourceType
from caliber_api.queue import JobQueueDep
from caliber_api.routes.intake_helpers import (
    DEFAULT_CONSENT_VERSION,
    StorageDep,
    commit_for_user,
    delete_row_gcs_first,
    enforce_active_job_limit,
    enqueue_or_fail_row,
    get_owned_or_404,
    read_pdf_upload,
    resolve_consent,
    upload_pdf_and_commit_row,
)
from caliber_api.services import build_document_gcs_key, validate_jd_url
from caliber_shared.schemas.common import strip_unsafe_text

router = APIRouter(prefix="/api/job-descriptions", tags=["job-descriptions"])

MIN_JD_TEXT_CHARS = 50
MAX_JD_TEXT_CHARS = 40_000


class CreateJobDescriptionRequest(BaseModel):
    """JSON payload for creating a job description from a public URL or pasted text."""

    source_type: Literal["url", "text"]
    source_url: str | None = None
    raw_text: str | None = None
    consent_accepted: bool = True
    consent_version: str | None = None


class JobDescriptionSummaryResponse(BaseModel):
    """Lightweight JD representation returned by list endpoints (omits raw_text & JSON)."""

    id: UUID
    source_type: str
    demo_preset_id: str | None = None
    source_url: str | None = None
    original_filename: str | None = None
    file_size_bytes: int | None = None
    status: str
    error_message: str | None = None
    role_title: str | None = None
    company_name: str | None = None
    created_at: datetime
    updated_at: datetime


class JobDescriptionDetailResponse(JobDescriptionSummaryResponse):
    """Full JD detail returned by GET /api/job-descriptions/{id} and POST responses."""

    extracted_json: dict[str, Any] | None = None


class JobDescriptionListResponse(BaseModel):
    """Collection envelope for user job descriptions."""

    items: list[JobDescriptionSummaryResponse]


def _extract_jd_meta(extracted_json: dict[str, Any] | None) -> tuple[str | None, str | None]:
    if not isinstance(extracted_json, dict):
        return None, None
    role_title = extracted_json.get("role_title")
    company_name = extracted_json.get("company_name")
    return (
        role_title if isinstance(role_title, str) and role_title.strip() else None,
        company_name if isinstance(company_name, str) and company_name.strip() else None,
    )


def serialize_jd_detail(row: JobDescription) -> JobDescriptionDetailResponse:
    """Serialize a JobDescription ORM instance into a full detail DTO."""
    role_title, company_name = _extract_jd_meta(row.extracted_json)
    return JobDescriptionDetailResponse(
        id=row.id,
        source_type=row.source_type,
        demo_preset_id=row.demo_preset_id,
        source_url=row.source_url,
        original_filename=row.original_filename,
        file_size_bytes=row.file_size_bytes,
        status=row.status,
        error_message=row.error_message,
        role_title=role_title,
        company_name=company_name,
        created_at=row.created_at,
        updated_at=row.updated_at,
        extracted_json=row.extracted_json,
    )


@router.post("", response_model=JobDescriptionDetailResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_job_description(
    payload: CreateJobDescriptionRequest,
    user: CurrentUserDep,
    db: DbSessionDep,
    job_queue: JobQueueDep,
) -> JobDescriptionDetailResponse:
    """Validate a JD URL or pasted text, commit a queued row, and enqueue extraction."""
    source_url: str | None = None
    raw_text: str | None = None

    if payload.source_type == JobDescriptionSourceType.URL.value:
        # Raises APIError(422, code="UNSUPPORTED_URL" | "INVALID_URL") directly so LinkedIn
        # guidance is never flattened by Pydantic validation error formatting.
        source_url = validate_jd_url(payload.source_url or "")
    else:
        cleaned_text = strip_unsafe_text(payload.raw_text or "").strip()
        if len(cleaned_text) < MIN_JD_TEXT_CHARS:
            raise APIError(
                status_code=422,
                code="INVALID_TEXT",
                message=(
                    f"Job description text must be at least {MIN_JD_TEXT_CHARS} characters long."
                ),
            )
        if len(cleaned_text) > MAX_JD_TEXT_CHARS:
            raise APIError(
                status_code=422,
                code="INVALID_TEXT",
                message=(
                    f"Job description text must be {MAX_JD_TEXT_CHARS:,} characters or fewer."
                ),
            )
        raw_text = cleaned_text

    consent_at, resolved_version = resolve_consent(
        consent_accepted=payload.consent_accepted,
        consent_version=payload.consent_version,
    )

    await enforce_active_job_limit(db, user.user_id, lock=True)

    jd_id = uuid4()
    row = JobDescription(
        id=jd_id,
        user_id=user.user_id,
        source_type=payload.source_type,
        source_url=source_url,
        raw_text=raw_text,
        status=DocumentStatus.QUEUED.value,
        consent_accepted_at=consent_at,
        consent_version=resolved_version,
    )
    db.add(row)
    await commit_for_user(db)

    await enqueue_or_fail_row(
        session=db,
        model_cls=JobDescription,
        row_id=jd_id,
        enqueue_fn=job_queue.enqueue_extract_job_description,
    )
    return serialize_jd_detail(row)


@router.post(
    "/upload",
    response_model=JobDescriptionDetailResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_job_description_pdf(
    file: Annotated[UploadFile, File(...)],
    user: CurrentUserDep,
    db: DbSessionDep,
    storage: StorageDep,
    job_queue: JobQueueDep,
    consent_accepted: Annotated[bool, Form()] = True,
    consent_version: Annotated[str, Form()] = DEFAULT_CONSENT_VERSION,
) -> JobDescriptionDetailResponse:
    """Validate and store a JD PDF permanently in GCS, commit queued row, and enqueue extraction."""
    consent_at, resolved_version = resolve_consent(
        consent_accepted=consent_accepted,
        consent_version=consent_version,
    )
    pdf = await read_pdf_upload(file)

    jd_id = uuid4()
    gcs_key = build_document_gcs_key("job-descriptions", user.user_id, jd_id)
    row = JobDescription(
        id=jd_id,
        user_id=user.user_id,
        source_type=JobDescriptionSourceType.PDF.value,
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
        model_cls=JobDescription,
        row_id=jd_id,
        enqueue_fn=job_queue.enqueue_extract_job_description,
    )
    return serialize_jd_detail(row)


@router.get("", response_model=JobDescriptionListResponse)
async def list_job_descriptions(
    user: CurrentUserDep,
    db: DbSessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> JobDescriptionListResponse:
    """List lightweight summaries of the signed-in user's job descriptions (newest first)."""
    stmt = (
        select(
            JobDescription.id,
            JobDescription.source_type,
            JobDescription.demo_preset_id,
            JobDescription.source_url,
            JobDescription.original_filename,
            JobDescription.file_size_bytes,
            JobDescription.status,
            JobDescription.error_message,
            JobDescription.extracted_json["role_title"].astext.label("role_title"),
            JobDescription.extracted_json["company_name"].astext.label("company_name"),
            JobDescription.created_at,
            JobDescription.updated_at,
        )
        .where(JobDescription.user_id == user.user_id)
        .order_by(JobDescription.created_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    items = [
        JobDescriptionSummaryResponse(
            id=r.id,
            source_type=r.source_type,
            demo_preset_id=r.demo_preset_id,
            source_url=r.source_url,
            original_filename=r.original_filename,
            file_size_bytes=r.file_size_bytes,
            status=r.status,
            error_message=r.error_message,
            role_title=r.role_title or None,
            company_name=r.company_name or None,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]
    return JobDescriptionListResponse(items=items)


@router.get("/{jd_id}", response_model=JobDescriptionDetailResponse)
async def get_job_description(
    jd_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
) -> JobDescriptionDetailResponse:
    """Return full status and extracted JSON for a user-owned job description."""
    row = await get_owned_or_404(db, JobDescription, jd_id, user.user_id, "Job description")
    return serialize_jd_detail(row)


@router.delete("/{jd_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_job_description(
    jd_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
    storage: StorageDep,
) -> Response:
    """Delete a user-owned job description (deleting any stored GCS PDF object first)."""
    row = await get_owned_or_404(db, JobDescription, jd_id, user.user_id, "Job description")
    await delete_row_gcs_first(session=db, storage=storage, row=row, gcs_key=row.gcs_key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
