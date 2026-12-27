"""Two-step interview planner: lenient LLM InterviewPlanDraft -> strict InterviewBrief."""

from __future__ import annotations

import json
import re
from uuid import UUID

from caliber_api.services.errors import NonRetryableExtractionError
from caliber_api.services.sarvam_extract import SarvamExtractor
from caliber_shared.schemas import (
    ExtractedJobDescription,
    ExtractedResume,
    InterviewBrief,
    InterviewPlanDraft,
    InterviewTopic,
)
from caliber_shared.schemas.brief import (
    InterviewTopicDraft,
    TopicCategory,
    sanitize_stt_keyterms,
)

MAX_KEYTERMS = 50
MAX_KEYTERM_LEN = 64
MIN_TOPIC_MINUTES = 1
MAX_TOPIC_MINUTES = 20

PLANNER_SYSTEM_PROMPT = (
    "You are a principal engineering interviewer designing a tailored technical voice mock "
    "interview plan from a candidate's structured resume and a target job description. "
    "Create focused, realistic technical topics grounded in concrete projects/experience from "
    "the resume ('resume_deep_dive') and core engineering skills from the job description "
    "('jd_technical'). Do NOT create 'memory_probe' topics. "
    "For 'keyterms', output individual technical terms or short phrases as separate array items "
    "without commas or semicolons. "
    "Keep every topic 'title' to a short 2-5 word label (never a full resume bullet or long JD "
    "sentence). "
    "Keep every 'opening_question' to ONE short spoken question (10-22 words max) anchored on a "
    "2-5 word project or concept name — NEVER recite resume bullet points, exact metrics, "
    "tech-stack lists, or full JD sentences, and never stack two questions with 'and'. "
    "Include 2-4 concrete key_concepts_to_probe and 2-3 brief nudge_hints per topic."
)

_SLUG_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def _recommended_topic_count(target_duration_min: int) -> int:
    if target_duration_min <= 8:
        return 2
    if target_duration_min <= 15:
        return 3
    if target_duration_min <= 25:
        return 4
    return 5


def _build_planner_system_prompt(target_duration_min: int, topic_count: int) -> str:
    return (
        f"{PLANNER_SYSTEM_PROMPT} "
        f"Target interview duration is {target_duration_min} minutes. "
        f"You MUST include a non-empty 'topics' array containing exactly {topic_count} "
        "focused topic objects balancing 'resume_deep_dive' and 'jd_technical' questions so "
        f"their target_minutes sum to {target_duration_min} minutes."
    )


def _minimize_resume_for_llm(resume: ExtractedResume) -> dict[str, object]:
    """Strip personal contact/location/link PII before sending resume context to the LLM."""
    dumped = resume.model_dump(mode="json")
    basics = dumped.get("basics")
    if isinstance(basics, dict):
        for field in ("email", "phone", "location", "links"):
            basics.pop(field, None)
    return dumped


def _slugify_topic_id(raw_id: str | None, fallback_title: str, index: int) -> str:
    source = raw_id or fallback_title
    slug = _SLUG_NON_ALNUM_RE.sub("-", source.lower()).strip("-")
    if not slug:
        return f"topic-{index + 1}"
    return slug[:48].rstrip("-") or f"topic-{index + 1}"


def _dedupe_topic_id(base_slug: str, seen: set[str]) -> str:
    candidate = base_slug
    suffix = 2
    while candidate in seen:
        candidate = f"{base_slug}-{suffix}"
        suffix += 1
    seen.add(candidate)
    return candidate


def _sanitize_keyterms(
    draft_keyterms: list[str],
    *,
    job_description: ExtractedJobDescription,
    resume: ExtractedResume,
) -> list[str]:
    """Split comma/semicolon lists, enforce Sarvam STT limits, dedupe, and cap at 50."""
    candidates: list[str] = list(draft_keyterms)
    candidates.extend(job_description.tech_stack)
    for skill_group in resume.skills:
        candidates.extend(skill_group.items)
    candidates.extend(job_description.required_skills)

    return sanitize_stt_keyterms(
        candidates,
        max_terms=MAX_KEYTERMS,
        max_chars=MAX_KEYTERM_LEN,
    )


