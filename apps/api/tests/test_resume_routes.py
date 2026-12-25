"""Real-PostgreSQL integration tests for /api/resumes endpoints."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import httpx
from conftest import seed_test_user
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.auth import AuthenticatedUser, get_current_user
from caliber_api.db import get_db_session
from caliber_api.main import app
from caliber_api.models import DocumentStatus, Resume, ResumeSourceType, utcnow
from caliber_api.queue import QueueUnavailableError, get_job_queue
from caliber_api.routes.intake_helpers import get_storage
from caliber_api.services import get_demo_preset
from caliber_shared.storage import StorageError

SAMPLE_PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


def _install_route_overrides(
    pg_session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: str,
) -> tuple[MagicMock, MagicMock]:
    """Bind FastAPI dependencies to real test Postgres + mocked GCS & ARQ queue."""
    storage = MagicMock()
    storage.upload_bytes = AsyncMock(return_value="resumes/mock.pdf")
    storage.delete_object = AsyncMock(return_value=True)

    job_queue = MagicMock()
    job_queue.enqueue_extract_resume = AsyncMock(
        side_effect=lambda resume_id: f"extract-resume:{resume_id}"
    )

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with pg_session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_job_queue] = lambda: job_queue
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=user_id,
        email=f"{user_id}@example.com",
        name="Test User",
    )
    return storage, job_queue


async def test_resumes_require_authentication(api_client: httpx.AsyncClient) -> None:
    response = await api_client.get("/api/resumes")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


async def test_upload_list_get_and_delete_resume_flow(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "resume-u1")
        other_user = await seed_test_user(session, "resume-u2")
        preset = get_demo_preset("fullstack_ai")
        assert preset is not None

        older_ready = Resume(
            user_id=user_id,
            source_type=ResumeSourceType.PDF.value,
            original_filename="older.pdf",
            gcs_key=f"resumes/{user_id}/older.pdf",
            file_size_bytes=1234,
            status=DocumentStatus.READY.value,
            extracted_json=preset.resume.model_dump(mode="json"),
            created_at=utcnow() - timedelta(minutes=5),
            updated_at=utcnow() - timedelta(minutes=5),
        )
        other_resume = Resume(
            user_id=other_user,
            source_type=ResumeSourceType.PDF.value,
            original_filename="other.pdf",
            gcs_key=f"resumes/{other_user}/other.pdf",
            status=DocumentStatus.READY.value,
            extracted_json=preset.resume.model_dump(mode="json"),
        )
        session.add_all([older_ready, other_resume])
        await session.commit()
        older_id = older_ready.id
        other_id = other_resume.id

    storage, job_queue = _install_route_overrides(pg_session_factory, user_id=user_id)

    # 1. Upload valid PDF -> 202 Accepted, uploaded to GCS, committed, and enqueued
    upload_resp = await api_client.post(
        "/api/resumes",
        files={"file": ("../Aarav Resume.pdf", SAMPLE_PDF_BYTES, "application/pdf")},
    )
    assert upload_resp.status_code == 202
    uploaded = upload_resp.json()
    uploaded_id = UUID(uploaded["id"])
    assert uploaded["status"] == "queued"
    assert uploaded["original_filename"] == "Aarav Resume.pdf"
    assert uploaded["file_size_bytes"] == len(SAMPLE_PDF_BYTES)
    assert uploaded["extracted_json"] is None
    storage.upload_bytes.assert_awaited_once()
    gcs_key_arg = storage.upload_bytes.call_args.args[0]
    assert gcs_key_arg == f"resumes/{user_id}/{uploaded_id}.pdf"
    job_queue.enqueue_extract_resume.assert_awaited_once_with(uploaded_id)

    # 2. List returns lightweight DTOs (no extracted_json, newest first, own rows only)
    list_resp = await api_client.get("/api/resumes")
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert [item["id"] for item in items] == [str(uploaded_id), str(older_id)]
    assert "extracted_json" not in items[1]
    assert "gcs_key" not in items[1]
    assert items[1]["candidate_name"] == "Aarav Sharma"
    assert items[1]["headline"] == "Full-Stack & Applied AI Engineer"

    # 3. Detail returns full extracted_json for owner, 404 for other user's ID
    detail_resp = await api_client.get(f"/api/resumes/{older_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["extracted_json"]["basics"]["full_name"] == "Aarav Sharma"

    cross_user_resp = await api_client.get(f"/api/resumes/{other_id}")
    assert cross_user_resp.status_code == 404
    assert cross_user_resp.json()["error"]["code"] == "NOT_FOUND"

    # 4. Delete enforces GCS-first: if GCS fails, keep DB row & return 503
    storage.delete_object.side_effect = StorageError("emulator down")
    failed_del = await api_client.delete(f"/api/resumes/{uploaded_id}")
    assert failed_del.status_code == 503
    assert failed_del.json()["error"]["code"] == "STORAGE_UNAVAILABLE"

    async with pg_session_factory() as session:
        assert await session.get(Resume, uploaded_id) is not None

    # 5. Delete succeeds once GCS succeeds -> 204 and row removed
    storage.delete_object.side_effect = None
    ok_del = await api_client.delete(f"/api/resumes/{uploaded_id}")
    assert ok_del.status_code == 204
    storage.delete_object.assert_awaited_with(f"resumes/{user_id}/{uploaded_id}.pdf")

    async with pg_session_factory() as session:
        assert await session.get(Resume, uploaded_id) is None


async def test_upload_resume_validation_concurrency_and_queue_failure(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "resume-guards")
        await session.commit()

    storage, job_queue = _install_route_overrides(pg_session_factory, user_id=user_id)

    # Bad PDF magic bytes -> 422 INVALID_PDF (never touches GCS or queue)
    bad_resp = await api_client.post(
        "/api/resumes",
        files={"file": ("fake.pdf", b"not actually a pdf", "application/pdf")},
    )
    assert bad_resp.status_code == 422
    assert bad_resp.json()["error"]["code"] == "INVALID_PDF"
    storage.upload_bytes.assert_not_awaited()
    job_queue.enqueue_extract_resume.assert_not_awaited()

    # Non-PDF extension -> 422 INVALID_PDF
    txt_resp = await api_client.post(
        "/api/resumes",
        files={"file": ("resume.txt", SAMPLE_PDF_BYTES, "text/plain")},
    )
    assert txt_resp.status_code == 422
    assert txt_resp.json()["error"]["code"] == "INVALID_PDF"

    # Enqueue failure -> commits row, marks row 'failed', returns 503 QUEUE_UNAVAILABLE
    job_queue.enqueue_extract_resume.side_effect = QueueUnavailableError("redis offline")
    qfail_resp = await api_client.post(
        "/api/resumes",
        files={"file": ("qfail.pdf", SAMPLE_PDF_BYTES, "application/pdf")},
    )
    assert qfail_resp.status_code == 503
    assert qfail_resp.json()["error"]["code"] == "QUEUE_UNAVAILABLE"

    list_after_qfail = await api_client.get("/api/resumes")
    items = list_after_qfail.json()["items"]
    assert len(items) == 1
    assert items[0]["status"] == "failed"
    assert items[0]["error_message"]

    # Per-user active job cap (>=3 active -> 429 TOO_MANY_REQUESTS)
    job_queue.enqueue_extract_resume.side_effect = None
    async with pg_session_factory() as session:
        for idx in range(3):
            session.add(
                Resume(
                    id=uuid4(),
                    user_id=user_id,
                    source_type=ResumeSourceType.PDF.value,
                    original_filename=f"active-{idx}.pdf",
                    status=DocumentStatus.PROCESSING.value,
                )
            )
        await session.commit()

    cap_resp = await api_client.post(
        "/api/resumes",
        files={"file": ("fourth.pdf", SAMPLE_PDF_BYTES, "application/pdf")},
    )
    assert cap_resp.status_code == 429
    assert cap_resp.json()["error"]["code"] == "TOO_MANY_REQUESTS"


async def test_resume_upload_concurrency_cap_consent_and_deleted_user_401(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "resume-concurrent")
        await session.commit()

    _install_route_overrides(pg_session_factory, user_id=user_id)

    # 1. Explicit consent_accepted=false rejected with 422 CONSENT_REQUIRED.
    no_consent = await api_client.post(
        "/api/resumes",
        files={"file": ("no-consent.pdf", SAMPLE_PDF_BYTES, "application/pdf")},
        data={"consent_accepted": "false"},
    )
    assert no_consent.status_code == 422
    assert no_consent.json()["error"]["code"] == "CONSENT_REQUIRED"

    # 2. 6 parallel uploads against cap of 3 accept at most 3 (advisory lock prevents bypass).
    responses = await asyncio.gather(
        *[
            api_client.post(
                "/api/resumes",
                files={"file": (f"par-{idx}.pdf", SAMPLE_PDF_BYTES, "application/pdf")},
                data={"consent_accepted": "true", "consent_version": "2026-04-v1"},
            )
            for idx in range(6)
        ]
    )
    statuses = [resp.status_code for resp in responses]
    assert statuses.count(202) == 3
    assert statuses.count(429) == 3

    # Verify accepted rows persisted consent metadata.
    accepted_id = UUID(next(r.json()["id"] for r in responses if r.status_code == 202))
    async with pg_session_factory() as session:
        row = await session.get(Resume, accepted_id)
        assert row is not None
        assert row.consent_accepted_at is not None
        assert row.consent_version == "2026-04-v1"

    # 3. Valid JWT for a deleted/unknown user returns 401 UNAUTHORIZED (not 500).
    _install_route_overrides(pg_session_factory, user_id="deleted-ghost-user")
    ghost_resp = await api_client.post(
        "/api/resumes",
        files={"file": ("ghost.pdf", SAMPLE_PDF_BYTES, "application/pdf")},
    )
    assert ghost_resp.status_code == 401
    assert ghost_resp.json()["error"]["code"] == "UNAUTHORIZED"
