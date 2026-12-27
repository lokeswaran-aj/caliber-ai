"""Unit tests for caliber_agent.api_client.InternalApiClient using httpx.MockTransport."""

from __future__ import annotations

import json

import httpx
import pytest

from caliber_agent.api_client import (
    AgentRestartedError,
    InternalApiClient,
    InternalApiError,
    InterviewAlreadyCompletedError,
    NotOwnerError,
)
from caliber_agent.fixtures import InterviewBrief


def _make_client(handler) -> InternalApiClient:
    return InternalApiClient(
        api_base_url="http://api.test/",
        internal_api_secret="secret-xyz",
        timeout_sec=2.0,
        max_retries=2,
        retry_delay_sec=0.001,
        transport=httpx.MockTransport(handler),
    )


async def test_fetch_interview_context_sends_auth_retries_5xx_and_validates_brief(
    sample_brief: InterviewBrief,
) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        assert request.headers["X-Internal-Secret"] == "secret-xyz"
        assert request.url.path == "/internal/interviews/iv-1/context"
        assert request.url.params["room_name"] == "interview-iv-1-abcd"
        assert request.url.params["job_id"] == "AJ_1"
        assert request.url.params["nonce"] == "n1"
        if attempts == 1:
            return httpx.Response(503, json={"error": {"code": "TEMP", "message": "retry"}})
        return httpx.Response(
            200,
            json={
                "interview_id": "iv-1",
                "status": "ready",
                "interview_brief": sample_brief.model_dump(mode="json"),
            },
        )

    client = _make_client(handler)
    brief = await client.fetch_interview_context(
        "iv-1",
        room_name="interview-iv-1-abcd",
        job_id="AJ_1",
        nonce="n1",
    )
    assert attempts == 2
    assert brief == sample_brief


async def test_mark_interview_started_retries_lost_response_and_succeeds_idempotently() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        body = json.loads(request.content)
        assert body == {"room_name": "room-1", "job_id": "AJ_1", "nonce": "n1"}
        if attempts == 1:
            raise httpx.ReadTimeout("response lost after server commit")
        return httpx.Response(
            200,
            json={
                "interview_id": "iv-1",
                "status": "in_progress",
                "agent_job_id": "AJ_1:n1",
            },
        )

    client = _make_client(handler)
    data = await client.mark_interview_started(
        "iv-1",
        room_name="room-1",
        job_id="AJ_1",
        nonce="n1",
    )
    assert attempts == 2
    assert data["status"] == "in_progress"


@pytest.mark.parametrize(
    ("error_code", "expected_exc"),
    [
        ("AGENT_RESTARTED", AgentRestartedError),
        ("NOT_OWNER", NotOwnerError),
        ("INTERVIEW_ALREADY_COMPLETED", InterviewAlreadyCompletedError),
        ("INTERVIEW_NOT_STARTABLE", InternalApiError),
    ],
)
async def test_409_error_codes_map_to_distinct_exceptions_without_retrying(
    error_code: str,
    expected_exc: type[InternalApiError],
) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            409,
            json={"error": {"code": error_code, "message": f"Conflict: {error_code}"}},
        )

    client = _make_client(handler)
    with pytest.raises(expected_exc) as exc_info:
        await client.mark_interview_started("iv-1", room_name="r1", job_id="j1", nonce="n1")
    assert calls == 1
    assert exc_info.value.code == error_code


async def test_notify_interview_ended_is_best_effort_and_never_raises() -> None:
    received: list[dict[str, object]] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        received.append(json.loads(request.content))
        return httpx.Response(200, json={"status": "completed", "updated": True})

    ok_client = _make_client(ok_handler)
    assert (
        await ok_client.notify_interview_ended(
            "iv-1",
            reason="completed",
            room_name="room-1",
            duration_sec=320.5,
            final_phase="wrap_up",
        )
        is True
    )
    assert received[0] == {
        "reason": "completed",
        "room_name": "room-1",
        "duration_sec": 320.5,
        "final_phase": "wrap_up",
    }

    def fail_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("API unreachable")

    fail_client = _make_client(fail_handler)
    assert await fail_client.notify_interview_ended("iv-1", reason="network_fail") is False


