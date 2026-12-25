from __future__ import annotations

import array
import json
import math
import threading
from pathlib import Path
from types import SimpleNamespace

import av
import pytest
from livekit.agents.llm import ChatContext, ChatMessage

from caliber_agent.fixtures import InterviewBrief, InterviewTopic
from caliber_agent.recording import compute_offset, export_session_recording
from caliber_agent.state import InterviewState


def _write_stereo_ogg(path: Path) -> None:
    """Create a 1.0s stereo OGG Opus file: Left=440Hz (first half), Right=880Hz (second half)."""
    sample_rate = 48_000
    chunk_samples = 960  # 20ms Opus frame
    total_chunks = 50  # 1.0s total

    path.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(path), mode="w", format="ogg") as container:
        stream = container.add_stream("libopus", rate=sample_rate)
        stream.codec_context.layout = "stereo"
        pts = 0

        for chunk_idx in range(total_chunks):
            pcm = array.array("h")
            for i in range(chunk_samples):
                t = (chunk_idx * chunk_samples + i) / sample_rate
                if chunk_idx < total_chunks // 2:
                    left = int(12_000 * math.sin(2.0 * math.pi * 440.0 * t))
                    right = 0
                else:
                    left = 0
                    right = int(12_000 * math.sin(2.0 * math.pi * 880.0 * t))
                pcm.append(left)
                pcm.append(right)

            frame = av.AudioFrame(format="s16", layout="stereo", samples=chunk_samples)
            frame.sample_rate = sample_rate
            frame.pts = pts
            pts += chunk_samples
            frame.planes[0].update(pcm.tobytes())
            for packet in stream.encode(frame):
                container.mux(packet)

        for packet in stream.encode(None):
            container.mux(packet)


def _decode_mono_rms_halves(mp3_path: Path) -> tuple[int, str, int, float, float, float]:
    """Decode an MP3 and return channel metadata plus first/second half RMS levels."""
    resampler = av.AudioResampler(format="s16", layout="mono", rate=44_100)
    samples = array.array("h")

    with av.open(str(mp3_path)) as container:
        stream = container.streams.audio[0]
        channels = stream.codec_context.channels
        layout = stream.codec_context.layout.name
        rate = stream.codec_context.rate
        for frame in container.decode(stream):
            for resampled in resampler.resample(frame):
                chunk = array.array("h")
                chunk.frombytes(bytes(resampled.planes[0]))
                samples.extend(chunk)
        for resampled in resampler.resample(None):
            chunk = array.array("h")
            chunk.frombytes(bytes(resampled.planes[0]))
            samples.extend(chunk)

    duration_sec = len(samples) / 44_100
    midpoint = len(samples) // 2
    first_half = samples[:midpoint]
    second_half = samples[midpoint:]
    rms_first = math.sqrt(sum(s * s for s in first_half) / max(1, len(first_half)))
    rms_second = math.sqrt(sum(s * s for s in second_half) / max(1, len(second_half)))
    return channels, layout, rate, duration_sec, rms_first, rms_second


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


