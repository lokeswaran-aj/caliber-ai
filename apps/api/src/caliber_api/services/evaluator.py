"""Calibrated post-interview transcript evaluator and short-session eligibility gate."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from caliber_api.services.debrief_tts import normalize_debrief_segments
from caliber_api.services.memory_service import (
    are_topics_similar,
    normalize_memory_topic,
)
from caliber_api.services.sarvam_extract import SarvamExtractor
from caliber_shared.schemas import (
    EvidenceMoment,
    InterviewBrief,
    InterviewReportData,
    InterviewReportDraft,
    MemoryFinding,
    MemoryResolution,
    ReportVerdict,
    RubricScores,
    TopicEvaluation,
    TranscriptSpeaker,
)

MIN_CANDIDATE_TECHNICAL_TURNS = 2
MAX_EXTRACTED_MEMORIES = 3
MEMORY_RESOLUTION_MIN_SCORE = 4
EVALUATOR_LLM_MODEL = "deepseekv4.1-flash-1214"

EVALUATOR_SYSTEM_PROMPT = (
    "You are a calibrated principal engineering hiring committee evaluator grading a live "
    "voice technical mock interview transcript against the planned InterviewBrief. "
    "Be honest, concrete, and evidence-backed — NEVER inflate scores or give vague generic praise. "
    "Scoring bar (1-5 rubric dimensions and 0-100 overall_score): "
    "5 / 88-100 (strong_hire) = crisp mechanisms, edge cases, trade-offs with rare nudging; "
    "4 / 74-87 (hire) = solid concrete answers with minor nudging; "
    "3 / 58-73 (lean_hire) = uneven depth or needed repeated nudging on key concepts; "
    "2 / 40-57 (lean_no_hire) = mostly surface-level or frequently stuck; "
    "1 / 0-39 (no_hire) = unable to explain core mechanisms even with hints. "
    "Count actual 'nudge_count' (interviewer turns that hinted, redirected, or probed a vague "
    "answer) and 'stuck_count' (moments the candidate could not answer or stayed vague after a "
    "nudge) per topic. "
    "For every topic in the brief, include 'topic_id' matching the brief exactly, 1-3 concrete "
    "'what_went_well' items, 0-3 concrete 'gaps' (specific engineering weaknesses to fix next "
    "round), a concise senior-engineer 'ideal_answer' (3-5 crisp sentences), and 1-3 'evidence' "
    "items referencing exact integer 'turn_index' numbers from the transcript. "
    "For cross-session memory: "
    "(1) Populate 'extracted_memories' with 0-3 concrete technical mistakes or missing mechanisms "
    "observed on COVERED topics where the candidate struggled or scored <= 3. Each item must have "
    "'topic' (2-6 words), 'past_mistake' (specific gap shown), 'expected_mastery' (what strong "
    "senior-level mastery looks like next round), and 'topic_id'. Never add uncovered topics. "
    "(2) If <interview_brief> includes 'past_mistakes', populate 'memory_resolutions' for each "
    "covered past mistake with exact 'memory_id', 'topic', boolean 'resolved' (true ONLY when the "
    "candidate clearly mastered the gap without getting stuck), and a 1-sentence 'evidence_note'. "
    "For the spoken coaching debrief: populate 'debrief_segments' with exactly 2 short, natural "
    "spoken coaching segments (each under 380 characters, written as a warm senior engineer "
    "talking directly to the candidate in second person, DO NOT state the numeric score or "
    "verdict label because those are spoken separately in code, spell out any numbers in words, "
    "avoid awkward acronyms, and use only optional Bulbul v4 Pro tags <happy>...</happy>, "
    "<confused>...</confused>, or [SIGH] sparingly: segment 1 = biggest concrete strength and "
    "the single biggest gap/moment to fix, segment 2 = one actionable retake habit and an "
    "encouraging close). "
    "You MUST populate all top-level keys: overall_score, verdict, executive_summary, rubric, "
    "strengths, improvements, topics, next_round_focus, extracted_memories, memory_resolutions, "
    "and debrief_segments."
)


@dataclass(slots=True)
class TurnRecord:
    """Lightweight turn projection shared by eligibility checks and report normalization."""

    turn_index: int
    speaker: str
    content: str
    start_offset_sec: float
    end_offset_sec: float
    topic_id: str | None = None
    interrupted: bool = False


@dataclass(slots=True)
class EventRecord:
    """Lightweight event projection shared by eligibility checks and evaluator prompts."""

    event_index: int
    event_type: str
    offset_sec: float
    phase: str | None = None
    topic_id: str | None = None
    summary: str | None = None


def check_evaluation_eligibility(
    *,
    brief: InterviewBrief,
    turns: list[TurnRecord],
    events: list[EventRecord],
    duration_sec: float | None,
    final_phase: str | None,
    target_duration_min: int,
) -> tuple[bool, str | None]:
    """Return ``(eligible, too_short_reason)`` enforcing the >= 50% session rule.

    A session is eligible for LLM evaluation only when the candidate actually engaged in
    technical turns (>= 2 candidate technical turns) AND either completed the interview
    (reached ``wrap_up``), covered at least half of the planned topics, or stayed active for
    at least half of the target interview duration.
    """
    planned_topic_ids = {topic.id for topic in brief.topics}
    planned_count = max(1, len(planned_topic_ids))
    required_topics = max(1, math.ceil(planned_count / 2))

    tech_started_offset: float | None = None
    for ev in events:
        if ev.event_type == "phase_change" and ev.phase == "technical":
            if tech_started_offset is None:
                tech_started_offset = ev.offset_sec

    candidate_technical_turns = 0
    topics_with_candidate_speech: set[str] = set()
    for turn in turns:
        if turn.speaker != "candidate" or not turn.content.strip():
            continue
        in_planned_topic = turn.topic_id in planned_topic_ids
        after_tech_start = (
            tech_started_offset is not None and turn.start_offset_sec >= tech_started_offset
        )
        if in_planned_topic or after_tech_start:
            candidate_technical_turns += 1
        if in_planned_topic and turn.topic_id is not None:
            topics_with_candidate_speech.add(turn.topic_id)

    # Require actual candidate speech on a topic rather than trusting bare topic_end events.
    covered_topics = topics_with_candidate_speech
    reached_wrap_up = (final_phase or "").strip().lower() == "wrap_up" or any(
        (ev.phase or "").strip().lower() == "wrap_up" for ev in events
    )
    half_duration_sec = max(60.0, float(target_duration_min) * 60.0 * 0.5)
    reached_half_duration = (duration_sec or 0.0) >= half_duration_sec

    if candidate_technical_turns < MIN_CANDIDATE_TECHNICAL_TURNS:
        return (
            False,
            "Session was too short — no report generated. Complete at least half of the "
            "technical interview to receive a detailed evaluation.",
        )

    if reached_wrap_up or len(covered_topics) >= required_topics or reached_half_duration:
        return True, None

    return (
        False,
        f"Session was too short — no report generated (covered {len(covered_topics)} of "
        f"{planned_count} planned topics). Complete at least half of the session for a report.",
    )


def _clamp_int(value: int | None, low: int, high: int, default: int) -> int:
    if value is None:
        return default
    return max(low, min(high, value))


def _verdict_from_score(score: int) -> ReportVerdict:
    if score >= 88:
        return "strong_hire"
    if score >= 74:
        return "hire"
    if score >= 58:
        return "lean_hire"
    if score >= 40:
        return "lean_no_hire"
    return "no_hire"


def _normalize_quote_for_match(text: str) -> str:
    return " ".join(text.lower().split())


def _ground_evidence_quote(raw_quote: str | None, turn_content: str) -> str:
    """Require evidence quotes to appear verbatim in the turn; otherwise use the turn text."""
    verbatim_turn = turn_content.strip()
    if not verbatim_turn:
        return ""
    candidate = (raw_quote or "").strip().strip('"').strip("'").strip()
    if candidate:
        norm_candidate = _normalize_quote_for_match(candidate)
        norm_turn = _normalize_quote_for_match(verbatim_turn)
        if norm_candidate and norm_candidate in norm_turn:
            return candidate[:280]
    return verbatim_turn[:280]


def _format_mm_ss(offset_sec: float) -> str:
    total = max(0, int(round(offset_sec)))
    mins, secs = divmod(total, 60)
    return f"{mins:02d}:{secs:02d}"


def normalize_report_draft(
    draft: InterviewReportDraft,
    *,
    brief: InterviewBrief,
    turns: list[TurnRecord],
) -> InterviewReportData:
    """Deterministically normalize a lenient LLM report draft into strict report data.

    Anchors every evidence timestamp, quote, speaker, topic coverage, and verdict directly
    in code so the LLM cannot hallucinate audio offsets, quotes, or contradictory verdicts.
    """
    turns_by_index = {turn.turn_index: turn for turn in turns}
    candidate_topics_spoken = {
        turn.topic_id
        for turn in turns
        if turn.speaker == "candidate" and turn.content.strip() and turn.topic_id is not None
    }

    draft_by_id: dict[str, int] = {}
    draft_by_title: dict[str, int] = {}
    for d_idx, d_topic in enumerate(draft.topics):
        if d_topic.topic_id and d_topic.topic_id.strip():
            draft_by_id.setdefault(d_topic.topic_id.strip().lower(), d_idx)
        if d_topic.title and d_topic.title.strip():
            draft_by_title.setdefault(d_topic.title.strip().lower(), d_idx)

    # First pass: bind exact topic_id / title matches before any positional fallback so one
    # topic's draft can never be misattributed to another topic or counted twice.
    matched_draft_indices: list[int | None] = [None] * len(brief.topics)
    used_draft_indices: set[int] = set()
    for idx, brief_topic in enumerate(brief.topics):
        hit = draft_by_id.get(brief_topic.id.strip().lower())
        if hit is None:
            hit = draft_by_title.get(brief_topic.title.strip().lower())
        if hit is not None and hit not in used_draft_indices:
            matched_draft_indices[idx] = hit
            used_draft_indices.add(hit)

    # Second pass: positional fallback ONLY when the draft item is unused and has no usable
    # topic_id or title of its own.
    for idx in range(len(brief.topics)):
        if matched_draft_indices[idx] is not None:
            continue
        if idx < len(draft.topics) and idx not in used_draft_indices:
            candidate_draft = draft.topics[idx]
            has_id = bool((candidate_draft.topic_id or "").strip())
            has_title = bool((candidate_draft.title or "").strip())
            if not has_id and not has_title:
                matched_draft_indices[idx] = idx
                used_draft_indices.add(idx)

    normalized_topics: list[TopicEvaluation] = []
    for idx, brief_topic in enumerate(brief.topics):
        matched_idx = matched_draft_indices[idx]
        matched = draft.topics[matched_idx] if matched_idx is not None else None

        # Derive topic coverage strictly from whether the candidate spoke on this topic.
        covered = brief_topic.id in candidate_topics_spoken

        score = _clamp_int(matched.score if matched else None, 1, 5, 3 if covered else 1)
        if not covered:
            score = 1
        nudge_count = max(0, matched.nudge_count or 0) if (matched and covered) else 0
        stuck_count = max(0, matched.stuck_count or 0) if (matched and covered) else 0

        what_went_well = list(matched.what_went_well[:4]) if (matched and covered) else []
        gaps = list(matched.gaps[:4]) if matched else []
        if not covered and not gaps:
            gaps = ["This topic was not covered before the session ended."]

        ideal_answer = ((matched.ideal_answer or "").strip() if matched else "") or (
            f"Address {', '.join(brief_topic.key_concepts_to_probe[:3])} with concrete "
            "production failure modes and trade-offs."
        )

        evidence_items: list[EvidenceMoment] = []
        seen_turn_indices: set[int] = set()
        if matched and covered:
            for raw_ev in matched.evidence:
                if raw_ev.turn_index is None:
                    continue
                turn_row = turns_by_index.get(raw_ev.turn_index)
                if turn_row is None or turn_row.turn_index in seen_turn_indices:
                    continue
                seen_turn_indices.add(turn_row.turn_index)
                speaker: TranscriptSpeaker = (
                    "interviewer" if turn_row.speaker == "interviewer" else "candidate"
                )
                quote = _ground_evidence_quote(raw_ev.quote, turn_row.content)
                if not quote:
                    continue
                note = (raw_ev.note or "Key moment from this topic.").strip()[:280]
                evidence_items.append(
                    EvidenceMoment(
                        turn_index=turn_row.turn_index,
                        offset_sec=round(max(0.0, float(turn_row.start_offset_sec)), 3),
                        speaker=speaker,
                        quote=quote,
                        note=note,
                    )
                )
                if len(evidence_items) >= 3:
                    break

        safe_topic_id = brief_topic.id.strip()[:64] or f"topic-{idx + 1}"
        safe_title = brief_topic.title.strip()[:160] or f"Topic {idx + 1}"
        normalized_topics.append(
            TopicEvaluation(
                topic_id=safe_topic_id,
                title=safe_title,
                category=brief_topic.category,
                score=score,
                nudge_count=nudge_count,
                stuck_count=stuck_count,
                covered=covered,
                what_went_well=what_went_well,
                gaps=gaps,
                ideal_answer=ideal_answer,
                evidence=evidence_items,
            )
        )

    covered_scores = [t.score for t in normalized_topics if t.covered]
    avg_topic_score = round(sum(covered_scores) / len(covered_scores)) if covered_scores else 3

    tech_depth = _clamp_int(draft.rubric.technical_depth, 1, 5, avg_topic_score)
    prob_solving = _clamp_int(draft.rubric.problem_solving, 1, 5, avg_topic_score)
    comm = _clamp_int(draft.rubric.communication, 1, 5, avg_topic_score)
    sys_design = (
        _clamp_int(draft.rubric.system_design, 1, 5, avg_topic_score)
        if draft.rubric.system_design is not None
        else None
    )

    rubric_values = [tech_depth, prob_solving, comm] + (
        [sys_design] if sys_design is not None else []
    )
    fallback_overall = round((sum(rubric_values) / len(rubric_values)) * 20)
    overall_score = _clamp_int(draft.overall_score, 0, 100, fallback_overall)
    # Derive verdict strictly from overall_score so verdict can never contradict the score.
    verdict = _verdict_from_score(overall_score)

    executive_summary = (draft.executive_summary or "").strip() or (
        f"Completed evaluation for {brief.role_title} with an overall score of {overall_score}/100."
    )

    total_nudges = sum(t.nudge_count for t in normalized_topics)
    total_stuck = sum(t.stuck_count for t in normalized_topics)

    memory_resolutions = _normalize_memory_resolutions(
        draft=draft,
        brief=brief,
        normalized_topics=normalized_topics,
    )
    extracted_memories = _normalize_extracted_memories(
        draft=draft,
        normalized_topics=normalized_topics,
        memory_resolutions=memory_resolutions,
    )
    debrief_segments = normalize_debrief_segments(list(draft.debrief_segments))

    return InterviewReportData(
        overall_score=overall_score,
        verdict=verdict,
        executive_summary=executive_summary,
        rubric=RubricScores(
            technical_depth=tech_depth,
            problem_solving=prob_solving,
            communication=comm,
            system_design=sys_design,
        ),
        strengths=list(draft.strengths[:5]),
        improvements=list(draft.improvements[:5]),
        topics=normalized_topics,
        total_nudges=total_nudges,
        total_stuck=total_stuck,
        next_round_focus=list(draft.next_round_focus[:4]),
        extracted_memories=extracted_memories,
        memory_resolutions=memory_resolutions,
        debrief_segments=debrief_segments,
    )


def _normalize_memory_resolutions(
    *,
    draft: InterviewReportDraft,
    brief: InterviewBrief,
    normalized_topics: list[TopicEvaluation],
) -> list[MemoryResolution]:
    """Deterministically gate past-mistake resolutions on real coverage and mastery."""
    if not brief.past_mistakes:
        return []

    topics_by_id = {t.topic_id: t for t in normalized_topics}
    brief_topics_by_memory_id = {
        bt.memory_id.strip(): bt for bt in brief.topics if bt.memory_id and bt.memory_id.strip()
    }
    brief_topics_by_norm_title = {
        normalize_memory_topic(bt.title): bt for bt in brief.topics if bt.title
    }

    draft_by_memory_id = {
        r.memory_id.strip(): r
        for r in draft.memory_resolutions
        if r.memory_id and r.memory_id.strip()
    }
    draft_by_norm_topic = {
        normalize_memory_topic(r.topic): r for r in draft.memory_resolutions if r.topic
    }

    resolutions: list[MemoryResolution] = []
    seen_keys: set[str] = set()

    for probe in brief.past_mistakes:
        probe_mem_id = probe.memory_id.strip() if probe.memory_id else None
        probe_norm = normalize_memory_topic(probe.topic)
        dedupe_key = probe_mem_id or probe_norm
        if not dedupe_key or dedupe_key in seen_keys:
            continue

        matched_brief_topic = brief_topics_by_memory_id.get(probe_mem_id) if probe_mem_id else None
        if matched_brief_topic is None:
            matched_brief_topic = brief_topics_by_norm_title.get(probe_norm)

        topic_eval = (
            topics_by_id.get(matched_brief_topic.id.strip()[:64])
            if matched_brief_topic is not None
            else None
        )
        # Never resolve or penalize a memory whose topic was never covered in this round.
        if topic_eval is None or not topic_eval.covered:
            continue

        seen_keys.add(dedupe_key)
        draft_res = draft_by_memory_id.get(probe_mem_id) if probe_mem_id else None
        if draft_res is None:
            draft_res = draft_by_norm_topic.get(probe_norm)

        mastered_bar = (
            topic_eval.score >= MEMORY_RESOLUTION_MIN_SCORE and topic_eval.stuck_count == 0
        )
        if draft_res is not None and draft_res.resolved is not None:
            # Strict deterministic guardrail: LLM cannot resolve a memory below the mastery bar.
            resolved = bool(draft_res.resolved) and mastered_bar
            note = (draft_res.evidence_note or "").strip()[:280]
        else:
            resolved = mastered_bar
            note = ""

        if not note:
            if resolved:
                note = (
                    f"Demonstrated solid mastery on {topic_eval.title} "
                    f"({topic_eval.score}/5, zero stuck moments)."
                )
            else:
                note = f"Still needs deeper command of {topic_eval.title} ({topic_eval.score}/5)."

        resolutions.append(
            MemoryResolution(
                memory_id=probe_mem_id,
                topic=probe.topic[:160],
                resolved=resolved,
                evidence_note=note[:280],
            )
        )

    return resolutions


def _normalize_extracted_memories(
    *,
    draft: InterviewReportDraft,
    normalized_topics: list[TopicEvaluation],
    memory_resolutions: list[MemoryResolution],
) -> list[MemoryFinding]:
    """Sanitize LLM-extracted mistakes and fall back to low-scoring covered topic gaps."""
    topics_by_id = {t.topic_id: t for t in normalized_topics}
    resolved_norms = {normalize_memory_topic(r.topic) for r in memory_resolutions if r.resolved}

    findings: list[MemoryFinding] = []
    seen_norms: list[str] = []

    for raw in draft.extracted_memories:
        topic_text = (raw.topic or "").strip()[:160]
        past_mistake = (raw.past_mistake or "").strip()[:500]
        expected_mastery = (raw.expected_mastery or "").strip()[:500]
        raw_topic_id = (raw.topic_id or "").strip()[:64] or None

        if not topic_text or not past_mistake or not expected_mastery:
            continue

        if raw_topic_id and raw_topic_id in topics_by_id:
            linked_topic = topics_by_id[raw_topic_id]
            if not linked_topic.covered:
                continue
        else:
            raw_topic_id = None

        norm = normalize_memory_topic(topic_text)
        if not norm:
            continue
        if any(are_topics_similar(norm, rn) for rn in resolved_norms):
            continue
        if any(are_topics_similar(norm, existing) for existing in seen_norms):
            continue

        seen_norms.append(norm)
        findings.append(
            MemoryFinding(
                topic=topic_text,
                past_mistake=past_mistake,
                expected_mastery=expected_mastery,
                topic_id=raw_topic_id,
            )
        )
        if len(findings) >= MAX_EXTRACTED_MEMORIES:
            return findings

    # Deterministic fallback: if the LLM omitted extracted_memories despite clear struggles,
    # synthesize grounded memories from the lowest-scoring covered topics with explicit gaps.
    if not findings:
        weak_topics = sorted(
            (
                t
                for t in normalized_topics
                if t.covered and (t.score <= 3 or t.stuck_count > 0) and t.gaps
            ),
            key=lambda t: (t.score, -t.stuck_count),
        )
        for topic in weak_topics:
            norm = normalize_memory_topic(topic.title)
            if not norm or any(are_topics_similar(norm, rn) for rn in resolved_norms):
                continue
            if any(are_topics_similar(norm, existing) for existing in seen_norms):
                continue
            seen_norms.append(norm)
            findings.append(
                MemoryFinding(
                    topic=topic.title[:160],
                    past_mistake=topic.gaps[0][:500],
                    expected_mastery=topic.ideal_answer[:500],
                    topic_id=topic.topic_id,
                )
            )
            if len(findings) >= 2:
                break

    return findings


def _format_transcript_for_llm(turns: list[TurnRecord]) -> str:
    lines: list[str] = []
    for turn in turns:
        label = "Interviewer" if turn.speaker == "interviewer" else "Candidate"
        topic_tag = f" topic={turn.topic_id}" if turn.topic_id else ""
        lines.append(
            f"[T{turn.turn_index} @ {_format_mm_ss(turn.start_offset_sec)}{topic_tag}] "
            f"{label}: {turn.content}"
        )
    return "\n".join(lines)


async def evaluate_interview_transcript(
    *,
    extractor: SarvamExtractor,
    brief: InterviewBrief,
    turns: list[TurnRecord],
    events: list[EventRecord],
) -> InterviewReportData:
    """Evaluate a completed interview transcript via ``deepseekv4.1-flash-1214`` and normalize."""
    brief_summary: dict[str, Any] = {
        "role_title": brief.role_title,
        "company_context": brief.company_context,
        "target_duration_min": brief.target_duration_min,
        "topics": [
            {
                "topic_id": t.id,
                "title": t.title,
                "category": t.category,
                "memory_id": t.memory_id,
                "key_concepts_to_probe": t.key_concepts_to_probe,
                "nudge_hints": t.nudge_hints,
            }
            for t in brief.topics
        ],
        "past_mistakes": [
            {
                "memory_id": m.memory_id,
                "topic": m.topic,
                "past_mistake": m.past_mistake,
                "expected_mastery": m.expected_mastery,
            }
            for m in brief.past_mistakes
        ],
    }
    event_summaries = [
        {
            "event_type": ev.event_type,
            "topic_id": ev.topic_id,
            "offset_sec": ev.offset_sec,
            "summary": ev.summary,
        }
        for ev in events
        if ev.summary or ev.event_type in {"topic_start", "topic_end"}
    ]

    payload_text = (
        "<interview_brief>\n"
        f"{json.dumps(brief_summary, ensure_ascii=False)}\n"
        "</interview_brief>\n\n"
        "<topic_outcomes>\n"
        f"{json.dumps(event_summaries, ensure_ascii=False)}\n"
        "</topic_outcomes>\n\n"
        "<numbered_transcript>\n"
        f"{_format_transcript_for_llm(turns)}\n"
        "</numbered_transcript>"
    )

    draft = await extractor.extract_text_to_model(
        text=payload_text,
        model_cls=InterviewReportDraft,
        system_prompt=EVALUATOR_SYSTEM_PROMPT,
        input_tag="interview_evaluation_input",
        model=EVALUATOR_LLM_MODEL,
        max_tokens=8192,
        reasoning_effort="low",
        temperature=0.2,
        not_usable_message="We couldn't generate an evaluation report for this transcript.",
    )

    return normalize_report_draft(draft, brief=brief, turns=turns)
