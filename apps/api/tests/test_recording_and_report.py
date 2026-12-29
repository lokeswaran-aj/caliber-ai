"""Real-PostgreSQL integration tests for Module 5 (recording-and-report)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.auth import AuthenticatedUser, get_current_user
from caliber_api.config import ApiSettings
from caliber_api.db import get_db_session
from caliber_api.main import app
from caliber_api.models import (
    Interview,
    InterviewEvent,
    InterviewReport,
    InterviewStatus,
    ReportStatus,
    TranscriptTurn,
    better_auth_user_table,
    utcnow,
)
from caliber_api.queue import QueueUnavailableError, get_job_queue
from caliber_api.routes import internal_interviews as internal_route_mod
from caliber_api.routes.intake_helpers import get_storage
from caliber_api.routes.interviews import MAX_AUDIO_STREAM_CHUNK_BYTES
from caliber_api.worker import reaper as reaper_mod
from caliber_api.worker import report_jobs as report_jobs_mod
from caliber_shared.schemas import (
    EvidenceMoment,
    InterviewBrief,
    InterviewReportData,
    InterviewTopic,
    RubricScores,
    TopicEvaluation,
)
from caliber_shared.storage import ObjectNotFoundError, SignedUploadTarget, StorageError


class FakeObjectStorage:
    """In-memory ObjectStorage test double supporting byte-range downloads & signed URLs."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.fail_delete: bool = False

    async def upload_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> str:
        self.objects[key] = (bytes(data), content_type)
        return key

    async def create_signed_upload_url(
        self,
        key: str,
        *,
        content_type: str,
        expiration_sec: int = 900,
    ) -> SignedUploadTarget:
        return SignedUploadTarget(
            url=f"https://storage.fake.local/upload/{key}",
            method="PUT",
            headers={"Content-Type": content_type},
            object_key=key,
        )

    async def get_object_size(self, key: str) -> int:
        if key not in self.objects:
            raise ObjectNotFoundError(key)
        return len(self.objects[key][0])

    async def download_bytes(self, key: str) -> bytes:
        if key not in self.objects:
            raise ObjectNotFoundError(key)
        return self.objects[key][0]

    async def download_range(
        self,
        key: str,
        *,
        start: int | None = None,
        end: int | None = None,
    ) -> bytes:
        if key not in self.objects:
            raise ObjectNotFoundError(key)
        data = self.objects[key][0]
        s = start or 0
        e = len(data) - 1 if end is None else end
        return data[s : e + 1]

    async def delete_object(self, key: str) -> bool:
        if self.fail_delete:
            raise StorageError("Simulated GCS delete outage")
        return self.objects.pop(key, None) is not None


class FakeJobQueue:
    """Minimal JobQueue test double recording enqueued evaluation jobs."""

    def __init__(self) -> None:
        self.enqueued_evaluations: list[tuple[UUID, bool]] = []
        self.fail_enqueue: bool = False

    async def enqueue_evaluate_interview(
        self,
        interview_id: UUID,
        *,
        unique_retry: bool = False,
    ) -> str:
        if self.fail_enqueue:
            raise QueueUnavailableError("Simulated Redis outage")
        self.enqueued_evaluations.append((interview_id, unique_retry))
        return f"eval:{interview_id}"


def _sample_brief(interview_id: str) -> dict[str, object]:
    return InterviewBrief(
        brief_id=interview_id,
        candidate_name="Aarav Mehta",
        role_title="Senior Backend Engineer",
        company_context="Caliber AI builds voice evaluation systems.",
        candidate_summary="Experienced in Python, FastAPI, and PostgreSQL.",
        target_duration_min=15,
        keyterms=["FastAPI", "PostgreSQL"],
        topics=[
            InterviewTopic(
                id="topic-1",
                category="resume_deep_dive",
                title="Redis Caching",
                opening_question="Walk me through your Redis caching architecture.",
                key_concepts_to_probe=["eviction", "invalidation"],
                nudge_hints=["Think about cache stampedes."],
                target_minutes=7,
            ),
            InterviewTopic(
                id="topic-2",
                category="jd_technical",
                title="Postgres Concurrency",
                opening_question="How do you prevent double-booking in Postgres?",
                key_concepts_to_probe=["SELECT FOR UPDATE"],
                nudge_hints=["Think about row-level locking."],
                target_minutes=8,
            ),
        ],
    ).model_dump(mode="json")


