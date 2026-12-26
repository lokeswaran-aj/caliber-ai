"""Real-PostgreSQL integration tests for Module 3 ORM models, FKs, timestamps, and JSONB."""

from __future__ import annotations

import asyncio

import pytest
from conftest import seed_test_user
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.config import ApiSettings
from caliber_api.models import (
    DocumentStatus,
    Interview,
    InterviewStatus,
    JobDescription,
    JobDescriptionSourceType,
    Resume,
    ResumeSourceType,
    better_auth_user_table,
)
from caliber_shared.schemas import (
    ExtractedJobDescription,
    ExtractedResume,
    InterviewBrief,
    InterviewTopic,
    ResumeBasics,
    ResumeExperience,
)


def test_api_settings_module3_defaults_and_emulator_slash_stripping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for env_key in ("REDIS_URL", "GCS_BUCKET_NAME", "STORAGE_EMULATOR_HOST"):
        monkeypatch.delenv(env_key, raising=False)

    settings = ApiSettings(
        _env_file=None,
        storage_emulator_host="http://127.0.0.1:4443/",
    )
    assert settings.gcs_bucket_name == "caliber-ai-local"
    assert settings.storage_emulator_host == "http://127.0.0.1:4443"
    assert settings.redis_url == "redis://127.0.0.1:6379/0"
    assert settings.max_pdf_upload_bytes == 10 * 1024 * 1024
    assert settings.max_active_jobs_per_user == 3

    blank_settings = ApiSettings(_env_file=None, storage_emulator_host="   ")
    assert blank_settings.storage_emulator_host is None


def test_api_settings_module4_livekit_and_internal_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for env_key in (
        "LIVEKIT_URL",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "LIVEKIT_AGENT_NAME",
        "LIVEKIT_AGENT_DEPLOYMENT",
        "INTERNAL_API_SECRET",
        "RECONNECT_GRACE_SECONDS",
    ):
        monkeypatch.delenv(env_key, raising=False)

    settings = ApiSettings(_env_file=None)
    assert settings.livekit_url is None
    assert settings.livekit_api_key is None
    assert settings.livekit_api_secret is None
    assert settings.livekit_agent_name == "caliber-interviewer"
    assert settings.livekit_agent_deployment == ""
    assert settings.internal_api_secret is None
    assert settings.reconnect_grace_seconds == 60

    configured = ApiSettings(
        _env_file=None,
        livekit_url="wss://demo.livekit.cloud/",
        livekit_agent_deployment="local",
        reconnect_grace_seconds=45,
    )
    assert configured.livekit_url == "wss://demo.livekit.cloud"
    assert configured.livekit_agent_deployment == "local"
    assert configured.reconnect_grace_seconds == 45


async def test_models_jsonb_roundtrip_and_updated_at_advances(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    resume_schema = ExtractedResume(
        basics=ResumeBasics(full_name="Aarav Mehta", location="Bengaluru"),
        experience=[
            ResumeExperience(
                company="Sarvam AI",
                role="Full-Stack Engineer",
                start_date="Jan 2024",
                end_date="Present",
                highlights=["Built async voice intake workers."],
            )
        ],
    )
    jd_schema = ExtractedJobDescription(
        role_title="Senior Full-Stack Engineer",
        company_name="Caliber Labs",
        required_skills=["Python", "FastAPI", "TypeScript"],
    )
    brief_schema = InterviewBrief(
        brief_id="brief-pg-1",
        candidate_name="Aarav Mehta",
        role_title="Senior Full-Stack Engineer",
        company_context="Caliber Labs builds AI voice assessment tools.",
        candidate_summary="Full-stack engineer experienced in FastAPI and Next.js.",
        target_duration_min=20,
        keyterms=["FastAPI", "PostgreSQL", "ARQ"],
        topics=[
            InterviewTopic(
                id="async-workers",
                category="jd_technical",
                title="Async Job Workers",
                opening_question="How do you prevent stuck background jobs?",
                key_concepts_to_probe=["timeouts", "idempotent retries"],
                nudge_hints=["What happens if a worker crashes mid-job?"],
                target_minutes=6,
            )
        ],
    )

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "user-roundtrip")
        resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            original_filename="aarav.pdf",
            gcs_key=f"resumes/{user_id}/doc.pdf",
            file_size_bytes=4096,
            status=DocumentStatus.QUEUED.value,
        )
        jd = JobDescription(
            user_id=user_id,
            source_type=JobDescriptionSourceType.TEXT.value,
            raw_text="Senior Full-Stack Engineer building Python and Next.js apps.",
            status=DocumentStatus.READY.value,
            extracted_json=jd_schema.model_dump(mode="json"),
        )
        session.add_all([resume, jd])
        await session.commit()

        initial_updated_at = resume.updated_at
        resume_id = resume.id
        jd_id = jd.id

    await asyncio.sleep(0.02)

    async with pg_session_factory() as session:
        loaded_resume = await session.get(Resume, resume_id)
        assert loaded_resume is not None
        loaded_resume.status = DocumentStatus.READY.value
        loaded_resume.extracted_json = resume_schema.model_dump(mode="json")

        interview = Interview(
            user_id="user-roundtrip",
            resume_id=resume_id,
            job_description_id=jd_id,
            role_title="Senior Full-Stack Engineer",
            company_name="Caliber Labs",
            target_duration_min=20,
            status=InterviewStatus.READY.value,
            interview_plan_json=brief_schema.model_dump(mode="json"),
        )
        session.add(interview)
        await session.commit()
        interview_id = interview.id

    async with pg_session_factory() as session:
        refetched_resume = await session.get(Resume, resume_id)
        refetched_jd = await session.get(JobDescription, jd_id)
        refetched_interview = await session.get(Interview, interview_id)

        assert refetched_resume is not None
        assert refetched_jd is not None
        assert refetched_interview is not None

        assert refetched_resume.updated_at > initial_updated_at
        assert ExtractedResume.model_validate(refetched_resume.extracted_json) == resume_schema
        assert ExtractedJobDescription.model_validate(refetched_jd.extracted_json) == jd_schema
        assert (
            InterviewBrief.model_validate(refetched_interview.interview_plan_json) == brief_schema
        )


