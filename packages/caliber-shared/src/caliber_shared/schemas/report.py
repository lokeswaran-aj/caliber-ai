"""Pydantic v2 schemas for post-interview evaluation reports (lenient LLM draft + strict DTO)."""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field

from caliber_shared.schemas.brief import TopicCategory
from caliber_shared.schemas.common import (
    CleanStringList,
    CleanText,
    OptionalText,
    SanitizedModel,
    none_to_empty_dict,
    none_to_empty_list,
)

ReportVerdict = Literal["strong_hire", "hire", "lean_hire", "lean_no_hire", "no_hire"]
TranscriptSpeaker = Literal["candidate", "interviewer"]


def _coerce_optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value) if math.isfinite(value) else None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            parsed = float(cleaned)
        except ValueError:
            return None
        return round(parsed) if math.isfinite(parsed) else None
    return None


def _coerce_optional_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "1"}:
            return True
        if lowered in {"false", "no", "0"}:
            return False
    return None


def _coerce_debrief_segments_draft(value: Any) -> list[str]:
    """Coerce malformed LLM ``debrief_segments`` into a safe string list (never fail report)."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item.strip()]


LenientInt = Annotated[int | None, BeforeValidator(_coerce_optional_int)]
LenientBool = Annotated[bool | None, BeforeValidator(_coerce_optional_bool)]
LenientDebriefSegments = Annotated[
    CleanStringList,
    BeforeValidator(_coerce_debrief_segments_draft),
]


class RubricScores(SanitizedModel):
    """Normalized 1-to-5 engineering rubric scores."""

    technical_depth: int = Field(ge=1, le=5)
    problem_solving: int = Field(ge=1, le=5)
    communication: int = Field(ge=1, le=5)
    system_design: int | None = Field(default=None, ge=1, le=5)


class EvidenceMoment(SanitizedModel):
    """Clickable transcript evidence anchored to a real ``transcript_turns`` offset."""

    turn_index: int = Field(ge=0)
    offset_sec: float = Field(ge=0.0)
    speaker: TranscriptSpeaker
    quote: CleanText = Field(min_length=1, max_length=280)
    note: CleanText = Field(min_length=1, max_length=280)


class TopicEvaluation(SanitizedModel):
    """Per-topic score, struggle counts, ideal senior answer, and clickable evidence."""

    topic_id: CleanText = Field(min_length=1, max_length=64)
    title: CleanText = Field(min_length=1, max_length=160)
    category: TopicCategory
    score: int = Field(ge=1, le=5)
    nudge_count: int = Field(default=0, ge=0)
    stuck_count: int = Field(default=0, ge=0)
    covered: bool = True
    what_went_well: CleanStringList = Field(default_factory=list)
    gaps: CleanStringList = Field(default_factory=list)
    ideal_answer: CleanText = Field(min_length=1)
    evidence: list[EvidenceMoment] = Field(default_factory=list)


class MemoryFinding(SanitizedModel):
    """Concrete technical gap extracted from an interview for cross-session memory."""

    topic: CleanText = Field(min_length=1, max_length=160)
    past_mistake: CleanText = Field(min_length=1, max_length=500)
    expected_mastery: CleanText = Field(min_length=1, max_length=500)
    topic_id: OptionalText = Field(default=None)


class MemoryResolution(SanitizedModel):
    """Outcome for a remembered past mistake probed during this interview."""

    memory_id: OptionalText = Field(default=None)
    topic: CleanText = Field(min_length=1, max_length=160)
    resolved: bool
    evidence_note: CleanText = Field(min_length=1, max_length=280)


class InterviewReportData(SanitizedModel):
    """Strict, validated post-interview evaluation report stored in ``interview_reports``."""

    overall_score: int = Field(ge=0, le=100)
    verdict: ReportVerdict
    executive_summary: CleanText = Field(min_length=1)
    rubric: RubricScores
    strengths: CleanStringList = Field(default_factory=list)
    improvements: CleanStringList = Field(default_factory=list)
    topics: list[TopicEvaluation] = Field(default_factory=list)
    total_nudges: int = Field(default=0, ge=0)
    total_stuck: int = Field(default=0, ge=0)
    next_round_focus: CleanStringList = Field(default_factory=list)
    extracted_memories: list[MemoryFinding] = Field(default_factory=list)
    memory_resolutions: list[MemoryResolution] = Field(default_factory=list)
    debrief_segments: CleanStringList = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Lenient LLM draft schemas (parsed from sarvam-105b before deterministic normalization)
# ---------------------------------------------------------------------------


class RubricScoresDraft(SanitizedModel):
    """Lenient rubric scores parsed from ``sarvam-105b`` output."""

    technical_depth: LenientInt = None
    problem_solving: LenientInt = None
    communication: LenientInt = None
    system_design: LenientInt = None


class EvidenceMomentDraft(SanitizedModel):
    """Lenient evidence citation referencing a numbered transcript turn."""

    turn_index: LenientInt = None
    quote: OptionalText = None
    note: OptionalText = None


class TopicEvaluationDraft(SanitizedModel):
    """Lenient per-topic evaluation draft returned by ``sarvam-105b``."""

    topic_id: OptionalText = None
    title: OptionalText = None
    score: LenientInt = None
    nudge_count: LenientInt = None
    stuck_count: LenientInt = None
    covered: LenientBool = None
    what_went_well: CleanStringList = Field(default_factory=list)
    gaps: CleanStringList = Field(default_factory=list)
    ideal_answer: OptionalText = None
    evidence: Annotated[
        list[EvidenceMomentDraft],
        BeforeValidator(none_to_empty_list),
    ] = Field(default_factory=list)


class MemoryFindingDraft(SanitizedModel):
    """Lenient technical gap draft parsed from the evaluator LLM."""

    topic: OptionalText = None
    past_mistake: OptionalText = None
    expected_mastery: OptionalText = None
    topic_id: OptionalText = None


class MemoryResolutionDraft(SanitizedModel):
    """Lenient memory resolution assessment parsed from the evaluator LLM."""

    memory_id: OptionalText = None
    topic: OptionalText = None
    resolved: LenientBool = None
    evidence_note: OptionalText = None


class InterviewReportDraft(SanitizedModel):
    """Lenient draft output produced by ``sarvam-105b`` before strict normalization."""

    overall_score: LenientInt = None
    verdict: OptionalText = None
    executive_summary: OptionalText = None
    rubric: Annotated[
        RubricScoresDraft,
        BeforeValidator(none_to_empty_dict),
    ] = Field(default_factory=RubricScoresDraft)
    strengths: CleanStringList = Field(default_factory=list)
    improvements: CleanStringList = Field(default_factory=list)
    topics: Annotated[
        list[TopicEvaluationDraft],
        BeforeValidator(none_to_empty_list),
    ] = Field(default_factory=list)
    next_round_focus: CleanStringList = Field(default_factory=list)
    extracted_memories: Annotated[
        list[MemoryFindingDraft],
        BeforeValidator(none_to_empty_list),
    ] = Field(default_factory=list)
    memory_resolutions: Annotated[
        list[MemoryResolutionDraft],
        BeforeValidator(none_to_empty_list),
    ] = Field(default_factory=list)
    debrief_segments: LenientDebriefSegments = Field(default_factory=list)

    def has_usable_content(self) -> bool:
        """Return True only when the LLM populated evaluation fields (not an empty stub)."""
        has_summary = bool(self.executive_summary and len(self.executive_summary.strip()) >= 20)
        has_topic_detail = any(
            bool(t.ideal_answer and t.ideal_answer.strip())
            or bool(t.what_went_well)
            or bool(t.gaps)
            or bool(t.evidence)
            for t in self.topics
        )
        return self.overall_score is not None and has_summary and has_topic_detail