def _sample_report_data() -> InterviewReportData:
    return InterviewReportData(
        overall_score=82,
        verdict="hire",
        executive_summary="Strong backend fundamentals with clear production instincts.",
        rubric=RubricScores(
            technical_depth=4,
            problem_solving=4,
            communication=5,
            system_design=4,
        ),
        strengths=["Explained row-level locking trade-offs cleanly"],
        improvements=["Could expand on cache stampede protection"],
        next_round_focus=["Deep dive on multi-region cache invalidation"],
        total_nudges=1,
        total_stuck=0,
        topics=[
            TopicEvaluation(
                topic_id="topic-1",
                title="Redis Caching",
                category="resume_deep_dive",
                covered=True,
                score=4,
                nudge_count=1,
                stuck_count=0,
                what_went_well=["Good TTL strategy"],
                gaps=["Missed singleflight coalescing"],
                evidence=[
                    EvidenceMoment(
                        turn_index=1,
                        offset_sec=15.0,
                        speaker="candidate",
                        quote="We used Redis with write-through updates.",
                        note="Clear architectural choice.",
                    )
                ],
                ideal_answer="Combine write-through with singleflight request coalescing.",
            ),
            TopicEvaluation(
                topic_id="topic-2",
                title="Postgres Concurrency",
                category="jd_technical",
                covered=True,
                score=4,
                nudge_count=0,
                stuck_count=0,
                what_went_well=["Identified lock ordering"],
                gaps=[],
                evidence=[],
                ideal_answer="Use SELECT FOR UPDATE SKIP LOCKED for worker queues.",
            ),
        ],
    )


async def _seed_interview(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: str,
    status: str = InterviewStatus.IN_PROGRESS.value,
    room_name: str | None = None,
    job_id: str = "AJ_1:n1",
) -> tuple[UUID, str]:
    iv_id = uuid4()
    resolved_room = room_name or f"interview-{iv_id}-abcd1234"
    now = utcnow()
    async with session_factory() as session:
        await session.execute(
            pg_insert(better_auth_user_table)
            .values(id=user_id)
            .on_conflict_do_nothing(index_elements=["id"])
        )
        session.add(
            Interview(
                id=iv_id,
                user_id=user_id,
                role_title="Senior Backend Engineer",
                company_name="Caliber AI",
                target_duration_min=15,
                status=status,
                livekit_room_name=resolved_room,
                agent_job_id=job_id,
                started_at=now - timedelta(minutes=10),
                ended_at=now if status == InterviewStatus.COMPLETED.value else None,
                interview_plan_json=_sample_brief(str(iv_id)),
            )
        )
        await session.commit()
    return iv_id, resolved_room


@pytest.fixture
def report_test_env(
    pg_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
):
    storage = FakeObjectStorage()
    queue = FakeJobQueue()
    user_holder = {
        "user": AuthenticatedUser(user_id="report-user-1", email="u1@test.dev", name="Aarav")
    }

    async def _get_session() -> AsyncIterator[AsyncSession]:
        async with pg_session_factory() as session:
            yield session

    monkeypatch.setattr(
        internal_route_mod,
        "get_settings",
        lambda: ApiSettings(_env_file=None, internal_api_secret="secret-report-test"),
    )
    app.dependency_overrides[get_db_session] = _get_session
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_current_user] = lambda: user_holder["user"]

    yield {"storage": storage, "queue": queue, "user_holder": user_holder}
    app.dependency_overrides.clear()