def test_export_session_recording_syncs_timestamps_topics_and_transcodes_stereo_to_mono_mp3(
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
    _write_stereo_ogg(source_audio)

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
    assert result.audio_file_path == result.run_dir / "recording.mp3"
    assert result.audio_file_path.is_file()

    channels, layout, rate, duration_sec, rms_first, rms_second = _decode_mono_rms_halves(
        result.audio_file_path
    )
    assert channels == 1
    assert layout == "mono"
    assert rate == 48_000
    assert duration_sec >= 0.85
    # First half came exclusively from Left channel, second half from Right channel.
    # Both must survive with strong energy in the downmixed mono MP3.
    assert rms_first > 1_000.0
    assert rms_second > 1_000.0

    saved = json.loads(result.export_json_path.read_text(encoding="utf-8"))
    assert saved["session_id"] == "sess-audio-1"
    assert saved["room_name"] == "interview-room-1"
    assert saved["audio_file"] == "recording.mp3"
    assert saved["final_phase"] == "wrap_up"
    assert saved["completed"] is True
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


@pytest.mark.asyncio
async def test_on_session_end_offloads_export_to_worker_thread(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from caliber_agent import server
    from caliber_agent.config import AgentSettings

    event_loop_thread_id = threading.get_ident()
    export_thread_ids: list[int] = []
    real_export = export_session_recording

    def _spy_export(**kwargs):  # type: ignore[no-untyped-def]
        export_thread_ids.append(threading.get_ident())
        return real_export(**kwargs)

    monkeypatch.setattr(server, "export_session_recording", _spy_export)
    monkeypatch.setattr(
        server,
        "get_settings",
        lambda: AgentSettings(_env_file=None, runs_dir=str(tmp_path / "runs")),
    )

    origin = 1_700_001_000.0
    state = InterviewState(
        brief=_sample_brief(),
        session_id="sess-threaded",
        clock=FakeClock(origin),
    )
    source_audio = tmp_path / "audio.ogg"
    _write_stereo_ogg(source_audio)

    report = SimpleNamespace(
        job_id="job-thread",
        room="room-thread",
        chat_history=ChatContext(items=[]),
        audio_recording_path=source_audio,
        audio_recording_started_at=origin,
        started_at=origin,
        timestamp=origin + 5.0,
        duration=5.0,
    )
    fake_session = SimpleNamespace(userdata=state)
    fake_ctx = SimpleNamespace(
        primary_session=fake_session,
        make_session_report=lambda _session: report,
    )

    await server.on_session_end(fake_ctx)  # type: ignore[arg-type]

    assert len(export_thread_ids) == 1
    assert export_thread_ids[0] != event_loop_thread_id
    assert (tmp_path / "runs" / "sess-threaded" / "recording.mp3").is_file()
    assert (tmp_path / "runs" / "sess-threaded" / "session_export.json").is_file()


def test_export_writes_json_even_when_fallback_audio_copy_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import shutil

    origin = 1_700_002_000.0
    state = InterviewState(
        brief=_sample_brief(),
        session_id="sess-copy-fail",
        clock=FakeClock(origin),
    )
    corrupt_audio = tmp_path / "corrupt.ogg"
    corrupt_audio.write_bytes(b"not-valid-ogg")

    def _boom(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copy2", _boom)

    report = SimpleNamespace(
        job_id="job-copy-fail",
        room="room-1",
        chat_history=ChatContext(items=[_make_message("user", "Hello", created_at=origin + 1.0)]),
        audio_recording_path=corrupt_audio,
        audio_recording_started_at=origin,
        started_at=origin,
        timestamp=origin + 5.0,
        duration=5.0,
    )

    result = export_session_recording(report=report, state=state, runs_dir=tmp_path / "runs")
    assert result.audio_file_path is None
    assert result.export_json_path.is_file()
    saved = json.loads(result.export_json_path.read_text(encoding="utf-8"))
    assert saved["audio_file"] is None
    assert saved["final_phase"] == "intro"
    assert saved["completed"] is False
    assert len(saved["turns"]) == 1


@pytest.mark.asyncio
async def test_on_session_end_closes_local_recorder_and_exports_audio(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from caliber_agent import server
    from caliber_agent.config import AgentSettings

    origin = 1_700_003_000.0
    state = InterviewState(
        brief=_sample_brief(),
        session_id="sess-local-rec",
        clock=FakeClock(origin),
    )
    source_audio = tmp_path / "local-audio.ogg"
    _write_stereo_ogg(source_audio)

    closed = False

    class _FakeRecorder:
        output_path = source_audio
        recording_started_at = origin

        async def aclose(self) -> None:
            nonlocal closed
            closed = True

    server._LOCAL_RECORDERS[state.session_id] = _FakeRecorder()  # type: ignore[assignment]
    monkeypatch.setattr(
        server,
        "get_settings",
        lambda: AgentSettings(_env_file=None, runs_dir=str(tmp_path / "runs")),
    )

    report = SimpleNamespace(
        job_id="job-local",
        room="room-local",
        chat_history=ChatContext(items=[]),
        audio_recording_path=None,
        audio_recording_started_at=None,
        started_at=origin,
        timestamp=origin + 12.0,
        duration=None,
    )
    fake_session = SimpleNamespace(userdata=state)
    fake_ctx = SimpleNamespace(
        primary_session=fake_session,
        make_session_report=lambda _session: report,
    )

    await server.on_session_end(fake_ctx)  # type: ignore[arg-type]

    assert closed is True
    assert state.session_id not in server._LOCAL_RECORDERS
    assert (tmp_path / "runs" / "sess-local-rec" / "recording.mp3").is_file()
    saved = json.loads(
        (tmp_path / "runs" / "sess-local-rec" / "session_export.json").read_text(encoding="utf-8")
    )
    assert saved["audio_file"] == "recording.mp3"
    assert saved["audio_recording_started_at"] == origin
    assert saved["duration_sec"] == 12.0
