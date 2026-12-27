"""Unit tests for interview evaluation eligibility, normalization, and LLM orchestration."""

from __future__ import annotations

from unittest.mock import AsyncMock

from caliber_api.services.evaluator import (
    EventRecord,
    TurnRecord,
    check_evaluation_eligibility,
    evaluate_interview_transcript,
    normalize_report_draft,
)
from caliber_shared.schemas import (
    EvidenceMomentDraft,
    InterviewBrief,
    InterviewReportDraft,
    InterviewTopic,
    RubricScoresDraft,
    TopicEvaluationDraft,
)


def _make_brief(topic_count: int = 4, target_duration_min: int = 20) -> InterviewBrief:
    topics = [
        InterviewTopic(
            id=f"topic-{i + 1}",
            category="resume_deep_dive" if i == 0 else "jd_technical",
            title=f"Topic {i + 1}",
            opening_question=f"Walk me through topic {i + 1}.",
            key_concepts_to_probe=["trade-offs", "failure modes"],
            nudge_hints=["Consider lock contention."],
            target_minutes=max(1, target_duration_min // topic_count),
        )
        for i in range(topic_count)
    ]
    return InterviewBrief(
        brief_id="brief-123",
        candidate_name="Aarav Mehta",
        role_title="Senior Backend Engineer",
        company_context="Caliber AI",
        candidate_summary="Built Python microservices and PostgreSQL pipelines.",
        target_duration_min=target_duration_min,
        keyterms=["PostgreSQL", "FastAPI"],
        topics=topics,
    )


def _cand_turn(idx: int, topic_id: str | None, offset: float, text: str = "Answer") -> TurnRecord:
    return TurnRecord(
        turn_index=idx,
        speaker="candidate",
        content=text,
        start_offset_sec=offset,
        end_offset_sec=offset + 12.0,
        topic_id=topic_id,
    )


def _int_turn(idx: int, topic_id: str | None, offset: float, text: str = "Question") -> TurnRecord:
    return TurnRecord(
        turn_index=idx,
        speaker="interviewer",
        content=text,
        start_offset_sec=offset,
        end_offset_sec=offset + 6.0,
        topic_id=topic_id,
    )


def test_eligibility_rejects_intro_only_or_fewer_than_two_technical_turns() -> None:
    brief = _make_brief(topic_count=4, target_duration_min=20)
    turns = [
        _int_turn(0, None, 0.0, "Welcome, ready to start?"),
        _cand_turn(1, None, 8.0, "Yes, ready."),
        _int_turn(2, "topic-1", 15.0, "Tell me about Topic 1."),
        _cand_turn(3, "topic-1", 25.0, "I used Redis."),
    ]
    eligible, reason = check_evaluation_eligibility(
        brief=brief,
        turns=turns,
        events=[],
        duration_sec=120.0,
        final_phase="technical",
        target_duration_min=20,
    )
    assert eligible is False
    assert reason is not None
    assert "too short" in reason.lower()


def test_eligibility_rejects_under_half_topics_and_under_half_duration() -> None:
    brief = _make_brief(topic_count=4, target_duration_min=20)
    turns = [
        _int_turn(0, "topic-1", 10.0),
        _cand_turn(1, "topic-1", 20.0),
        _int_turn(2, "topic-1", 40.0),
        _cand_turn(3, "topic-1", 55.0),
    ]
    eligible, reason = check_evaluation_eligibility(
        brief=brief,
        turns=turns,
        events=[],
        duration_sec=300.0,  # 5m < 10m (50% of 20m) and only 1/4 topics (< ceil(4/2)=2)
        final_phase="technical",
        target_duration_min=20,
    )
    assert eligible is False
    assert reason is not None
    assert "1 of 4" in reason


def test_eligibility_accepts_half_topics_or_half_duration_or_wrap_up() -> None:
    brief = _make_brief(topic_count=4, target_duration_min=20)

    # Case A: Covered 2 of 4 topics (>= 50%) with >= 2 candidate technical turns.
    turns_two_topics = [
        _int_turn(0, "topic-1", 10.0),
        _cand_turn(1, "topic-1", 20.0),
        _int_turn(2, "topic-2", 90.0),
        _cand_turn(3, "topic-2", 105.0),
    ]
    ok_a, reason_a = check_evaluation_eligibility(
        brief=brief,
        turns=turns_two_topics,
        events=[],
        duration_sec=240.0,
        final_phase="technical",
        target_duration_min=20,
    )
    assert ok_a is True
    assert reason_a is None

    # Case B: Reached wrap_up even on 1 topic if >= 2 technical turns exist.
    turns_one_topic = [
        _int_turn(0, "topic-1", 10.0),
        _cand_turn(1, "topic-1", 25.0),
        _int_turn(2, "topic-1", 60.0),
        _cand_turn(3, "topic-1", 80.0),
    ]
    ok_b, reason_b = check_evaluation_eligibility(
        brief=brief,
        turns=turns_one_topic,
        events=[EventRecord(0, "phase_change", 150.0, phase="wrap_up")],
        duration_sec=160.0,
        final_phase=None,
        target_duration_min=20,
    )
    assert ok_b is True
    assert reason_b is None

    # Case C: Stayed >= 50% of target duration (600s of 1200s).
    ok_c, reason_c = check_evaluation_eligibility(
        brief=brief,
        turns=turns_one_topic,
        events=[],
        duration_sec=610.0,
        final_phase="technical",
        target_duration_min=20,
    )
    assert ok_c is True
    assert reason_c is None


def test_normalize_report_draft_clamps_scores_grounds_timestamps_and_fills_missing_topics() -> None:
    brief = _make_brief(topic_count=2, target_duration_min=15)
    turns = [
        _int_turn(0, "topic-1", 12.4, "Explain topic 1."),
        _cand_turn(1, "topic-1", 21.8, "I used optimistic locking with version columns."),
        _int_turn(2, "topic-1", 40.0, "What if contention spikes?"),
        _cand_turn(3, "topic-1", 52.3, "Then maybe retry?"),
    ]
    draft = InterviewReportDraft(
        overall_score=142,  # out of bounds -> clamped to 100
        verdict="INVALID_VERDICT",  # invalid -> derived from score (100 -> strong_hire)
        executive_summary="Solid fundamentals on locking, lacked contention analysis.",
        rubric=RubricScoresDraft(
            technical_depth=9,  # clamped to 5
            problem_solving=0,  # clamped to 1
            communication=4,
            system_design=None,
        ),
        strengths=["Clear explanation of optimistic locking"],
        improvements=["Did not analyze high-contention retry storms"],
        next_round_focus=["Practice lock contention and backpressure patterns"],
        topics=[
            TopicEvaluationDraft(
                topic_id="topic-1",
                title="Ignored LLM title",
                covered=True,
                score=4,
                nudge_count=2,
                stuck_count=1,
                what_went_well=["Knew version column pattern"],
                gaps=["Missed exponential backoff + jitter"],
                evidence=[
                    EvidenceMomentDraft(
                        turn_index=1,
                        quote="optimistic locking with version columns",
                        note="Strong baseline answer.",
                    ),
                    EvidenceMomentDraft(
                        turn_index=99,  # nonexistent turn -> dropped
                        quote="ghost quote",
                        note="should disappear",
                    ),
                ],
                ideal_answer="Use SELECT FOR UPDATE SKIP LOCKED or bounded jittered retries.",
            ),
            # topic-2 omitted by LLM -> filled as uncovered
        ],
    )

    normalized = normalize_report_draft(draft, brief=brief, turns=turns)

    assert normalized.overall_score == 100
    assert normalized.verdict == "strong_hire"
    assert normalized.rubric.technical_depth == 5
    assert normalized.rubric.problem_solving == 1
    assert normalized.rubric.communication == 4
    assert normalized.rubric.system_design is None
    assert normalized.total_nudges == 2
    assert normalized.total_stuck == 1
    assert len(normalized.topics) == 2

    t1, t2 = normalized.topics
    assert t1.topic_id == "topic-1"
    assert t1.title == "Topic 1"
    assert t1.category == "resume_deep_dive"
    assert t1.covered is True
    assert t1.score == 4
    assert len(t1.evidence) == 1
    assert t1.evidence[0].turn_index == 1
    assert t1.evidence[0].offset_sec == 21.8
    assert t1.evidence[0].speaker == "candidate"

    assert t2.topic_id == "topic-2"
    assert t2.category == "jd_technical"
    assert t2.covered is False
    assert t2.score == 1


async def test_evaluate_interview_transcript_calls_sarvam_and_returns_normalized_report() -> None:
    brief = _make_brief(topic_count=2, target_duration_min=15)
    turns = [
        _int_turn(0, "topic-1", 10.0, "Walk me through your cache."),
        _cand_turn(1, "topic-1", 20.0, "We used Redis with write-through invalidation."),
        _int_turn(2, "topic-2", 120.0, "How do you prevent SQL deadlocks?"),
        _cand_turn(3, "topic-2", 132.0, "Consistent lock ordering across transactions."),
    ]
    events = [EventRecord(0, "topic_start", 118.0, phase="technical", topic_id="topic-2")]

    mock_extractor = AsyncMock()
    mock_extractor.extract_text_to_model = AsyncMock(
        return_value=InterviewReportDraft(
            overall_score=78,
            verdict="hire",
            executive_summary="Strong practical backend fundamentals across both topics.",
            rubric=RubricScoresDraft(
                technical_depth=4,
                problem_solving=4,
                communication=4,
                system_design=4,
            ),
            strengths=["Clear cache invalidation reasoning"],
            improvements=["Could quantify p99 latency impact"],
            next_round_focus=["Quantify throughput and tail latency trade-offs"],
            topics=[
                TopicEvaluationDraft(
                    topic_id="topic-1",
                    covered=True,
                    score=4,
                    nudge_count=0,
                    stuck_count=0,
                    what_went_well=["Solid Redis explanation."],
                    evidence=[
                        EvidenceMomentDraft(
                            turn_index=1,
                            quote="write-through invalidation",
                            note="Good choice.",
                        )
                    ],
                    ideal_answer="Discuss stampede mitigation and TTL jitter too.",
                ),
                TopicEvaluationDraft(
                    topic_id="topic-2",
                    covered=True,
                    score=4,
                    nudge_count=1,
                    stuck_count=0,
                    what_went_well=["Identified lock ordering after one probe."],
                    ideal_answer="Include lock_timeout and deadlock detection monitoring.",
                ),
            ],
        )
    )

    report = await evaluate_interview_transcript(
        extractor=mock_extractor,
        brief=brief,
        turns=turns,
        events=events,
    )

    mock_extractor.extract_text_to_model.assert_awaited_once()
    call_kwargs = mock_extractor.extract_text_to_model.await_args.kwargs
    assert call_kwargs["model"] == "deepseekv4.1-flash-1214"
    assert call_kwargs["max_tokens"] == 8192
    assert call_kwargs["reasoning_effort"] == "low"
    assert report.overall_score == 78
    assert report.verdict == "hire"
    assert report.total_nudges == 1
    assert report.topics[0].evidence[0].offset_sec == 20.0


def test_eligibility_requires_candidate_speech_not_bare_topic_end_event() -> None:
    brief = _make_brief(topic_count=4, target_duration_min=20)
    turns = [
        _int_turn(0, "topic-1", 10.0),
        _cand_turn(1, "topic-1", 20.0),
        _int_turn(2, "topic-1", 40.0),
        _cand_turn(3, "topic-1", 55.0),
    ]
    # Bare topic_end for topic-2 without any candidate turn on topic-2 must NOT count as covered.
    events = [EventRecord(0, "topic_end", 80.0, phase="technical", topic_id="topic-2")]
    eligible, reason = check_evaluation_eligibility(
        brief=brief,
        turns=turns,
        events=events,
        duration_sec=200.0,
        final_phase="technical",
        target_duration_min=20,
    )
    assert eligible is False
    assert reason is not None
    assert "1 of 4" in reason


def test_normalize_does_not_misattribute_topic_2_to_topic_1_or_double_count_nudges() -> None:
    brief = _make_brief(topic_count=2, target_duration_min=15)
    turns = [
        _int_turn(0, "topic-2", 10.0, "Explain topic 2."),
        _cand_turn(1, "topic-2", 20.0, "I used consistent hashing for topic 2."),
    ]
    # LLM only returned topic-2 (omitted topic-1); topic-1 MUST NOT inherit topic-2's draft.
    draft = InterviewReportDraft(
        overall_score=65,
        verdict="strong_hire",
        executive_summary="Summary",
        rubric=RubricScoresDraft(technical_depth=3, problem_solving=3, communication=3),
        topics=[
            TopicEvaluationDraft(
                topic_id="topic-2",
                title="Topic 2",
                covered=True,
                score=4,
                nudge_count=2,
                stuck_count=1,
                what_went_well=["Mentioned consistent hashing"],
                gaps=["Missed virtual nodes"],
                evidence=[
                    EvidenceMomentDraft(
                        turn_index=1,
                        quote="consistent hashing",
                        note="Good core idea.",
                    )
                ],
                ideal_answer="Use consistent hashing with virtual nodes.",
            )
        ],
    )

    normalized = normalize_report_draft(draft, brief=brief, turns=turns)
    t1, t2 = normalized.topics

    assert t1.topic_id == "topic-1"
    assert t1.covered is False
    assert t1.score == 1
    assert t1.nudge_count == 0
    assert t1.stuck_count == 0
    assert t1.evidence == []
    assert t1.what_went_well == []

    assert t2.topic_id == "topic-2"
    assert t2.covered is True
    assert t2.score == 4
    assert t2.nudge_count == 2
    assert t2.stuck_count == 1
    assert normalized.total_nudges == 2
    assert normalized.total_stuck == 1


def test_normalize_grounds_invented_quotes_derives_verdict_and_covered_and_truncates_title() -> (
    None
):
    long_title = "Distributed Transactions " + ("X" * 200)
    brief = InterviewBrief(
        brief_id="brief-long",
        candidate_name="Aarav Mehta",
        role_title="Senior Backend Engineer",
        company_context="Caliber AI",
        candidate_summary="Backend engineer.",
        target_duration_min=15,
        topics=[
            InterviewTopic(
                id="topic-1",
                category="jd_technical",
                title=long_title,
                opening_question="Walk me through transactions.",
                key_concepts_to_probe=["ACID"],
                nudge_hints=["Think about isolation levels."],
                target_minutes=7,
            ),
            InterviewTopic(
                id="topic-2",
                category="jd_technical",
                title="Observability",
                opening_question="How do you trace requests?",
                key_concepts_to_probe=["OpenTelemetry"],
                nudge_hints=["Trace propagation."],
                target_minutes=8,
            ),
        ],
    )
    turns = [
        _cand_turn(0, "topic-1", 10.0, "We used serializable snapshots for billing writes."),
    ]
    draft = InterviewReportDraft(
        overall_score=45,
        verdict="strong_hire",  # Contradicts score 45 -> must be derived as lean_no_hire!
        executive_summary="Needs deeper fundamentals.",
        rubric=RubricScoresDraft(technical_depth=2, problem_solving=2, communication=3),
        topics=[
            TopicEvaluationDraft(
                topic_id="topic-1",
                covered=False,  # Candidate DID speak -> derived True!
                score=2,
                evidence=[
                    EvidenceMomentDraft(
                        turn_index=0,
                        quote="Completely fabricated quote never spoken by candidate",
                        note="Hallucinated quote must be replaced.",
                    )
                ],
            ),
            TopicEvaluationDraft(
                topic_id="topic-2",
                covered=True,  # Candidate NEVER spoke -> derived False!
                score=5,
            ),
        ],
    )

    normalized = normalize_report_draft(draft, brief=brief, turns=turns)

    assert normalized.overall_score == 45
    assert normalized.verdict == "lean_no_hire"
    assert len(normalized.topics[0].title) == 160
    assert normalized.topics[0].covered is True
    assert (
        normalized.topics[0].evidence[0].quote
        == "We used serializable snapshots for billing writes."
    )
    assert normalized.topics[1].covered is False
    assert normalized.topics[1].score == 1


async def test_sarvam_extractor_length_retry_raises_cap_to_16384_and_starter_falls_back_4096() -> (
    None
):
    import json
    from types import SimpleNamespace

    from sarvamai.core.api_error import ApiError as SarvamApiError

    from caliber_api.services.sarvam_extract import SarvamExtractor

    valid_json_1 = json.dumps(
        {
            "overall_score": 80,
            "executive_summary": "Solid backend fundamentals across key topics.",
            "topics": [{"topic_id": "t1", "score": 4, "what_went_well": ["Clear"]}],
        }
    )
    valid_json_2 = json.dumps(
        {
            "overall_score": 76,
            "executive_summary": "Consistent engineering depth on database locks.",
            "topics": [{"topic_id": "t1", "score": 4, "what_went_well": ["Good"]}],
        }
    )

    # Case 1: finish_reason='length' retries with max_tokens=16384 and reasoning_effort='none'.
    calls_1: list[dict[str, object]] = []

    async def _completions_length(**kwargs):
        calls_1.append(kwargs)
        if len(calls_1) == 1:
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(finish_reason="length", message=SimpleNamespace(content=""))
                ]
            )
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(content=valid_json_1),
                )
            ]
        )

    client_1 = SimpleNamespace(chat=SimpleNamespace(completions_v2=_completions_length))
    extractor_1 = SarvamExtractor(client_1)  # type: ignore[arg-type]
    res_1 = await extractor_1.extract_text_to_model(
        text="Transcript text",
        model_cls=InterviewReportDraft,
        system_prompt="Grade it.",
        model="deepseekv4.1-flash-1214",
        max_tokens=8192,
        reasoning_effort="low",
    )
    assert res_1.overall_score == 80
    assert calls_1[0]["model"] == "deepseekv4.1-flash-1214"
    assert calls_1[0]["max_tokens"] == 8192
    assert calls_1[0]["reasoning_effort"] == "low"
    assert calls_1[1]["model"] == "deepseekv4.1-flash-1214"
    assert calls_1[1]["max_tokens"] == 16384
    assert calls_1[1]["reasoning_effort"] == "none"

    # Case 2: Starter plan rejecting max_tokens=8192 automatically falls back to 4096 + none.
    calls_2: list[dict[str, object]] = []

    async def _completions_starter(**kwargs):
        calls_2.append(kwargs)
        if len(calls_2) == 1:
            raise SarvamApiError(
                status_code=400,
                body={"error": {"message": "max_tokens cannot exceed 4096 on Starter tier"}},
            )
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(content=valid_json_2),
                )
            ]
        )

    client_2 = SimpleNamespace(chat=SimpleNamespace(completions_v2=_completions_starter))
    extractor_2 = SarvamExtractor(client_2)  # type: ignore[arg-type]
    res_2 = await extractor_2.extract_text_to_model(
        text="Transcript text",
        model_cls=InterviewReportDraft,
        system_prompt="Grade it.",
        max_tokens=8192,
        reasoning_effort="low",
    )
    assert res_2.overall_score == 76
    assert calls_2[1]["max_tokens"] == 4096
    assert calls_2[1]["reasoning_effort"] == "none"