def _fit_topic_minutes(raw_minutes: list[int], target_duration_min: int) -> list[int]:
    """Scale and adjust topic budgets so every topic is in 1..20 and total fits target duration."""
    count = len(raw_minutes)
    if count == 0:
        return []

    clamped = [max(MIN_TOPIC_MINUTES, min(MAX_TOPIC_MINUTES, m)) for m in raw_minutes]
    desired_total = max(
        count * MIN_TOPIC_MINUTES, min(count * MAX_TOPIC_MINUTES, target_duration_min)
    )

    current_total = sum(clamped)
    if current_total > 0 and current_total != desired_total:
        scaled = [
            max(
                MIN_TOPIC_MINUTES,
                min(MAX_TOPIC_MINUTES, round((m / current_total) * desired_total)),
            )
            for m in clamped
        ]
    else:
        scaled = list(clamped)

    # Distribute any rounding remainder deterministically across topics.
    diff = desired_total - sum(scaled)
    if diff > 0:
        order = sorted(range(count), key=lambda idx: (-clamped[idx], idx))
        while diff > 0:
            progressed = False
            for idx in order:
                if diff == 0:
                    break
                if scaled[idx] < MAX_TOPIC_MINUTES:
                    scaled[idx] += 1
                    diff -= 1
                    progressed = True
            if not progressed:
                break
    elif diff < 0:
        order = sorted(range(count), key=lambda idx: (-scaled[idx], idx))
        while diff < 0:
            progressed = False
            for idx in order:
                if diff == 0:
                    break
                if scaled[idx] > MIN_TOPIC_MINUTES:
                    scaled[idx] -= 1
                    diff += 1
                    progressed = True
            if not progressed:
                break

    return scaled


def _build_fallback_topics(
    needed: int,
    *,
    job_description: ExtractedJobDescription,
    role_title: str,
) -> list[InterviewTopicDraft]:
    """Build grounded supplemental JD topics when the LLM returns too few to cover duration."""
    seeds = list(job_description.interview_focus_areas) or list(job_description.required_skills)
    if not seeds:
        seeds = [f"{role_title} architecture and engineering trade-offs"]

    topics: list[InterviewTopicDraft] = []
    for idx in range(needed):
        focus = seeds[idx % len(seeds)]
        topics.append(
            InterviewTopicDraft(
                category="jd_technical",
                title=focus[:80],
                opening_question=f"How would you approach {focus} in production?",
                key_concepts_to_probe=[
                    f"Core design and reliability trade-offs for {focus}",
                    "Failure modes, monitoring, and performance bottlenecks",
                ],
                nudge_hints=[
                    "Walk through a concrete bottleneck and how you would measure it.",
                    "What trade-offs would you make if traffic doubled?",
                ],
            )
        )
    return topics


