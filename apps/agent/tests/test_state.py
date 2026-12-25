from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from caliber_agent.config import AgentSettings
from caliber_agent.fixtures import (
    InterviewBrief,
    InterviewTopic,
    MemoryProbe,
    build_default_brief,
    load_interview_brief,
)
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
        brief_id="test-brief",
        candidate_name="Alex",
        role_title="Full-Stack + AI Engineer",
        company_context="Voice AI startup building high-scale products.",
        candidate_summary="Built real-time voice agents with LiveKit, FastAPI, Postgres, Redis.",
        target_duration_min=12,
        keyterms=["LiveKit", "FastAPI", "PostgreSQL", "Redis"],
        topics=[
            InterviewTopic(
                id="topic-voice-scale",
                category="resume_deep_dive",
                title="Voice Agent Scaling",
                opening_question="How did you isolate API workloads from voice workers?",
                key_concepts_to_probe=["backpressure", "connection pooling"],
                nudge_hints=["Think about what fails first when peak traffic spikes."],
                target_minutes=4,
            ),
            InterviewTopic(
                id="topic-memory-probe",
                category="memory_probe",
                title="Webhook Idempotency",
                opening_question="How would you guarantee a retried payment webhook runs once?",
                key_concepts_to_probe=["idempotency key", "unique constraint"],
                nudge_hints=["What happens if two identical webhooks arrive concurrently?"],
                target_minutes=3,
            ),
        ],
        past_mistakes=[
            MemoryProbe(
                topic="Webhook Idempotency",
                past_mistake="Checked Redis cache without a database unique constraint fallback.",
                expected_mastery=(
                    "Uses atomic DB unique constraint plus idempotent state transitions."
                ),
            )
        ],
    )


def test_default_brief_is_valid_and_within_sarvam_keyterm_limit() -> None:
    brief = build_default_brief()

    assert brief.candidate_name
    assert len(brief.topics) >= 3
    assert len(brief.keyterms) <= 50
    assert len(brief.past_mistakes) >= 1


def test_brief_rejects_empty_topics_and_duplicate_topic_ids() -> None:
    with pytest.raises(ValidationError):
        InterviewBrief(
            brief_id="empty",
            candidate_name="Alex",
            role_title="SWE",
            company_context="Tech Co",
            candidate_summary="Backend engineer",
            topics=[],
        )

    dup_topic = InterviewTopic(
        id="same-id",
        category="jd_technical",
        title="Databases",
        opening_question="Explain indexing.",
        key_concepts_to_probe=["B-tree"],
        nudge_hints=["Think about lookup cost."],
    )
    with pytest.raises(ValidationError, match="duplicate"):
        InterviewBrief(
            brief_id="dup",
            candidate_name="Alex",
            role_title="SWE",
            company_context="Tech Co",
            candidate_summary="Backend engineer",
            topics=[dup_topic, dup_topic],
        )


