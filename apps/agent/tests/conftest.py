"""Shared test fixtures for Caliber AI agent unit and workflow tests."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from caliber_agent.fixtures import InterviewBrief, InterviewTopic, MemoryProbe


class FakeClock:
    """Deterministic controllable clock for state, pacing, and recording tests."""

    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def make_clock() -> Callable[[float], FakeClock]:
    """Return a factory for deterministic FakeClock instances."""

    def _factory(start: float = 1_700_000_000.0) -> FakeClock:
        return FakeClock(start)

    return _factory


@pytest.fixture
def sample_brief() -> InterviewBrief:
    """Return a fresh two-topic SWE/AI interview brief with a matching memory probe."""
    return InterviewBrief(
        brief_id="test-brief",
        candidate_name="Sam",
        role_title="Full-Stack + AI Engineer",
        company_context="Voice AI startup scaling real-time agents.",
        candidate_summary=(
            "Built LiveKit voice agents with FastAPI, PostgreSQL, and Redis; "
            "built a UPI payments webhook service."
        ),
        target_duration_min=10,
        keyterms=["LiveKit", "FastAPI", "PostgreSQL", "Redis", "idempotency"],
        topics=[
            InterviewTopic(
                id="topic-voice-scale",
                category="resume_deep_dive",
                title="Voice Worker Isolation",
                opening_question=(
                    "How did you stop slow database writes from adding latency to live voice calls?"
                ),
                key_concepts_to_probe=[
                    "decoupling live audio loop from DB persistence via Redis queue",
                    "PostgreSQL connection pooling under burst traffic",
                ],
                nudge_hints=[
                    "What happens to turn latency if Postgres takes two seconds mid-call?",
                    "Think about pushing persistence to an async Redis worker queue.",
                ],
                target_minutes=4,
            ),
            InterviewTopic(
                id="topic-memory-idempotency",
                category="memory_probe",
                title="Webhook Idempotency",
                opening_question=(
                    "Last time webhook retries tripped you up. If two identical payment webhooks "
                    "arrive at the same millisecond, how do you ensure you only credit once?"
                ),
                key_concepts_to_probe=[
                    "PostgreSQL UNIQUE constraint on idempotency key",
                    "atomic conditional state update instead of check-then-insert",
                ],
                nudge_hints=[
                    "What happens if two workers both run SELECT first and see no row?",
                    "Think about INSERT ON CONFLICT DO NOTHING with a Postgres UNIQUE constraint.",
                ],
                target_minutes=3,
            ),
        ],
        past_mistakes=[
            MemoryProbe(
                topic="Webhook Idempotency",
                past_mistake=(
                    "Only checked Redis cache without a durable Postgres UNIQUE constraint."
                ),
                expected_mastery=(
                    "Enforces idempotency atomically with a Postgres UNIQUE constraint and "
                    "guarded state transition."
                ),
            )
        ],
    )
