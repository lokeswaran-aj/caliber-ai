"""Authenticated REST endpoints for idempotent Demo Quick-Fill presets."""

from __future__ import annotations

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import select

from caliber_api.auth import CurrentUserDep
from caliber_api.db import DbSessionDep
from caliber_api.errors import APIError
from caliber_api.models import (
    DocumentStatus,
    JobDescription,
    JobDescriptionSourceType,
    Resume,
    ResumeSourceType,
)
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

    existing_resume = await db.scalar(
        select(Resume)
        .where(
            Resume.user_id == user.user_id,
            Resume.source_type == ResumeSourceType.DEMO.value,
            Resume.demo_preset_id == preset.preset_id,
            Resume.status == DocumentStatus.READY.value,
        )
        .order_by(Resume.created_at.desc())
        .limit(1)
    )
    existing_jd = await db.scalar(
        select(JobDescription)
        .where(
            JobDescription.user_id == user.user_id,
            JobDescription.source_type == JobDescriptionSourceType.DEMO.value,
            JobDescription.demo_preset_id == preset.preset_id,
            JobDescription.status == DocumentStatus.READY.value,
        )
        .order_by(JobDescription.created_at.desc())
        .limit(1)
    )

    created = False
    resume_row = existing_resume
    if resume_row is None:
        resume_row = Resume(
            user_id=user.user_id,
            source_type=ResumeSourceType.DEMO.value,
            demo_preset_id=preset.preset_id,
            status=DocumentStatus.READY.value,
            extracted_json=preset.resume.model_dump(mode="json"),
        )
        db.add(resume_row)
        created = True

    jd_row = existing_jd
    if jd_row is None:
        jd_row = JobDescription(
            user_id=user.user_id,
            source_type=JobDescriptionSourceType.DEMO.value,
            demo_preset_id=preset.preset_id,
            status=DocumentStatus.READY.value,
            extracted_json=preset.job_description.model_dump(mode="json"),
        )
        db.add(jd_row)
        created = True

    if created:
        await db.commit()
        response.status_code = status.HTTP_201_CREATED
    else:
        response.status_code = status.HTTP_200_OK

    return ApplyDemoPresetResponse(
        preset_id=preset.preset_id,
        resume=serialize_resume_detail(resume_row),
        job_description=serialize_jd_detail(jd_row),
    )
