"""Unit and real-Postgres integration tests for Bulbul v4 Pro spoken coaching debriefs."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import wave
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from arq import Retry
from conftest import seed_test_user
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.auth import AuthenticatedUser, get_current_user
from caliber_api.db import get_db_session
from caliber_api.main import app
from caliber_api.models import (
    DebriefStatus,
    Interview,
    InterviewReport,
    InterviewStatus,
    ReportStatus,
    TranscriptTurn,
    utcnow,
)
from caliber_api.queue import GENERATE_DEBRIEF_JOB_NAME, QueueUnavailableError, get_job_queue
from caliber_api.routes.intake_helpers import get_storage
from caliber_api.services import (
    DEFAULT_DEBRIEF_MODEL,
    DEFAULT_DEBRIEF_SPEAKER,
    DebriefScriptRejectedError,
    DebriefSynthesizer,
    NonRetryableExtractionError,
    TransientExtractionError,
    build_debrief_gcs_key,
    concatenate_wav_chunks,
    resolve_debrief_segments,
    sanitize_debrief_segment,
)
from caliber_api.worker import (
    evaluate_interview_job,
    generate_debrief_audio_job,
    reap_stale_jobs,
)
from caliber_shared.schemas import (
    InterviewBrief,
    InterviewReportData,
    InterviewReportDraft,
    InterviewTopic,
    RubricScores,
    TopicEvaluation,
)
from caliber_shared.storage import ObjectNotFoundError


def _make_wav_bytes(*, duration_sec: float = 0.25, sample_rate: int = 24000) -> bytes:
    """Create a valid mono 16-bit PCM WAV buffer of silence for testing."""
    buf = io.BytesIO()
    nframes = int(round(sample_rate * duration_sec))
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(b"\x00\x00" * nframes)
    return buf.getvalue()


def _sample_report_data(
    *,
    overall_score: int = 64,
    verdict: str = "lean_hire",
    debrief_segments: list[str] | None = None,
) -> InterviewReportData:
    return InterviewReportData(
        overall_score=overall_score,
        verdict=verdict,  # type: ignore[arg-type]
        executive_summary="Solid API fundamentals, but cache failover trade-offs needed probing.",
        rubric=RubricScores(
            technical_depth=3,
            problem_solving=3,
            communication=4,
            system_design=3,
        ),
        strengths=["Explained idempotency keys and database uniqueness constraints crisply."],
        improvements=["Clarify fail-open versus fail-closed trade-offs during cache outages."],
        topics=[
            TopicEvaluation(
                topic_id="t1",
                title="Distributed Rate Limiter",
                category="jd_technical",
                score=3,
                nudge_count=2,
                stuck_count=1,
                covered=True,
                what_went_well=["Picked sliding window counters quickly."],
                gaps=["Skipped Redis failover behavior and latency impact."],
                ideal_answer=(
                    "Name the failure mode first, weigh fail-open vs fail-closed, then shard."
                ),
                evidence=[],
            )
        ],
        total_nudges=2,
        total_stuck=1,
        next_round_focus=[
            "Pause before answering failover questions and state the default policy."
        ],
        extracted_memories=[],
        memory_resolutions=[],
        debrief_segments=debrief_segments or [],
    )


def _sample_brief() -> InterviewBrief:
    return InterviewBrief(
        brief_id="brief-debrief-test-1",
        candidate_name="Alex Candidate",
        candidate_summary="Backend engineer with distributed systems experience.",
        role_title="Senior Backend Engineer",
        company_context="Stripe",
        target_duration_min=15,
        topics=[
            InterviewTopic(
                id="t1",
                title="Distributed Rate Limiter",
                category="jd_technical",
                opening_question="How would you design a distributed rate limiter?",
                key_concepts_to_probe=["fail-open vs fail-closed", "sliding window"],
                nudge_hints=["What happens if Redis becomes unreachable?"],
            )
        ],
        keyterms=["Redis", "Stripe"],
    )


class _InMemoryStorage:
    """Minimal ObjectStorage double supporting uploads, range reads, and deletes."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.deleted_keys: list[str] = []

    async def upload_bytes(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        self.objects[key] = (data, content_type)
        return key

    async def get_object_size(self, key: str) -> int:
        if key not in self.objects:
            raise ObjectNotFoundError(key)
        return len(self.objects[key][0])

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
        e = (end + 1) if end is not None else len(data)
        return data[s:e]

    async def delete_object(self, key: str) -> None:
        self.deleted_keys.append(key)
        self.objects.pop(key, None)


class _FakeJobQueue:
    def __init__(self, *, fail_enqueue: bool = False) -> None:
        self.fail_enqueue = fail_enqueue
        self.enqueued_debriefs: list[tuple[UUID, bool]] = []
        self.enqueued_evaluations: list[tuple[UUID, bool]] = []

    async def enqueue_generate_debrief_audio(
        self,
        interview_id: UUID,
        *,
        unique_retry: bool = False,
    ) -> str:
        if self.fail_enqueue:
            raise QueueUnavailableError("Redis offline")
        self.enqueued_debriefs.append((interview_id, unique_retry))
        return f"generate-debrief:{interview_id}"

    async def enqueue_evaluate_interview(
        self,
        interview_id: UUID,
        *,
        unique_retry: bool = False,
    ) -> str:
        if self.fail_enqueue:
            raise QueueUnavailableError("Redis offline")
        self.enqueued_evaluations.append((interview_id, unique_retry))
        return f"evaluate-interview:{interview_id}"


class _FakeRedis:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.jobs: list[tuple[str, tuple[Any, ...], str | None]] = []

    async def enqueue_job(self, name: str, *args: Any, _job_id: str | None = None) -> None:
        if self.fail:
            raise RuntimeError("Redis connection lost")
        self.jobs.append((name, args, _job_id))


# ---------------------------------------------------------------------------
# Unit tests: tag sanitization, verdict consistency, draft coercion, WAV, HTTP
# ---------------------------------------------------------------------------


def test_sanitize_debrief_segment_keeps_coaching_tags_and_technical_terms() -> None:
    raw = (
        "<happy>**Nice work in C# with user_id and List<String>!**</happy> "
        "[SIGH] <pause/> [YAWN] <lust>nope</lust> <shout>loud</shout> <angry>mad</angry> "
        "<confused>You skipped failover.</confused> `code`"
    )
    cleaned = sanitize_debrief_segment(raw)
    assert cleaned is not None
    assert "C#" in cleaned
    assert "user_id" in cleaned
    assert "List of String" in cleaned
    assert "<happy>" in cleaned and "</happy>" in cleaned
    assert "[SIGH]" in cleaned
    assert "<confused>You skipped failover.</confused>" in cleaned
    for forbidden in ("<pause", "[YAWN]", "<lust>", "<shout>", "<angry>", "**", "`"):
        assert forbidden not in cleaned


def test_sanitize_debrief_segment_balances_short_tags_and_handles_literal_lt() -> None:
    assert sanitize_debrief_segment("<happy>[SIGH]</happy>") is None

    # Short unclosed tag gets closed properly.
    short_unclosed = sanitize_debrief_segment("<happy>Strong clarity on retries.")
    assert short_unclosed == "<happy>Strong clarity on retries.</happy>"

    # Over-length segment with a literal '<' near the start must NOT truncate to 17 chars.
    long_with_lt = "Latency stays < 50ms when " + (
        "you partition cache keys cleanly across shards and handle timeouts. " * 10
    )
    cleaned_lt = sanitize_debrief_segment(long_with_lt)
    assert cleaned_lt is not None
    assert len(cleaned_lt) > 200
    assert len(cleaned_lt) <= 480
    assert "Latency stays < 50ms" in cleaned_lt

    # Long tagged segment still closes cleanly within the 480-char limit.
    long_tagged = "<happy>" + ("This is a detailed coaching point about backend resilience. " * 15)
    cleaned = sanitize_debrief_segment(long_tagged)
    assert cleaned is not None
    assert len(cleaned) <= 480
    assert cleaned.endswith("</happy>")


def test_resolve_debrief_segments_verdict_and_min_coaching_segments() -> None:
    # Score 70 / lean_hire must ALWAYS be spoken as seventy / Lean Hire,
    # even when the LLM tried to say something contradictory.
    contradictory = _sample_report_data(
        overall_score=70,
        verdict="lean_hire",
        debrief_segments=[
            "Your strongest moment was laying out idempotency keys cleanly.",
            "Next round, name your fail-open policy before jumping into sharding.",
        ],
    )
    resolved = resolve_debrief_segments(
        contradictory,
        role_title="Senior Backend Engineer",
        company_name="Stripe",
    )
    assert len(resolved) == 3
    assert "seventy out of a hundred" in resolved[0].lower()
    assert "lean hire" in resolved[0].lower()
    assert resolved[1] == "Your strongest moment was laying out idempotency keys cleanly."
    assert resolved[2] == "Next round, name your fail-open policy before jumping into sharding."

    # Single LLM segment must NOT suppress the fallback (would omit gap & fix).
    partial = _sample_report_data(
        overall_score=64,
        verdict="lean_hire",
        debrief_segments=["Only one segment here."],
    )
    partial_resolved = resolve_debrief_segments(partial, role_title="Senior Backend Engineer")
    assert len(partial_resolved) == 3
    assert "Only one segment here." not in partial_resolved[1]
    assert "fail-open" in partial_resolved[1].lower() or "failover" in partial_resolved[2].lower()


def test_interview_report_draft_coerces_malformed_debrief_segments() -> None:
    base_payload: dict[str, Any] = {
        "overall_score": 72,
        "verdict": "lean_hire",
        "executive_summary": "Good structure overall.",
        "rubric": {
            "technical_depth": 4,
            "problem_solving": 3,
            "communication": 4,
            "system_design": 3,
        },
        "strengths": ["Clear communication."],
        "improvements": ["Deeper failover analysis."],
        "topics": [
            {
                "topic_id": "t1",
                "title": "Rate Limiter",
                "score": 3,
                "what_went_well": ["Good framing."],
                "gaps": ["Missed Redis outage."],
                "ideal_answer": "Discuss fail-open vs fail-closed.",
            }
        ],
        "next_round_focus": ["Practice failure modes."],
    }

    for malformed in ("bare string", {"text": "obj"}, 42, [{"bad": True}, 99]):
        draft = InterviewReportDraft.model_validate({**base_payload, "debrief_segments": malformed})
        assert draft.debrief_segments == []

    mixed = InterviewReportDraft.model_validate(
        {**base_payload, "debrief_segments": ["Keep this.", {"drop": 1}, "And this."]}
    )
    assert mixed.debrief_segments == ["Keep this.", "And this."]


def test_concatenate_wav_chunks_joins_with_pause_and_rejects_mismatched_formats() -> None:
    chunk_a = _make_wav_bytes(duration_sec=0.5, sample_rate=24000)
    chunk_b = _make_wav_bytes(duration_sec=0.5, sample_rate=24000)
    joined, duration = concatenate_wav_chunks([chunk_a, chunk_b], pause_sec=0.3)

    assert duration == pytest.approx(1.3, abs=0.02)
    with wave.open(io.BytesIO(joined), "rb") as w:
        assert w.getframerate() == 24000
        assert w.getnchannels() == 1
        assert w.getsampwidth() == 2

    mismatched = _make_wav_bytes(duration_sec=0.5, sample_rate=16000)
    with pytest.raises(NonRetryableExtractionError):
        concatenate_wav_chunks([chunk_a, mismatched])


@pytest.mark.asyncio
async def test_debrief_synthesizer_calls_bulbul_v4_pro_with_sanchita_voice() -> None:
    recorded_payloads: list[dict[str, Any]] = []
    wav_b64 = base64.b64encode(_make_wav_bytes(duration_sec=0.4)).decode("ascii")

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-subscription-key"] == "test-key"
        recorded_payloads.append(json.loads(request.read().decode("utf-8")))
        return httpx.Response(
            200,
            json={"request_id": "req-123", "audios": [wav_b64], "warnings": None},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        synth = DebriefSynthesizer(api_key="test-key", http_client=client)
        result = await synth.synthesize_segments(
            [
                "<happy>Great work finishing the Stripe round!</happy>",
                "[SIGH] Tighten up your cache failover trade-offs next round.",
            ]
        )

    assert len(recorded_payloads) == 2
    assert recorded_payloads[0]["model"] == DEFAULT_DEBRIEF_MODEL == "bulbul:v4-pro"
    assert recorded_payloads[0]["speaker"] == DEFAULT_DEBRIEF_SPEAKER == "sanchita_en_social"
    assert recorded_payloads[0]["output_audio_codec"] == "wav"
    assert result.content_type == "audio/wav"
    assert result.segment_count == 2
    assert result.duration_sec == pytest.approx(1.1, abs=0.05)


@pytest.mark.asyncio
async def test_debrief_synthesizer_error_classification_hides_raw_vendor_strings() -> None:
    cases = [
        (400, {"error": "Invalid tag syntax"}, DebriefScriptRejectedError),
        (402, {"error": "No credits available."}, NonRetryableExtractionError),
        (403, {"error": "Invalid subscription key"}, NonRetryableExtractionError),
        (422, {"error": "Invalid speaker parameter"}, NonRetryableExtractionError),
        (429, {"error": "Rate limit exceeded"}, TransientExtractionError),
        (503, {"error": "Upstream overloaded"}, TransientExtractionError),
    ]
    for status_code, body, expected_cls in cases:
        raw_secret = body["error"]
        transport = httpx.MockTransport(
            lambda _req, sc=status_code, b=body: httpx.Response(sc, json=b)
        )
        async with httpx.AsyncClient(transport=transport) as client:
            synth = DebriefSynthesizer(api_key="test-key", http_client=client)
            with pytest.raises(expected_cls) as exc_info:
                await synth.synthesize_segments(["Hello there, this is a spoken test line."])
        assert raw_secret not in exc_info.value.user_message
        assert str(status_code) in exc_info.value.detail


# ---------------------------------------------------------------------------
# Real-Postgres worker, concurrency, delete-race, DB-blip & reaper tests
# ---------------------------------------------------------------------------


async def _seed_ready_report(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: str,
    seed_user: bool = True,
    interview_id: UUID | None = None,
    report_data: InterviewReportData | None = None,
    debrief_status: str | None = DebriefStatus.PENDING.value,
    debrief_updated_at: Any = None,
    debrief_audio_object_key: str | None = None,
    audio_object_key: str | None = None,
) -> UUID:
    iid = interview_id or uuid4()
    rd = report_data or _sample_report_data()
    async with session_factory() as session:
        if seed_user:
            await seed_test_user(session, user_id)
        session.add(
            Interview(
                id=iid,
                user_id=user_id,
                role_title="Senior Backend Engineer",
                company_name="Stripe",
                target_duration_min=15,
                status=InterviewStatus.COMPLETED.value,
                interview_plan_json=_sample_brief().model_dump(mode="json"),
            )
        )
        session.add(
            InterviewReport(
                id=uuid4(),
                interview_id=iid,
                status=ReportStatus.READY.value,
                overall_score=rd.overall_score,
                verdict=rd.verdict,
                audio_object_key=audio_object_key,
                audio_content_type="audio/mpeg" if audio_object_key else None,
                audio_size_bytes=12 if audio_object_key else None,
                report_json=rd.model_dump(mode="json"),
                debrief_status=debrief_status,
                debrief_updated_at=debrief_updated_at or (utcnow() if debrief_status else None),
                debrief_audio_object_key=debrief_audio_object_key,
                debrief_audio_content_type="audio/wav" if debrief_audio_object_key else None,
                debrief_audio_size_bytes=100 if debrief_audio_object_key else None,
                debrief_duration_sec=1.0 if debrief_audio_object_key else None,
            )
        )
        await session.commit()
    return iid


@pytest.mark.asyncio
async def test_generate_debrief_audio_job_success_and_unique_storage_key(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user_id = "debrief-worker-user-1"
    interview_id = await _seed_ready_report(pg_session_factory, user_id=user_id)

    storage = _InMemoryStorage()
    wav_b64 = base64.b64encode(_make_wav_bytes(duration_sec=0.5)).decode("ascii")
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json={"request_id": "r1", "audios": [wav_b64]})
    )

    async with httpx.AsyncClient(transport=transport) as client:
        synth = DebriefSynthesizer(api_key="live-key", http_client=client)
        await generate_debrief_audio_job(
            {
                "session_factory": pg_session_factory,
                "storage": storage,
                "debrief_synthesizer": synth,
                "job_try": 1,
                "max_tries": 2,
            },
            str(interview_id),
        )

    assert len(storage.objects) == 1
    stored_key = next(iter(storage.objects))
    assert stored_key.startswith(f"debriefs/{user_id}/{interview_id}/debrief-")
    assert stored_key.endswith(".wav")

    async with pg_session_factory() as session:
        row = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == interview_id)
        )
        assert row is not None
        assert row.status == ReportStatus.READY.value
        assert row.debrief_status == DebriefStatus.READY.value
        assert row.debrief_audio_object_key == stored_key
        assert row.debrief_audio_content_type == "audio/wav"
        assert row.debrief_audio_size_bytes == len(storage.objects[stored_key][0])
        assert row.debrief_duration_sec is not None and row.debrief_duration_sec > 1.5
        assert row.debrief_error_message is None