async def test_recording_upload_complete_worker_report_audio_range_and_delete(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
    report_test_env: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage: FakeObjectStorage = report_test_env["storage"]  # type: ignore[assignment]
    queue: FakeJobQueue = report_test_env["queue"]  # type: ignore[assignment]
    internal_headers = {"X-Internal-Secret": "secret-report-test"}

    iv_id, room_name = await _seed_interview(
        pg_session_factory,
        user_id="report-user-1",
        status=InterviewStatus.IN_PROGRESS.value,
    )

    # 1. Blind invariant: GET /report returns 409 before completion.
    pre_resp = await api_client.get(f"/api/interviews/{iv_id}/report")
    assert pre_resp.status_code == 409
    assert pre_resp.json()["error"]["code"] == "INTERVIEW_NOT_COMPLETED"

    # 2. Upload recording via internal endpoint.
    audio_payload = b"ID3" + bytes(range(256)) * 4  # 1027 bytes
    upload_resp = await api_client.post(
        f"/internal/interviews/{iv_id}/recording",
        params={"room_name": room_name},
        headers={**internal_headers, "Content-Type": "audio/mpeg"},
        content=audio_payload,
    )
    assert upload_resp.status_code == 200
    upload_body = upload_resp.json()
    assert upload_body["audio_size_bytes"] == len(audio_payload)
    audio_key = upload_body["audio_object_key"]
    assert audio_key in storage.objects

    # 3. Complete interview with eligible transcript (>= 50% topics covered).
    complete_payload = {
        "reason": "completed",
        "room_name": room_name,
        "duration_sec": 420.0,
        "final_phase": "wrap_up",
        "completed": True,
        "turns": [
            {
                "turn_index": 0,
                "speaker": "interviewer",
                "content": "Walk me through your Redis cache.",
                "start_offset_sec": 5.0,
                "end_offset_sec": 10.0,
                "topic_id": "topic-1",
            },
            {
                "turn_index": 1,
                "speaker": "candidate",
                "content": "We used Redis with write-through updates.",
                "start_offset_sec": 15.0,
                "end_offset_sec": 35.0,
                "topic_id": "topic-1",
            },
            {
                "turn_index": 2,
                "speaker": "interviewer",
                "content": "How do you prevent double-booking?",
                "start_offset_sec": 180.0,
                "end_offset_sec": 186.0,
                "topic_id": "topic-2",
            },
            {
                "turn_index": 3,
                "speaker": "candidate",
                "content": "SELECT FOR UPDATE with consistent lock ordering.",
                "start_offset_sec": 190.0,
                "end_offset_sec": 215.0,
                "topic_id": "topic-2",
            },
        ],
        "events": [
            {
                "event_type": "topic_start",
                "phase": "technical",
                "topic_id": "topic-2",
                "offset_sec": 178.0,
                "summary": "Postgres Concurrency",
            }
        ],
    }
    complete_resp = await api_client.post(
        f"/internal/interviews/{iv_id}/complete",
        headers=internal_headers,
        json=complete_payload,
    )
    assert complete_resp.status_code == 200
    assert complete_resp.json()["report_status"] == ReportStatus.PENDING.value
    assert complete_resp.json()["enqueued"] is True
    assert len(queue.enqueued_evaluations) == 1

    # Re-posting /complete while report is still pending re-enqueues the deterministic ARQ job
    # (rescuing a prior crash between commit and enqueue) without duplicating turns.
    complete_dup = await api_client.post(
        f"/internal/interviews/{iv_id}/complete",
        headers=internal_headers,
        json=complete_payload,
    )
    assert complete_dup.status_code == 200
    assert complete_dup.json()["enqueued"] is True
    assert len(queue.enqueued_evaluations) == 2

    async with pg_session_factory() as session:
        turns_count = len((await session.scalars(select(TranscriptTurn))).all())
        events_count = len((await session.scalars(select(InterviewEvent))).all())
    assert turns_count == 4
    assert events_count == 1

    # 4. Run ARQ evaluate_interview_job with mocked evaluator.
    monkeypatch.setattr(
        report_jobs_mod,
        "evaluate_interview_transcript",
        AsyncMock(return_value=_sample_report_data()),
    )
    ctx = {
        "session_factory": pg_session_factory,
        "sarvam_extractor": object(),
        "job_try": 1,
    }
    await report_jobs_mod.evaluate_interview_job(ctx, str(iv_id))

    # 5. GET /api/interviews/{id}/report returns complete report + turns + events + audio_url.
    report_resp = await api_client.get(f"/api/interviews/{iv_id}/report")
    assert report_resp.status_code == 200
    body = report_resp.json()
    assert body["report_status"] == "ready"
    assert body["has_audio"] is True
    assert body["audio_url"] == f"/api/interviews/{iv_id}/audio"
    assert body["report"]["overall_score"] == 82
    assert body["report"]["verdict"] == "hire"
    assert len(body["turns"]) == 4
    assert len(body["events"]) == 1

    # 6. Dashboard list endpoint exposes report summary fields.
    list_resp = await api_client.get("/api/interviews")
    assert list_resp.status_code == 200
    item = list_resp.json()["items"][0]
    assert item["report_status"] == "ready"
    assert item["overall_score"] == 82
    assert item["verdict"] == "hire"
    assert item["has_audio"] is True

    # 7. Audio endpoint serves 200 OK, 206 Partial Content, and 416 Invalid Range.
    audio_full = await api_client.get(f"/api/interviews/{iv_id}/audio")
    assert audio_full.status_code == 200
    assert audio_full.content == audio_payload
    assert audio_full.headers["accept-ranges"] == "bytes"
    assert audio_full.headers["cache-control"] == "private, no-store"

    audio_partial = await api_client.get(
        f"/api/interviews/{iv_id}/audio",
        headers={"Range": "bytes=10-49"},
    )
    assert audio_partial.status_code == 206
    assert audio_partial.content == audio_payload[10:50]
    assert audio_partial.headers["content-range"] == f"bytes 10-49/{len(audio_payload)}"

    audio_bad_range = await api_client.get(
        f"/api/interviews/{iv_id}/audio",
        headers={"Range": "bytes=99999-100000"},
    )
    assert audio_bad_range.status_code == 416

    # 8. DELETE /api/interviews/{id} deletes DB rows AND stored audio object.
    del_resp = await api_client.delete(f"/api/interviews/{iv_id}")
    assert del_resp.status_code == 204
    assert audio_key not in storage.objects


async def test_short_session_marks_too_short_without_enqueueing_and_retry_only_for_failed(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
    report_test_env: dict[str, object],
) -> None:
    queue: FakeJobQueue = report_test_env["queue"]  # type: ignore[assignment]
    internal_headers = {"X-Internal-Secret": "secret-report-test"}

    iv_id, room_name = await _seed_interview(
        pg_session_factory,
        user_id="report-user-1",
        status=InterviewStatus.IN_PROGRESS.value,
    )

    # Complete with only 1 short intro exchange -> too_short, NOT enqueued.
    resp = await api_client.post(
        f"/internal/interviews/{iv_id}/complete",
        headers=internal_headers,
        json={
            "reason": "candidate_left",
            "room_name": room_name,
            "duration_sec": 35.0,
            "final_phase": "intro",
            "completed": False,
            "turns": [
                {
                    "turn_index": 0,
                    "speaker": "interviewer",
                    "content": "Hi, ready to begin?",
                    "start_offset_sec": 1.0,
                    "end_offset_sec": 4.0,
                },
                {
                    "turn_index": 1,
                    "speaker": "candidate",
                    "content": "Actually I need to drop.",
                    "start_offset_sec": 6.0,
                    "end_offset_sec": 9.0,
                },
            ],
            "events": [],
        },
    )
    assert resp.status_code == 200
    assert resp.json()["report_status"] == ReportStatus.TOO_SHORT.value
    assert resp.json()["enqueued"] is False
    assert len(queue.enqueued_evaluations) == 0

    report_resp = await api_client.get(f"/api/interviews/{iv_id}/report")
    assert report_resp.status_code == 200
    assert report_resp.json()["report_status"] == "too_short"
    assert report_resp.json()["too_short_reason"] is not None
    assert len(report_resp.json()["turns"]) == 2

    # Retrying a too_short report returns 409 REPORT_NOT_RETRYABLE.
    retry_too_short = await api_client.post(f"/api/interviews/{iv_id}/report/retry")
    assert retry_too_short.status_code == 409
    assert retry_too_short.json()["error"]["code"] == "REPORT_NOT_RETRYABLE"

    # Simulate an eligible interview whose report failed -> retry re-enqueues cleanly.
    async with pg_session_factory() as session:
        report = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == iv_id)
        )
        assert report is not None
        report.status = ReportStatus.FAILED.value
        report.duration_sec = 500.0
        report.error_message = "Transient LLM outage"
        session.add_all(
            [
                TranscriptTurn(
                    interview_id=iv_id,
                    turn_index=2,
                    speaker="candidate",
                    content="I use Redis for read-heavy endpoints.",
                    start_offset_sec=50.0,
                    end_offset_sec=70.0,
                    topic_id="topic-1",
                ),
                TranscriptTurn(
                    interview_id=iv_id,
                    turn_index=3,
                    speaker="candidate",
                    content="And SELECT FOR UPDATE for concurrency.",
                    start_offset_sec=200.0,
                    end_offset_sec=230.0,
                    topic_id="topic-2",
                ),
            ]
        )
        await session.commit()

    retry_ok = await api_client.post(f"/api/interviews/{iv_id}/report/retry")
    assert retry_ok.status_code == 200
    assert retry_ok.json()["report_status"] == "pending"
    assert len(queue.enqueued_evaluations) == 1
    assert queue.enqueued_evaluations[0] == (iv_id, True)


