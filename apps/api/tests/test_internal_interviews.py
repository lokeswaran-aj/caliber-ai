"""Real-PostgreSQL tests for hidden /internal/interviews/* endpoints and ownership table."""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import uuid4

import httpx
import pytest
from conftest import seed_test_user
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.config import ApiSettings
from caliber_api.db import get_db_session
from caliber_api.main import app
from caliber_api.models import Interview, InterviewStatus, utcnow
from caliber_api.routes import internal_interviews as internal_route_mod
from caliber_shared.schemas import InterviewBrief, InterviewTopic


def _sample_brief(interview_id: str) -> dict[str, object]:
    return InterviewBrief(
        brief_id=interview_id,
        candidate_name="Aarav Mehta",
        role_title="Backend Engineer",
        company_context="Caliber AI builds voice evaluation systems.",
        candidate_summary="Experienced in Python, FastAPI, and PostgreSQL.",
        target_duration_min=15,
        keyterms=["FastAPI", "PostgreSQL"],
        topics=[
            InterviewTopic(
                id="topic-1",
                category="jd_technical",
                title="Database Concurrency",
                opening_question="How do you prevent double-booking in Postgres?",
                key_concepts_to_probe=["SELECT FOR UPDATE"],
                nudge_hints=["Think about row-level locking."],
                target_minutes=15,
            )
        ],
    ).model_dump(mode="json")


@pytest.fixture
def override_pg_db(pg_session_factory: async_sessionmaker[AsyncSession]):
    async def _get_session() -> AsyncIterator[AsyncSession]:
        async with pg_session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _get_session
    yield
    app.dependency_overrides.clear()


def test_internal_routes_are_excluded_from_openapi_schema() -> None:
    schema = app.openapi()
    paths = list(schema.get("paths", {}).keys())
    assert not any(path.startswith("/internal") for path in paths)