@pytest.mark.asyncio
async def test_generate_debrief_audio_job_deletes_gcs_object_if_interview_deleted_mid_synthesis(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user_id = "debrief-delete-race-user"
    interview_id = await _seed_ready_report(pg_session_factory, user_id=user_id)
    storage = _InMemoryStorage()
    wav_bytes = _make_wav_bytes(duration_sec=0.4)

    class _DeleteDuringSynthesis:
        async def synthesize_segments(self, _segments: Any) -> Any:
            # Simulate user deleting the interview while Sarvam TTS is running.
            async with pg_session_factory() as session:
                row = await session.get(Interview, interview_id)
                assert row is not None
                await session.delete(row)
                await session.commit()
            return type(
                "SynthResult",
                (),
                {
                    "audio_bytes": wav_bytes,
                    "content_type": "audio/wav",
                    "duration_sec": 0.4,
                    "speaker": DEFAULT_DEBRIEF_SPEAKER,
                    "model": DEFAULT_DEBRIEF_MODEL,
                    "segment_count": 3,
                },
            )()

    await generate_debrief_audio_job(
        {
            "session_factory": pg_session_factory,
            "storage": storage,
            "debrief_synthesizer": _DeleteDuringSynthesis(),
            "job_try": 1,
            "max_tries": 2,
        },
        str(interview_id),
    )

    # Zero orphaned objects left in GCS.
    assert storage.objects == {}
    assert len(storage.deleted_keys) == 1


@pytest.mark.asyncio
async def test_generate_debrief_audio_job_retries_and_cleans_gcs_on_final_db_operational_error(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user_id = "debrief-db-blip-user"
    interview_id = await _seed_ready_report(pg_session_factory, user_id=user_id)
    storage = _InMemoryStorage()
    wav_b64 = base64.b64encode(_make_wav_bytes(duration_sec=0.3)).decode("ascii")
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json={"request_id": "r-blip", "audios": [wav_b64]})
    )

    session_open_count = 0

    class _FlakyFinalSaveSessionFactory:
        def __call__(self) -> Any:
            nonlocal session_open_count
            session_open_count += 1
            real_cm = pg_session_factory()
            if session_open_count != 2:
                return real_cm

            class _FailingCommitCM:
                async def __aenter__(self) -> Any:
                    self._session = await real_cm.__aenter__()
                    orig_commit = self._session.commit

                    async def _boom() -> None:
                        await self._session.rollback()
                        raise OperationalError("COMMIT", {}, Exception("db connection dropped"))

                    self._session.commit = _boom  # type: ignore[method-assign]
                    self._orig_commit = orig_commit
                    return self._session

                async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
                    return await real_cm.__aexit__(exc_type, exc, tb)

            return _FailingCommitCM()

    async with httpx.AsyncClient(transport=transport) as client:
        synth = DebriefSynthesizer(api_key="live-key", http_client=client)
        with pytest.raises(Retry):
            await generate_debrief_audio_job(
                {
                    "session_factory": _FlakyFinalSaveSessionFactory(),
                    "storage": storage,
                    "debrief_synthesizer": synth,
                    "job_try": 1,
                    "max_tries": 2,
                },
                str(interview_id),
            )

    # Uploaded object was cleaned up when final commit failed.
    assert storage.objects == {}
    assert len(storage.deleted_keys) == 1