async def test_signed_url_upload_above_11mib_and_chunked_streaming_audio(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
    report_test_env: dict[str, object],
) -> None:
    """C1 + H8: recordings >11 MiB upload via signed URL and stream in bounded chunks."""
    storage: FakeObjectStorage = report_test_env["storage"]  # type: ignore[assignment]
    internal_headers = {"X-Internal-Secret": "secret-report-test"}
    iv_id, room_name = await _seed_interview(
        pg_session_factory,
        user_id="report-user-1",
        status=InterviewStatus.COMPLETED.value,
    )

    twelve_mib = 12 * 1024 * 1024
    # 1. Mint signed upload URL for a 12 MiB recording (exceeds global 11 MiB API body cap).
    url_resp = await api_client.post(
        f"/internal/interviews/{iv_id}/recording/upload-url",
        headers=internal_headers,
        json={
            "room_name": room_name,
            "content_type": "audio/mpeg",
            "expected_size_bytes": twelve_mib,
        },
    )
    assert url_resp.status_code == 200
    url_data = url_resp.json()
    object_key = url_data["object_key"]
    assert url_data["upload_method"] == "PUT"

    # 2. Simulate agent streaming 12 MiB directly to GCS.
    large_audio = (b"A" * 1024) * (12 * 1024)
    await storage.upload_bytes(object_key, large_audio, content_type="audio/mpeg")

    # 3. Finalize metadata with FastAPI.
    fin_resp = await api_client.post(
        f"/internal/interviews/{iv_id}/recording/finalize",
        headers=internal_headers,
        json={
            "room_name": room_name,
            "object_key": object_key,
            "content_type": "audio/mpeg",
        },
    )
    assert fin_resp.status_code == 200
    assert fin_resp.json()["audio_size_bytes"] == twelve_mib

    # 4. Open-ended Range: bytes=0- is capped to MAX_AUDIO_STREAM_CHUNK_BYTES (2 MiB).
    range_resp = await api_client.get(
        f"/api/interviews/{iv_id}/audio",
        headers={"Range": "bytes=0-"},
    )
    assert range_resp.status_code == 206
    assert len(range_resp.content) == MAX_AUDIO_STREAM_CHUNK_BYTES
    assert (
        range_resp.headers["content-range"]
        == f"bytes 0-{MAX_AUDIO_STREAM_CHUNK_BYTES - 1}/{twelve_mib}"
    )

    # 5. Full GET without Range streams all 12 MiB with 200 OK.
    full_resp = await api_client.get(f"/api/interviews/{iv_id}/audio")
    assert full_resp.status_code == 200
    assert len(full_resp.content) == twelve_mib
    assert full_resp.headers["content-length"] == str(twelve_mib)

    # 6. RFC 7233 edge cases: 5000-digit range -> 416 (no 500); multi/unknown range -> 200.
    huge_range = await api_client.get(
        f"/api/interviews/{iv_id}/audio",
        headers={"Range": f"bytes={'9' * 5000}-"},
    )
    assert huge_range.status_code == 416

    multi_range = await api_client.get(
        f"/api/interviews/{iv_id}/audio",
        headers={"Range": "bytes=0-10, 20-30"},
    )
    assert multi_range.status_code == 200

    unknown_unit = await api_client.get(
        f"/api/interviews/{iv_id}/audio",
        headers={"Range": "items=0-10"},
    )
    assert unknown_unit.status_code == 200