def normalize_plan_draft_to_brief(
    draft: InterviewPlanDraft,
    *,
    interview_id: UUID,
    resume: ExtractedResume,
    job_description: ExtractedJobDescription,
    target_duration_min: int,
) -> InterviewBrief:
    """Deterministically normalize a lenient LLM draft into a strict ``InterviewBrief``."""
    candidate_name = resume.basics.full_name or "Candidate"
    role_title = draft.role_title or job_description.role_title or "Software Engineer"
    company_context = (
        draft.company_context
        or job_description.company_summary
        or f"{job_description.company_name or 'Hiring team'} hiring for {role_title}."
    )
    candidate_summary = (
        draft.candidate_summary
        or resume.basics.summary
        or resume.basics.headline
        or f"{candidate_name} interviewing for {role_title}."
    )
    keyterms = _sanitize_keyterms(
        draft.keyterms,
        job_description=job_description,
        resume=resume,
    )

    usable_drafts = [topic for topic in draft.topics if topic.title and topic.opening_question]
    if not usable_drafts:
        raise NonRetryableExtractionError(
            "We couldn't generate an interview plan from these documents.",
            detail="InterviewPlanDraft contained zero usable topics with title & opening_question.",
        )

    # Cap excessive topics so every topic gets meaningful time and sum fits target_duration_min.
    max_topics = min(max(_recommended_topic_count(target_duration_min) + 2, 1), target_duration_min)
    selected_drafts = usable_drafts[:max_topics]

    # Ensure enough topics exist to reach target_duration_min without exceeding MAX_TOPIC_MINUTES.
    min_topics_for_budget = (target_duration_min + MAX_TOPIC_MINUTES - 1) // MAX_TOPIC_MINUTES
    if len(selected_drafts) < min_topics_for_budget:
        selected_drafts.extend(
            _build_fallback_topics(
                min_topics_for_budget - len(selected_drafts),
                job_description=job_description,
                role_title=role_title,
            )
        )

    default_minutes = max(MIN_TOPIC_MINUTES, target_duration_min // len(selected_drafts))
    raw_minutes = [
        topic.target_minutes if topic.target_minutes is not None else default_minutes
        for topic in selected_drafts
    ]
    fitted_minutes = _fit_topic_minutes(raw_minutes, target_duration_min)

    seen_ids: set[str] = set()
    normalized_topics: list[InterviewTopic] = []
    for idx, (topic_draft, minutes) in enumerate(zip(selected_drafts, fitted_minutes, strict=True)):
        title = topic_draft.title or f"Technical Topic {idx + 1}"
        opening_question = topic_draft.opening_question or (
            f"Walk me through your experience with {title}."
        )
        base_slug = _slugify_topic_id(topic_draft.id, title, idx)
        unique_id = _dedupe_topic_id(base_slug, seen_ids)
        # Module 3 has no past_mistakes memory probes yet; coerce unknown categories safely.
        category: TopicCategory = (
            "resume_deep_dive" if topic_draft.category == "resume_deep_dive" else "jd_technical"
        )
        concepts = topic_draft.key_concepts_to_probe or [
            f"Core architecture and design trade-offs in {title}"
        ]
        nudges = topic_draft.nudge_hints or [
            f"Walk through a concrete failure mode or bottleneck in {title}."
        ]
        normalized_topics.append(
            InterviewTopic(
                id=unique_id,
                category=category,
                title=title,
                opening_question=opening_question,
                key_concepts_to_probe=concepts,
                nudge_hints=nudges,
                target_minutes=minutes,
            )
        )

    return InterviewBrief(
        brief_id=str(interview_id),
        candidate_name=candidate_name,
        role_title=role_title,
        company_context=company_context,
        candidate_summary=candidate_summary,
        target_duration_min=target_duration_min,
        keyterms=keyterms,
        topics=normalized_topics,
        past_mistakes=[],
    )


async def generate_interview_brief(
    *,
    extractor: SarvamExtractor,
    interview_id: UUID,
    resume: ExtractedResume,
    job_description: ExtractedJobDescription,
    target_duration_min: int = 15,
) -> InterviewBrief:
    """Generate and deterministically normalize an ``InterviewBrief`` using ``sarvam-105b``."""
    topic_count = _recommended_topic_count(target_duration_min)
    payload_text = (
        "<candidate_resume>\n"
        f"{json.dumps(_minimize_resume_for_llm(resume), ensure_ascii=False)}\n"
        "</candidate_resume>\n\n"
        "<job_description>\n"
        f"{json.dumps(job_description.model_dump(mode='json'), ensure_ascii=False)}\n"
        "</job_description>"
    )

    draft = await extractor.extract_text_to_model(
        text=payload_text,
        model_cls=InterviewPlanDraft,
        system_prompt=_build_planner_system_prompt(target_duration_min, topic_count),
        input_tag="interview_context",
        max_tokens=4096,
        reasoning_effort="low",
        temperature=0.2,
        not_usable_message="We couldn't generate an interview plan from these documents.",
    )

    return normalize_plan_draft_to_brief(
        draft,
        interview_id=interview_id,
        resume=resume,
        job_description=job_description,
        target_duration_min=target_duration_min,
    )