@pytest.mark.asyncio
async def test_generate_debrief_audio_job_overlapping_claims_never_corrupt_audio_size(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user_id = "debrief-overlap-user"
    interview_id = await _seed_ready_report(pg_session_factory, user_id=user_id)
    storage = _InMemoryStorage()

    job_a_entered = asyncio.Event()
    job_b_finished = asyncio.Event()

    wav_a = _make_wav_bytes(duration_sec=1.5)
    wav_b = _make_wav_bytes(duration_sec=0.4)
    assert len(wav_a) != len(wav_b)

    class _SlowSynthA:
        async def synthesize_segments(self, _segments: Any) -> Any:
            job_a_entered.set()
            await job_b_finished.wait()
            return type(
                "SynthResult",
                (),
                {
                    "audio_bytes": wav_a,
                    "content_type": "audio/wav",
                    "duration_sec": 1.5,
                    "speaker": DEFAULT_DEBRIEF_SPEAKER,
                    "model": DEFAULT_DEBRIEF_MODEL,
                    "segment_count": 3,
                },
            )()

    class _FastSynthB:
        async def synthesize_segments(self, _segments: Any) -> Any:
            return type(
                "SynthResult",
                (),
                {
                    "audio_bytes": wav_b,
                    "content_type": "audio/wav",
                    "duration_sec": 0.4,
                    "speaker": DEFAULT_DEBRIEF_SPEAKER,
                    "model": DEFAULT_DEBRIEF_MODEL,
                    "segment_count": 3,
                },
            )()

    async def _run_job_a() -> None:
        await generate_debrief_audio_job(
            {
                "session_factory": pg_session_factory,
                "storage": storage,
                "debrief_synthesizer": _SlowSynthA(),
                "job_try": 1,
                "max_tries": 2,
            },
            str(interview_id),
        )

    async def _run_job_b() -> None:
        await job_a_entered.wait()
        await generate_debrief_audio_job(
            {
                "session_factory": pg_session_factory,
                "storage": storage,
                "debrief_synthesizer": _FastSynthB(),
                "job_try": 1,
                "max_tries": 2,
            },
            str(interview_id),
        )
        job_b_finished.set()

    await asyncio.gather(_run_job_a(), _run_job_b())

    # Only winning Job B's object remains in storage, and DB size matches byte-for-byte.
    assert len(storage.objects) == 1
    assert len(storage.deleted_keys) == 1
    async with pg_session_factory() as session:
        row = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == interview_id)
        )
        assert row is not None
        assert row.debrief_status == DebriefStatus.READY.value
        assert row.debrief_audio_object_key in storage.objects
        actual_bytes = storage.objects[row.debrief_audio_object_key][0]
        assert row.debrief_audio_size_bytes == len(actual_bytes) == len(wav_b)


