"""Authenticated REST endpoints for idempotent Demo Quick-Fill presets."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from caliber_api.auth import CurrentUserDep
from caliber_api.db import DbSessionDep
from caliber_api.errors import APIError
from caliber_api.models import (
    DocumentStatus,
    JobDescription,
    JobDescriptionSourceType,
    Resume,
    ResumeSourceType,
    utcnow,
)
from caliber_api.routes.intake_helpers import commit_for_user, handle_user_integrity_error
from caliber_api.routes.job_descriptions import JobDescriptionDetailResponse, serialize_jd_detail
from caliber_api.routes.resumes import ResumeDetailResponse, serialize_resume_detail
from caliber_api.services import get_demo_preset, list_demo_presets

router = APIRouter(prefix="/api/demo/presets", tags=["demo"])


class DemoPresetSummaryResponse(BaseModel):
    """Metadata describing a quick-fill demo preset."""

    preset_id: str
    label: str
    role_title: str
    company_name: str
    description: str


class DemoPresetListResponse(BaseModel):
    """Collection envelope for available demo presets."""

    items: list[DemoPresetSummaryResponse]


class ApplyDemoPresetResponse(BaseModel):
    """Ready Resume + JobDescription pair returned when applying a demo preset."""

    preset_id: str
    resume: ResumeDetailResponse
    job_description: JobDescriptionDetailResponse


@router.get("", response_model=DemoPresetListResponse)
async def get_demo_presets(_user: CurrentUserDep) -> DemoPresetListResponse:
    """List available demo quick-fill presets."""
    items = [
        DemoPresetSummaryResponse(
            preset_id=p.preset_id,
            label=p.label,
            role_title=p.role_title,
            company_name=p.company_name,
            description=p.description,
        )
        for p in list_demo_presets()
    ]
    return DemoPresetListResponse(items=items)


@router.post("/{preset_id}", response_model=ApplyDemoPresetResponse)
async def apply_demo_preset(
    preset_id: str,
    response: Response,
    user: CurrentUserDep,
    db: DbSessionDep,
) -> ApplyDemoPresetResponse:
    """Idempotently fetch or create ready demo Resume + JobDescription records for this user."""
    preset = get_demo_preset(preset_id)
    if preset is None:
        raise APIError(
            status_code=404,
            code="NOT_FOUND",
            message=f"Demo preset '{preset_id}' not found.",
        )

    now = utcnow()
    resume_payload = preset.resume.model_dump(mode="json")
    jd_payload = preset.job_description.model_dump(mode="json")

    resume_stmt = (
        pg_insert(Resume)
        .values(
            id=uuid4(),
            user_id=user.user_id,
            source_type=ResumeSourceType.DEMO.value,
            demo_preset_id=preset.preset_id,
            status=DocumentStatus.READY.value,
            extracted_json=resume_payload,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(
            index_elements=["user_id", "demo_preset_id"],
            index_where=text("demo_preset_id IS NOT NULL"),
        )
        .returning(Resume.id)
    )
    jd_stmt = (
        pg_insert(JobDescription)
        .values(
            id=uuid4(),
            user_id=user.user_id,
            source_type=JobDescriptionSourceType.DEMO.value,
            demo_preset_id=preset.preset_id,
            source_url=preset.source_url,
            raw_text=preset.raw_text,
            status=DocumentStatus.READY.value,
            extracted_json=jd_payload,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(
            index_elements=["user_id", "demo_preset_id"],
            index_where=text("demo_preset_id IS NOT NULL"),
        )
        .returning(JobDescription.id)
    )

    try:
        inserted_resume_id = (await db.execute(resume_stmt)).scalar_one_or_none()
        inserted_jd_id = (await db.execute(jd_stmt)).scalar_one_or_none()
        await commit_for_user(db)
    except IntegrityError as exc:
        await handle_user_integrity_error(db, exc)
    except APIError:
        raise
    except Exception:
        await db.rollback()
        raise

    resume_row = await db.scalar(
        select(Resume)
        .where(
            Resume.user_id == user.user_id,
            Resume.demo_preset_id == preset.preset_id,
        )
        .limit(1)
    )
    jd_row = await db.scalar(
        select(JobDescription)
        .where(
            JobDescription.user_id == user.user_id,
            JobDescription.demo_preset_id == preset.preset_id,
        )
        .limit(1)
    )

    if resume_row is None or jd_row is None:
        raise APIError(
            status_code=500,
            code="INTERNAL_SERVER_ERROR",
            message="Failed to load demo preset records.",
        )

    # Refresh existing demo rows in place if preset definitions were updated.
    needs_refresh = False
    if resume_row.extracted_json != resume_payload:
        resume_row.extracted_json = resume_payload
        resume_row.status = DocumentStatus.READY.value
        resume_row.updated_at = now
        needs_refresh = True
    if (
        jd_row.extracted_json != jd_payload
        or jd_row.source_url != preset.source_url
        or jd_row.raw_text != preset.raw_text
    ):
        jd_row.extracted_json = jd_payload
        jd_row.source_url = preset.source_url
        jd_row.raw_text = preset.raw_text
        jd_row.status = DocumentStatus.READY.value
        jd_row.updated_at = now
        needs_refresh = True
    if needs_refresh:
        await commit_for_user(db)

    created = inserted_resume_id is not None or inserted_jd_id is not None
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK

    return ApplyDemoPresetResponse(
        preset_id=preset.preset_id,
        resume=serialize_resume_detail(resume_row),
        job_description=serialize_jd_detail(jd_row),
    )