async def test_orphaned_completed_interview_terminal_state_and_reaper_creates_failed_rows(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
    report_test_env: dict[str, object],
) -> None:
    """C2: completed interviews without a report row never stay pending forever."""
    old_iv_id, _ = await _seed_interview(
        pg_session_factory,
        user_id="report-user-1",
        status=InterviewStatus.COMPLETED.value,
    )
    stale_in_progress_id, _ = await _seed_interview(
        pg_session_factory,
        user_id="report-user-1",
        status=InterviewStatus.IN_PROGRESS.value,
    )

    past = utcnow() - timedelta(hours=3)
    async with pg_session_factory() as session:
        old_iv = await session.get(Interview, old_iv_id)
        stale_iv = await session.get(Interview, stale_in_progress_id)
        assert old_iv is not None and stale_iv is not None
        old_iv.ended_at = past
        old_iv.updated_at = past
        stale_iv.started_at = past
        stale_iv.updated_at = past
        await session.commit()

    # Before reaper even runs, GET /report returns terminal failed (can_retry=False).
    resp = await api_client.get(f"/api/interviews/{old_iv_id}/report")
    assert resp.status_code == 200
    assert resp.json()["report_status"] == "failed"
    assert resp.json()["can_retry"] is False

    # Running reaper creates terminal failed InterviewReport rows for BOTH interviews.
    counts = await reaper_mod.reap_stale_jobs({"session_factory": pg_session_factory})
    assert counts["in_progress_interviews"] == 1
    assert counts["interview_reports"] == 2

    async with pg_session_factory() as session:
        r_old = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == old_iv_id)
        )
        r_stale = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == stale_in_progress_id)
        )
        assert r_old is not None and r_old.status == ReportStatus.FAILED.value
        assert r_stale is not None and r_stale.status == ReportStatus.FAILED.value


async def test_pii_deletion_gcs_first_and_mid_upload_delete_cleans_orphan(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
    report_test_env: dict[str, object],
) -> None:
    """H1: delete returns 503 if GCS fails (keeping row); finalize deletes orphan if vanished."""
    storage: FakeObjectStorage = report_test_env["storage"]  # type: ignore[assignment]
    internal_headers = {"X-Internal-Secret": "secret-report-test"}

    iv_id, room_name = await _seed_interview(
        pg_session_factory,
        user_id="report-user-1",
        status=InterviewStatus.COMPLETED.value,
    )
    key = f"recordings/report-user-1/{iv_id}/recording.mp3"
    await storage.upload_bytes(key, b"ID3voice-pii", content_type="audio/mpeg")
    fin = await api_client.post(
        f"/internal/interviews/{iv_id}/recording/finalize",
        headers=internal_headers,
        json={"room_name": room_name, "object_key": key, "content_type": "audio/mpeg"},
    )
    assert fin.status_code == 200

    # 1. Storage failure during DELETE -> 503 and DB row still exists.
    storage.fail_delete = True
    del_fail = await api_client.delete(f"/api/interviews/{iv_id}")
    assert del_fail.status_code == 503
    async with pg_session_factory() as session:
        assert await session.get(Interview, iv_id) is not None

    # 2. Storage recovers -> DELETE succeeds and removes both GCS object and DB row.
    storage.fail_delete = False
    del_ok = await api_client.delete(f"/api/interviews/{iv_id}")
    assert del_ok.status_code == 204
    assert key not in storage.objects

    # 3. Simulate recording uploaded for an interview that was deleted mid-upload -> finalize
    # returns 404 AND removes the orphaned GCS object.
    await storage.upload_bytes(key, b"ID3orphan-pii", content_type="audio/mpeg")
    orphan_fin = await api_client.post(
        f"/internal/interviews/{iv_id}/recording/finalize",
        headers=internal_headers,
        json={"room_name": room_name, "object_key": key, "content_type": "audio/mpeg"},
    )
    assert orphan_fin.status_code == 404
    assert key not in storage.objects


