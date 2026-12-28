from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from caliber_agent.config import AgentSettings
from caliber_agent.fixtures import (
    InterviewBrief,
    InterviewTopic,
    build_default_brief,
    load_interview_brief,
)
from caliber_agent.state import InterviewState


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


def test_load_interview_brief_reads_valid_json_file(
    tmp_path: Path,
    sample_brief: InterviewBrief,
) -> None:
    fixture_file = tmp_path / "brief.json"
    fixture_file.write_text(sample_brief.model_dump_json(indent=2), encoding="utf-8")

    loaded, source = load_interview_brief(fixture_file)

    assert loaded == sample_brief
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


def test_brief_validates_sarvam_keyterm_bounds(sample_brief: InterviewBrief) -> None:
    base = sample_brief.model_dump()

    cleaned = InterviewBrief.model_validate({**base, "keyterms": ["  FastAPI  ", "Redis"]})
    assert cleaned.keyterms == ["FastAPI", "Redis"]

    with pytest.raises(ValidationError):
        InterviewBrief.model_validate({**base, "keyterms": ["   "]})

    with pytest.raises(ValidationError):
        InterviewBrief.model_validate({**base, "keyterms": ["x" * 65]})


def test_state_progresses_intro_to_topics_to_wrap_up(
    make_clock: Callable[[float], Any],
    sample_brief: InterviewBrief,
) -> None:
    clock = make_clock(1_000.0)
    state = InterviewState(brief=sample_brief, clock=clock)

    assert state.phase == "intro"
    assert state.current_topic is None
    assert state.current_topic_number == 0
    assert state.total_topics == 2
    assert state.events[-1].event_type == "phase_change"
    assert state.events[-1].phase == "intro"

    clock.advance(25.0)
    first_topic = state.start_technical()
    assert state.phase == "technical"
    assert first_topic.id == "topic-voice-scale"
    assert state.current_topic == first_topic
    assert state.current_topic_number == 1
    assert state.topic_elapsed_seconds == 0.0

    clock.advance(250.0)
    assert state.topic_elapsed_seconds == 250.0
    assert state.is_over_topic_budget is True

    has_next = state.advance_topic("Explained queue isolation and Redis worker pool clearly.")
    assert has_next is True
    assert state.phase == "technical"
    assert state.current_topic is not None
    assert state.current_topic.id == "topic-memory-idempotency"
    assert state.current_topic_number == 2
    assert state.topic_elapsed_seconds == 0.0
    assert state.is_over_topic_budget is False
    assert (
        state.topic_summaries["topic-voice-scale"]
        == "Explained queue isolation and Redis worker pool clearly."
    )

    clock.advance(120.0)
    has_next = state.advance_topic("Proposed Postgres unique constraint for webhook deduplication.")
    assert has_next is False
    assert state.phase == "wrap_up"
    assert state.current_topic is None
    assert state.current_topic_number == 0

    event_types = [(e.event_type, e.phase, e.topic_id) for e in state.events]
    assert event_types == [
        ("phase_change", "intro", None),
        ("phase_change", "technical", None),
        ("topic_start", "technical", "topic-voice-scale"),
        ("topic_end", "technical", "topic-voice-scale"),
        ("topic_start", "technical", "topic-memory-idempotency"),
        ("topic_end", "technical", "topic-memory-idempotency"),
        ("phase_change", "wrap_up", None),
    ]


def test_state_guards_duplicate_transitions(
    make_clock: Callable[[float], Any],
    sample_brief: InterviewBrief,
) -> None:
    clock = make_clock(500.0)
    state = InterviewState(brief=sample_brief, clock=clock)

    assert state.advance_topic("premature") is False
    assert state.phase == "intro"

    t1 = state.start_technical()
    event_count_after_start = len(state.events)
    assert state.start_technical() == t1
    assert len(state.events) == event_count_after_start

    assert state.advance_topic("done 1") is True
    assert state.advance_topic("done 2") is False
    assert state.phase == "wrap_up"

    event_count_at_wrap = len(state.events)
    assert state.advance_topic("extra") is False
    assert len(state.events) == event_count_at_wrap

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
        "API_BASE_URL",
        "INTERNAL_API_SECRET",
        "LIVEKIT_AGENT_NAME",
        "RECONNECT_GRACE_SECONDS",
    ):
        monkeypatch.delenv(var, raising=False)

    # Empty string in env must fall back to default 60 via env_ignore_empty=True.
    monkeypatch.setenv("RECONNECT_GRACE_SECONDS", "")

    settings = AgentSettings(_env_file=None)

    assert settings.sarvam_api_key == ""
    assert settings.sarvam_tts_speaker == ""
    assert settings.interview_fixture_path == ".local_fixtures/brief.json"
    assert settings.runs_dir == ".local_runs"
    assert settings.api_base_url == ""
    assert settings.internal_api_secret == ""
    assert settings.livekit_agent_name == "caliber-interviewer"
    assert settings.reconnect_grace_seconds == 60


