"""Lightweight interview brief models and PII-free fixture loader for Module 1."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from caliber_agent.config import find_workspace_root

TopicCategory = Literal["resume_deep_dive", "jd_technical", "memory_probe"]
Keyterm = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class InterviewTopic(BaseModel):
    """One focused technical topic the interviewer probes before calling advance_topic."""

    model_config = ConfigDict(hide_input_in_errors=True)

    id: str = Field(min_length=1)
    category: TopicCategory
    title: str = Field(min_length=1)
    opening_question: str = Field(min_length=1)
    key_concepts_to_probe: list[str] = Field(min_length=1)
    nudge_hints: list[str] = Field(min_length=1)
    target_minutes: int = Field(default=4, ge=1, le=20)


class MemoryProbe(BaseModel):
    """A past mistake remembered from an earlier mock round to re-test today."""

    model_config = ConfigDict(hide_input_in_errors=True)

    topic: str = Field(min_length=1)
    past_mistake: str = Field(min_length=1)
    expected_mastery: str = Field(min_length=1)


class InterviewBrief(BaseModel):
    """Structured context loaded before the voice session starts (static now, API-driven later)."""

    model_config = ConfigDict(hide_input_in_errors=True)

    brief_id: str = Field(min_length=1)
    candidate_name: str = Field(min_length=1)
    role_title: str = Field(min_length=1)
    company_context: str = Field(min_length=1)
    candidate_summary: str = Field(min_length=1)
    target_duration_min: int = Field(default=15, ge=5, le=60)
    keyterms: list[Keyterm] = Field(default_factory=list, max_length=50)
    topics: list[InterviewTopic] = Field(min_length=1)
    past_mistakes: list[MemoryProbe] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_unique_topic_ids(self) -> InterviewBrief:
        seen: set[str] = set()
        for topic in self.topics:
            if topic.id in seen:
                raise ValueError(f"duplicate topic id: {topic.id}")
            seen.add(topic.id)
        return self


def build_default_brief() -> InterviewBrief:
    """Return a realistic, PII-free Full-Stack + AI Engineer fixture safe for public git."""
    return InterviewBrief(
        brief_id="default-fullstack-ai-v1",
        candidate_name="Aarav",
        role_title="Full-Stack + AI Engineer",
        company_context=(
            "Sarvam AI — GenAI startup building 0-to-1 voice and chat agent products "
            "designed to scale to millions of users."
        ),
        candidate_summary=(
            "Full-stack and AI engineer with ~3 years of experience across TypeScript, Next.js, "
            "Python, FastAPI, PostgreSQL, Redis, LangGraph, and LiveKit voice agents."
        ),
        target_duration_min=15,
        keyterms=[
            "Sarvam AI",
            "LiveKit",
            "FastAPI",
            "Next.js",
            "TypeScript",
            "PostgreSQL",
            "Redis",
            "LangGraph",
            "WebRTC",
            "MCP",
            "idempotency",
            "backpressure",
            "B-tree",
            "WebSockets",
            "SSE",
        ],
        topics=[
            InterviewTopic(
                id="resume-voice-scaling",
                category="resume_deep_dive",
                title="Scaling Real-Time Voice Agents",
                opening_question=(
                    "Walk me through the hardest bottleneck you hit when scaling a live voice "
                    "agent workload, and how you isolated real-time media from backend APIs."
                ),
                key_concepts_to_probe=[
                    "worker process isolation from HTTP APIs",
                    "async queue / Redis backpressure",
                    "connection pool exhaustion under burst traffic",
                    "measuring p95 turn latency across STT, LLM, and TTS",
                ],
                nudge_hints=[
                    "What specifically started failing first when concurrency spiked?",
                    (
                        "If Postgres writes slow down mid-call, how do you stop audio turns "
                        "from stalling?"
                    ),
                    (
                        "Think about decoupling post-call persistence via a Redis queue versus "
                        "inline DB writes."
                    ),
                ],
                target_minutes=4,
            ),
            InterviewTopic(
                id="jd-fullstack-agent-architecture",
                category="jd_technical",
                title="0-to-1 Full-Stack AI Agent Architecture",
                opening_question=(
                    "Suppose we are building a new Next.js and FastAPI product where users run "
                    "long-running multi-step AI agent workflows. How do you stream state cleanly "
                    "and recover if the browser disconnects?"
                ),
                key_concepts_to_probe=[
                    "SSE vs WebSockets trade-offs",
                    "persisted workflow checkpoints in Postgres or Redis",
                    "server-owned state vs client-only UI state",
                    "preventing duplicate tool side effects on retry",
                ],
                nudge_hints=[
                    "What happens if the user refreshes the page halfway through step three?",
                    (
                        "Would you keep the agent loop inside the HTTP request handler or in a "
                        "separate worker?"
                    ),
                    (
                        "Consider persisting step checkpoints and letting the client resume an "
                        "event stream from an offset."
                    ),
                ],
                target_minutes=4,
            ),
            InterviewTopic(
                id="jd-postgres-data-modeling",
                category="jd_technical",
                title="PostgreSQL & Caching at High Traffic",
                opening_question=(
                    "In a system storing millions of conversation turns and analytics reports in "
                    "PostgreSQL, how would you design the schema, indexes, and Redis caching layer?"
                ),
                key_concepts_to_probe=[
                    "composite index ordering (equality before range)",
                    "JSONB vs normalized relational tables",
                    "cache invalidation and thundering herd protection",
                    "pagination with keyset cursors vs OFFSET",
                ],
                nudge_hints=[
                    "Why does OFFSET pagination get slower on deep pages?",
                    (
                        "If a hot Redis key expires under 500 concurrent requests, what happens "
                        "to Postgres?"
                    ),
                    (
                        "Think about composite indexes like (user_id, created_at DESC) and "
                        "singleflight or TTL jitter."
                    ),
                ],
                target_minutes=4,
            ),
            InterviewTopic(
                id="memory-webhook-idempotency",
                category="memory_probe",
                title="Idempotent Retries Under Concurrency",
                opening_question=(
                    "Last time we practiced, webhook retries came up as a tricky spot. If a "
                    "payment or tool webhook fires twice at the exact same millisecond, how do "
                    "you guarantee you only process it once?"
                ),
                key_concepts_to_probe=[
                    "database unique constraint on idempotency key",
                    "check-then-insert race condition",
                    "transactional state transitions",
                    "Redis SET NX limitations vs durable Postgres guarantees",
                ],
                nudge_hints=[
                    (
                        "What goes wrong if two workers both run SELECT first and both see no "
                        "existing row?"
                    ),
                    (
                        "What if Redis restarts or evicts the dedup key before a delayed retry "
                        "arrives?"
                    ),
                    (
                        "Consider INSERT ... ON CONFLICT DO NOTHING backed by a Postgres UNIQUE "
                        "constraint."
                    ),
                ],
                target_minutes=3,
            ),
        ],
        past_mistakes=[
            MemoryProbe(
                topic="Idempotent Retries Under Concurrency",
                past_mistake=(
                    "Relied only on an application-level SELECT or Redis key check without a "
                    "durable database UNIQUE constraint to guard concurrent duplicate webhooks."
                ),
                expected_mastery=(
                    "Explains the check-then-act race condition and enforces idempotency "
                    "atomically using a Postgres UNIQUE constraint and explicit state machine "
                    "transitions."
                ),
            )
        ],
    )


def load_interview_brief(fixture_path: str | Path | None = None) -> tuple[InterviewBrief, str]:
    """Load an InterviewBrief JSON file if present, else fall back to the public default fixture."""
    if fixture_path is not None:
        candidate = Path(fixture_path)
        if not candidate.is_absolute():
            candidate = find_workspace_root() / candidate
        if candidate.is_file():
            try:
                raw = candidate.read_text(encoding="utf-8")
                return InterviewBrief.model_validate_json(raw), str(candidate)
            except (OSError, ValidationError, ValueError) as exc:
                raise ValueError(f"Invalid interview fixture at {candidate}: {exc}") from exc

    return build_default_brief(), "default_fixture"