@pytest.mark.asyncio
async def test_generate_debrief_audio_job_falls_back_on_http_400_rejected_script(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user_id = "debrief-400-fallback-user"
    report_data = _sample_report_data(
        debrief_segments=[
            "Custom coaching segment one from LLM.",
            "Custom coaching segment two from LLM.",
        ]
    )
    interview_id = await _seed_ready_report(
        pg_session_factory,
        user_id=user_id,
        report_data=report_data,
    )
    storage = _InMemoryStorage()
    wav_b64 = base64.b64encode(_make_wav_bytes(duration_sec=0.3)).decode("ascii")
    seen_texts: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.read().decode("utf-8"))
        seen_texts.append(payload["text"])
        if "Custom coaching segment" in payload["text"]:
            return httpx.Response(400, json={"error": "Rejected phrase"})
        return httpx.Response(200, json={"request_id": "ok", "audios": [wav_b64]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        synth = DebriefSynthesizer(api_key="live-key", http_client=client)
        await generate_debrief_audio_job(
            {
                "session_factory": pg_session_factory,
                "storage": storage,
                "debrief_synthesizer": synth,
                "job_try": 1,
                "max_tries": 2,
            },
            str(interview_id),
        )

    assert any("Custom coaching segment" in t for t in seen_texts)
    async with pg_session_factory() as session:
        row = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == interview_id)
        )
        assert row is not None
        assert row.debrief_status == DebriefStatus.READY.value