async def test_upload_interview_recording_uses_signed_url_stream_retries_5xx_and_finalizes(
    tmp_path,
) -> None:
    mp3_path = tmp_path / "recording.mp3"
    mp3_path.write_bytes(b"ID3test-audio-bytes")

    events: list[str] = []
    gcs_attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal gcs_attempts
        if request.url.path == "/internal/interviews/iv-1/recording/upload-url":
            assert request.headers["X-Internal-Secret"] == "secret-xyz"
            body = json.loads(request.content)
            assert body == {
                "room_name": "room-1",
                "content_type": "audio/mpeg",
                "expected_size_bytes": len(b"ID3test-audio-bytes"),
            }
            events.append("upload-url")
            return httpx.Response(
                200,
                json={
                    "interview_id": "iv-1",
                    "object_key": "recordings/u1/iv-1/recording.mp3",
                    "upload_url": "https://storage.test/signed-put?sig=abc",
                    "upload_method": "PUT",
                    "upload_headers": {"Content-Type": "audio/mpeg"},
                    "content_type": "audio/mpeg",
                    "max_bytes": 52428800,
                },
            )
        if str(request.url) == "https://storage.test/signed-put?sig=abc":
            gcs_attempts += 1
            assert request.method == "PUT"
            assert request.headers["content-type"] == "audio/mpeg"
            assert request.content == b"ID3test-audio-bytes"
            events.append(f"gcs-put-{gcs_attempts}")
            if gcs_attempts == 1:
                return httpx.Response(503, text="transient gcs error")
            return httpx.Response(200)
        if request.url.path == "/internal/interviews/iv-1/recording/finalize":
            assert request.headers["X-Internal-Secret"] == "secret-xyz"
            body = json.loads(request.content)
            assert body == {
                "room_name": "room-1",
                "object_key": "recordings/u1/iv-1/recording.mp3",
                "content_type": "audio/mpeg",
            }
            events.append("finalize")
            return httpx.Response(
                200,
                json={
                    "interview_id": "iv-1",
                    "audio_object_key": "recordings/u1/iv-1/recording.mp3",
                    "audio_content_type": "audio/mpeg",
                    "audio_size_bytes": len(b"ID3test-audio-bytes"),
                },
            )
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    client = _make_client(handler)
    ok = await client.upload_interview_recording(
        "iv-1",
        mp3_path,
        room_name="room-1",
    )
    assert ok is True
    assert events == ["upload-url", "gcs-put-1", "gcs-put-2", "finalize"]

    missing_ok = await client.upload_interview_recording(
        "iv-1",
        tmp_path / "does-not-exist.mp3",
        room_name="room-1",
    )
    assert missing_ok is False

    missing_room_ok = await client.upload_interview_recording(
        "iv-1",
        mp3_path,
        room_name=None,
    )
    assert missing_room_ok is False


async def test_complete_interview_posts_turns_events_and_retries_transient_error() -> None:
    attempts = 0
    captured: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        assert request.url.path == "/internal/interviews/iv-1/complete"
        captured.append(json.loads(request.content))
        if attempts == 1:
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(
            200,
            json={"interview_id": "iv-1", "report_status": "pending", "enqueued": True},
        )

    client = _make_client(handler)
    ok = await client.complete_interview(
        "iv-1",
        payload={
            "duration_sec": 410.0,
            "final_phase": "wrap_up",
            "completed": True,
            "topic_summaries": {"topic-1": "Covered Redis."},
            "turns": [
                {
                    "turn_index": 0,
                    "speaker": "interviewer",
                    "content": "Hello",
                    "start_offset_sec": 1.0,
                    "end_offset_sec": 3.0,
                }
            ],
            "events": [
                {
                    "event_type": "phase_transition",
                    "phase": "wrap_up",
                    "offset_sec": 400.0,
                }
            ],
        },
        reason="completed",
        room_name="room-1",
    )
    assert attempts == 2
    assert ok is True
    assert captured[0]["final_phase"] == "wrap_up"
    assert len(captured[0]["turns"]) == 1  # type: ignore[arg-type]
