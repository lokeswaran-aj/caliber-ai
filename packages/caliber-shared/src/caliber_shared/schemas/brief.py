"""Interview brief schemas shared between the API planner and the LiveKit voice agent."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Annotated, Literal
from urllib.parse import urlencode

from pydantic import BeforeValidator, Field, StringConstraints, model_validator

from caliber_shared.schemas.common import (
    CleanStringList,
    OptionalText,
    SanitizedModel,
    none_to_empty_list,
    strip_unsafe_text,
)

TopicCategory = Literal["resume_deep_dive", "jd_technical", "memory_probe"]
Keyterm = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]

MAX_STT_KEYTERMS = 50
MAX_STT_KEYTERM_CHARS = 64
MAX_STT_KEYTERMS_ENCODED_BYTES = 7800

_KEYTERM_SPLIT_RE = re.compile(r"[,;\r\n\t()]+")
_WHITESPACE_RE = re.compile(r"\s+")


def sanitize_stt_keyterms(
    raw_terms: Iterable[str],
    *,
    max_terms: int = MAX_STT_KEYTERMS,
    max_chars: int = MAX_STT_KEYTERM_CHARS,
    max_encoded_bytes: int = MAX_STT_KEYTERMS_ENCODED_BYTES,
) -> list[str]:
    """Normalize keyterms to Sarvam ``saaras:v4`` STT realtime limits.

    Sarvam rejects any keyterm containing commas or semicolons as a fatal HTTP 400 error,
    caps lists at 50 distinct items of <=64 chars, and rejects WebSocket handshakes when
    the URL-encoded ``keyterms`` query parameter exceeds ~8 KB.
    """
    result: list[str] = []
    seen_lower: set[str] = set()

    for raw in raw_terms:
        if not isinstance(raw, str):
            continue
        cleaned = strip_unsafe_text(raw)
        for chunk in _KEYTERM_SPLIT_RE.split(cleaned):
            term = _WHITESPACE_RE.sub(" ", chunk).strip(" \t\r\n•")
            if not term or len(term) > max_chars:
                continue
            lowered = term.lower()
            if lowered in seen_lower:
                continue
            candidate_list = [*result, term]
            if len(urlencode({"keyterms": json.dumps(candidate_list)})) > max_encoded_bytes:
                continue
            seen_lower.add(lowered)
            result.append(term)
            if len(result) >= max_terms:
                return result

    return result


class InterviewTopic(SanitizedModel):
    """One focused technical topic the interviewer probes before calling advance_topic."""

    id: str = Field(min_length=1)
    category: TopicCategory
    title: str = Field(min_length=1)
    opening_question: str = Field(min_length=1)
    key_concepts_to_probe: list[str] = Field(min_length=1)
    nudge_hints: list[str] = Field(min_length=1)
    target_minutes: int = Field(default=4, ge=1, le=20)
    memory_id: OptionalText = Field(default=None)


class MemoryProbe(SanitizedModel):
    """A past mistake remembered from an earlier mock round to re-test today."""

    memory_id: OptionalText = Field(default=None)
    topic: str = Field(min_length=1)
    past_mistake: str = Field(min_length=1)
    expected_mastery: str = Field(min_length=1)


class InterviewBrief(SanitizedModel):
    """Strict structured context loaded before the voice session starts."""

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


def _coerce_optional_minutes(value: object) -> int | None:
    """Coerce int, float, or numeric string to an int; return None for blank/invalid values."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value)
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            return round(float(cleaned))
        except ValueError:
            return None
    return None


OptionalMinutes = Annotated[int | None, BeforeValidator(_coerce_optional_minutes)]


class InterviewTopicDraft(SanitizedModel):
    """Lenient LLM-generated topic draft before deterministic planner normalization."""

    id: OptionalText = Field(
        default=None,
        description="Short kebab-case topic identifier (e.g., resume-distributed-cache).",
    )
    category: OptionalText = Field(
        default="jd_technical",
        description="Topic category: resume_deep_dive or jd_technical.",
    )
    title: OptionalText = Field(
        default=None,
        description="Concise technical topic title (3-8 words).",
    )
    opening_question: OptionalText = Field(
        default=None,
        description="Direct, natural spoken opening question grounded in the resume or JD.",
    )
    key_concepts_to_probe: CleanStringList = Field(
        default_factory=list,
        description="Specific technical concepts and trade-offs to probe during this topic.",
    )
    nudge_hints: CleanStringList = Field(
        default_factory=list,
        description="Follow-up nudge questions if the candidate gets stuck or stays high-level.",
    )
    target_minutes: OptionalMinutes = Field(
        default=4,
        description="Suggested minutes to spend on this topic.",
    )
    memory_id: OptionalText = Field(
        default=None,
        description=(
            "Exact memory_id from <past_mistakes> when category is 'memory_probe', else null."
        ),
    )


class InterviewPlanDraft(SanitizedModel):
    """Lenient LLM output schema converted into a strict InterviewBrief in Python."""

    role_title: OptionalText = Field(
        default=None,
        description="Target role title for the interview.",
    )
    company_context: OptionalText = Field(
        default=None,
        description="1-2 sentence summary of the hiring company and engineering environment.",
    )
    candidate_summary: OptionalText = Field(
        default=None,
        description="1-2 sentence summary of the candidate's relevant background and strengths.",
    )
    keyterms: CleanStringList = Field(
        default_factory=list,
        description=(
            "Individual technical terms, frameworks, libraries, and acronyms likely to be "
            "spoken during the interview (used to prime speech recognition; one term per "
            "array item with no commas or semicolons)."
        ),
    )
    topics: Annotated[list[InterviewTopicDraft], BeforeValidator(none_to_empty_list)] = Field(
        default_factory=list,
        description="Ordered list of focused technical interview topics.",
    )

    def has_usable_content(self) -> bool:
        """Return True if at least one topic has both a non-empty title and opening question."""
        return any(bool(topic.title and topic.opening_question) for topic in self.topics)