@pytest.mark.asyncio
async def test_generate_debrief_audio_job_transient_retry_preserves_ready_report(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user_id = "debrief-worker-user-2"
    interview_id = await _seed_ready_report(pg_session_factory, user_id=user_id)

    storage = _InMemoryStorage()
    transport = httpx.MockTransport(lambda _req: httpx.Response(503, text="busy"))
    async with httpx.AsyncClient(transport=transport) as client:
        synth = DebriefSynthesizer(api_key="live-key", http_client=client)
        with pytest.raises(Retry):
            await generate_debrief_audio_job(
                {
                    "session_factory": pg_session_factory,
                    "storage": storage,
                    "debrief_synthesizer": synth,
                    "job_try": 1,
                    "max_tries": 2,
                },
                str(interview_id),
            )

        await generate_debrief_audio_job(
            {
                "session_factory": pg_session_factory,
                "storage": storage,
                "debrief_synthesizer": synth,
                "job_try": 2,
                "max_tries": 2,
            },
            str(interview_id),
        )

    async with pg_session_factory() as session:
        row = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == interview_id)
        )
        assert row is not None
        assert row.status == ReportStatus.READY.value
        assert row.debrief_status == DebriefStatus.FAILED.value
        assert row.debrief_error_message is not None


@pytest.mark.asyncio
async def test_evaluate_interview_job_auto_enqueues_debrief_with_verdict_alignment_and_reaper(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user_id = "debrief-auto-user"
    interview_id = uuid4()
    brief = _sample_brief()

    async with pg_session_factory() as session:
        await seed_test_user(session, user_id)
        session.add(
            Interview(
                id=interview_id,
                user_id=user_id,
                role_title="Senior Backend Engineer",
                company_name="Stripe",
                target_duration_min=15,
                status=InterviewStatus.COMPLETED.value,
                interview_plan_json=brief.model_dump(mode="json"),
            )
        )
        session.add(
            InterviewReport(
                id=uuid4(),
                interview_id=interview_id,
                status=ReportStatus.PENDING.value,
            )
        )
        session.add_all(
            [
                TranscriptTurn(
                    id=uuid4(),
                    interview_id=interview_id,
                    turn_index=0,
                    speaker="interviewer",
                    content="Walk me through your rate limiter.",
                    start_offset_sec=5.0,
                    end_offset_sec=10.0,
                    topic_id="t1",
                ),
                TranscriptTurn(
                    id=uuid4(),
                    interview_id=interview_id,
                    turn_index=1,
                    speaker="candidate",
                    content="I would use a sliding window counter backed by Redis.",
                    start_offset_sec=11.0,
                    end_offset_sec=25.0,
                    topic_id="t1",
                ),
            ]
        )
        await session.commit()

    class _FakeExtractor:
        async def extract_text_to_model(self, **_kwargs: Any) -> InterviewReportDraft:
            # Deliberately supply an LLM verdict ("hire") that disagrees with score 70
            # (which code recalculates to "lean_hire").
            return InterviewReportDraft.model_validate(
                {
                    "overall_score": 70,
                    "verdict": "hire",
                    "executive_summary": "Solid rate limiter architecture with crisp trade-offs.",
                    "rubric": {
                        "technical_depth": 4,
                        "problem_solving": 3,
                        "communication": 4,
                        "system_design": 3,
                    },
                    "strengths": ["Clear sliding window trade-offs."],
                    "improvements": ["Cover multi-region failover earlier."],
                    "topics": [
                        {
                            "topic_id": "t1",
                            "title": "Distributed Rate Limiter",
                            "score": 4,
                            "nudge_count": 0,
                            "stuck_count": 0,
                            "what_went_well": ["Crisp counter explanation."],
                            "gaps": [],
                            "ideal_answer": (
                                "Use sliding window counters with fail-open guardrails."
                            ),
                            "evidence": [{"turn_index": 1, "note": "Clear architecture."}],
                        }
                    ],
                    "next_round_focus": ["Discuss multi-region replication."],
                    "debrief_segments": [
                        "Your sliding window explanation was super clear, though failover lagged.",
                        (
                            "<happy>Lead with fail-open trade-offs next round "
                            "and you will crush it!</happy>"
                        ),
                    ],
                }
            )

    fake_redis = _FakeRedis()
    ctx = {
        "session_factory": pg_session_factory,
        "sarvam_extractor": _FakeExtractor(),
        "debrief_synthesizer": DebriefSynthesizer(api_key="live-key"),
        "redis": fake_redis,
        "job_try": 1,
        "max_tries": 2,
    }
    await evaluate_interview_job(ctx, str(interview_id))

    assert len(fake_redis.jobs) == 1
    assert fake_redis.jobs[0][0] == GENERATE_DEBRIEF_JOB_NAME
    assert fake_redis.jobs[0][1] == (str(interview_id),)

    # Simulate stale debrief stuck in pending > 15m and ensure reaper marks it failed.
    stale_time = utcnow() - timedelta(minutes=20)
    async with pg_session_factory() as session:
        row = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == interview_id)
        )
        assert row is not None
        assert row.status == ReportStatus.READY.value
        assert row.verdict == "lean_hire"
        assert row.debrief_status == DebriefStatus.PENDING.value
        assert row.report_json is not None
        saved_segments = row.report_json["debrief_segments"]
        assert len(saved_segments) == 2
        resolved = resolve_debrief_segments(
            InterviewReportData.model_validate(row.report_json),
            role_title="Senior Backend Engineer",
            company_name="Stripe",
        )
        assert len(resolved) == 3
        assert "seventy out of a hundred" in resolved[0].lower()
        assert "lean hire" in resolved[0].lower()
        row.debrief_updated_at = stale_time
        await session.commit()

    counts = await reap_stale_jobs({"session_factory": pg_session_factory})
    assert counts["debriefs"] == 1

    async with pg_session_factory() as session:
        refreshed = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == interview_id)
        )
        assert refreshed is not None
        assert refreshed.status == ReportStatus.READY.value
        assert refreshed.debrief_status == DebriefStatus.FAILED.value