async def test_concurrent_finalize_and_complete_succeed_without_deadlock_or_500(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
    report_test_env: dict[str, object],
) -> None:
    """M3: overlapping /recording/finalize and /complete serialize cleanly via Interview lock."""
    storage: FakeObjectStorage = report_test_env["storage"]  # type: ignore[assignment]
    internal_headers = {"X-Internal-Secret": "secret-report-test"}
    iv_id, room_name = await _seed_interview(
        pg_session_factory,
        user_id="report-user-1",
        status=InterviewStatus.IN_PROGRESS.value,
    )
    key = f"recordings/report-user-1/{iv_id}/recording.mp3"
    await storage.upload_bytes(key, b"ID3concurrent-audio", content_type="audio/mpeg")

    fin_req = api_client.post(
        f"/internal/interviews/{iv_id}/recording/finalize",
        headers=internal_headers,
        json={"room_name": room_name, "object_key": key, "content_type": "audio/mpeg"},
    )
    comp_req = api_client.post(
        f"/internal/interviews/{iv_id}/complete",
        headers=internal_headers,
        json={
            "reason": "completed",
            "room_name": room_name,
            "duration_sec": 300.0,
            "final_phase": "wrap_up",
            "completed": True,
            "turns": [
                {
                    "turn_index": 0,
                    "speaker": "candidate",
                    "content": "Used Redis with write-through.",
                    "start_offset_sec": 10.0,
                    "end_offset_sec": 20.0,
                    "topic_id": "topic-1",
                },
                {
                    "turn_index": 1,
                    "speaker": "candidate",
                    "content": "Used SELECT FOR UPDATE.",
                    "start_offset_sec": 30.0,
                    "end_offset_sec": 45.0,
                    "topic_id": "topic-2",
                },
            ],
            "events": [
                {
                    "event_type": "topic_end",
                    "phase": "technical",
                    "topic_id": "topic-1",
                    "offset_sec": 25.0,
                    "summary": "PRIVATE AGENT ASSESSMENT: candidate struggled slightly. "
                    + ("Z" * 2500),  # Also tests M6 (>2000 chars truncated, not 422)
                }
            ],
        },
    )
    fin_resp, comp_resp = await asyncio.gather(fin_req, comp_req)
    assert fin_resp.status_code == 200
    assert comp_resp.status_code == 200

    # H6: GET /report must NOT leak private assessment text; resolves planned topic title instead.
    rep = await api_client.get(f"/api/interviews/{iv_id}/report")
    assert rep.status_code == 200
    events = rep.json()["events"]
    assert len(events) == 1
    assert events[0]["summary"] == "Redis Caching"
    assert "PRIVATE AGENT ASSESSMENT" not in (events[0]["summary"] or "")


async def test_stale_worker_claim_cannot_overwrite_finished_report(
    pg_session_factory: async_sessionmaker[AsyncSession],
    report_test_env: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """M4: a stale evaluate_interview_job cannot overwrite a report finished by a newer run."""
    iv_id, _ = await _seed_interview(
        pg_session_factory,
        user_id="report-user-1",
        status=InterviewStatus.COMPLETED.value,
    )
    async with pg_session_factory() as session:
        session.add(
            InterviewReport(
                interview_id=iv_id,
                status=ReportStatus.PENDING.value,
                duration_sec=300.0,
            )
        )
        session.add_all(
            [
                TranscriptTurn(
                    interview_id=iv_id,
                    turn_index=0,
                    speaker="candidate",
                    content="Turn 1",
                    start_offset_sec=10.0,
                    end_offset_sec=20.0,
                    topic_id="topic-1",
                ),
                TranscriptTurn(
                    interview_id=iv_id,
                    turn_index=1,
                    speaker="candidate",
                    content="Turn 2",
                    start_offset_sec=30.0,
                    end_offset_sec=40.0,
                    topic_id="topic-2",
                ),
            ]
        )
        await session.commit()

    async def _slow_eval(**_kwargs):
        # Simulate another worker/retry finishing and marking the report READY while we ran.
        async with pg_session_factory() as other_session:
            rep = await other_session.scalar(
                select(InterviewReport).where(InterviewReport.interview_id == iv_id)
            )
            assert rep is not None
            rep.status = ReportStatus.READY.value
            rep.overall_score = 91
            rep.verdict = "strong_hire"
            rep.updated_at = utcnow() + timedelta(seconds=5)
            await other_session.commit()
        return _sample_report_data()  # overall_score=82 (stale!)

    monkeypatch.setattr(report_jobs_mod, "evaluate_interview_transcript", _slow_eval)
    await report_jobs_mod.evaluate_interview_job(
        {"session_factory": pg_session_factory, "sarvam_extractor": object(), "job_try": 1},
        str(iv_id),
    )

    async with pg_session_factory() as session:
        rep = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == iv_id)
        )
        assert rep is not None
        assert rep.status == ReportStatus.READY.value
        assert rep.overall_score == 91  # Newer result preserved, stale 82 ignored!


