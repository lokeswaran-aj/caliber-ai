"""Unit tests for caliber_shared Pydantic schemas and Sarvam Doc AI schema converter."""

from __future__ import annotations

import subprocess
import sys
from typing import Any, Literal

import pytest
from pydantic import BaseModel, Field, ValidationError

from caliber_shared.schemas import (
    ExtractedJobDescription,
    ExtractedResume,
    InterviewBrief,
    InterviewPlanDraft,
    InterviewReportData,
    InterviewReportDraft,
    InterviewTopic,
    InterviewTopicDraft,
    ResumeBasics,
    ResumeEducation,
    ResumeExperience,
    ResumeSkillGroup,
    RubricScores,
    TopicEvaluation,
    pydantic_to_doc_ai_schema,
    sanitize_stt_keyterms,
    strip_unsafe_text,
)

ALLOWED_DOC_AI_KEYS = {"type", "properties", "items", "description", "enum"}


def _assert_valid_doc_ai_tree(node: dict[str, Any], path: str = "$") -> None:
    """Recursively verify a schema node emits only Sarvam-supported keywords."""
    extra_keys = set(node.keys()) - ALLOWED_DOC_AI_KEYS
    assert not extra_keys, f"Unsupported keys at {path}: {extra_keys}"
    assert "title" not in node, f"JSON Schema metadata 'title' leaked at {path}"

    if "properties" in node:
        assert isinstance(node["properties"], dict)
        for prop_name, prop_schema in node["properties"].items():
            assert isinstance(prop_schema, dict)
            _assert_valid_doc_ai_tree(prop_schema, f"{path}.properties.{prop_name}")

    if "items" in node:
        assert isinstance(node["items"], dict)
        assert "enum" not in node["items"], f"Enum inside array items at {path}.items"
        _assert_valid_doc_ai_tree(node["items"], f"{path}.items")


def test_top_level_package_stays_lightweight() -> None:
    # Run in a fresh interpreter so test collection of test_storage.py does not pollute sys.modules.
    subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys, caliber_shared, caliber_shared.schemas; "
                "assert 'caliber_shared.storage' not in sys.modules; "
                "assert 'google.cloud.storage' not in sys.modules"
            ),
        ],
        check=True,
    )


def test_strip_unsafe_text_removes_nul_and_lone_surrogates() -> None:
    raw = "Aarav\x00 Sharma \ud800\udfff — Bengaluru 🚀"
    cleaned = strip_unsafe_text(raw)
    assert "\x00" not in cleaned
    assert "\ud800" not in cleaned
    assert "\udfff" not in cleaned
    assert cleaned == "Aarav Sharma  — Bengaluru 🚀"


def test_extracted_resume_accepts_sarvam_nulls_and_sanitizes() -> None:
    sarvam_payload = {
        "basics": {
            "full_name": "  Priya\x00 Nair  ",
            "headline": "   ",
            "email": None,
            "phone": None,
            "location": "Bengaluru\ud83d",
            "summary": None,
            "links": None,
        },
        "experience": [
            {
                "company": "Acme Cloud",
                "role": "Senior Backend Engineer",
                "location": None,
                "start_date": "Jan 2022",
                "end_date": "Present",
                "highlights": [
                    "Built async ingestion pipeline handling 10k RPS.",
                    None,
                    "   ",
                    "Reduced p99 latency\x00 by 42%.",
                ],
            },
            None,
        ],
        "projects": None,
        "education": None,
        "skills": [{"category": "Languages", "items": None}],
        "achievements": None,
    }

    resume = ExtractedResume.model_validate(sarvam_payload)
    assert resume.basics.full_name == "Priya Nair"
    assert resume.basics.headline is None
    assert resume.basics.location == "Bengaluru"
    assert resume.basics.links == []
    assert len(resume.experience) == 1
    assert resume.experience[0].highlights == [
        "Built async ingestion pipeline handling 10k RPS.",
        "Reduced p99 latency by 42%.",
    ]
    assert resume.projects == []
    assert resume.education == []
    assert resume.skills[0].items == []
    assert resume.achievements == []
    assert resume.has_usable_content() is True


def test_extracted_resume_handles_null_basics_and_rejects_non_resume() -> None:
    empty_resume = ExtractedResume.model_validate({"basics": None, "experience": None})
    assert empty_resume.basics == ResumeBasics()
    assert empty_resume.has_usable_content() is False

    # Invoice-like document with only name/email should not pass usable content check.
    invoice_like = ExtractedResume(
        basics=ResumeBasics(full_name="Acme Billing", email="billing@acme.com")
    )
    assert invoice_like.has_usable_content() is False

    # Student resume with education only should pass.
    student_resume = ExtractedResume(
        education=[ResumeEducation(institution="IIT Madras", degree="B.Tech CS")]
    )
    assert student_resume.has_usable_content() is True

    # Skills-only resume with at least 2 skills should pass.
    skills_resume = ExtractedResume(
        skills=[ResumeSkillGroup(category="Core", items=["Python", "PostgreSQL"])]
    )
    assert skills_resume.has_usable_content() is True