@pytest.mark.asyncio
async def test_evaluate_interview_job_auto_enqueue_failure_keeps_report_ready(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user_id = "debrief-auto-fail-user"
    interview_id = uuid4()
    brief = _sample_brief()

    async with pg_session_factory() as session:
        await seed_test_user(session, user_id)
        session.add(
            Interview(
                id=interview_id,
                user_id=user_id,
                role_title="Backend Engineer",
                target_duration_min=15,
                status=InterviewStatus.COMPLETED.value,
                interview_plan_json=brief.model_dump(mode="json"),
            )
        )
        session.add(
            InterviewReport(
                id=uuid4(),
                interview_id=interview_id,
                status=ReportStatus.PENDING.value,
            )
        )
        session.add_all(
            [
                TranscriptTurn(
                    id=uuid4(),
                    interview_id=interview_id,
                    turn_index=0,
                    speaker="interviewer",
                    content="Walk me through your rate limiter.",
                    start_offset_sec=5.0,
                    end_offset_sec=10.0,
                    topic_id="t1",
                ),
                TranscriptTurn(
                    id=uuid4(),
                    interview_id=interview_id,
                    turn_index=1,
                    speaker="candidate",
                    content="I would use Redis sorted sets with TTL.",
                    start_offset_sec=11.0,
                    end_offset_sec=25.0,
                    topic_id="t1",
                ),
            ]
        )
        await session.commit()

    class _FakeExtractor:
        async def extract_text_to_model(self, **_kwargs: Any) -> InterviewReportDraft:
            return InterviewReportDraft.model_validate(
                {
                    "overall_score": 76,
                    "verdict": "hire",
                    "executive_summary": "Strong design.",
                    "rubric": {
                        "technical_depth": 4,
                        "problem_solving": 4,
                        "communication": 4,
                        "system_design": 4,
                    },
                    "strengths": ["Crisp Redis design."],
                    "improvements": ["Add failover details."],
                    "topics": [
                        {
                            "topic_id": "t1",
                            "title": "Distributed Rate Limiter",
                            "score": 4,
                            "what_went_well": ["Good design."],
                            "gaps": [],
                            "ideal_answer": "Include failover.",
                        }
                    ],
                    "next_round_focus": ["Failover."],
                }
            )

    await evaluate_interview_job(
        {
            "session_factory": pg_session_factory,
            "sarvam_extractor": _FakeExtractor(),
            "debrief_synthesizer": DebriefSynthesizer(api_key="live-key"),
            "redis": _FakeRedis(fail=True),
            "job_try": 1,
            "max_tries": 2,
        },
        str(interview_id),
    )

    async with pg_session_factory() as session:
        row = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == interview_id)
        )
        assert row is not None
        assert row.status == ReportStatus.READY.value
        assert row.debrief_status == DebriefStatus.FAILED.value


