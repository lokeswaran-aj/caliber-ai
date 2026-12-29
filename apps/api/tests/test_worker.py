"""Real-PostgreSQL tests for ARQ JobQueue, worker jobs, retries, timeouts, and stale sweeper."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from arq import Retry
from conftest import seed_test_user
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import delete
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.models import (
    DocumentStatus,
    Interview,
    InterviewStatus,
    JobDescription,
    JobDescriptionSourceType,
    Resume,
    ResumeSourceType,
    utcnow,
)
from caliber_api.queue import (
    EXTRACT_JD_JOB_NAME,
    EXTRACT_RESUME_JOB_NAME,
    GENERATE_PLAN_JOB_NAME,
    JobQueue,
    QueueUnavailableError,
)
from caliber_api.services import (
    NonRetryableExtractionError,
    TransientExtractionError,
    get_demo_preset,
)
from caliber_api.worker import (
    JOB_MAX_TRIES,
    JOB_TIMEOUT_SECONDS,
    STALE_JOB_ERROR_MESSAGE,
    WorkerSettings,
    evaluate_interview_job,
    extract_job_description_job,
    extract_resume_job,
    generate_debrief_audio_job,
    generate_interview_plan_job,
    reap_stale_jobs,
)
from caliber_shared.schemas import (
    ExtractedJobDescription,
    ExtractedResume,
    InterviewBrief,
    InterviewPlanDraft,
    InterviewTopicDraft,
)


def _make_worker_ctx(
    pg_session_factory: async_sessionmaker[AsyncSession],
    *,
    job_try: int = 1,
    max_tries: int = 2,
    job_deadline_sec: float = 5.0,
) -> dict[str, object]:
    storage = MagicMock()
    storage.download_bytes = AsyncMock(return_value=b"%PDF-1.4\n...")

    extractor = MagicMock()
    extractor.extract_pdf_to_model = AsyncMock()
    extractor.extract_text_to_model = AsyncMock()

    scraper = MagicMock()
    scraper.scrape_jd_markdown = AsyncMock()

    return {
        "session_factory": pg_session_factory,
        "storage": storage,
        "sarvam_extractor": extractor,
        "firecrawl_scraper": scraper,
        "job_try": job_try,
        "max_tries": max_tries,
        "job_deadline_sec": job_deadline_sec,
    }


# ---------------------------------------------------------------------------
# JobQueue & WorkerSettings contracts
# ---------------------------------------------------------------------------


async def test_job_queue_enqueues_with_deterministic_ids_and_maps_redis_errors() -> None:
    mock_pool = MagicMock()
    mock_pool.enqueue_job = AsyncMock(
        side_effect=lambda _name, *_args, _job_id: SimpleNamespace(job_id=_job_id)
    )
    mock_pool.aclose = AsyncMock()

    queue = JobQueue("redis://127.0.0.1:6379/0", pool=mock_pool)
    r_id, jd_id, iv_id = uuid4(), uuid4(), uuid4()

    assert await queue.enqueue_extract_resume(r_id) == f"extract-resume:{r_id}"
    assert await queue.enqueue_extract_job_description(jd_id) == f"extract-jd:{jd_id}"
    assert await queue.enqueue_generate_interview_plan(iv_id) == f"generate-plan:{iv_id}"

    assert mock_pool.enqueue_job.call_args_list[0].args == (EXTRACT_RESUME_JOB_NAME, str(r_id))
    assert mock_pool.enqueue_job.call_args_list[1].args == (EXTRACT_JD_JOB_NAME, str(jd_id))
    assert mock_pool.enqueue_job.call_args_list[2].args == (GENERATE_PLAN_JOB_NAME, str(iv_id))

    # Redis error raises QueueUnavailableError and resets the pool cleanly.
    mock_pool.enqueue_job.side_effect = RedisConnectionError("redis down")
    with pytest.raises(QueueUnavailableError):
        await queue.enqueue_extract_resume(r_id)
    mock_pool.aclose.assert_awaited_once()


def test_worker_settings_hardening_defaults() -> None:
    assert WorkerSettings.keep_result == 0
    assert WorkerSettings.job_timeout == JOB_TIMEOUT_SECONDS == 180
    assert WorkerSettings.max_tries == JOB_MAX_TRIES == 2
    assert WorkerSettings.functions == [
        extract_resume_job,
        extract_job_description_job,
        generate_interview_plan_job,
        evaluate_interview_job,
        generate_debrief_audio_job,
    ]
    assert len(WorkerSettings.cron_jobs) == 1


# ---------------------------------------------------------------------------
# extract_resume_job: happy path, retry/reclaim, timeout, mid-job delete
# ---------------------------------------------------------------------------


async def test_extract_resume_job_happy_path(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    preset = get_demo_preset("fullstack_ai")
    assert preset is not None

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "worker-u1")
        resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            original_filename="aarav.pdf",
            gcs_key=f"resumes/{user_id}/r1.pdf",
            file_size_bytes=2048,
            status=DocumentStatus.QUEUED.value,
        )
        session.add(resume)
        await session.commit()
        resume_id = resume.id

    ctx = _make_worker_ctx(pg_session_factory)
    ctx["sarvam_extractor"].extract_pdf_to_model.return_value = preset.resume  # type: ignore[attr-defined]

    await extract_resume_job(ctx, str(resume_id))

    async with pg_session_factory() as session:
        updated = await session.get(Resume, resume_id)
        assert updated is not None
        assert updated.status == DocumentStatus.READY.value
        assert updated.error_message is None
        assert ExtractedResume.model_validate(updated.extracted_json) == preset.resume


async def test_extract_resume_job_retries_transient_then_fails_on_final_try(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "worker-u2")
        resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            original_filename="r.pdf",
            gcs_key=f"resumes/{user_id}/r2.pdf",
            status=DocumentStatus.QUEUED.value,
        )
        session.add(resume)
        await session.commit()
        resume_id = resume.id

    # Try 1: transient error raises Retry and leaves row in 'processing' for reclaim.
    ctx_try1 = _make_worker_ctx(pg_session_factory, job_try=1, max_tries=2)
    ctx_try1["sarvam_extractor"].extract_pdf_to_model.side_effect = TransientExtractionError(  # type: ignore[attr-defined]
        "Sarvam AI is temporarily busy."
    )
    with pytest.raises(Retry):
        await extract_resume_job(ctx_try1, str(resume_id))

    async with pg_session_factory() as session:
        mid = await session.get(Resume, resume_id)
        assert mid is not None
        assert mid.status == DocumentStatus.PROCESSING.value

    # Try 2: reclaims 'processing' row and marks 'failed' when retries are exhausted.
    ctx_try2 = _make_worker_ctx(pg_session_factory, job_try=2, max_tries=2)
    ctx_try2["sarvam_extractor"].extract_pdf_to_model.side_effect = TransientExtractionError(  # type: ignore[attr-defined]
        "Sarvam AI is temporarily busy."
    )
    await extract_resume_job(ctx_try2, str(resume_id))

    async with pg_session_factory() as session:
        final = await session.get(Resume, resume_id)
        assert final is not None
        assert final.status == DocumentStatus.FAILED.value
        assert final.error_message == "Sarvam AI is temporarily busy."


async def test_extract_resume_job_timeout_and_mid_job_deletion(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    preset = get_demo_preset("fullstack_ai")
    assert preset is not None

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "worker-u3")
        slow_resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            gcs_key=f"resumes/{user_id}/slow.pdf",
            status=DocumentStatus.QUEUED.value,
        )
        deleted_resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            gcs_key=f"resumes/{user_id}/deleted.pdf",
            status=DocumentStatus.QUEUED.value,
        )
        session.add_all([slow_resume, deleted_resume])
        await session.commit()
        slow_id = slow_resume.id
        deleted_id = deleted_resume.id

    # 1. Internal asyncio.timeout marks row 'failed' cleanly on final try (never stuck).
    async def _hang(*_args: object, **_kwargs: object) -> ExtractedResume:
        await asyncio.sleep(1.0)
        return preset.resume

    ctx_timeout = _make_worker_ctx(
        pg_session_factory, job_try=2, max_tries=2, job_deadline_sec=0.05
    )
    ctx_timeout["sarvam_extractor"].extract_pdf_to_model.side_effect = _hang  # type: ignore[attr-defined]
    await extract_resume_job(ctx_timeout, str(slow_id))

    async with pg_session_factory() as session:
        row = await session.get(Resume, slow_id)
        assert row is not None
        assert row.status == DocumentStatus.FAILED.value
        assert row.error_message == STALE_JOB_ERROR_MESSAGE

    # 2. Deleting the row mid-job exits cleanly with zero StaleDataError.
    async def _delete_mid_job(*_args: object, **_kwargs: object) -> ExtractedResume:
        async with pg_session_factory() as inner:
            await inner.execute(delete(Resume).where(Resume.id == deleted_id))
            await inner.commit()
        return preset.resume

    ctx_delete = _make_worker_ctx(pg_session_factory)
    ctx_delete["sarvam_extractor"].extract_pdf_to_model.side_effect = _delete_mid_job  # type: ignore[attr-defined]
    await extract_resume_job(ctx_delete, str(deleted_id))

    async with pg_session_factory() as session:
        assert await session.get(Resume, deleted_id) is None


# ---------------------------------------------------------------------------
# extract_job_description_job: url, pdf, text, non-retryable
# ---------------------------------------------------------------------------


async def test_extract_job_description_job_all_three_modes_and_permanent_error(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    preset = get_demo_preset("backend_swe")
    assert preset is not None

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "worker-jd")
        jd_url = JobDescription(
            user_id=user_id,
            source_type=JobDescriptionSourceType.URL.value,
            source_url="https://jobs.ashbyhq.com/razorflow/backend",
            status=DocumentStatus.QUEUED.value,
        )
        jd_pdf = JobDescription(
            user_id=user_id,
            source_type=JobDescriptionSourceType.PDF.value,
            original_filename="jd.pdf",
            gcs_key=f"job-descriptions/{user_id}/jd.pdf",
            status=DocumentStatus.QUEUED.value,
        )
        jd_text = JobDescription(
            user_id=user_id,
            source_type=JobDescriptionSourceType.TEXT.value,
            raw_text="Hiring a Senior Backend Software Engineer with Python and PostgreSQL.",
            status=DocumentStatus.QUEUED.value,
        )
        jd_blocked = JobDescription(
            user_id=user_id,
            source_type=JobDescriptionSourceType.URL.value,
            source_url="https://blocked.example.com/job",
            status=DocumentStatus.QUEUED.value,
        )
        session.add_all([jd_url, jd_pdf, jd_text, jd_blocked])
        await session.commit()
        url_id, pdf_id, text_id, blocked_id = jd_url.id, jd_pdf.id, jd_text.id, jd_blocked.id

    ctx = _make_worker_ctx(pg_session_factory)
    ctx["firecrawl_scraper"].scrape_jd_markdown.return_value = "# Backend SWE\nPython PostgreSQL"  # type: ignore[attr-defined]
    ctx["sarvam_extractor"].extract_text_to_model.return_value = preset.job_description  # type: ignore[attr-defined]
    ctx["sarvam_extractor"].extract_pdf_to_model.return_value = preset.job_description  # type: ignore[attr-defined]

    await extract_job_description_job(ctx, str(url_id))
    await extract_job_description_job(ctx, str(pdf_id))
    await extract_job_description_job(ctx, str(text_id))

    # Non-retryable Firecrawl 403 marks 'failed' immediately on try 1 without raising Retry.
    ctx["firecrawl_scraper"].scrape_jd_markdown.side_effect = NonRetryableExtractionError(  # type: ignore[attr-defined]
        "This website blocked automated extraction."
    )
    await extract_job_description_job(ctx, str(blocked_id))

    async with pg_session_factory() as session:
        got_url = await session.get(JobDescription, url_id)
        got_pdf = await session.get(JobDescription, pdf_id)
        got_text = await session.get(JobDescription, text_id)
        got_blocked = await session.get(JobDescription, blocked_id)

        assert got_url is not None and got_url.status == DocumentStatus.READY.value
        assert got_url.raw_text == "# Backend SWE\nPython PostgreSQL"
        assert (
            ExtractedJobDescription.model_validate(got_url.extracted_json) == preset.job_description
        )
        assert got_pdf is not None and got_pdf.status == DocumentStatus.READY.value
        assert got_text is not None and got_text.status == DocumentStatus.READY.value
        assert got_blocked is not None and got_blocked.status == DocumentStatus.FAILED.value
        assert got_blocked.error_message == "This website blocked automated extraction."


# ---------------------------------------------------------------------------
# generate_interview_plan_job: happy path & deleted linked resume
# ---------------------------------------------------------------------------


async def test_generate_interview_plan_job_happy_path_and_deleted_resume(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    preset = get_demo_preset("fullstack_ai")
    assert preset is not None

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "worker-plan")
        resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.DEMO.value,
            status=DocumentStatus.READY.value,
            extracted_json=preset.resume.model_dump(mode="json"),
        )
        jd = JobDescription(
            user_id=user_id,
            source_type=JobDescriptionSourceType.DEMO.value,
            status=DocumentStatus.READY.value,
            extracted_json=preset.job_description.model_dump(mode="json"),
        )
        session.add_all([resume, jd])
        await session.flush()

        iv_ok = Interview(
            user_id=user_id,
            resume_id=resume.id,
            job_description_id=jd.id,
            role_title="Full-Stack + AI Engineer",
            company_name="Sarvam AI",
            target_duration_min=15,
            status=InterviewStatus.QUEUED.value,
        )
        iv_orphan = Interview(
            user_id=user_id,
            resume_id=None,  # simulates resume deleted while interview was queued
            job_description_id=jd.id,
            role_title="Full-Stack + AI Engineer",
            target_duration_min=15,
            status=InterviewStatus.QUEUED.value,
        )
        session.add_all([iv_ok, iv_orphan])
        await session.commit()
        ok_id, orphan_id = iv_ok.id, iv_orphan.id

    ctx = _make_worker_ctx(pg_session_factory)
    ctx["sarvam_extractor"].extract_text_to_model.return_value = InterviewPlanDraft(  # type: ignore[attr-defined]
        role_title="Full-Stack + AI Engineer",
        company_context="Sarvam AI builds voice & chat agents.",
        candidate_summary="Full-stack engineer with LiveKit & FastAPI experience.",
        keyterms=["LiveKit", "FastAPI", "PostgreSQL"],
        topics=[
            InterviewTopicDraft(
                id="voice-scaling",
                category="resume_deep_dive",
                title="Voice Agent Scaling",
                opening_question="How did you isolate media workers from APIs?",
                key_concepts_to_probe=["worker isolation"],
                nudge_hints=["What failed first under burst traffic?"],
                target_minutes=8,
            ),
            InterviewTopicDraft(
                id="arq-retries",
                category="jd_technical",
                title="ARQ Job Retries",
                opening_question="How do you recover stuck background jobs?",
                key_concepts_to_probe=["sweeper cron", "timeouts"],
                nudge_hints=["What if Redis fails right after DB commit?"],
                target_minutes=7,
            ),
        ],
    )

    await generate_interview_plan_job(ctx, str(ok_id))
    await generate_interview_plan_job(ctx, str(orphan_id))

    async with pg_session_factory() as session:
        ready_iv = await session.get(Interview, ok_id)
        failed_iv = await session.get(Interview, orphan_id)

        assert ready_iv is not None and ready_iv.status == InterviewStatus.READY.value
        brief = InterviewBrief.model_validate(ready_iv.interview_plan_json)
        assert brief.brief_id == str(ok_id)
        assert brief.candidate_name == "Aarav Sharma"
        assert sum(t.target_minutes for t in brief.topics) == 15

        assert failed_iv is not None and failed_iv.status == InterviewStatus.FAILED.value
        assert failed_iv.error_message and "resume" in failed_iv.error_message.lower()


# ---------------------------------------------------------------------------
# reap_stale_jobs cron
# ---------------------------------------------------------------------------


async def test_reap_stale_jobs_fails_only_old_in_progress_rows(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    stale_time = utcnow() - timedelta(minutes=15)
    fresh_time = utcnow() - timedelta(minutes=2)

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "worker-reaper")
        stale_resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            status=DocumentStatus.PROCESSING.value,
            created_at=stale_time,
            updated_at=stale_time,
        )
        fresh_resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            status=DocumentStatus.PROCESSING.value,
            created_at=fresh_time,
            updated_at=fresh_time,
        )
        ready_resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.DEMO.value,
            status=DocumentStatus.READY.value,
            created_at=stale_time,
            updated_at=stale_time,
        )
        stale_jd = JobDescription(
            user_id=user_id,
            source_type=JobDescriptionSourceType.URL.value,
            status=DocumentStatus.QUEUED.value,
            created_at=stale_time,
            updated_at=stale_time,
        )
        stale_iv = Interview(
            user_id=user_id,
            role_title="SWE",
            status=InterviewStatus.GENERATING_PLAN.value,
            created_at=stale_time,
            updated_at=stale_time,
        )
        session.add_all([stale_resume, fresh_resume, ready_resume, stale_jd, stale_iv])
        await session.commit()
        ids = (stale_resume.id, fresh_resume.id, ready_resume.id, stale_jd.id, stale_iv.id)

    counts = await reap_stale_jobs({"session_factory": pg_session_factory})
    assert counts == {
        "resumes": 1,
        "job_descriptions": 1,
        "interviews": 1,
        "in_progress_interviews": 0,
        "interview_reports": 0,
        "debriefs": 0,
    }

    async with pg_session_factory() as session:
        got_stale_r = await session.get(Resume, ids[0])
        got_fresh_r = await session.get(Resume, ids[1])
        got_ready_r = await session.get(Resume, ids[2])
        got_stale_jd = await session.get(JobDescription, ids[3])
        got_stale_iv = await session.get(Interview, ids[4])

        assert got_stale_r is not None and got_stale_r.status == DocumentStatus.FAILED.value
        assert got_stale_r.error_message == STALE_JOB_ERROR_MESSAGE
        assert got_fresh_r is not None and got_fresh_r.status == DocumentStatus.PROCESSING.value
        assert got_ready_r is not None and got_ready_r.status == DocumentStatus.READY.value
        assert got_stale_jd is not None and got_stale_jd.status == DocumentStatus.FAILED.value
        assert got_stale_iv is not None and got_stale_iv.status == InterviewStatus.FAILED.value


async def test_reap_stale_jobs_completes_only_old_in_progress_interviews(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    now = utcnow()
    stale_started = now - timedelta(hours=2, minutes=15)
    fresh_started = now - timedelta(minutes=30)
    prior_ended = now - timedelta(hours=3)

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "worker-reaper-live")
        stale_live = Interview(
            user_id=user_id,
            role_title="Stale Live",
            status=InterviewStatus.IN_PROGRESS.value,
            livekit_room_name="interview-stale-live",
            started_at=stale_started,
            created_at=stale_started,
            updated_at=stale_started,
        )
        fresh_live = Interview(
            user_id=user_id,
            role_title="Fresh Live",
            status=InterviewStatus.IN_PROGRESS.value,
            livekit_room_name="interview-fresh-live",
            started_at=fresh_started,
            created_at=fresh_started,
            updated_at=fresh_started,
        )
        old_ready = Interview(
            user_id=user_id,
            role_title="Old Ready",
            status=InterviewStatus.READY.value,
            created_at=stale_started,
            updated_at=stale_started,
        )
        old_completed = Interview(
            user_id=user_id,
            role_title="Old Completed",
            status=InterviewStatus.COMPLETED.value,
            started_at=stale_started,
            ended_at=prior_ended,
            created_at=stale_started,
            updated_at=stale_started,
        )
        session.add_all([stale_live, fresh_live, old_ready, old_completed])
        await session.commit()
        ids = (stale_live.id, fresh_live.id, old_ready.id, old_completed.id)

    counts = await reap_stale_jobs({"session_factory": pg_session_factory})
    assert counts == {
        "resumes": 0,
        "job_descriptions": 0,
        "interviews": 0,
        "in_progress_interviews": 1,
        "interview_reports": 2,
        "debriefs": 0,
    }

    async with pg_session_factory() as session:
        got_stale = await session.get(Interview, ids[0])
        got_fresh = await session.get(Interview, ids[1])
        got_ready = await session.get(Interview, ids[2])
        got_completed = await session.get(Interview, ids[3])

        assert got_stale is not None
        assert got_stale.status == InterviewStatus.COMPLETED.value
        assert got_stale.ended_at is not None
        assert got_stale.ended_at >= now
        assert got_stale.error_message is None

        assert got_fresh is not None
        assert got_fresh.status == InterviewStatus.IN_PROGRESS.value
        assert got_fresh.ended_at is None

        assert got_ready is not None
        assert got_ready.status == InterviewStatus.READY.value
        assert got_ready.ended_at is None

        assert got_completed is not None
        assert got_completed.status == InterviewStatus.COMPLETED.value
        assert got_completed.ended_at == prior_ended


async def test_doc_ai_idempotency_key_bumps_only_after_failed_doc_ai_job(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    preset = get_demo_preset("fullstack_ai")
    assert preset is not None

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "worker-idem")
        r_net = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            original_filename="net.pdf",
            gcs_key=f"resumes/{user_id}/net.pdf",
            status=DocumentStatus.QUEUED.value,
        )
        r_job = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            original_filename="job.pdf",
            gcs_key=f"resumes/{user_id}/job.pdf",
            status=DocumentStatus.QUEUED.value,
        )
        session.add_all([r_net, r_job])
        await session.commit()
        net_id, job_id = r_net.id, r_job.id

    # 1. Network error (bump_idempotency_key=False) keeps the exact same idempotency_key.
    ctx_net = _make_worker_ctx(pg_session_factory, job_try=1, max_tries=2)
    ctx_net["sarvam_extractor"].extract_pdf_to_model.side_effect = TransientExtractionError(  # type: ignore[attr-defined]
        "Temporary network error",
        bump_idempotency_key=False,
    )
    with pytest.raises(Retry):
        await extract_resume_job(ctx_net, str(net_id))
    key_net_1 = ctx_net["sarvam_extractor"].extract_pdf_to_model.call_args.kwargs["idempotency_key"]  # type: ignore[attr-defined]

    ctx_net["job_try"] = 2
    ctx_net["sarvam_extractor"].extract_pdf_to_model.side_effect = None  # type: ignore[attr-defined]
    ctx_net["sarvam_extractor"].extract_pdf_to_model.return_value = preset.resume  # type: ignore[attr-defined]
    await extract_resume_job(ctx_net, str(net_id))
    key_net_2 = ctx_net["sarvam_extractor"].extract_pdf_to_model.call_args.kwargs["idempotency_key"]  # type: ignore[attr-defined]
    assert key_net_1 == key_net_2 == f"resume-{net_id}"

    # 2. Failed Doc AI job (bump_idempotency_key=True) rotates idempotency_key on retry.
    ctx_job = _make_worker_ctx(pg_session_factory, job_try=1, max_tries=2)
    ctx_job["sarvam_extractor"].extract_pdf_to_model.side_effect = TransientExtractionError(  # type: ignore[attr-defined]
        "Doc AI job failed transiently",
        bump_idempotency_key=True,
    )
    with pytest.raises(Retry):
        await extract_resume_job(ctx_job, str(job_id))
    key_job_1 = ctx_job["sarvam_extractor"].extract_pdf_to_model.call_args.kwargs["idempotency_key"]  # type: ignore[attr-defined]

    ctx_job["job_try"] = 2
    ctx_job["sarvam_extractor"].extract_pdf_to_model.side_effect = None  # type: ignore[attr-defined]
    ctx_job["sarvam_extractor"].extract_pdf_to_model.return_value = preset.resume  # type: ignore[attr-defined]
    await extract_resume_job(ctx_job, str(job_id))
    key_job_2 = ctx_job["sarvam_extractor"].extract_pdf_to_model.call_args.kwargs["idempotency_key"]  # type: ignore[attr-defined]
    assert key_job_1 == f"resume-{job_id}"
    assert key_job_2 == f"resume-{job_id}-try-2"


async def test_permanent_failure_logs_detail_and_row_id(
    pg_session_factory: async_sessionmaker[AsyncSession],
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "worker-log")
        resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            original_filename="bad.pdf",
            gcs_key=f"resumes/{user_id}/bad.pdf",
            status=DocumentStatus.QUEUED.value,
        )
        session.add(resume)
        await session.commit()
        resume_id = resume.id

    ctx = _make_worker_ctx(pg_session_factory)
    ctx["sarvam_extractor"].extract_pdf_to_model.side_effect = NonRetryableExtractionError(  # type: ignore[attr-defined]
        "Service configuration error.",
        detail="Sarvam HTTP 403 invalid API key",
    )

    with caplog.at_level(logging.WARNING, logger="caliber_api.worker.common"):
        await extract_resume_job(ctx, str(resume_id))

    assert any(
        str(resume_id) in record.getMessage() and "Sarvam HTTP 403" in record.getMessage()
        for record in caplog.records
    )


async def test_transient_db_error_on_final_write_triggers_retry(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    preset = get_demo_preset("fullstack_ai")
    assert preset is not None

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "worker-db-retry")
        resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            original_filename="r.pdf",
            gcs_key=f"resumes/{user_id}/r.pdf",
            status=DocumentStatus.QUEUED.value,
        )
        session.add(resume)
        await session.commit()
        resume_id = resume.id

    session_calls = 0

    class _FlakyFinalWriteFactory:
        def __call__(self):
            nonlocal session_calls
            session_calls += 1
            if session_calls == 2:
                # 2nd session is the final ready-write in _persist.
                class _FailingSessionCtx:
                    async def __aenter__(self):
                        raise OperationalError("UPDATE resumes", {}, Exception("connection reset"))

                    async def __aexit__(self, *_args):
                        return False

                return _FailingSessionCtx()
            return pg_session_factory()

    ctx = _make_worker_ctx(pg_session_factory, job_try=1, max_tries=2)
    ctx["session_factory"] = _FlakyFinalWriteFactory()
    ctx["sarvam_extractor"].extract_pdf_to_model.return_value = preset.resume  # type: ignore[attr-defined]

    with pytest.raises(Retry):
        await extract_resume_job(ctx, str(resume_id))