def test_extracted_jd_accepts_nulls_and_usable_content_check() -> None:
    sarvam_jd = {
        "role_title": "Full-Stack Engineer\x00",
        "company_name": None,
        "company_summary": "   ",
        "location": "Bengaluru",
        "experience_level": None,
        "employment_type": None,
        "role_summary": None,
        "responsibilities": None,
        "required_skills": ["TypeScript", None, "FastAPI"],
        "preferred_skills": None,
        "tech_stack": None,
        "interview_focus_areas": None,
    }

    jd = ExtractedJobDescription.model_validate(sarvam_jd)
    assert jd.role_title == "Full-Stack Engineer"
    assert jd.company_summary is None
    assert jd.responsibilities == []
    assert jd.required_skills == ["TypeScript", "FastAPI"]
    assert jd.has_usable_content() is True

    # Stub page with only title/company and no actual JD content should fail usable check.
    stub_jd = ExtractedJobDescription(role_title="Careers", company_name="Example")
    assert stub_jd.has_usable_content() is False


def test_hide_input_in_errors_prevents_pii_leak() -> None:
    secret_pii = "SENSITIVE_CANDIDATE_PHONE_9876543210"

    with pytest.raises(ValidationError) as resume_exc:
        ExtractedResume.model_validate({"experience": secret_pii})
    assert secret_pii not in str(resume_exc.value)

    with pytest.raises(ValidationError) as jd_exc:
        ExtractedJobDescription.model_validate({"required_skills": secret_pii})
    assert secret_pii not in str(jd_exc.value)

    with pytest.raises(ValidationError) as brief_exc:
        InterviewBrief.model_validate({"brief_id": 123, "candidate_name": secret_pii})
    assert secret_pii not in str(brief_exc.value)


def test_interview_brief_strict_vs_plan_draft_lenient() -> None:
    long_keyterm = "x" * 80
    draft = InterviewPlanDraft.model_validate(
        {
            "role_title": None,
            "company_context": "AI startup building real-time voice platforms.",
            "candidate_summary": "Backend engineer with 4 years of Python experience.",
            "keyterms": [long_keyterm, None, "FastAPI", "  "],
            "topics": [
                {
                    "id": None,
                    "title": "Async Worker Retries",
                    "opening_question": "How do you prevent duplicate job execution?",
                    "key_concepts_to_probe": ["idempotency keys"],
                    "nudge_hints": ["What happens when a worker crashes mid-job?"],
                    "target_minutes": 25,
                }
            ],
        }
    )
    assert draft.keyterms == [long_keyterm, "FastAPI"]
    assert draft.topics[0].id is None
    assert draft.topics[0].category == "jd_technical"

    # Strict InterviewBrief still rejects duplicate topic IDs and >64-char keyterms.
    topic = InterviewTopic(
        id="dup-topic",
        category="jd_technical",
        title="Redis Queues",
        opening_question="How do you handle backpressure?",
        key_concepts_to_probe=["backpressure"],
        nudge_hints=["What happens when queue depth spikes?"],
        target_minutes=5,
    )
    with pytest.raises(ValidationError, match="duplicate topic id"):
        InterviewBrief(
            brief_id="b-1",
            candidate_name="Aarav",
            role_title="Backend Engineer",
            company_context="AI startup",
            candidate_summary="Python engineer",
            topics=[topic, topic],
        )

    with pytest.raises(ValidationError):
        InterviewBrief(
            brief_id="b-2",
            candidate_name="Aarav",
            role_title="Backend Engineer",
            company_context="AI startup",
            candidate_summary="Python engineer",
            keyterms=[long_keyterm],
            topics=[topic],
        )


def test_pydantic_to_doc_ai_schema_on_resume_and_jd() -> None:
    resume_schema = pydantic_to_doc_ai_schema(ExtractedResume)
    _assert_valid_doc_ai_tree(resume_schema)

    assert resume_schema["type"] == "object"
    # Sibling description on $ref field `basics` must be preserved.
    assert resume_schema["properties"]["basics"]["description"] == (
        "Candidate basic contact details and summary."
    )
    assert resume_schema["properties"]["basics"]["properties"]["full_name"]["type"] == "string"
    assert resume_schema["properties"]["experience"]["type"] == "array"
    assert resume_schema["properties"]["experience"]["items"]["type"] == "object"
    assert (
        resume_schema["properties"]["experience"]["items"]["properties"]["highlights"]["type"]
        == "array"
    )

    jd_schema = pydantic_to_doc_ai_schema(ExtractedJobDescription)
    _assert_valid_doc_ai_tree(jd_schema)
    assert jd_schema["properties"]["role_title"]["type"] == "string"
    assert jd_schema["properties"]["responsibilities"]["type"] == "array"