# ---------------------------------------------------------------------------
# API route integration tests: limits, cooldown, missing-GCS regen, retry, delete
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_debrief_routes_generate_stream_missing_object_regen_and_delete(
    pg_session_factory: async_sessionmaker[AsyncSession],
    api_client: httpx.AsyncClient,
) -> None:
    owner_id = "debrief-api-owner"
    other_id = "debrief-api-other"
    recording_key = f"recordings/{owner_id}/rec.mp3"
    interview_id = await _seed_ready_report(
        pg_session_factory,
        user_id=owner_id,
        debrief_status=None,
        audio_object_key=recording_key,
    )
    async with pg_session_factory() as session:
        await seed_test_user(session, other_id)
        await session.commit()

    debrief_key = build_debrief_gcs_key(owner_id, interview_id, claim_id="claim001")
    wav_bytes = _make_wav_bytes(duration_sec=0.5)

    storage = _InMemoryStorage()
    await storage.upload_bytes(recording_key, b"ID3recording", content_type="audio/mpeg")
    queue = _FakeJobQueue()
    active_user = AuthenticatedUser(user_id=owner_id, email="owner@test.dev", name="Owner")

    async def _db_override():
        async with pg_session_factory() as s:
            yield s

    app.dependency_overrides[get_db_session] = _db_override
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_current_user] = lambda: active_user

    # 1. Before generation, debrief audio is 404.
    before_resp = await api_client.get(f"/api/interviews/{interview_id}/debrief/audio")
    assert before_resp.status_code == 404

    # 2. Trigger on-demand generation -> transitions to pending and enqueues once.
    gen_resp = await api_client.post(f"/api/interviews/{interview_id}/debrief/generate")
    assert gen_resp.status_code == 200
    assert gen_resp.json()["debrief_status"] == "pending"
    assert len(queue.enqueued_debriefs) == 1

    # 3. Calling generate again while pending is idempotent.
    assert (
        await api_client.post(f"/api/interviews/{interview_id}/debrief/generate")
    ).status_code == 200
    assert len(queue.enqueued_debriefs) == 1

    # 4. Mark debrief ready with stored WAV and verify 200 & 206 streaming.
    await storage.upload_bytes(debrief_key, wav_bytes, content_type="audio/wav")
    async with pg_session_factory() as session:
        row = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == interview_id)
        )
        assert row is not None
        row.debrief_status = DebriefStatus.READY.value
        row.debrief_audio_object_key = debrief_key
        row.debrief_audio_content_type = "audio/wav"
        row.debrief_audio_size_bytes = len(wav_bytes)
        row.debrief_duration_sec = 0.5
        await session.commit()

    full_audio = await api_client.get(f"/api/interviews/{interview_id}/debrief/audio")
    assert full_audio.status_code == 200
    assert full_audio.headers["cache-control"] == "private, no-store"
    assert full_audio.content == wav_bytes

    partial_audio = await api_client.get(
        f"/api/interviews/{interview_id}/debrief/audio",
        headers={"Range": "bytes=0-63"},
    )
    assert partial_audio.status_code == 206
    assert partial_audio.content == wav_bytes[:64]

    # 5. If the GCS object disappears (e.g. retention expiry), audio returns 404 AND
    # POST /debrief/generate regenerates instead of returning stale 'ready'.
    await storage.delete_object(debrief_key)
    missing_resp = await api_client.get(f"/api/interviews/{interview_id}/debrief/audio")
    assert missing_resp.status_code == 404
    regen_resp = await api_client.post(f"/api/interviews/{interview_id}/debrief/generate")
    assert regen_resp.status_code == 200
    assert regen_resp.json()["debrief_status"] == "pending"
    assert regen_resp.json()["has_debrief_audio"] is False
    assert len(queue.enqueued_debriefs) == 2

    # 6. Restore ready state and verify another user cannot stream or generate.
    await storage.upload_bytes(debrief_key, wav_bytes, content_type="audio/wav")
    async with pg_session_factory() as session:
        row = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == interview_id)
        )
        assert row is not None
        row.debrief_status = DebriefStatus.READY.value
        row.debrief_audio_object_key = debrief_key
        await session.commit()

    other_user = AuthenticatedUser(user_id=other_id, email="other@test.dev", name="Other")
    app.dependency_overrides[get_current_user] = lambda: other_user
    other_audio = await api_client.get(f"/api/interviews/{interview_id}/debrief/audio")
    assert other_audio.status_code == 404
    assert (
        await api_client.post(f"/api/interviews/{interview_id}/debrief/generate")
    ).status_code == 404

    # 7. Deleting the interview deletes BOTH call recording and debrief audio from GCS.
    app.dependency_overrides[get_current_user] = lambda: active_user
    assert (await api_client.delete(f"/api/interviews/{interview_id}")).status_code == 204
    assert recording_key in storage.deleted_keys
    assert debrief_key in storage.deleted_keys