async def test_security_auth_cross_user_corrupt_retry_and_queue_failure(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
    report_test_env: dict[str, object],
) -> None:
    """Covers M7, M8, M9, wrong secret/room, cross-user 404, and queue failure."""
    queue: FakeJobQueue = report_test_env["queue"]  # type: ignore[assignment]
    user_holder: dict[str, AuthenticatedUser] = report_test_env["user_holder"]  # type: ignore[assignment]
    internal_headers = {"X-Internal-Secret": "secret-report-test"}

    # 1. M9: /complete on a 'ready' interview is rejected (409), and missing room_name is 422.
    ready_id, ready_room = await _seed_interview(
        pg_session_factory,
        user_id="report-user-1",
        status=InterviewStatus.READY.value,
    )
    missing_room = await api_client.post(
        f"/internal/interviews/{ready_id}/complete",
        headers=internal_headers,
        json={"reason": "completed", "turns": []},
    )
    assert missing_room.status_code == 422

    wrong_state = await api_client.post(
        f"/internal/interviews/{ready_id}/complete",
        headers=internal_headers,
        json={"reason": "completed", "room_name": ready_room, "turns": []},
    )
    assert wrong_state.status_code == 409

    # Wrong secret -> 401; wrong room -> 409 NOT_OWNER.
    bad_secret = await api_client.post(
        f"/internal/interviews/{ready_id}/recording/upload-url",
        headers={"X-Internal-Secret": "wrong-secret"},
        json={"room_name": ready_room},
    )
    assert bad_secret.status_code == 401

    iv_id, room_name = await _seed_interview(
        pg_session_factory,
        user_id="report-user-1",
        status=InterviewStatus.IN_PROGRESS.value,
    )
    wrong_room = await api_client.post(
        f"/internal/interviews/{iv_id}/recording/upload-url",
        headers=internal_headers,
        json={"room_name": "someone-elses-room"},
    )
    assert wrong_room.status_code == 409
    assert wrong_room.json()["error"]["code"] == "NOT_OWNER"

    # 2. Queue unavailable on /complete marks report failed cleanly instead of 500.
    queue.fail_enqueue = True
    comp_q_fail = await api_client.post(
        f"/internal/interviews/{iv_id}/complete",
        headers=internal_headers,
        json={
            "reason": "completed",
            "room_name": room_name,
            "duration_sec": 300.0,
            "final_phase": "wrap_up",
            "completed": True,
            "turns": [
                {
                    "turn_index": 0,
                    "speaker": "candidate",
                    "content": "Answer 1",
                    "start_offset_sec": 10.0,
                    "end_offset_sec": 20.0,
                    "topic_id": "topic-1",
                },
                {
                    "turn_index": 1,
                    "speaker": "candidate",
                    "content": "Answer 2",
                    "start_offset_sec": 30.0,
                    "end_offset_sec": 45.0,
                    "topic_id": "topic-2",
                },
            ],
        },
    )
    assert comp_q_fail.status_code == 200
    assert comp_q_fail.json()["report_status"] == "failed"
    assert comp_q_fail.json()["enqueued"] is False
    queue.fail_enqueue = False

    # 3. Cross-user access returns 404 across report, retry, audio, and delete.
    user_holder["user"] = AuthenticatedUser(
        user_id="other-user-2", email="u2@test.dev", name="Other"
    )
    assert (await api_client.get(f"/api/interviews/{iv_id}/report")).status_code == 404
    assert (await api_client.post(f"/api/interviews/{iv_id}/report/retry")).status_code == 404
    assert (await api_client.get(f"/api/interviews/{iv_id}/audio")).status_code == 404
    assert (await api_client.delete(f"/api/interviews/{iv_id}")).status_code == 404

    # 4. M7 & M8: Corrupt 'ready' report sets can_retry=True and allows retry;
    # invalid plan returns 409 INVALID_INTERVIEW_PLAN (not 500).
    user_holder["user"] = AuthenticatedUser(
        user_id="report-user-1", email="u1@test.dev", name="Aarav"
    )
    async with pg_session_factory() as session:
        rep = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == iv_id)
        )
        assert rep is not None
        rep.status = ReportStatus.READY.value
        rep.report_json = {"corrupt": "payload"}
        await session.commit()

    corrupt_get = await api_client.get(f"/api/interviews/{iv_id}/report")
    assert corrupt_get.status_code == 200
    assert corrupt_get.json()["report"] is None
    assert corrupt_get.json()["can_retry"] is True

    corrupt_retry = await api_client.post(f"/api/interviews/{iv_id}/report/retry")
    assert corrupt_retry.status_code == 200
    assert corrupt_retry.json()["report_status"] == "pending"

    async with pg_session_factory() as session:
        iv = await session.get(Interview, iv_id)
        rep = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == iv_id)
        )
        assert iv is not None and rep is not None
        iv.interview_plan_json = {"broken": True}
        rep.status = ReportStatus.FAILED.value
        await session.commit()

    invalid_plan_retry = await api_client.post(f"/api/interviews/{iv_id}/report/retry")
    assert invalid_plan_retry.status_code == 409
    assert invalid_plan_retry.json()["error"]["code"] == "INVALID_INTERVIEW_PLAN"


