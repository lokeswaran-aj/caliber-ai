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
from caliber_api.routes.intake_helpers import get_storage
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

    storage = MagicMock()
    storage.delete_object = AsyncMock()

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with pg_session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_job_queue] = lambda: job_queue
    app.dependency_overrides[get_storage] = lambda: storage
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

    # 4. Invalid duration (<5 or >45) -> 422
    too_short_dur = await api_client.post(
        "/api/interviews",
        json={
            "resume_id": str(ids[0]),
            "job_description_id": str(ids[2]),
            "target_duration_min": 4,
        },
    )
    assert too_short_dur.status_code == 422

    bad_dur = await api_client.post(
        "/api/interviews",
        json={
            "resume_id": str(ids[0]),
            "job_description_id": str(ids[2]),
            "target_duration_min": 90,
        },
    )
    assert bad_dur.status_code == 422

    # 5. Valid create (including 5-min quick round) -> 202 queued + enqueued
    ok_resp = await api_client.post(
        "/api/interviews",
        json={
            "resume_id": str(ids[0]),
            "job_description_id": str(ids[2]),
            "target_duration_min": 5,
        },
    )
    assert ok_resp.status_code == 202
    created = ok_resp.json()
    iv_id = UUID(created["id"])
    assert created["status"] == "queued"
    assert created["role_title"] == "Software Development Engineer 2, Model API Platform"
    assert created["company_name"] == "Sarvam AI"
    assert created["target_duration_min"] == 5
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

    # 7. Simulate ready interview plan JSON: both list and detail omit interview_plan_json (blind).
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
    detail_body = detail_resp.json()
    assert detail_body["status"] == "ready"
    assert "interview_plan_json" not in detail_body
    assert detail_body["started_at"] is None
    assert detail_body["ended_at"] is None
    assert detail_body["recording_consent_accepted_at"] is None
    assert detail_body["recording_consent_version"] is None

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


def _make_mock_livekit(
    *,
    is_room_active_return: bool = True,
    is_room_active_exc: Exception | None = None,
) -> MagicMock:
    from caliber_api.config import ApiSettings
    from caliber_api.services.livekit_service import LiveKitService

    real_svc = LiveKitService(
        ApiSettings(
            _env_file=None,
            livekit_url="wss://test.livekit.cloud",
            livekit_api_key="APIkeytest123",
            livekit_api_secret="super-secret-livekit-signing-key-32bytes!",
            livekit_agent_name="caliber-interviewer",
            livekit_agent_deployment="local",
            reconnect_grace_seconds=60,
        )
    )
    mock_svc = MagicMock(wraps=real_svc)
    mock_svc.is_configured = True
    mock_svc.server_url = real_svc.server_url
    mock_svc.agent_name = real_svc.agent_name
    mock_svc.agent_deployment = real_svc.agent_deployment
    mock_svc.reconnect_grace_seconds = real_svc.reconnect_grace_seconds
    if is_room_active_exc is not None:
        mock_svc.is_room_active = AsyncMock(side_effect=is_room_active_exc)
    else:
        mock_svc.is_room_active = AsyncMock(return_value=is_room_active_return)
    mock_svc.delete_room = AsyncMock(return_value=None)
    return mock_svc