@pytest.mark.asyncio
async def test_debrief_generate_enforces_active_cap_cooldown_and_handles_queue_error(
    pg_session_factory: async_sessionmaker[AsyncSession],
    api_client: httpx.AsyncClient,
) -> None:
    owner_id = "debrief-cap-user"
    interview_ids = [
        await _seed_ready_report(
            pg_session_factory,
            user_id=owner_id,
            seed_user=(idx == 0),
            debrief_status=None,
        )
        for idx in range(4)
    ]
    storage = _InMemoryStorage()
    queue = _FakeJobQueue()
    active_user = AuthenticatedUser(user_id=owner_id, email="cap@test.dev", name="Cap")

    async def _db_override():
        async with pg_session_factory() as s:
            yield s

    app.dependency_overrides[get_db_session] = _db_override
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_current_user] = lambda: active_user

    # First 3 succeed, 4th hits active debrief cap (429).
    for iid in interview_ids[:3]:
        resp = await api_client.post(f"/api/interviews/{iid}/debrief/generate")
        assert resp.status_code == 200
    fourth_resp = await api_client.post(f"/api/interviews/{interview_ids[3]}/debrief/generate")
    assert fourth_resp.status_code == 429
    assert fourth_resp.json()["error"]["code"] == "TOO_MANY_REQUESTS"

    # Mark first three as failed recently -> cooldown blocks immediate retry with 429.
    async with pg_session_factory() as session:
        for iid in interview_ids[:3]:
            row = await session.scalar(
                select(InterviewReport).where(InterviewReport.interview_id == iid)
            )
            assert row is not None
            row.debrief_status = DebriefStatus.FAILED.value
            row.debrief_updated_at = utcnow()
        await session.commit()

    cooldown_resp = await api_client.post(f"/api/interviews/{interview_ids[0]}/debrief/generate")
    assert cooldown_resp.status_code == 429
    assert cooldown_resp.json()["error"]["code"] == "DEBRIEF_RETRY_COOLDOWN"

    # After cooldown expires, retry works; if queue fails, returns 503 and sets failed.
    async with pg_session_factory() as session:
        row = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == interview_ids[0])
        )
        assert row is not None
        row.debrief_updated_at = utcnow() - timedelta(seconds=30)
        await session.commit()

    queue.fail_enqueue = True
    qfail_resp = await api_client.post(f"/api/interviews/{interview_ids[0]}/debrief/generate")
    assert qfail_resp.status_code == 503
    assert qfail_resp.json()["error"]["code"] == "QUEUE_UNAVAILABLE"

    async with pg_session_factory() as session:
        refreshed = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == interview_ids[0])
        )
        assert refreshed is not None
        assert refreshed.debrief_status == DebriefStatus.FAILED.value


@pytest.mark.asyncio
async def test_report_retry_clears_existing_debrief_and_deletes_old_object(
    pg_session_factory: async_sessionmaker[AsyncSession],
    api_client: httpx.AsyncClient,
) -> None:
    owner_id = "debrief-report-retry-user"
    interview_id = uuid4()
    old_debrief_key = build_debrief_gcs_key(owner_id, interview_id, claim_id="old001")
    storage = _InMemoryStorage()
    await storage.upload_bytes(old_debrief_key, _make_wav_bytes(), content_type="audio/wav")

    async with pg_session_factory() as session:
        await seed_test_user(session, owner_id)
        session.add(
            Interview(
                id=interview_id,
                user_id=owner_id,
                role_title="Backend Engineer",
                target_duration_min=15,
                status=InterviewStatus.COMPLETED.value,
                interview_plan_json=_sample_brief().model_dump(mode="json"),
            )
        )
        session.add(
            InterviewReport(
                id=uuid4(),
                interview_id=interview_id,
                status=ReportStatus.FAILED.value,
                duration_sec=120,
                debrief_status=DebriefStatus.READY.value,
                debrief_audio_object_key=old_debrief_key,
                debrief_audio_content_type="audio/wav",
                debrief_audio_size_bytes=200,
                debrief_duration_sec=1.2,
                debrief_updated_at=utcnow(),
            )
        )
        session.add_all(
            [
                TranscriptTurn(
                    id=uuid4(),
                    interview_id=interview_id,
                    turn_index=0,
                    speaker="interviewer",
                    content="Explain Redis failover.",
                    start_offset_sec=1.0,
                    end_offset_sec=6.0,
                    topic_id="t1",
                ),
                TranscriptTurn(
                    id=uuid4(),
                    interview_id=interview_id,
                    turn_index=1,
                    speaker="candidate",
                    content="I would configure fail-open with local token buckets.",
                    start_offset_sec=7.0,
                    end_offset_sec=35.0,
                    topic_id="t1",
                ),
                TranscriptTurn(
                    id=uuid4(),
                    interview_id=interview_id,
                    turn_index=2,
                    speaker="interviewer",
                    content="How do you bound drift across nodes during failover?",
                    start_offset_sec=36.0,
                    end_offset_sec=42.0,
                    topic_id="t1",
                ),
                TranscriptTurn(
                    id=uuid4(),
                    interview_id=interview_id,
                    turn_index=3,
                    speaker="candidate",
                    content="Use short sliding windows and cap per-pod burst limits locally.",
                    start_offset_sec=43.0,
                    end_offset_sec=75.0,
                    topic_id="t1",
                ),
            ]
        )
        await session.commit()

    queue = _FakeJobQueue()
    active_user = AuthenticatedUser(user_id=owner_id, email="retry@test.dev", name="Retry")

    async def _db_override():
        async with pg_session_factory() as s:
            yield s

    app.dependency_overrides[get_db_session] = _db_override
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_current_user] = lambda: active_user

    resp = await api_client.post(f"/api/interviews/{interview_id}/report/retry")
    assert resp.status_code == 200
    body = resp.json()
    assert body["report_status"] == "pending"
    assert body["debrief_status"] is None
    assert body["has_debrief_audio"] is False
    assert old_debrief_key in storage.deleted_keys
    assert old_debrief_key not in storage.objects