def test_pydantic_to_doc_ai_schema_preserves_property_named_title_and_ref_siblings() -> None:
    class _Child(BaseModel):
        """Default child docstring."""

        title: str | None = Field(default=None, description="Actual title property.")
        level: Literal["junior", "senior"] | None = Field(
            default=None,
            description="Seniority enum.",
        )

    class _Parent(BaseModel):
        title: str = Field(description="Top-level property literally named title.")
        child: _Child | None = Field(
            default=None,
            description="Sibling description on nullable $ref.",
        )
        direct_child: _Child = Field(description="Sibling description on direct $ref.")

    schema = pydantic_to_doc_ai_schema(_Parent)
    _assert_valid_doc_ai_tree(schema)

    assert "title" not in schema
    assert "title" in schema["properties"]
    assert schema["properties"]["title"] == {
        "type": "string",
        "description": "Top-level property literally named title.",
    }
    assert schema["properties"]["child"]["description"] == "Sibling description on nullable $ref."
    assert (
        schema["properties"]["direct_child"]["description"] == "Sibling description on direct $ref."
    )
    assert "title" in schema["properties"]["child"]["properties"]
    assert schema["properties"]["child"]["properties"]["level"]["enum"] == ["junior", "senior"]


def test_pydantic_to_doc_ai_schema_rejects_excessive_depth_and_cycles() -> None:
    class _Recursive(BaseModel):
        name: str | None = None
        child: _Recursive | None = None

    with pytest.raises(ValueError, match="Circular \\$ref"):
        pydantic_to_doc_ai_schema(_Recursive)

    with pytest.raises(ValueError, match="nesting depth"):
        pydantic_to_doc_ai_schema(ExtractedResume, max_depth=2)


def test_sanitize_stt_keyterms_splits_commas_semicolons_and_enforces_sarvam_limits() -> None:
    cleaned = sanitize_stt_keyterms(
        [
            "PostgreSQL & Redis (schema design, query performance, caching strategy)",
            "vLLM; TGI; Triton Inference Server",
            "  fastapi  ",
            "FastAPI",
            "x" * 65,
            "GGUF, AWQ, GPTQ",
            "",
        ]
    )
    assert all("," not in term and ";" not in term for term in cleaned)
    assert all(1 <= len(term) <= 64 for term in cleaned)
    assert cleaned == [
        "PostgreSQL & Redis",
        "schema design",
        "query performance",
        "caching strategy",
        "vLLM",
        "TGI",
        "Triton Inference Server",
        "fastapi",
        "GGUF",
        "AWQ",
        "GPTQ",
    ]

    # Enforces URL-encoded byte limit (Sarvam rejects WebSocket handshake over ~8 KB).
    bounded = sanitize_stt_keyterms(
        [f"term-{i:02d}-" + ("a" * 30) for i in range(60)],
        max_encoded_bytes=200,
    )
    assert 0 < len(bounded) < 10


def test_resume_experience_and_draft_exports_smoke() -> None:
    exp = ResumeExperience(company="Sarvam", role="Engineer", highlights=["Built STT"])
    assert exp.has_content() is True
    draft_topic = InterviewTopicDraft(
        title="Voice Pipelines",
        opening_question="Walk me through STT latency.",
        key_concepts_to_probe=["streaming"],
        nudge_hints=["How do you measure TTFT?"],
    )
    assert draft_topic.target_minutes == 4