async def test_join_versioned_consent_concurrent_double_join_and_ready_end_race(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch,
) -> None:
    import asyncio
    from uuid import uuid4

    from caliber_api.config import ApiSettings
    from caliber_api.models import utcnow
    from caliber_api.routes import internal_interviews as internal_mod
    from caliber_api.services.livekit_service import get_livekit_service

    iv_id = uuid4()
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "iv-join-u1")
        session.add(
            Interview(
                id=iv_id,
                user_id=user_id,
                role_title="Backend Engineer",
                target_duration_min=15,
                status=InterviewStatus.READY.value,
                interview_plan_json={"brief_id": str(iv_id)},
                # Outdated consent version must require re-acceptance.
                recording_consent_accepted_at=utcnow(),
                recording_consent_version="v0",
            )
        )
        await session.commit()

    _install_overrides(pg_session_factory, user_id=user_id)
    lk_mock = _make_mock_livekit()
    app.dependency_overrides[get_livekit_service] = lambda: lk_mock
    monkeypatch.setattr(
        internal_mod,
        "get_settings",
        lambda: ApiSettings(_env_file=None, internal_api_secret="sec-123"),
    )

    # 1. Explicit consent with a mismatched version still returns
    # 422 RECORDING_CONSENT_VERSION_MISMATCH.
    resp_bad_ver = await api_client.post(
        f"/api/interviews/{iv_id}/join",
        json={"recording_consent_accepted": True, "recording_consent_version": "v0"},
    )
    assert resp_bad_ver.status_code == 422
    assert resp_bad_ver.json()["error"]["code"] == "RECORDING_CONSENT_VERSION_MISMATCH"

    # 2. Concurrent double-/join on Postgres succeeds without requiring a consent gate,
    # returns the exact same room_name, and keeps status == 'ready' (never burning the
    # interview before the agent connects).
    r1, r2 = await asyncio.gather(
        api_client.post(f"/api/interviews/{iv_id}/join", json={}),
        api_client.post(f"/api/interviews/{iv_id}/join", json={}),
    )
    assert r1.status_code == 200 and r2.status_code == 200
    b1, b2 = r1.json(), r2.json()
    assert b1["room_name"] == b2["room_name"]
    assert b1["is_rejoin"] is False and b2["is_rejoin"] is False
    assert b1["reconnect_grace_seconds"] == 60
    old_room = b1["room_name"]

    async with pg_session_factory() as session:
        row = await session.get(Interview, iv_id)
        assert row is not None
        assert row.status == InterviewStatus.READY.value
        assert row.livekit_room_name == old_room

    # 3. /end while still 'ready' resets livekit_room_name=None, keeps status='ready',
    # deletes old room, and causes a racing agent /started for old_room to get 409 NOT_OWNER.
    end_ready = await api_client.post(f"/api/interviews/{iv_id}/end")
    assert end_ready.status_code == 200
    assert end_ready.json()["status"] == "ready"
    lk_mock.delete_room.assert_awaited_once_with(old_room)

    racing_started = await api_client.post(
        f"/internal/interviews/{iv_id}/started",
        json={"room_name": old_room, "job_id": "AJ_stale", "nonce": "n1"},
        headers={"X-Internal-Secret": "sec-123"},
    )
    assert racing_started.status_code == 409
    assert racing_started.json()["error"]["code"] == "NOT_OWNER"

    # 4. Subsequent /join (no consent payload needed now that v1 is saved) mints a fresh room.
    retry_join = await api_client.post(f"/api/interviews/{iv_id}/join", json={})
    assert retry_join.status_code == 200
    new_room = retry_join.json()["room_name"]
    assert new_room != old_room


async def test_rejoin_alive_503_expired_end_and_delete_guards(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    from uuid import uuid4

    from caliber_api.models import utcnow
    from caliber_api.services.livekit_service import LiveKitUnavailableError, get_livekit_service

    iv_id = uuid4()
    room_name = f"interview-{iv_id}-live1234"
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "iv-rejoin-u1")
        session.add(
            Interview(
                id=iv_id,
                user_id=user_id,
                role_title="Platform Engineer",
                target_duration_min=15,
                status=InterviewStatus.IN_PROGRESS.value,
                livekit_room_name=room_name,
                agent_job_id="AJ_live:nonce1",
                started_at=utcnow(),
                interview_plan_json={"brief_id": str(iv_id)},
                recording_consent_accepted_at=utcnow(),
                recording_consent_version="v1",
            )
        )
        await session.commit()

    _install_overrides(pg_session_factory, user_id=user_id)

    # 1. DELETE while in_progress is rejected with 409 INTERVIEW_IN_PROGRESS.
    del_live = await api_client.delete(f"/api/interviews/{iv_id}")
    assert del_live.status_code == 409
    assert del_live.json()["error"]["code"] == "INTERVIEW_IN_PROGRESS"

    # 2. Rejoin while room is alive -> 200 with is_rejoin=True.
    lk_alive = _make_mock_livekit(is_room_active_return=True)
    app.dependency_overrides[get_livekit_service] = lambda: lk_alive
    rejoin_ok = await api_client.post(f"/api/interviews/{iv_id}/join", json={})
    assert rejoin_ok.status_code == 200
    assert rejoin_ok.json()["is_rejoin"] is True
    assert rejoin_ok.json()["room_name"] == room_name

    # 3. LiveKit 503 during rejoin never closes the interview row.
    lk_down = _make_mock_livekit(is_room_active_exc=LiveKitUnavailableError())
    app.dependency_overrides[get_livekit_service] = lambda: lk_down
    rejoin_503 = await api_client.post(f"/api/interviews/{iv_id}/join", json={})
    assert rejoin_503.status_code == 503
    async with pg_session_factory() as session:
        still_live = await session.get(Interview, iv_id)
        assert still_live is not None and still_live.status == InterviewStatus.IN_PROGRESS.value

    # 4. Rejoin when LiveKit confirms room is gone -> closes row conditionally and returns 409.
    lk_gone = _make_mock_livekit(is_room_active_return=False)
    app.dependency_overrides[get_livekit_service] = lambda: lk_gone
    rejoin_gone = await api_client.post(f"/api/interviews/{iv_id}/join", json={})
    assert rejoin_gone.status_code == 409
    assert rejoin_gone.json()["error"]["code"] == "INTERVIEW_ALREADY_COMPLETED"

    async with pg_session_factory() as session:
        closed = await session.get(Interview, iv_id)
        assert closed is not None
        assert closed.status == InterviewStatus.COMPLETED.value
        assert closed.ended_at is not None

    # 5. Idempotent /end on completed -> 200 OK; DELETE on completed -> 204.
    end_done = await api_client.post(f"/api/interviews/{iv_id}/end")
    assert end_done.status_code == 200
    assert end_done.json()["status"] == "completed"

    del_done = await api_client.delete(f"/api/interviews/{iv_id}")
    assert del_done.status_code == 204


