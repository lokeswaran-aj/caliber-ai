"""Unit and real-Postgres integration tests for Module 6 (cross-session memory & retakes)."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
from conftest import seed_test_user
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from caliber_api.auth import AuthenticatedUser, get_current_user
from caliber_api.db import get_db_session
from caliber_api.main import app
from caliber_api.models import (
    DocumentStatus,
    Interview,
    InterviewReport,
    InterviewStatus,
    JobDescription,
    JobDescriptionSourceType,
    MemoryStatus,
    ReportStatus,
    Resume,
    ResumeSourceType,
    TranscriptTurn,
    UserMemory,
    utcnow,
)
from caliber_api.queue import get_job_queue
from caliber_api.services import (
    TurnRecord,
    generate_interview_brief,
    normalize_plan_draft_to_brief,
    normalize_report_draft,
    sync_memories_from_report,
)
from caliber_api.worker.plan_jobs import generate_interview_plan_job
from caliber_api.worker.report_jobs import evaluate_interview_job
from caliber_shared.schemas import (
    ExtractedJobDescription,
    ExtractedResume,
    InterviewBrief,
    InterviewPlanDraft,
    InterviewReportDraft,
    InterviewTopic,
    InterviewTopicDraft,
    MemoryFindingDraft,
    MemoryProbe,
    MemoryResolutionDraft,
    ResumeBasics,
    RubricScoresDraft,
    TopicEvaluationDraft,
)


class FakeJobQueue:
    """In-memory JobQueue stub capturing enqueued plan/report jobs."""

    def __init__(self) -> None:
        self.plan_jobs: list[UUID] = []
        self.report_jobs: list[UUID] = []

    async def enqueue_generate_interview_plan(self, interview_id: UUID) -> str:
        self.plan_jobs.append(interview_id)
        return f"plan:{interview_id}"

    async def enqueue_evaluate_interview(
        self, interview_id: UUID, *, unique_retry: bool = False
    ) -> str:
        self.report_jobs.append(interview_id)
        return f"report:{interview_id}"


def _sample_resume() -> ExtractedResume:
    return ExtractedResume(
        basics=ResumeBasics(
            full_name="Aarav Mehta",
            headline="Senior Backend Engineer",
            summary="Builds distributed Python & PostgreSQL services.",
        )
    )


def _sample_jd() -> ExtractedJobDescription:
    return ExtractedJobDescription(
        role_title="Senior Backend Engineer",
        company_name="Stripe",
        company_summary="Financial infrastructure platform.",
        required_skills=["PostgreSQL", "Redis", "Idempotency"],
        tech_stack=["Python", "PostgreSQL", "Redis"],
        interview_focus_areas=["Idempotent payment APIs", "Database locking"],
    )


# ---------------------------------------------------------------------------
# Unit tests: Evaluator memory resolution guardrails & fallback extraction
# ---------------------------------------------------------------------------


def test_normalize_memory_resolutions_enforces_mastery_bar_and_coverage() -> None:
    mem_mastered = str(uuid4())
    mem_still_weak = str(uuid4())
    mem_uncovered = str(uuid4())

    brief = InterviewBrief(
        brief_id="brief-r2",
        candidate_name="Aarav",
        role_title="Senior Backend Engineer",
        company_context="Stripe",
        candidate_summary="Backend engineer.",
        target_duration_min=20,
        topics=[
            InterviewTopic(
                id="mem-idempotency",
                category="memory_probe",
                title="Webhook Idempotency",
                opening_question="How do you handle duplicate webhooks?",
                key_concepts_to_probe=["UNIQUE constraint"],
                nudge_hints=["Think about race conditions."],
                target_minutes=6,
                memory_id=mem_mastered,
            ),
            InterviewTopic(
                id="mem-locking",
                category="memory_probe",
                title="Postgres Deadlock Prevention",
                opening_question="How do you avoid deadlocks?",
                key_concepts_to_probe=["Lock ordering"],
                nudge_hints=["Consistent table order."],
                target_minutes=7,
                memory_id=mem_still_weak,
            ),
            InterviewTopic(
                id="mem-uncovered",
                category="memory_probe",
                title="Cache Stampede",
                opening_question="How do you prevent cache stampedes?",
                key_concepts_to_probe=["Singleflight"],
                nudge_hints=["TTL jitter."],
                target_minutes=7,
                memory_id=mem_uncovered,
            ),
        ],
        past_mistakes=[
            MemoryProbe(
                memory_id=mem_mastered,
                topic="Webhook Idempotency",
                past_mistake="Used SELECT before INSERT.",
                expected_mastery="Use DB UNIQUE constraint + ON CONFLICT DO NOTHING.",
            ),
            MemoryProbe(
                memory_id=mem_still_weak,
                topic="Postgres Deadlock Prevention",
                past_mistake="Missed deterministic lock ordering.",
                expected_mastery="Acquire row locks in deterministic ID order with timeouts.",
            ),
            MemoryProbe(
                memory_id=mem_uncovered,
                topic="Cache Stampede",
                past_mistake="No stampede guard.",
                expected_mastery="Use singleflight + jittered TTLs.",
            ),
        ],
    )

    turns = [
        TurnRecord(
            0, "interviewer", "How do you handle duplicate webhooks?", 5.0, 9.0, "mem-idempotency"
        ),
        TurnRecord(
            1,
            "candidate",
            "Use a Postgres UNIQUE constraint on the idempotency key with ON CONFLICT DO NOTHING.",
            10.0,
            25.0,
            "mem-idempotency",
        ),
        TurnRecord(
            2, "interviewer", "How do you prevent Postgres deadlocks?", 30.0, 35.0, "mem-locking"
        ),
        TurnRecord(
            3,
            "candidate",
            "I think Postgres just handles deadlocks automatically with retries.",
            36.0,
            45.0,
            "mem-locking",
        ),
    ]

    draft = InterviewReportDraft(
        overall_score=72,
        verdict="lean_hire",
        executive_summary="Mastered idempotency cleanly, still weak on lock ordering.",
        rubric=RubricScoresDraft(technical_depth=4, problem_solving=3, communication=4),
        topics=[
            TopicEvaluationDraft(
                topic_id="mem-idempotency",
                score=5,
                nudge_count=0,
                stuck_count=0,
                what_went_well=["Nailed atomic UNIQUE constraint."],
                ideal_answer="Use UNIQUE key + transactional state machine.",
            ),
            TopicEvaluationDraft(
                topic_id="mem-locking",
                score=2,
                nudge_count=2,
                stuck_count=1,
                gaps=["Relied on DB rollback instead of deterministic lock ordering."],
                ideal_answer="Order row locks deterministically and set lock_timeout.",
            ),
            TopicEvaluationDraft(
                topic_id="mem-uncovered",
                score=5,
            ),
        ],
        memory_resolutions=[
            MemoryResolutionDraft(
                memory_id=mem_mastered,
                topic="Webhook Idempotency",
                resolved=True,
                evidence_note="Clearly explained UNIQUE constraint + ON CONFLICT DO NOTHING.",
            ),
            # LLM optimistically claims resolved=True despite score=2 & stuck=1 -> forced False!
            MemoryResolutionDraft(
                memory_id=mem_still_weak,
                topic="Postgres Deadlock Prevention",
                resolved=True,
                evidence_note="Mentioned retries.",
            ),
            # Uncovered topic must be dropped completely.
            MemoryResolutionDraft(
                memory_id=mem_uncovered,
                topic="Cache Stampede",
                resolved=True,
                evidence_note="Should be ignored.",
            ),
        ],
        extracted_memories=[
            # Should be dropped because Webhook Idempotency was just resolved!
            MemoryFindingDraft(
                topic="Webhook Idempotency",
                past_mistake="Old gap",
                expected_mastery="Mastered already",
                topic_id="mem-idempotency",
            ),
            # Should be dropped because mem-uncovered was never covered!
            MemoryFindingDraft(
                topic="Cache Stampede",
                past_mistake="Never reached",
                expected_mastery="Singleflight",
                topic_id="mem-uncovered",
            ),
        ],
    )

    normalized = normalize_report_draft(draft, brief=brief, turns=turns)

    assert len(normalized.memory_resolutions) == 2
    by_id = {r.memory_id: r for r in normalized.memory_resolutions}
    assert by_id[mem_mastered].resolved is True
    assert by_id[mem_still_weak].resolved is False
    assert mem_uncovered not in by_id

    # Fallback extraction synthesizes a memory from the low-scoring covered topic (mem-locking)
    # since both raw extracted_memories were filtered out.
    assert len(normalized.extracted_memories) == 1
    assert normalized.extracted_memories[0].topic == "Postgres Deadlock Prevention"


# ---------------------------------------------------------------------------
# Unit tests: Planner memory injection & deterministic fallback
# ---------------------------------------------------------------------------


def test_planner_injects_memory_probe_fallback_when_llm_omits_it() -> None:
    mem_id = str(uuid4())
    active_memories = [
        MemoryProbe(
            memory_id=mem_id,
            topic="Webhook Idempotency",
            past_mistake="Used SELECT-before-INSERT without a UNIQUE constraint.",
            expected_mastery="Enforce idempotency atomically with Postgres UNIQUE + ON CONFLICT.",
        )
    ]
    draft = InterviewPlanDraft(
        role_title="Senior Backend Engineer",
        topics=[
            InterviewTopicDraft(
                id="resume-orders",
                category="resume_deep_dive",
                title="Orders Service Scaling",
                opening_question="What broke first when order volume spiked?",
                key_concepts_to_probe=["Connection pooling"],
                nudge_hints=["Check DB pool exhaustion."],
                target_minutes=8,
            ),
            InterviewTopicDraft(
                id="jd-caching",
                category="jd_technical",
                title="Redis Cache Strategy",
                opening_question="How do you handle stale reads in Redis?",
                key_concepts_to_probe=["Invalidation"],
                nudge_hints=["Write-through vs TTL."],
                target_minutes=7,
            ),
        ],
    )

    brief = normalize_plan_draft_to_brief(
        draft,
        interview_id=uuid4(),
        resume=_sample_resume(),
        job_description=_sample_jd(),
        target_duration_min=15,
        active_memories=active_memories,
    )

    memory_topics = [t for t in brief.topics if t.category == "memory_probe"]
    assert len(memory_topics) == 1
    assert memory_topics[0].memory_id == mem_id
    assert memory_topics[0].title == "Webhook Idempotency"
    assert len(brief.past_mistakes) == 1
    assert brief.past_mistakes[0].memory_id == mem_id
    assert brief.past_mistakes[0].topic == memory_topics[0].title


async def test_generate_interview_brief_passes_past_mistakes_block_to_llm() -> None:
    mem_id = str(uuid4())
    active_memories = [
        MemoryProbe(
            memory_id=mem_id,
            topic="Webhook Idempotency",
            past_mistake="Missed DB unique constraint.",
            expected_mastery="Use UNIQUE constraint + ON CONFLICT DO NOTHING.",
        )
    ]

    mock_extractor = AsyncMock()
    mock_extractor.extract_text_to_model = AsyncMock(
        return_value=InterviewPlanDraft(
            role_title="Senior Backend Engineer",
            topics=[
                InterviewTopicDraft(
                    id="resume-api",
                    category="resume_deep_dive",
                    title="API Architecture",
                    opening_question="Walk me through your core API design.",
                    key_concepts_to_probe=["Latency"],
                    nudge_hints=["P99 tail latency."],
                    target_minutes=5,
                ),
                InterviewTopicDraft(
                    id="mem-webhooks",
                    category="memory_probe",
                    memory_id=mem_id,
                    title="Webhook Idempotency",
                    opening_question="If a webhook fires twice concurrently, how do you dedupe it?",
                    key_concepts_to_probe=["UNIQUE constraint"],
                    nudge_hints=["Check-then-insert race."],
                    target_minutes=5,
                ),
                InterviewTopicDraft(
                    id="jd-postgres",
                    category="jd_technical",
                    title="Postgres Indexing",
                    opening_question="How do you index multi-tenant queries?",
                    key_concepts_to_probe=["Composite index"],
                    nudge_hints=["Equality before range."],
                    target_minutes=5,
                ),
            ],
        )
    )

    brief = await generate_interview_brief(
        extractor=mock_extractor,
        interview_id=uuid4(),
        resume=_sample_resume(),
        job_description=_sample_jd(),
        target_duration_min=15,
        active_memories=active_memories,
    )

    call_kwargs = mock_extractor.extract_text_to_model.await_args.kwargs
    assert "<past_mistakes>" in call_kwargs["text"]
    assert mem_id in call_kwargs["text"]
    assert "memory_probe" in call_kwargs["system_prompt"]
    assert len(brief.past_mistakes) == 1
    assert brief.past_mistakes[0].memory_id == mem_id
    assert any(t.category == "memory_probe" and t.memory_id == mem_id for t in brief.topics)


# ---------------------------------------------------------------------------
# Real-Postgres Integration: Round 1 -> Memory -> Round 2 Retake -> Resolution -> REST CRUD
# ---------------------------------------------------------------------------


async def _seed_ready_resume_and_jd(
    session: AsyncSession,
    user_id: str,
) -> tuple[Resume, JobDescription]:
    resume = Resume(
        id=uuid4(),
        user_id=user_id,
        source_type=ResumeSourceType.DEMO.value,
        status=DocumentStatus.READY.value,
        extracted_json=_sample_resume().model_dump(mode="json"),
    )
    jd = JobDescription(
        id=uuid4(),
        user_id=user_id,
        source_type=JobDescriptionSourceType.DEMO.value,
        status=DocumentStatus.READY.value,
        extracted_json=_sample_jd().model_dump(mode="json"),
    )
    session.add_all([resume, jd])
    await session.flush()
    return resume, jd


async def test_full_cross_session_memory_loop_round1_to_round2_resolution(
    pg_session_factory: async_sessionmaker[AsyncSession],
    api_client: httpx.AsyncClient,
) -> None:
    user_id = "user-memory-loop"
    other_user_id = "user-other-memory"
    fake_queue = FakeJobQueue()

    async with pg_session_factory() as session:
        await seed_test_user(session, user_id)
        await seed_test_user(session, other_user_id)
        resume, jd = await _seed_ready_resume_and_jd(session, user_id)

        r1_id = uuid4()
        r1_brief = InterviewBrief(
            brief_id=str(r1_id),
            candidate_name="Aarav Mehta",
            role_title="Senior Backend Engineer",
            company_context="Stripe",
            candidate_summary="Backend engineer.",
            target_duration_min=15,
            topics=[
                InterviewTopic(
                    id="topic-idempotency",
                    category="jd_technical",
                    title="Webhook Idempotency",
                    opening_question="How do you deduplicate webhooks?",
                    key_concepts_to_probe=["UNIQUE constraint"],
                    nudge_hints=["What if two requests race?"],
                    target_minutes=8,
                ),
                InterviewTopic(
                    id="topic-locking",
                    category="jd_technical",
                    title="Postgres Deadlocks",
                    opening_question="How do you prevent deadlocks?",
                    key_concepts_to_probe=["Lock ordering"],
                    nudge_hints=["Order writes."],
                    target_minutes=7,
                ),
            ],
        )
        now = utcnow()
        round1 = Interview(
            id=r1_id,
            user_id=user_id,
            resume_id=resume.id,
            job_description_id=jd.id,
            role_title="Senior Backend Engineer",
            company_name="Stripe",
            target_duration_min=15,
            status=InterviewStatus.COMPLETED.value,
            interview_plan_json=r1_brief.model_dump(mode="json"),
            started_at=now - timedelta(minutes=15),
            ended_at=now,
        )
        round1_report = InterviewReport(
            id=uuid4(),
            interview_id=r1_id,
            status=ReportStatus.PENDING.value,
            duration_sec=600.0,
        )
        session.add_all(
            [
                round1,
                round1_report,
                TranscriptTurn(
                    interview_id=r1_id,
                    turn_index=0,
                    speaker="interviewer",
                    content="How do you deduplicate concurrent webhooks?",
                    start_offset_sec=5.0,
                    end_offset_sec=10.0,
                    topic_id="topic-idempotency",
                ),
                TranscriptTurn(
                    interview_id=r1_id,
                    turn_index=1,
                    speaker="candidate",
                    content="I check Redis first then insert.",
                    start_offset_sec=11.0,
                    end_offset_sec=20.0,
                    topic_id="topic-idempotency",
                ),
                TranscriptTurn(
                    interview_id=r1_id,
                    turn_index=2,
                    speaker="interviewer",
                    content="How do you prevent Postgres deadlocks?",
                    start_offset_sec=30.0,
                    end_offset_sec=35.0,
                    topic_id="topic-locking",
                ),
                TranscriptTurn(
                    interview_id=r1_id,
                    turn_index=3,
                    speaker="candidate",
                    content="I just catch the error and retry.",
                    start_offset_sec=36.0,
                    end_offset_sec=44.0,
                    topic_id="topic-locking",
                ),
            ]
        )
        await session.commit()

    # 1. Run Round 1 evaluate_interview_job -> extracts 2 active memories.
    r1_extractor = AsyncMock()
    r1_extractor.extract_text_to_model = AsyncMock(
        return_value=InterviewReportDraft(
            overall_score=54,
            verdict="lean_no_hire",
            executive_summary="Missed durable DB guarantees on both idempotency and locking.",
            rubric=RubricScoresDraft(technical_depth=2, problem_solving=3, communication=3),
            topics=[
                TopicEvaluationDraft(
                    topic_id="topic-idempotency",
                    score=2,
                    nudge_count=2,
                    stuck_count=1,
                    gaps=["Relied on Redis check-then-insert without a DB UNIQUE constraint."],
                    ideal_answer="Use a Postgres UNIQUE constraint + ON CONFLICT DO NOTHING.",
                ),
                TopicEvaluationDraft(
                    topic_id="topic-locking",
                    score=2,
                    nudge_count=1,
                    stuck_count=1,
                    gaps=["Did not mention deterministic row lock ordering."],
                    ideal_answer="Acquire locks in deterministic key order and set lock_timeout.",
                ),
            ],
            extracted_memories=[
                MemoryFindingDraft(
                    topic="Webhook Idempotency",
                    past_mistake=(
                        "Relied on Redis check-then-insert without a DB UNIQUE constraint."
                    ),
                    expected_mastery=(
                        "Use a Postgres UNIQUE constraint with ON CONFLICT DO NOTHING."
                    ),
                    topic_id="topic-idempotency",
                ),
                MemoryFindingDraft(
                    topic="Postgres Deadlocks",
                    past_mistake=(
                        "Relied only on blind retries instead of deterministic lock ordering."
                    ),
                    expected_mastery=(
                        "Order row locks consistently by primary key and configure lock_timeout."
                    ),
                    topic_id="topic-locking",
                ),
            ],
        )
    )
    await evaluate_interview_job(
        {"session_factory": pg_session_factory, "sarvam_extractor": r1_extractor},
        str(r1_id),
    )

    async with pg_session_factory() as session:
        mems = (
            await session.scalars(select(UserMemory).where(UserMemory.user_id == user_id))
        ).all()
        assert len(mems) == 2
        assert all(m.status == MemoryStatus.ACTIVE.value for m in mems)
        assert all(m.occurrence_count == 1 for m in mems)
        idempotency_mem = next(m for m in mems if "Idempotency" in m.topic)

        # Idempotency check: re-running sync for Round 1 must NOT double-increment occurrence_count.
        r1_rep = await session.scalar(
            select(InterviewReport).where(InterviewReport.interview_id == r1_id)
        )
        assert r1_rep is not None and r1_rep.report_json is not None
        from caliber_shared.schemas import InterviewReportData

        second_sync = await sync_memories_from_report(
            session,
            user_id=user_id,
            interview_id=r1_id,
            report_data=InterviewReportData.model_validate(r1_rep.report_json),
        )
        await session.commit()
        assert second_sync.created == 0
        assert second_sync.reinforced == 0

    # 2. Wire API overrides and call POST /api/interviews/{r1_id}/retake.
    async def _override_db():
        async with pg_session_factory() as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_job_queue] = lambda: fake_queue
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=user_id, email="aarav@test.dev", name="Aarav Mehta"
    )

    retake_resp = await api_client.post(f"/api/interviews/{r1_id}/retake", json={})
    assert retake_resp.status_code == 202, retake_resp.text
    r2_data = retake_resp.json()
    r2_id = UUID(r2_data["id"])
    assert r2_data["parent_interview_id"] == str(r1_id)
    assert r2_data["round_number"] == 2
    assert r2_id in fake_queue.plan_jobs

    # 3. Run generate_interview_plan_job for Round 2 -> injects active memories!
    plan_extractor = AsyncMock()
    plan_extractor.extract_text_to_model = AsyncMock(
        return_value=InterviewPlanDraft(
            role_title="Senior Backend Engineer",
            topics=[
                InterviewTopicDraft(
                    id="mem-idempotency",
                    category="memory_probe",
                    memory_id=str(idempotency_mem.id),
                    title="Webhook Idempotency",
                    opening_question="How do you guarantee concurrent webhooks only run once?",
                    key_concepts_to_probe=["UNIQUE constraint", "ON CONFLICT"],
                    nudge_hints=["What happens if two workers SELECT first?"],
                    target_minutes=8,
                ),
                InterviewTopicDraft(
                    id="jd-queues",
                    category="jd_technical",
                    title="Background Job Queues",
                    opening_question="How do you design idempotent worker retries?",
                    key_concepts_to_probe=["Dead letter queue"],
                    nudge_hints=["Exponential backoff."],
                    target_minutes=7,
                ),
            ],
        )
    )
    await generate_interview_plan_job(
        {"session_factory": pg_session_factory, "sarvam_extractor": plan_extractor},
        str(r2_id),
    )

    async with pg_session_factory() as session:
        r2_row = await session.get(Interview, r2_id)
        assert r2_row is not None
        assert r2_row.status == InterviewStatus.READY.value
        r2_brief = InterviewBrief.model_validate(r2_row.interview_plan_json)
        assert len(r2_brief.past_mistakes) == 1
        assert r2_brief.past_mistakes[0].memory_id == str(idempotency_mem.id)

        # Simulate Round 2 completion & mastery of Webhook Idempotency.
        r2_row.status = InterviewStatus.COMPLETED.value
        r2_row.ended_at = utcnow()
        session.add_all(
            [
                InterviewReport(
                    id=uuid4(),
                    interview_id=r2_id,
                    status=ReportStatus.PENDING.value,
                    duration_sec=500.0,
                ),
                TranscriptTurn(
                    interview_id=r2_id,
                    turn_index=0,
                    speaker="interviewer",
                    content="How do you guarantee concurrent webhooks only run once?",
                    start_offset_sec=5.0,
                    end_offset_sec=10.0,
                    topic_id="mem-idempotency",
                ),
                TranscriptTurn(
                    interview_id=r2_id,
                    turn_index=1,
                    speaker="candidate",
                    content=(
                        "Enforce a Postgres UNIQUE constraint on idempotency_key "
                        "with INSERT ON CONFLICT DO NOTHING."
                    ),
                    start_offset_sec=11.0,
                    end_offset_sec=24.0,
                    topic_id="mem-idempotency",
                ),
                TranscriptTurn(
                    interview_id=r2_id,
                    turn_index=2,
                    speaker="interviewer",
                    content="How do you design background worker retries?",
                    start_offset_sec=30.0,
                    end_offset_sec=35.0,
                    topic_id="jd-queues",
                ),
                TranscriptTurn(
                    interview_id=r2_id,
                    turn_index=3,
                    speaker="candidate",
                    content="Use exponential backoff, claim tokens, and a dead-letter queue.",
                    start_offset_sec=36.0,
                    end_offset_sec=48.0,
                    topic_id="jd-queues",
                ),
            ]
        )
        await session.commit()

    r2_eval_extractor = AsyncMock()
    r2_eval_extractor.extract_text_to_model = AsyncMock(
        return_value=InterviewReportDraft(
            overall_score=84,
            verdict="hire",
            executive_summary="Clear improvement — nailed atomic idempotency guarantees.",
            rubric=RubricScoresDraft(technical_depth=4, problem_solving=4, communication=4),
            topics=[
                TopicEvaluationDraft(
                    topic_id="mem-idempotency",
                    score=5,
                    nudge_count=0,
                    stuck_count=0,
                    what_went_well=["Nailed Postgres UNIQUE + ON CONFLICT DO NOTHING."],
                    ideal_answer="Use UNIQUE key + transactional state transitions.",
                ),
                TopicEvaluationDraft(
                    topic_id="jd-queues",
                    score=4,
                    nudge_count=0,
                    stuck_count=0,
                    what_went_well=["Covered claim tokens and DLQs."],
                    ideal_answer="Combine claim tokens with bounded retry budgets.",
                ),
            ],
            memory_resolutions=[
                MemoryResolutionDraft(
                    memory_id=str(idempotency_mem.id),
                    topic="Webhook Idempotency",
                    resolved=True,
                    evidence_note=(
                        "Explained Postgres UNIQUE + ON CONFLICT DO NOTHING without hints."
                    ),
                )
            ],
        )
    )
    await evaluate_interview_job(
        {"session_factory": pg_session_factory, "sarvam_extractor": r2_eval_extractor},
        str(r2_id),
    )

    # 4. Verify Round 2 report exposes lineage, parent_score delta, and memory resolution.
    rep_resp = await api_client.get(f"/api/interviews/{r2_id}/report")
    assert rep_resp.status_code == 200
    rep_body = rep_resp.json()
    assert rep_body["round_number"] == 2
    assert rep_body["parent_interview_id"] == str(r1_id)
    assert rep_body["parent_score"] == 54
    assert rep_body["parent_round_number"] == 1
    assert rep_body["can_retake"] is True
    assert rep_body["report"]["memory_resolutions"][0]["resolved"] is True

    # 5. Verify GET /api/memories counts & joined role titles.
    mem_resp = await api_client.get("/api/memories")
    assert mem_resp.status_code == 200
    mem_body = mem_resp.json()
    assert mem_body["counts"] == {"active": 1, "resolved": 1, "dismissed": 0, "total": 2}
    resolved_item = next(i for i in mem_body["items"] if i["id"] == str(idempotency_mem.id))
    assert resolved_item["status"] == "resolved"
    assert resolved_item["resolved_interview_id"] == str(r2_id)
    assert resolved_item["resolved_role_title"] == "Senior Backend Engineer"
    assert resolved_item["source_role_title"] == "Senior Backend Engineer"

    # Filter by status=resolved
    res_only = await api_client.get("/api/memories", params={"status": "resolved"})
    assert res_only.status_code == 200
    assert len(res_only.json()["items"]) == 1

    # PATCH status back to active, then dismissed, then DELETE.
    patch_active = await api_client.patch(
        f"/api/memories/{idempotency_mem.id}", json={"status": "active"}
    )
    assert patch_active.status_code == 200
    assert patch_active.json()["status"] == "active"
    assert patch_active.json()["resolved_at"] is None
    assert patch_active.json()["resolved_interview_id"] is None

    # Cross-user isolation: another user cannot PATCH or DELETE this memory.
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=other_user_id, email="other@test.dev", name="Other"
    )
    other_patch = await api_client.patch(
        f"/api/memories/{idempotency_mem.id}", json={"status": "dismissed"}
    )
    assert other_patch.status_code == 404
    other_delete = await api_client.delete(f"/api/memories/{idempotency_mem.id}")
    assert other_delete.status_code == 404
    other_retake = await api_client.post(f"/api/interviews/{r1_id}/retake", json={})
    assert other_retake.status_code == 404

    # Owner deletes the memory cleanly.
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=user_id, email="aarav@test.dev", name="Aarav Mehta"
    )
    del_resp = await api_client.delete(f"/api/memories/{idempotency_mem.id}")
    assert del_resp.status_code == 204
    after_del = await api_client.get("/api/memories")
    assert after_del.json()["counts"]["total"] == 1


async def test_retake_rejects_incomplete_or_missing_source_docs(
    pg_session_factory: async_sessionmaker[AsyncSession],
    api_client: httpx.AsyncClient,
) -> None:
    user_id = "user-retake-errors"
    fake_queue = FakeJobQueue()

    async with pg_session_factory() as session:
        await seed_test_user(session, user_id)
        resume, jd = await _seed_ready_resume_and_jd(session, user_id)

        ready_iv = Interview(
            id=uuid4(),
            user_id=user_id,
            resume_id=resume.id,
            job_description_id=jd.id,
            role_title="Backend Engineer",
            status=InterviewStatus.READY.value,
        )
        orphaned_iv = Interview(
            id=uuid4(),
            user_id=user_id,
            resume_id=None,
            job_description_id=jd.id,
            role_title="Backend Engineer",
            status=InterviewStatus.COMPLETED.value,
        )
        session.add_all([ready_iv, orphaned_iv])
        await session.commit()

    async def _override_db():
        async with pg_session_factory() as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_job_queue] = lambda: fake_queue
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=user_id, email="u@test.dev", name="User"
    )

    resp_ready = await api_client.post(f"/api/interviews/{ready_iv.id}/retake", json={})
    assert resp_ready.status_code == 409
    assert resp_ready.json()["error"]["code"] == "INTERVIEW_NOT_COMPLETED"

    resp_orphan = await api_client.post(f"/api/interviews/{orphaned_iv.id}/retake", json={})
    assert resp_orphan.status_code == 409
    assert resp_orphan.json()["error"]["code"] == "SOURCE_DOCUMENTS_UNAVAILABLE"
