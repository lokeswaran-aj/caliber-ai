from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from livekit.agents.llm import ChatContext, ChatMessage

from caliber_agent.fixtures import InterviewBrief, InterviewTopic
from caliber_agent.recording import compute_offset, export_session_recording
from caliber_agent.state import InterviewState


class FakeClock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _sample_brief() -> InterviewBrief:
    return InterviewBrief(
        brief_id="rec-test-brief",
        candidate_name="Alex",
        role_title="Full-Stack + AI Engineer",
        company_context="Voice AI startup",
        candidate_summary="Voice + full-stack engineer",
        topics=[
            InterviewTopic(
                id="topic-1",
                category="resume_deep_dive",
                title="Voice Scaling",
                opening_question="How did you isolate API workloads?",
                key_concepts_to_probe=["Redis queue"],
                nudge_hints=["Think about DB latency."],
            ),
            InterviewTopic(
                id="topic-2",
                category="memory_probe",
                title="Webhook Idempotency",
                opening_question="How do you prevent double credits?",
                key_concepts_to_probe=["Postgres UNIQUE constraint"],
                nudge_hints=["Think about concurrent SELECTs."],
            ),
        ],
    )


def _make_message(
    role: str,
    text: str,
    *,
    created_at: float,
    started_speaking_at: float | None = None,
    stopped_speaking_at: float | None = None,
    interrupted: bool = False,
) -> ChatMessage:
    metrics: dict[str, float] = {}
    if started_speaking_at is not None:
        metrics["started_speaking_at"] = started_speaking_at
    if stopped_speaking_at is not None:
        metrics["stopped_speaking_at"] = stopped_speaking_at
    return ChatMessage(
        role=role,  # type: ignore[arg-type]
        content=[text],
        created_at=created_at,
        interrupted=interrupted,
        metrics=metrics,  # type: ignore[arg-type]
    )


def test_compute_offset_clamps_negative_values_and_rounds() -> None:
    assert compute_offset(1000.0, origin=1005.0) == 0.0
    assert compute_offset(1012.3456, origin=1000.0) == 12.346
    assert compute_offset(None, origin=1000.0) == 0.0


def test_export_session_recording_syncs_timestamps_topics_and_copies_audio(
    tmp_path: Path,
) -> None:
    origin = 1_700_000_100.0
    clock = FakeClock(origin)
    state = InterviewState(brief=_sample_brief(), session_id="sess-audio-1", clock=clock)

    # Intro -> Topic 1 at +15s -> Topic 2 at +60s -> WrapUp at +110s
    clock.advance(15.0)
    state.start_technical()
    clock.advance(45.0)
    state.advance_topic("Explained Redis worker decoupling cleanly.")
    clock.advance(50.0)
    state.advance_topic("Proposed Postgres UNIQUE constraint.")

    chat_ctx = ChatContext(
        items=[
            _make_message("system", "hidden system prompt", created_at=origin),
            _make_message(
                "assistant",
                "Welcome! Ready to get started?",
                created_at=origin + 1.0,
                started_speaking_at=origin + 1.25,
                stopped_speaking_at=origin + 4.5,
            ),
            _make_message(
                "user",
                "Yes, let's begin.",
                created_at=origin + 6.0,
                started_speaking_at=origin + 5.5,
                stopped_speaking_at=origin + 7.0,
            ),
            _make_message(
                "assistant",
                "How did you isolate API workloads?",
                created_at=origin + 16.0,
                started_speaking_at=origin + 16.0,
                stopped_speaking_at=origin + 19.2,
            ),
            _make_message(
                "user",
                "We pushed DB writes onto a Redis queue.",
                created_at=origin + 25.0,
                started_speaking_at=origin + 22.0,
                stopped_speaking_at=origin + 26.5,
                interrupted=True,
            ),
            _make_message(
                "assistant",
                "How do you prevent double credits?",
                created_at=origin + 62.0,
                started_speaking_at=origin + 62.0,
                stopped_speaking_at=origin + 65.0,
            ),
            _make_message(
                "assistant",
                "Thanks for your time, your report will be ready soon.",
                created_at=origin + 112.0,
                started_speaking_at=origin + 112.0,
                stopped_speaking_at=origin + 115.0,
            ),
            _make_message("user", "   ", created_at=origin + 116.0),
        ]
    )

    source_audio = tmp_path / "lk-temp" / "audio.ogg"
    source_audio.parent.mkdir(parents=True)
    source_audio.write_bytes(b"OggS-fake-audio-payload")

    report = SimpleNamespace(
        job_id="job-123",
        room="interview-room-1",
        chat_history=chat_ctx,
        audio_recording_path=source_audio,
        audio_recording_started_at=origin,
        started_at=origin,
        timestamp=origin + 120.0,
        duration=120.0,
    )

    runs_dir = tmp_path / "runs"
    result = export_session_recording(report=report, state=state, runs_dir=runs_dir)

    assert result.run_dir == runs_dir / "sess-audio-1"
    assert result.export_json_path.is_file()
    assert result.audio_file_path == result.run_dir / "recording.ogg"
    assert result.audio_file_path.read_bytes() == b"OggS-fake-audio-payload"

    saved = json.loads(result.export_json_path.read_text(encoding="utf-8"))
    assert saved["session_id"] == "sess-audio-1"
    assert saved["room_name"] == "interview-room-1"
    assert saved["audio_file"] == "recording.ogg"
    assert saved["duration_sec"] == 120.0
    assert saved["topic_summaries"] == {
        "topic-1": "Explained Redis worker decoupling cleanly.",
        "topic-2": "Proposed Postgres UNIQUE constraint.",
    }

    turns = saved["turns"]
    # System message and whitespace-only message are excluded -> 6 real turns
    assert len(turns) == 6
    assert [t["speaker"] for t in turns] == [
        "interviewer",
        "candidate",
        "interviewer",
        "candidate",
        "interviewer",
        "interviewer",
    ]
    assert [t["topic_id"] for t in turns] == [
        None,
        None,
        "topic-1",
        "topic-1",
        "topic-2",
        None,
    ]
    assert turns[0]["start_offset_sec"] == 1.25
    assert turns[0]["end_offset_sec"] == 4.5
    assert turns[3]["interrupted"] is True
    assert turns[4]["start_offset_sec"] == 62.0

    event_offsets = [(e["event_type"], e["topic_id"], e["offset_sec"]) for e in saved["events"]]
    assert event_offsets == [
        ("phase_change", None, 0.0),
        ("phase_change", None, 15.0),
        ("topic_start", "topic-1", 15.0),
        ("topic_end", "topic-1", 60.0),
        ("topic_start", "topic-2", 60.0),
        ("topic_end", "topic-2", 110.0),
        ("phase_change", None, 110.0),
    ]