def test_state_pause_and_resume_excludes_disconnect_time_from_topic_budget(
    make_clock: Callable[[float], Any],
    sample_brief: InterviewBrief,
) -> None:
    clock = make_clock(2_000.0)
    state = InterviewState(brief=sample_brief, interview_id="iv-123", clock=clock)
    assert state.interview_id == "iv-123"

    # Pausing outside technical phase is a safe no-op.
    state.pause_topic_timer()
    state.resume_topic_timer()

    state.start_technical()
    clock.advance(100.0)
    assert state.topic_elapsed_seconds == 100.0

    # Candidate disconnects for 180 seconds; topic timer stays frozen at 100s.
    state.pause_topic_timer()
    clock.advance(180.0)
    assert state.topic_elapsed_seconds == 100.0
    assert state.is_over_topic_budget is False

    # Double pause is idempotent.
    state.pause_topic_timer()
    clock.advance(20.0)
    assert state.topic_elapsed_seconds == 100.0

    # Resume and advance 140s -> total active time = 240s (hits 4-min topic budget).
    state.resume_topic_timer()
    clock.advance(140.0)
    assert state.topic_elapsed_seconds == 240.0
    assert state.is_over_topic_budget is True

    # Advancing to topic 2 resets pause accounting cleanly.
    state.advance_topic("Covered topic 1.")
    assert state.topic_elapsed_seconds == 0.0
    clock.advance(30.0)
    assert state.topic_elapsed_seconds == 30.0


async def test_build_voice_session_wires_verified_sarvam_and_livekit_models(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    monkeypatch.delenv("SARVAM_TTS_SPEAKER", raising=False)
    from caliber_agent.server import build_voice_session

    state = InterviewState(brief=sample_brief)
    settings = AgentSettings(_env_file=None, sarvam_api_key="test-key")

    session, tts = build_voice_session(settings, state)
    try:
        assert session.stt is not None and session.stt.model == "saaras:v4"
        assert session.llm is not None and session.llm.model == "sarvam-105b-conversations"
        assert tts.model == "bulbul:v4-flash"
        assert session.vad is not None and session.vad.model == "silero"
        assert session.turn_detection is not None
        assert session.turn_detection.model == "turn-detector-v1-mini"
        assert session.options.endpointing["min_delay"] == 1.1
        assert session.options.endpointing["max_delay"] == 3.5
        assert session.options.interruption["enabled"] is True
        assert session.options.interruption["mode"] == "vad"
        assert session.options.interruption["min_duration"] == 0.5
        assert session.options.interruption["min_words"] == 2
        assert session.options.interruption["false_interruption_timeout"] == 1.5
        assert session.options.interruption["resume_false_interruption"] is True
    finally:
        await session.aclose()


async def test_build_voice_session_sanitizes_comma_and_semicolon_keyterms_for_sarvam_stt(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    """Regression: already-saved briefs with commas/semicolons must not crash Sarvam STT."""
    monkeypatch.delenv("SARVAM_TTS_SPEAKER", raising=False)
    from caliber_agent.server import build_voice_session

    dirty_brief = sample_brief.model_copy(
        update={
            "keyterms": [
                "PostgreSQL & Redis (schema design, query performance)",
                "vLLM; TGI; Triton",
                "FastAPI",
            ]
        }
    )
    state = InterviewState(brief=dirty_brief)
    settings = AgentSettings(_env_file=None, sarvam_api_key="test-key")

    session, _tts = build_voice_session(settings, state)
    try:
        stt = session.stt
        assert stt is not None
        configured_keyterms = stt._opts.keyterms
        assert configured_keyterms is not None
        assert all("," not in k and ";" not in k for k in configured_keyterms)
        assert "PostgreSQL & Redis" in configured_keyterms
        assert "schema design" in configured_keyterms
        assert "vLLM" in configured_keyterms
        assert "Triton" in configured_keyterms
        assert "FastAPI" in configured_keyterms
    finally:
        await session.aclose()


def test_build_technical_instructions_matches_memory_probe_by_memory_id(
    sample_brief: InterviewBrief,
) -> None:
    from caliber_agent.fixtures import InterviewTopic, MemoryProbe
    from caliber_agent.prompts import build_technical_instructions

    brief = sample_brief.model_copy(
        update={
            "topics": [
                InterviewTopic(
                    id="mem-topic-1",
                    category="memory_probe",
                    title="Idempotency Keys",
                    opening_question="How do you dedupe duplicate payment webhooks?",
                    key_concepts_to_probe=["UNIQUE constraint"],
                    nudge_hints=["Think about concurrent inserts."],
                    target_minutes=5,
                    memory_id="mem-uuid-42",
                )
            ],
            "past_mistakes": [
                MemoryProbe(
                    memory_id="mem-uuid-42",
                    topic="Idempotent Retries Under Concurrency",
                    past_mistake="Used SELECT before INSERT without a DB UNIQUE constraint.",
                    expected_mastery="Enforce atomically via Postgres UNIQUE + ON CONFLICT.",
                )
            ],
        }
    )
    state = InterviewState(brief=brief)
    state.start_technical()

    instructions = build_technical_instructions(state)
    assert "Remembered Past Mistake (Cross-Interview Memory):" in instructions
    assert "Used SELECT before INSERT without a DB UNIQUE constraint." in instructions
    assert "Enforce atomically via Postgres UNIQUE + ON CONFLICT." in instructions
