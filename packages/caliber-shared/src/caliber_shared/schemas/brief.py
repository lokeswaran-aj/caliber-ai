"""Interview brief schemas shared between the API planner and the LiveKit voice agent."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, StringConstraints, model_validator

from caliber_shared.schemas.common import (
    CleanStringList,
    OptionalText,
    SanitizedModel,
    none_to_empty_list,
)

TopicCategory = Literal["resume_deep_dive", "jd_technical", "memory_probe"]
Keyterm = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class InterviewTopic(SanitizedModel):
    """One focused technical topic the interviewer probes before calling advance_topic."""

    id: str = Field(min_length=1)
    category: TopicCategory
    title: str = Field(min_length=1)
    opening_question: str = Field(min_length=1)
    key_concepts_to_probe: list[str] = Field(min_length=1)
    nudge_hints: list[str] = Field(min_length=1)
    target_minutes: int = Field(default=4, ge=1, le=20)


class MemoryProbe(SanitizedModel):
    """A past mistake remembered from an earlier mock round to re-test today."""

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
            "Technical terms, frameworks, libraries, and acronyms likely to be spoken "
            "during the interview (used to prime speech recognition)."
        ),
    )
    topics: Annotated[list[InterviewTopicDraft], BeforeValidator(none_to_empty_list)] = Field(
        default_factory=list,
        description="Ordered list of focused technical interview topics.",
    )

    def has_usable_content(self) -> bool:
        """Return True if at least one topic has both a non-empty title and opening question."""
        return any(bool(topic.title and topic.opening_question) for topic in self.topics)