def test_export_session_recording_handles_text_mode_without_audio_or_metrics(
    tmp_path: Path,
) -> None:
    start = 1_700_000_500.0
    clock = FakeClock(start)
    state = InterviewState(brief=_sample_brief(), session_id="sess-text-only", clock=clock)
    clock.advance(5.0)
    state.start_technical()

    chat_ctx = ChatContext(
        items=[
            _make_message("assistant", "Hello, ready?", created_at=start + 1.0),
            _make_message("user", "Yes!", created_at=start + 3.0),
            _make_message("assistant", "How did you scale?", created_at=start + 6.0),
        ]
    )

    report = SimpleNamespace(
        job_id="job-text",
        room="debugger-room",
        chat_history=chat_ctx,
        audio_recording_path=None,
        audio_recording_started_at=None,
        started_at=start,
        timestamp=start + 20.0,
        duration=None,
    )

    result = export_session_recording(report=report, state=state, runs_dir=tmp_path)

    assert result.audio_file_path is None
    saved = json.loads(result.export_json_path.read_text(encoding="utf-8"))
    assert saved["audio_file"] is None
    assert saved["duration_sec"] == 20.0
    actual_turns = [
        (t["start_offset_sec"], t["end_offset_sec"], t["topic_id"]) for t in saved["turns"]
    ]
    assert actual_turns == [
        (1.0, 1.0, None),
        (3.0, 3.0, None),
        (6.0, 6.0, "topic-1"),
    ]


def test_export_session_recording_supports_explicit_audio_override_and_skips_empty_audio(
    tmp_path: Path,
) -> None:
    origin = 1_700_000_900.0
    clock = FakeClock(origin)
    state = InterviewState(brief=_sample_brief(), session_id="sess-override", clock=clock)

    chat_ctx = ChatContext(
        items=[
            _make_message(
                "assistant",
                "Welcome!",
                created_at=origin + 2.0,
                started_speaking_at=origin + 2.5,
                stopped_speaking_at=origin + 1.0,  # out-of-order clock guard
            )
        ]
    )

    # 1. Explicit audio override works even when report.audio_recording_path is None
    custom_audio = tmp_path / "console_capture.ogg"
    custom_audio.write_bytes(b"OggS-console-recording")
    report = SimpleNamespace(
        job_id="job-console",
        room="console",
        chat_history=chat_ctx,
        audio_recording_path=None,
        audio_recording_started_at=None,
        started_at=origin - 10.0,
        timestamp=origin + 10.0,
        duration=10.0,
    )

    res = export_session_recording(
        report=report,
        state=state,
        runs_dir=tmp_path / "runs",
        audio_path=custom_audio,
        audio_started_at=origin,
    )
    assert res.audio_file_path is not None
    assert res.audio_file_path.read_bytes() == b"OggS-console-recording"
    assert res.payload["turns"][0]["start_offset_sec"] == 2.5
    assert res.payload["turns"][0]["end_offset_sec"] == 2.5  # never less than start

    # 2. Empty (0-byte) audio file is ignored cleanly without crashing
    empty_audio = tmp_path / "empty.ogg"
    empty_audio.write_bytes(b"")
    state2 = InterviewState(brief=_sample_brief(), session_id="sess-empty", clock=clock)
    res2 = export_session_recording(
        report=report,
        state=state2,
        runs_dir=tmp_path / "runs",
        audio_path=empty_audio,
        audio_started_at=origin,
    )
    assert res2.audio_file_path is None
    assert res2.payload["audio_file"] is None