async def test_internal_secret_fail_closed_503_and_non_ascii_safe_401(
    api_client: httpx.AsyncClient,
    override_pg_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    iv_id = uuid4()

    # Unconfigured secret fails closed with 503.
    monkeypatch.setattr(
        internal_route_mod,
        "get_settings",
        lambda: ApiSettings(_env_file=None, internal_api_secret=None),
    )
    resp_503 = await api_client.get(
        f"/internal/interviews/{iv_id}/context",
        params={"room_name": "r1", "job_id": "j1", "nonce": "n1"},
        headers={"X-Internal-Secret": "anything"},
    )
    assert resp_503.status_code == 503
    assert resp_503.json()["error"]["code"] == "INTERNAL_AUTH_NOT_CONFIGURED"

    # Configured secret rejects missing, wrong, and non-ASCII values with 401 (never TypeError).
    monkeypatch.setattr(
        internal_route_mod,
        "get_settings",
        lambda: ApiSettings(_env_file=None, internal_api_secret="top-secret-token"),
    )
    with pytest.raises(internal_route_mod.APIError) as exc_info:
        internal_route_mod.verify_internal_secret("café-token")
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "UNAUTHORIZED"

    for bad_headers in (
        httpx.Headers(),
        httpx.Headers({"X-Internal-Secret": "wrong-token"}),
        httpx.Headers([(b"x-internal-secret", "café-token".encode("latin-1"))]),
    ):
        resp_401 = await api_client.post(
            f"/internal/interviews/{iv_id}/started",
            json={"room_name": "r1", "job_id": "j1", "nonce": "n1"},
            headers=bad_headers,
        )
        assert resp_401.status_code == 401
        assert resp_401.json()["error"]["code"] == "UNAUTHORIZED"


async def test_internal_ownership_table_context_started_and_ended(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
    override_pg_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        internal_route_mod,
        "get_settings",
        lambda: ApiSettings(_env_file=None, internal_api_secret="agent-secret-123"),
    )
    headers = {"X-Internal-Secret": "agent-secret-123"}

    iv_id = uuid4()
    room_name = f"interview-{iv_id}-aaaa1111"

    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "internal-owner-user")
        row = Interview(
            id=iv_id,
            user_id=user_id,
            role_title="Backend Engineer",
            company_name="Caliber AI",
            target_duration_min=15,
            status=InterviewStatus.READY.value,
            livekit_room_name=room_name,
            interview_plan_json=_sample_brief(str(iv_id)),
        )
        session.add(row)
        await session.commit()

    # 1. Missing interview -> 404.
    resp_missing = await api_client.get(
        f"/internal/interviews/{uuid4()}/context",
        params={"room_name": room_name, "job_id": "AJ_1", "nonce": "nonce1"},
        headers=headers,
    )
    assert resp_missing.status_code == 404

    # 2. Stale room_name -> 409 NOT_OWNER.
    resp_wrong_room = await api_client.get(
        f"/internal/interviews/{iv_id}/context",
        params={"room_name": "interview-stale-room", "job_id": "AJ_1", "nonce": "nonce1"},
        headers=headers,
    )
    assert resp_wrong_room.status_code == 409
    assert resp_wrong_room.json()["error"]["code"] == "NOT_OWNER"

    # 3. Ready row + matching room -> /context returns 200 with validated InterviewBrief.
    resp_ctx = await api_client.get(
        f"/internal/interviews/{iv_id}/context",
        params={"room_name": room_name, "job_id": "AJ_1", "nonce": "nonce1"},
        headers=headers,
    )
    assert resp_ctx.status_code == 200
    ctx_body = resp_ctx.json()
    assert ctx_body["status"] == "ready"
    assert ctx_body["interview_brief"]["brief_id"] == str(iv_id)

    # 4. /started atomically transitions ready -> in_progress and records agent_job_id.
    resp_start = await api_client.post(
        f"/internal/interviews/{iv_id}/started",
        json={"room_name": room_name, "job_id": "AJ_1", "nonce": "nonce1"},
        headers=headers,
    )
    assert resp_start.status_code == 200
    start_body = resp_start.json()
    assert start_body["status"] == "in_progress"
    assert start_body["agent_job_id"] == "AJ_1:nonce1"
    assert start_body["started_at"] is not None

    # 5. Lost-response retry with same (job_id, nonce) -> idempotent 200 on /context & /started.
    resp_retry_ctx = await api_client.get(
        f"/internal/interviews/{iv_id}/context",
        params={"room_name": room_name, "job_id": "AJ_1", "nonce": "nonce1"},
        headers=headers,
    )
    assert resp_retry_ctx.status_code == 200

    resp_retry_start = await api_client.post(
        f"/internal/interviews/{iv_id}/started",
        json={"room_name": room_name, "job_id": "AJ_1", "nonce": "nonce1"},
        headers=headers,
    )
    assert resp_retry_start.status_code == 200
    assert resp_retry_start.json()["started_at"] == start_body["started_at"]

    # 6. Same job_id + different nonce (LiveKit mid-call crash restart) -> 409 AGENT_RESTARTED.
    for method, url, kwargs in (
        (
            "GET",
            f"/internal/interviews/{iv_id}/context",
            {"params": {"room_name": room_name, "job_id": "AJ_1", "nonce": "nonce2"}},
        ),
        (
            "POST",
            f"/internal/interviews/{iv_id}/started",
            {"json": {"room_name": room_name, "job_id": "AJ_1", "nonce": "nonce2"}},
        ),
    ):
        resp_restart = await api_client.request(method, url, headers=headers, **kwargs)
        assert resp_restart.status_code == 409
        assert resp_restart.json()["error"]["code"] == "AGENT_RESTARTED"

    # 7. Different job_id -> 409 NOT_OWNER (stale/concurrent duplicate job).
    resp_other_job = await api_client.post(
        f"/internal/interviews/{iv_id}/started",
        json={"room_name": room_name, "job_id": "AJ_2", "nonce": "nonce9"},
        headers=headers,
    )
    assert resp_other_job.status_code == 409
    assert resp_other_job.json()["error"]["code"] == "NOT_OWNER"

    # 8. /ended with mismatched room_name does NOT close the active interview.
    resp_end_wrong_room = await api_client.post(
        f"/internal/interviews/{iv_id}/ended",
        json={"reason": "stale_cleanup", "room_name": "interview-stale-room"},
        headers=headers,
    )
    assert resp_end_wrong_room.status_code == 200
    assert resp_end_wrong_room.json()["updated"] is False
    assert resp_end_wrong_room.json()["status"] == "in_progress"

    # 9. /ended with matching room_name transitions in_progress -> completed.
    resp_end_ok = await api_client.post(
        f"/internal/interviews/{iv_id}/ended",
        json={
            "reason": "completed",
            "room_name": room_name,
            "duration_sec": 842.5,
            "final_phase": "wrap_up",
        },
        headers=headers,
    )
    assert resp_end_ok.status_code == 200
    assert resp_end_ok.json()["updated"] is True
    assert resp_end_ok.json()["status"] == "completed"
    assert resp_end_ok.json()["ended_at"] is not None

    # 10. Repeated /ended is idempotent 200 (updated=False); /started on completed -> 409.
    resp_end_again = await api_client.post(
        f"/internal/interviews/{iv_id}/ended",
        json={"reason": "completed", "room_name": room_name},
        headers=headers,
    )
    assert resp_end_again.status_code == 200
    assert resp_end_again.json()["updated"] is False

    resp_after_done = await api_client.post(
        f"/internal/interviews/{iv_id}/started",
        json={"room_name": room_name, "job_id": "AJ_1", "nonce": "nonce1"},
        headers=headers,
    )
    assert resp_after_done.status_code == 409
    assert resp_after_done.json()["error"]["code"] == "INTERVIEW_ALREADY_COMPLETED"


async def test_internal_rejects_unstartable_interview_and_missing_ended(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
    override_pg_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        internal_route_mod,
        "get_settings",
        lambda: ApiSettings(_env_file=None, internal_api_secret="agent-secret-123"),
    )
    headers = {"X-Internal-Secret": "agent-secret-123"}

    iv_id = uuid4()
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "internal-unstartable-user")
        session.add(
            Interview(
                id=iv_id,
                user_id=user_id,
                role_title="SWE",
                status=InterviewStatus.READY.value,
                livekit_room_name=f"interview-{iv_id}-noplan",
                interview_plan_json=None,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await session.commit()

    resp = await api_client.get(
        f"/internal/interviews/{iv_id}/context",
        params={"room_name": f"interview-{iv_id}-noplan", "job_id": "AJ_1", "nonce": "n1"},
        headers=headers,
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "INTERVIEW_NOT_STARTABLE"

    resp_end_404 = await api_client.post(
        f"/internal/interviews/{uuid4()}/ended",
        json={"reason": "done"},
        headers=headers,
    )
    assert resp_end_404.status_code == 404