def test_interview_report_draft_lenient_and_strict_bounds() -> None:
    draft = InterviewReportDraft.model_validate(
        {
            "overall_score": "78.4",
            "verdict": "hire",
            "executive_summary": "Solid backend fundamentals\x00 with minor gaps in idempotency.",
            "rubric": {
                "technical_depth": "4",
                "problem_solving": 3.6,
                "communication": 4,
                "system_design": None,
            },
            "strengths": ["Clear trade-off reasoning", None, ""],
            "improvements": None,
            "topics": [
                {
                    "topic_id": "redis-queue",
                    "title": "Redis Backpressure",
                    "score": "4",
                    "nudge_count": "1",
                    "stuck_count": 0,
                    "covered": "true",
                    "ideal_answer": "Use bounded queues and DLQs.",
                    "evidence": [
                        {"turn_index": "3", "quote": "We capped workers.", "note": "Good"}
                    ],
                }
            ],
            "next_round_focus": ["Practice atomic Postgres constraints"],
        }
    )
    assert draft.overall_score == 78
    assert draft.rubric.technical_depth == 4
    assert draft.rubric.problem_solving == 4
    assert draft.strengths == ["Clear trade-off reasoning"]
    assert draft.improvements == []
    assert draft.topics[0].covered is True
    assert draft.topics[0].evidence[0].turn_index == 3
    assert draft.has_usable_content() is True
    assert InterviewReportDraft().has_usable_content() is False

    strict = InterviewReportData(
        overall_score=78,
        verdict="hire",
        executive_summary="Solid fundamentals.",
        rubric=RubricScores(technical_depth=4, problem_solving=4, communication=4),
        topics=[
            TopicEvaluation(
                topic_id="redis-queue",
                title="Redis Backpressure",
                category="jd_technical",
                score=4,
                nudge_count=1,
                stuck_count=0,
                ideal_answer="Use bounded queues and DLQs.",
            )
        ],
        total_nudges=1,
        total_stuck=0,
    )
    assert strict.overall_score == 78

    with pytest.raises(ValidationError):
        InterviewReportData(
            overall_score=105,
            verdict="hire",
            executive_summary="Out of bounds.",
            rubric=RubricScores(technical_depth=4, problem_solving=4, communication=4),
        )


def test_interview_report_draft_handles_non_finite_floats_without_overflow() -> None:
    draft = InterviewReportDraft.model_validate(
        {
            "overall_score": float("inf"),
            "executive_summary": "Summary",
            "rubric": {
                "technical_depth": float("-inf"),
                "problem_solving": float("nan"),
                "communication": "inf",
                "system_design": "NaN",
            },
            "topics": [
                {
                    "topic_id": "t1",
                    "score": float("inf"),
                    "nudge_count": float("nan"),
                    "stuck_count": float("-inf"),
                    "evidence": [{"turn_index": float("inf"), "quote": "q", "note": "n"}],
                }
            ],
        }
    )
    assert draft.overall_score is None
    assert draft.rubric.technical_depth is None
    assert draft.rubric.problem_solving is None
    assert draft.rubric.communication is None
    assert draft.rubric.system_design is None
    assert draft.topics[0].score is None
    assert draft.topics[0].nudge_count is None
    assert draft.topics[0].stuck_count is None
    assert draft.topics[0].evidence[0].turn_index is None


def test_memory_schemas_are_backward_compatible_with_module5_payloads() -> None:
    from caliber_shared.schemas import (
        InterviewBrief,
        InterviewReportData,
        MemoryFinding,
        MemoryProbe,
        MemoryResolution,
    )

    legacy_brief = InterviewBrief.model_validate(
        {
            "brief_id": "legacy-1",
            "candidate_name": "Aarav",
            "role_title": "Backend Engineer",
            "company_context": "Caliber",
            "candidate_summary": "Python engineer.",
            "topics": [
                {
                    "id": "t1",
                    "category": "memory_probe",
                    "title": "Idempotency",
                    "opening_question": "How do you dedupe webhooks?",
                    "key_concepts_to_probe": ["UNIQUE constraint"],
                    "nudge_hints": ["Check concurrent inserts."],
                }
            ],
            "past_mistakes": [
                {
                    "topic": "Idempotency",
                    "past_mistake": "Used SELECT before INSERT.",
                    "expected_mastery": "Use DB UNIQUE constraint.",
                }
            ],
        }
    )
    assert legacy_brief.topics[0].memory_id is None
    assert legacy_brief.past_mistakes[0].memory_id is None

    probe = MemoryProbe(
        memory_id="mem-1",
        topic="Idempotency",
        past_mistake="Missed UNIQUE constraint.",
        expected_mastery="Use UNIQUE + ON CONFLICT.",
    )
    assert probe.memory_id == "mem-1"

    report = InterviewReportData(
        overall_score=80,
        verdict="hire",
        executive_summary="Solid engineering depth.",
        rubric=RubricScores(technical_depth=4, problem_solving=4, communication=4),
        extracted_memories=[
            MemoryFinding(
                topic="Postgres Deadlocks",
                past_mistake="Missed deterministic lock ordering.",
                expected_mastery="Lock rows in deterministic key order.",
                topic_id="t2",
            )
        ],
        memory_resolutions=[
            MemoryResolution(
                memory_id="mem-1",
                topic="Idempotency",
                resolved=True,
                evidence_note="Explained UNIQUE + ON CONFLICT clearly.",
            )
        ],
    )
    assert len(report.extracted_memories) == 1
    assert report.memory_resolutions[0].resolved is True
