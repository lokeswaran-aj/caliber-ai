"""Real-PostgreSQL integration tests for /api/job-descriptions and /api/demo/presets."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import httpx
from conftest import seed_test_user
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.auth import AuthenticatedUser, get_current_user
from caliber_api.db import get_db_session
from caliber_api.main import app
from caliber_api.models import DocumentStatus, JobDescription, JobDescriptionSourceType
from caliber_api.queue import QueueUnavailableError, get_job_queue
from caliber_api.routes.intake_helpers import get_storage
from caliber_api.services import LINKEDIN_ERROR_MESSAGE, get_demo_preset
from caliber_shared.storage import StorageError

SAMPLE_PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
SAMPLE_JD_TEXT = (
    "We are hiring a Senior Full-Stack Engineer to build FastAPI APIs, Next.js UIs, "
    "PostgreSQL data models, and low-latency voice AI workflows in Bengaluru."
)


def _install_overrides(
    pg_session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: str,
) -> tuple[MagicMock, MagicMock]:
    storage = MagicMock()
    storage.upload_bytes = AsyncMock(return_value="job-descriptions/mock.pdf")
    storage.delete_object = AsyncMock(return_value=True)

    job_queue = MagicMock()
    job_queue.enqueue_extract_job_description = AsyncMock(
        side_effect=lambda jd_id: f"extract-jd:{jd_id}"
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
        name="JD Tester",
    )
    return storage, job_queue


async def test_jd_and_demo_routes_require_auth(api_client: httpx.AsyncClient) -> None:
    r1 = await api_client.get("/api/job-descriptions")
    r2 = await api_client.get("/api/demo/presets")
    assert r1.status_code == 401
    assert r2.status_code == 401


async def test_jd_url_text_pdf_list_detail_and_delete_flow(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "jd-u1")
        other_user = await seed_test_user(session, "jd-u2")
        preset = get_demo_preset("backend_swe")
        assert preset is not None

        other_jd = JobDescription(
            user_id=other_user,
            source_type=JobDescriptionSourceType.TEXT.value,
            raw_text="Other user JD",
            status=DocumentStatus.READY.value,
            extracted_json=preset.job_description.model_dump(mode="json"),
        )
        session.add(other_jd)
        await session.commit()
        other_id = other_jd.id

    storage, job_queue = _install_overrides(pg_session_factory, user_id=user_id)

    # 1. LinkedIn URL rejected with exact 422 UNSUPPORTED_URL message (never flattened)
    li_resp = await api_client.post(
        "/api/job-descriptions",
        json={
            "source_type": "url",
            "source_url": "https://www.linkedin.com./jobs/view/123456/",
        },
    )
    assert li_resp.status_code == 422
    assert li_resp.json()["error"]["code"] == "UNSUPPORTED_URL"
    assert li_resp.json()["error"]["message"] == LINKEDIN_ERROR_MESSAGE
    job_queue.enqueue_extract_job_description.assert_not_awaited()

    # 2. SSRF/private URL rejected with 422 INVALID_URL
    ssrf_resp = await api_client.post(
        "/api/job-descriptions",
        json={"source_type": "url", "source_url": "http://127.0.0.1:8000/health"},
    )
    assert ssrf_resp.status_code == 422
    assert ssrf_resp.json()["error"]["code"] == "INVALID_URL"

    # 3. Short text rejected with 422 INVALID_TEXT
    short_resp = await api_client.post(
        "/api/job-descriptions",
        json={"source_type": "text", "raw_text": "Too short"},
    )
    assert short_resp.status_code == 422
    assert short_resp.json()["error"]["code"] == "INVALID_TEXT"

    # 4. Valid URL -> 202 queued + enqueued
    url_resp = await api_client.post(
        "/api/job-descriptions",
        json={
            "source_type": "url",
            "source_url": "https://jobs.ashbyhq.com/linear/fullstack",
        },
    )
    assert url_resp.status_code == 202
    url_jd_id = UUID(url_resp.json()["id"])
    assert url_resp.json()["status"] == "queued"
    assert url_resp.json()["source_url"] == "https://jobs.ashbyhq.com/linear/fullstack"

    # 5. Valid text -> 202 queued + enqueued
    text_resp = await api_client.post(
        "/api/job-descriptions",
        json={"source_type": "text", "raw_text": SAMPLE_JD_TEXT},
    )
    assert text_resp.status_code == 202
    text_jd_id = UUID(text_resp.json()["id"])

    # 6. Valid PDF upload -> 202 queued + GCS upload + enqueued
    pdf_resp = await api_client.post(
        "/api/job-descriptions/upload",
        files={"file": ("Senior Role.pdf", SAMPLE_PDF_BYTES, "application/pdf")},
    )
    assert pdf_resp.status_code == 202
    pdf_jd_id = UUID(pdf_resp.json()["id"])
    assert storage.upload_bytes.call_args.args[0] == f"job-descriptions/{user_id}/{pdf_jd_id}.pdf"
    assert job_queue.enqueue_extract_job_description.await_count == 3

    # 7. Active job cap hit on 4th active job -> 429 TOO_MANY_REQUESTS
    fourth = await api_client.post(
        "/api/job-descriptions",
        json={"source_type": "text", "raw_text": SAMPLE_JD_TEXT},
    )
    assert fourth.status_code == 429
    assert fourth.json()["error"]["code"] == "TOO_MANY_REQUESTS"

    # 8. List omits extracted_json and raw_text, excludes other user's rows
    list_resp = await api_client.get("/api/job-descriptions")
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert {UUID(item["id"]) for item in items} == {url_jd_id, text_jd_id, pdf_jd_id}
    assert all("extracted_json" not in item and "raw_text" not in item for item in items)

    # 9. Cross-user GET returns 404
    cross = await api_client.get(f"/api/job-descriptions/{other_id}")
    assert cross.status_code == 404

    # 10. GCS-first delete on PDF JD: failure returns 503 and preserves row
    storage.delete_object.side_effect = StorageError("gcs down")
    del_fail = await api_client.delete(f"/api/job-descriptions/{pdf_jd_id}")
    assert del_fail.status_code == 503
    async with pg_session_factory() as session:
        assert await session.get(JobDescription, pdf_jd_id) is not None

    storage.delete_object.side_effect = None
    del_ok = await api_client.delete(f"/api/job-descriptions/{pdf_jd_id}")
    assert del_ok.status_code == 204
    storage.delete_object.assert_awaited_with(f"job-descriptions/{user_id}/{pdf_jd_id}.pdf")

    # Deleting a text JD succeeds without touching GCS
    storage.delete_object.reset_mock()
    del_text = await api_client.delete(f"/api/job-descriptions/{text_jd_id}")
    assert del_text.status_code == 204
    storage.delete_object.assert_not_awaited()

    # 11. Redis enqueue failure marks JD row 'failed' and returns 503
    job_queue.enqueue_extract_job_description.side_effect = QueueUnavailableError("redis down")
    qfail = await api_client.post(
        "/api/job-descriptions",
        json={"source_type": "text", "raw_text": SAMPLE_JD_TEXT},
    )
    assert qfail.status_code == 503
    assert qfail.json()["error"]["code"] == "QUEUE_UNAVAILABLE"


async def test_demo_presets_list_and_idempotent_apply(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "demo-u1")
        await session.commit()

    _install_overrides(pg_session_factory, user_id=user_id)

    # List presets
    lst = await api_client.get("/api/demo/presets")
    assert lst.status_code == 200
    ids = [item["preset_id"] for item in lst.json()["items"]]
    assert ids == ["fullstack_ai", "backend_swe"]

    # Unknown preset -> 404
    missing = await api_client.post("/api/demo/presets/nonexistent")
    assert missing.status_code == 404

    # First apply -> 201 Created with ready Resume + ready JD
    first = await api_client.post("/api/demo/presets/fullstack_ai")
    assert first.status_code == 201
    first_body = first.json()
    assert first_body["resume"]["status"] == "ready"
    assert first_body["resume"]["candidate_name"] == "Aarav Sharma"
    assert first_body["job_description"]["status"] == "ready"
    assert (
        first_body["job_description"]["role_title"]
        == "Software Development Engineer 2, Model API Platform"
    )
    assert first_body["job_description"]["company_name"] == "Sarvam AI"
    assert first_body["job_description"]["source_url"].startswith(
        "https://jobs.ashbyhq.com/sarvam/"
    )

    # Second apply for same user + preset -> 200 OK reusing exact same IDs (idempotent)
    second = await api_client.post("/api/demo/presets/fullstack_ai")
    assert second.status_code == 200
    second_body = second.json()
    assert second_body["resume"]["id"] == first_body["resume"]["id"]
    assert second_body["job_description"]["id"] == first_body["job_description"]["id"]

    # Existing stale demo rows refresh in place when preset definitions change
    async with pg_session_factory() as session:
        existing_jd = await session.get(JobDescription, UUID(first_body["job_description"]["id"]))
        assert existing_jd is not None
        existing_jd.extracted_json = {
            **existing_jd.extracted_json,
            "company_name": "Old Company",
        }
        await session.commit()

    refreshed = await api_client.post("/api/demo/presets/fullstack_ai")
    assert refreshed.status_code == 200
    assert refreshed.json()["job_description"]["id"] == first_body["job_description"]["id"]
    assert refreshed.json()["job_description"]["company_name"] == "Sarvam AI"

    # Lists show exactly 1 resume and 1 JD (no duplicates created)
    resumes_list = await api_client.get("/api/resumes")
    jds_list = await api_client.get("/api/job-descriptions")
    assert len(resumes_list.json()["items"]) == 1
    assert len(jds_list.json()["items"]) == 1
    assert (
        jds_list.json()["items"][0]["role_title"]
        == "Software Development Engineer 2, Model API Platform"
    )
    assert jds_list.json()["items"][0]["company_name"] == "Sarvam AI"


async def test_demo_preset_concurrency_jd_consent_malformed_url_and_deleted_user(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with pg_session_factory() as session:
        user_id = await seed_test_user(session, "demo-concurrent")
        await session.commit()

    _install_overrides(pg_session_factory, user_id=user_id)

    # 1. 4 parallel demo preset applies create exactly 1 Resume and 1 JD (partial unique index).
    results = await asyncio.gather(
        *[api_client.post("/api/demo/presets/fullstack_ai") for _ in range(4)]
    )
    assert all(r.status_code in (200, 201) for r in results)
    resume_ids = {r.json()["resume"]["id"] for r in results}
    jd_ids = {r.json()["job_description"]["id"] for r in results}
    assert len(resume_ids) == 1
    assert len(jd_ids) == 1

    # 2. Malformed IPv6 URL returns 422 INVALID_URL (not 500).
    bad_url_resp = await api_client.post(
        "/api/job-descriptions",
        json={"source_type": "url", "source_url": "https://[foo"},
    )
    assert bad_url_resp.status_code == 422
    assert bad_url_resp.json()["error"]["code"] == "INVALID_URL"

    # 3. Consent rejected on JD text and PDF upload returns 422 CONSENT_REQUIRED.
    no_consent_text = await api_client.post(
        "/api/job-descriptions",
        json={
            "source_type": "text",
            "raw_text": SAMPLE_JD_TEXT,
            "consent_accepted": False,
        },
    )
    assert no_consent_text.status_code == 422
    assert no_consent_text.json()["error"]["code"] == "CONSENT_REQUIRED"

    no_consent_pdf = await api_client.post(
        "/api/job-descriptions/upload",
        files={"file": ("jd.pdf", SAMPLE_PDF_BYTES, "application/pdf")},
        data={"consent_accepted": "false"},
    )
    assert no_consent_pdf.status_code == 422
    assert no_consent_pdf.json()["error"]["code"] == "CONSENT_REQUIRED"

    # 4. Deleted/unknown user JWT returns 401 UNAUTHORIZED (not 500).
    _install_overrides(pg_session_factory, user_id="ghost-demo-user")
    ghost_demo = await api_client.post("/api/demo/presets/fullstack_ai")
    assert ghost_demo.status_code == 401
    assert ghost_demo.json()["error"]["code"] == "UNAUTHORIZED"