async def test_fk_on_delete_set_null_and_cascade(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with pg_session_factory() as session:
        user_a = await seed_test_user(session, "user-a")
        user_b = await seed_test_user(session, "user-b")

        resume_a = Resume(
            user_id=user_a,
            source_type=ResumeSourceType.DEMO.value,
            demo_preset_id="fullstack_ai",
            status=DocumentStatus.READY.value,
        )
        jd_a = JobDescription(
            user_id=user_a,
            source_type=JobDescriptionSourceType.DEMO.value,
            demo_preset_id="fullstack_ai",
            status=DocumentStatus.READY.value,
        )
        resume_b = Resume(
            user_id=user_b,
            source_type=ResumeSourceType.DEMO.value,
            demo_preset_id="backend_swe",
            status=DocumentStatus.READY.value,
        )
        session.add_all([resume_a, jd_a, resume_b])
        await session.flush()

        interview_a = Interview(
            user_id=user_a,
            resume_id=resume_a.id,
            job_description_id=jd_a.id,
            role_title="Full-Stack + AI Engineer",
            company_name="Sarvam AI",
            status=InterviewStatus.READY.value,
        )
        session.add(interview_a)
        await session.commit()

        resume_a_id = resume_a.id
        jd_a_id = jd_a.id
        interview_a_id = interview_a.id
        resume_b_id = resume_b.id

    # Deleting resume_a and jd_a must SET NULL on interview_a without deleting it.
    async with pg_session_factory() as session:
        await session.execute(delete(Resume).where(Resume.id == resume_a_id))
        await session.execute(delete(JobDescription).where(JobDescription.id == jd_a_id))
        await session.commit()

    async with pg_session_factory() as session:
        kept_interview = await session.get(Interview, interview_a_id)
        assert kept_interview is not None
        assert kept_interview.resume_id is None
        assert kept_interview.job_description_id is None

    # Deleting user_a must CASCADE delete user_a's interview while keeping user_b's resume.
    async with pg_session_factory() as session:
        await session.execute(
            delete(better_auth_user_table).where(better_auth_user_table.c.id == "user-a")
        )
        await session.commit()

    async with pg_session_factory() as session:
        assert await session.get(Interview, interview_a_id) is None
        remaining = (await session.execute(select(Resume.id))).scalars().all()
        assert remaining == [resume_b_id]


async def test_fk_rejects_unknown_user_id(pg_session: AsyncSession) -> None:
    pg_session.add(
        Resume(
            user_id="nonexistent-user",
            source_type=ResumeSourceType.PDF.value,
            status=DocumentStatus.QUEUED.value,
        )
    )
    with pytest.raises(IntegrityError):
        await pg_session.commit()
    await pg_session.rollback()


async def test_interview_room_fields_persistence_and_room_name_uniqueness(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    from datetime import UTC, datetime

    assert InterviewStatus.IN_PROGRESS.value == "in_progress"
    assert InterviewStatus.COMPLETED.value == "completed"

    consent_at = datetime(2026, 12, 26, 5, 0, tzinfo=UTC)
    started_at = datetime(2026, 12, 26, 5, 1, tzinfo=UTC)
    ended_at = datetime(2026, 12, 26, 5, 16, tzinfo=UTC)

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "user-room-fields")
        iv_null_a = Interview(
            user_id=user_id,
            role_title="Backend Engineer",
            status=InterviewStatus.READY.value,
        )
        iv_null_b = Interview(
            user_id=user_id,
            role_title="Frontend Engineer",
            status=InterviewStatus.READY.value,
        )
        iv_active = Interview(
            user_id=user_id,
            role_title="Full-Stack Engineer",
            status=InterviewStatus.COMPLETED.value,
            livekit_room_name="interview-unique-room-1",
            agent_job_id="AJ_123:nonce-abc",
            started_at=started_at,
            ended_at=ended_at,
            recording_consent_accepted_at=consent_at,
            recording_consent_version="v1",
        )
        session.add_all([iv_null_a, iv_null_b, iv_active])
        await session.commit()
        active_id = iv_active.id

    async with pg_session_factory() as session:
        loaded = await session.get(Interview, active_id)
        assert loaded is not None
        assert loaded.livekit_room_name == "interview-unique-room-1"
        assert loaded.agent_job_id == "AJ_123:nonce-abc"
        assert loaded.started_at == started_at
        assert loaded.ended_at == ended_at
        assert loaded.recording_consent_accepted_at == consent_at
        assert loaded.recording_consent_version == "v1"

        # Duplicate non-null livekit_room_name must be rejected by Postgres UNIQUE constraint.
        dup = Interview(
            user_id="user-room-fields",
            role_title="Duplicate Room",
            status=InterviewStatus.IN_PROGRESS.value,
            livekit_room_name="interview-unique-room-1",
        )
        session.add(dup)
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()
