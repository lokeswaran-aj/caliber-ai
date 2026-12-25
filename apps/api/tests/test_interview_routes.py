"""Real-PostgreSQL integration tests for /api/interviews endpoints."""

from __future__ import annotations

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import httpx
from conftest import seed_test_user
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.auth import AuthenticatedUser, get_current_user
from caliber_api.db import get_db_session
from caliber_api.main import app
from caliber_api.models import (
    DocumentStatus,
    Interview,
    InterviewStatus,
    JobDescription,
    JobDescriptionSourceType,
    Resume,
    ResumeSourceType,
)
from caliber_api.queue import QueueUnavailableError, get_job_queue
from caliber_api.services import get_demo_preset


def _install_overrides(
    pg_session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: str,
) -> MagicMock:
    job_queue = MagicMock()
    job_queue.enqueue_generate_interview_plan = AsyncMock(
        side_effect=lambda iv_id: f"generate-plan:{iv_id}"
    )

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with pg_session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_job_queue] = lambda: job_queue
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=user_id,
        email=f"{user_id}@example.com",
        name="Interview Tester",
    )
    return job_queue


async def test_interviews_require_auth(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get("/api/interviews")
    assert resp.status_code == 401


async def test_interview_create_guards_list_detail_and_delete(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    preset = get_demo_preset("fullstack_ai")
    assert preset is not None

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "iv-u1")
        other_user = await seed_test_user(session, "iv-u2")

        ready_resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.DEMO.value,
            status=DocumentStatus.READY.value,
            extracted_json=preset.resume.model_dump(mode="json"),
        )
        queued_resume = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            status=DocumentStatus.QUEUED.value,
        )
        ready_jd = JobDescription(
            user_id=user_id,
            source_type=JobDescriptionSourceType.DEMO.value,
            status=DocumentStatus.READY.value,
            extracted_json=preset.job_description.model_dump(mode="json"),
        )
        queued_jd = JobDescription(
            user_id=user_id,
            source_type=JobDescriptionSourceType.URL.value,
            status=DocumentStatus.PROCESSING.value,
        )
        other_resume = Resume(
            user_id=other_user,
            source_type=ResumeSourceType.DEMO.value,
            status=DocumentStatus.READY.value,
            extracted_json=preset.resume.model_dump(mode="json"),
        )
        other_interview = Interview(
            user_id=other_user,
            role_title="Other Role",
            target_duration_min=15,
            status=InterviewStatus.READY.value,
            interview_plan_json={"brief_id": "other"},
        )
        session.add_all(
            [ready_resume, queued_resume, ready_jd, queued_jd, other_resume, other_interview]
        )
        await session.commit()
        ids = (
            ready_resume.id,
            queued_resume.id,
            ready_jd.id,
            queued_jd.id,
            other_resume.id,
            other_interview.id,
        )

    job_queue = _install_overrides(pg_session_factory, user_id=user_id)

    # 1. Cross-user resume -> 404
    cross_res = await api_client.post(
        "/api/interviews",
        json={
            "resume_id": str(ids[4]),
            "job_description_id": str(ids[2]),
            "target_duration_min": 20,
        },
    )
    assert cross_res.status_code == 404

    # 2. Unready resume -> 409 RESUME_NOT_READY
    unready_r = await api_client.post(
        "/api/interviews",
        json={
            "resume_id": str(ids[1]),
            "job_description_id": str(ids[2]),
            "target_duration_min": 15,
        },
    )
    assert unready_r.status_code == 409
    assert unready_r.json()["error"]["code"] == "RESUME_NOT_READY"

    # 3. Unready JD -> 409 JOB_DESCRIPTION_NOT_READY
    unready_jd = await api_client.post(
        "/api/interviews",
        json={
            "resume_id": str(ids[0]),
            "job_description_id": str(ids[3]),
            "target_duration_min": 15,
        },
    )
    assert unready_jd.status_code == 409
    assert unready_jd.json()["error"]["code"] == "JOB_DESCRIPTION_NOT_READY"

    # 4. Invalid duration -> 422
    bad_dur = await api_client.post(
        "/api/interviews",
        json={
            "resume_id": str(ids[0]),
            "job_description_id": str(ids[2]),
            "target_duration_min": 90,
        },
    )
    assert bad_dur.status_code == 422

    # 5. Valid create -> 202 queued + enqueued (note: 2 queued docs exist, so 3rd active succeeds)
    ok_resp = await api_client.post(
        "/api/interviews",
        json={
            "resume_id": str(ids[0]),
            "job_description_id": str(ids[2]),
            "target_duration_min": 20,
        },
    )
    assert ok_resp.status_code == 202
    created = ok_resp.json()
    iv_id = UUID(created["id"])
    assert created["status"] == "queued"
    assert created["role_title"] == "Full-Stack + AI Engineer"
    assert created["company_name"] == "VayuGrid AI"
    assert created["target_duration_min"] == 20
    job_queue.enqueue_generate_interview_plan.assert_awaited_once_with(iv_id)

    # 6. Now user has 3 active jobs across tables -> next create returns 429
    cap_resp = await api_client.post(
        "/api/interviews",
        json={
            "resume_id": str(ids[0]),
            "job_description_id": str(ids[2]),
            "target_duration_min": 15,
        },
    )
    assert cap_resp.status_code == 429
    assert cap_resp.json()["error"]["code"] == "TOO_MANY_REQUESTS"

    # 7. Simulate ready interview plan JSON: list omits plan JSON while detail includes it.
    async with pg_session_factory() as session:
        row = await session.get(Interview, iv_id)
        assert row is not None
        row.status = InterviewStatus.READY.value
        row.interview_plan_json = {"brief_id": str(iv_id), "role_title": "Full-Stack + AI Engineer"}
        await session.commit()

    list_resp = await api_client.get("/api/interviews")
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert [UUID(item["id"]) for item in items] == [iv_id]
    assert "interview_plan_json" not in items[0]

    detail_resp = await api_client.get(f"/api/interviews/{iv_id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["interview_plan_json"]["brief_id"] == str(iv_id)

    # Cross-user GET & DELETE -> 404
    assert (await api_client.get(f"/api/interviews/{ids[5]}")).status_code == 404
    assert (await api_client.delete(f"/api/interviews/{ids[5]}")).status_code == 404

    # Redis enqueue failure -> marks row 'failed' and returns 503
    job_queue.enqueue_generate_interview_plan.side_effect = QueueUnavailableError("redis down")
    qfail = await api_client.post(
        "/api/interviews",
        json={
            "resume_id": str(ids[0]),
            "job_description_id": str(ids[2]),
            "target_duration_min": 15,
        },
    )
    assert qfail.status_code == 503
    assert qfail.json()["error"]["code"] == "QUEUE_UNAVAILABLE"

    # Owner DELETE -> 204
    del_resp = await api_client.delete(f"/api/interviews/{iv_id}")
    assert del_resp.status_code == 204
    assert (await api_client.get(f"/api/interviews/{iv_id}")).status_code == 404