async def test_recording_finalize_during_evaluation_does_not_clobber_worker_claim_token(
    api_client: httpx.AsyncClient,
    pg_session_factory: async_sessionmaker[AsyncSession],
    report_test_env: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: POST /recording/finalize arriving mid-evaluation must not stall the report."""
    storage: FakeObjectStorage = report_test_env["storage"]  # type: ignore[assignment]
    internal_headers = {"X-Internal-Secret": "secret-report-test"}

    iv_id, room_name = await _seed_interview(
        pg_session_factory,
        user_id="report-user-1",
        status=InterviewStatus.IN_PROGRESS.value,
    )

    # 1. Agent completes the interview first (creates pending report row).
    comp_resp = await api_client.post(
        f"/internal/interviews/{iv_id}/complete",
        headers=internal_headers,
        json={
            "reason": "completed",
            "room_name": room_name,
            "duration_sec": 300.0,
            "final_phase": "wrap_up",
            "completed": True,
            "turns": [
                {
                    "turn_index": 0,
                    "speaker": "interviewer",
                    "content": "Walk me through your Redis caching architecture.",
                    "start_offset_sec": 5.0,
                    "end_offset_sec": 10.0,
                    "topic_id": "topic-1",
                },
                {
                    "turn_index": 1,
                    "speaker": "candidate",
                    "content": "We used Redis with write-through updates and TTL jitter.",
                    "start_offset_sec": 11.0,
                    "end_offset_sec": 28.0,
                    "topic_id": "topic-1",
                },
                {
                    "turn_index": 2,
                    "speaker": "interviewer",
                    "content": "How do you prevent double-booking in Postgres?",
                    "start_offset_sec": 30.0,
                    "end_offset_sec": 35.0,
                    "topic_id": "topic-2",
                },
                {
                    "turn_index": 3,
                    "speaker": "candidate",
                    "content": "We use SELECT FOR UPDATE with consistent lock ordering.",
                    "start_offset_sec": 36.0,
                    "end_offset_sec": 55.0,
                    "topic_id": "topic-2",
                },
            ],
        },
    )
    assert comp_resp.status_code == 200
    assert comp_resp.json()["report_status"] == "pending"

    # 2. Simulate /recording/finalize landing AFTER evaluate_interview_job claimed the row
    #    and BEFORE evaluate_interview_job persists its result.
    audio_payload = b"ID3" + b"\x01\x02\x03" * 200
    audio_key = f"recordings/report-user-1/{iv_id}/recording.mp3"
    await storage.upload_bytes(audio_key, audio_payload, content_type="audio/mpeg")

    async def _eval_while_recording_finalizes(**_kwargs: object) -> InterviewReportData:
        fin_resp = await api_client.post(
            f"/internal/interviews/{iv_id}/recording/finalize",
            headers=internal_headers,
            json={
                "room_name": room_name,
                "object_key": audio_key,
                "content_type": "audio/mpeg",
            },
        )
        assert fin_resp.status_code == 200
        return _sample_report_data()

    monkeypatch.setattr(
        report_jobs_mod,
        "evaluate_interview_transcript",
        _eval_while_recording_finalizes,
    )

    await report_jobs_mod.evaluate_interview_job(
        {
            "session_factory": pg_session_factory,
            "sarvam_extractor": object(),
            "job_try": 1,
            "max_tries": 2,
        },
        str(iv_id),
    )

    # 3. Both the evaluated report AND the finalized audio metadata must be persisted.
    async with pg_session_factory() as session:
        rep = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == iv_id)
        )
        assert rep is not None
        assert rep.status == ReportStatus.READY.value
        assert rep.overall_score == 82
        assert rep.verdict == "hire"
        assert rep.audio_object_key == audio_key
        assert rep.audio_size_bytes == len(audio_payload)