def test_load_interview_brief_falls_back_when_file_missing(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist.json"

    brief, source = load_interview_brief(missing)

    assert source == "default_fixture"
    assert brief.brief_id == build_default_brief().brief_id


def test_load_interview_brief_reads_valid_json_file(tmp_path: Path) -> None:
    expected = _sample_brief()
    fixture_file = tmp_path / "brief.json"
    fixture_file.write_text(expected.model_dump_json(indent=2), encoding="utf-8")

    loaded, source = load_interview_brief(fixture_file)

    assert loaded == expected
    assert source == str(fixture_file)


def test_load_interview_brief_raises_on_corrupt_json_file(tmp_path: Path) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text(
        json.dumps(
            {
                "brief_id": "broken",
                "candidate_name": "Secret Candidate PII",
                "topics": [],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Invalid interview fixture") as exc_info:
        load_interview_brief(broken)
    assert "Secret Candidate PII" not in str(exc_info.value)


def test_brief_validates_sarvam_keyterm_bounds() -> None:
    base = _sample_brief().model_dump()

    cleaned = InterviewBrief.model_validate({**base, "keyterms": ["  FastAPI  ", "Redis"]})
    assert cleaned.keyterms == ["FastAPI", "Redis"]

    with pytest.raises(ValidationError):
        InterviewBrief.model_validate({**base, "keyterms": ["   "]})

    with pytest.raises(ValidationError):
        InterviewBrief.model_validate({**base, "keyterms": ["x" * 65]})


def test_state_progresses_intro_to_topics_to_wrap_up() -> None:
    clock = FakeClock(1_000.0)
    state = InterviewState(brief=_sample_brief(), clock=clock)

    # Initial intro phase
    assert state.phase == "intro"
    assert state.current_topic is None
    assert state.current_topic_number == 0
    assert state.total_topics == 2
    assert state.events[-1].event_type == "phase_change"
    assert state.events[-1].phase == "intro"

    # Start technical round -> topic 1
    clock.advance(25.0)
    first_topic = state.start_technical()
    assert state.phase == "technical"
    assert first_topic.id == "topic-voice-scale"
    assert state.current_topic == first_topic
    assert state.current_topic_number == 1
    assert state.topic_elapsed_seconds == 0.0

    # Time passes on topic 1; crosses 4-minute target budget
    clock.advance(250.0)
    assert state.topic_elapsed_seconds == 250.0
    assert state.is_over_topic_budget is True

    # Advance to topic 2
    has_next = state.advance_topic("Explained queue isolation and Redis worker pool clearly.")
    assert has_next is True
    assert state.phase == "technical"
    assert state.current_topic is not None
    assert state.current_topic.id == "topic-memory-probe"
    assert state.current_topic_number == 2
    assert state.topic_elapsed_seconds == 0.0
    assert state.is_over_topic_budget is False
    assert (
        state.topic_summaries["topic-voice-scale"]
        == "Explained queue isolation and Redis worker pool clearly."
    )

    # Advance past final topic -> wrap_up
    clock.advance(120.0)
    has_next = state.advance_topic("Proposed Postgres unique constraint for webhook deduplication.")
    assert has_next is False
    assert state.phase == "wrap_up"
    assert state.current_topic is None
    assert state.current_topic_number == 0
    assert state.total_elapsed_seconds == 395.0

    event_types = [(e.event_type, e.phase, e.topic_id) for e in state.events]
    assert event_types == [
        ("phase_change", "intro", None),
        ("phase_change", "technical", None),
        ("topic_start", "technical", "topic-voice-scale"),
        ("topic_end", "technical", "topic-voice-scale"),
        ("topic_start", "technical", "topic-memory-probe"),
        ("topic_end", "technical", "topic-memory-probe"),
        ("phase_change", "wrap_up", None),
    ]


def test_state_guards_duplicate_transitions() -> None:
    clock = FakeClock(500.0)
    state = InterviewState(brief=_sample_brief(), clock=clock)

    # Calling advance_topic during intro is a safe no-op returning False
    assert state.advance_topic("premature") is False
    assert state.phase == "intro"

    # Calling start_technical twice is idempotent
    t1 = state.start_technical()
    event_count_after_start = len(state.events)
    assert state.start_technical() == t1
    assert len(state.events) == event_count_after_start

    # Move all the way to wrap_up
    assert state.advance_topic("done 1") is True
    assert state.advance_topic("done 2") is False
    assert state.phase == "wrap_up"

    # Calling advance_topic again in wrap_up is a safe no-op
    event_count_at_wrap = len(state.events)
    assert state.advance_topic("extra") is False
    assert len(state.events) == event_count_at_wrap

    # Cannot restart technical round after wrap_up
    with pytest.raises(RuntimeError, match="wrap_up"):
        state.start_technical()


def test_settings_defaults_cover_paths_and_blank_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in (
        "SARVAM_API_KEY",
        "SARVAM_TTS_SPEAKER",
        "INTERVIEW_FIXTURE_PATH",
        "RUNS_DIR",
    ):
        monkeypatch.delenv(var, raising=False)

    settings = AgentSettings(_env_file=None)

    assert settings.sarvam_api_key == ""
    assert settings.sarvam_tts_speaker == ""
    assert settings.interview_fixture_path == ".local_fixtures/brief.json"
    assert settings.runs_dir == ".local_runs"


@pytest.mark.asyncio
async def test_build_voice_session_wires_verified_sarvam_and_livekit_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SARVAM_TTS_SPEAKER", raising=False)
    from caliber_agent.server import build_voice_session

    state = InterviewState(brief=_sample_brief())
    settings = AgentSettings(_env_file=None, sarvam_api_key="test-key")

    session, tts = build_voice_session(settings, state)
    try:
        assert session.stt is not None and session.stt.model == "saaras:v4"
        assert session.stt._opts.vad_sot_threshold == 0.7
        assert session.stt._opts.vad_min_speech_ms == 250
        assert session.llm is not None and session.llm.model == "sarvam-105b-conversations"
        assert tts.model == "bulbul:v4-flash"
        assert session.vad is not None and session.vad.model == "silero"
        assert session.vad._opts.activation_threshold == 0.65
        assert session.vad._opts.min_speech_duration == 0.15
        assert session.turn_detection is not None
        assert session.turn_detection.model == "turn-detector-v1-mini"
        assert session.options.interruption["min_words"] == 2
    finally:
        await session.aclose()