async def test_end_in_progress_only_if_ready_guard_and_display_name_fallback(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    from uuid import uuid4

    import jwt

    from caliber_api.auth import AuthenticatedUser, get_current_user
    from caliber_api.models import utcnow
    from caliber_api.services.livekit_service import get_livekit_service

    iv_id = uuid4()
    room_name = f"interview-{iv_id}-endtest1"
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "iv-end-u1")
        session.add(
            Interview(
                id=iv_id,
                user_id=user_id,
                role_title="Systems Engineer",
                target_duration_min=15,
                status=InterviewStatus.IN_PROGRESS.value,
                livekit_room_name=room_name,
                agent_job_id="AJ_live:n1",
                started_at=utcnow(),
                interview_plan_json={"brief_id": str(iv_id)},
                recording_consent_accepted_at=utcnow(),
                recording_consent_version="v1",
            )
        )
        await session.commit()

    _install_overrides(pg_session_factory, user_id=user_id)
    # Override user with empty name and an email to verify email is NOT leaked to LiveKit.
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=user_id,
        email="private-email@example.com",
        name="   ",
    )
    lk_mock = _make_mock_livekit(is_room_active_return=True)
    app.dependency_overrides[get_livekit_service] = lambda: lk_mock

    # 1. Rejoin token uses "Candidate" fallback instead of email.
    rejoin = await api_client.post(f"/api/interviews/{iv_id}/join", json={})
    assert rejoin.status_code == 200
    claims = jwt.decode(rejoin.json()["participant_token"], options={"verify_signature": False})
    assert claims["name"] == "Candidate"
    assert "private-email@example.com" not in str(claims)

    # 2. /end with only_if_ready=True on in_progress -> 409 INTERVIEW_IN_PROGRESS, room untouched.
    guarded_end = await api_client.post(
        f"/api/interviews/{iv_id}/end",
        json={"only_if_ready": True},
    )
    assert guarded_end.status_code == 409
    assert guarded_end.json()["error"]["code"] == "INTERVIEW_IN_PROGRESS"
    lk_mock.delete_room.assert_not_awaited()

    async with pg_session_factory() as session:
        still_live = await session.get(Interview, iv_id)
        assert still_live is not None
        assert still_live.status == InterviewStatus.IN_PROGRESS.value
        assert still_live.ended_at is None

    # 3. Normal /end on in_progress -> marks completed, sets ended_at, and deletes LiveKit room.
    normal_end = await api_client.post(f"/api/interviews/{iv_id}/end")
    assert normal_end.status_code == 200
    body = normal_end.json()
    assert body["status"] == "completed"
    assert body["ended_at"] is not None
    lk_mock.delete_room.assert_awaited_once_with(room_name)

    async with pg_session_factory() as session:
        completed = await session.get(Interview, iv_id)
        assert completed is not None
        assert completed.status == InterviewStatus.COMPLETED.value
        assert completed.ended_at is not None
