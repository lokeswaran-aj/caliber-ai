"""Shared Pydantic v2 schemas for resumes, job descriptions, and interview briefs."""

from caliber_shared.schemas.brief import (
    InterviewBrief,
    InterviewPlanDraft,
    InterviewTopic,
    InterviewTopicDraft,
    Keyterm,
    MemoryProbe,
    TopicCategory,
    sanitize_stt_keyterms,
)
from caliber_shared.schemas.common import (
    CleanStringList,
    CleanText,
    OptionalText,
    SanitizedModel,
    none_to_empty_dict,
    none_to_empty_list,
    strip_unsafe_text,
)
from caliber_shared.schemas.doc_ai import pydantic_to_doc_ai_schema
from caliber_shared.schemas.job_description import ExtractedJobDescription
from caliber_shared.schemas.resume import (
    ExtractedResume,
    ResumeBasics,
    ResumeEducation,
    ResumeExperience,
    ResumeProject,
    ResumeSkillGroup,
)

__all__ = [
    "CleanStringList",
    "CleanText",
    "ExtractedJobDescription",
    "ExtractedResume",
    "InterviewBrief",
    "InterviewPlanDraft",
    "InterviewTopic",
    "InterviewTopicDraft",
    "Keyterm",
    "MemoryProbe",
    "OptionalText",
    "ResumeBasics",
    "ResumeEducation",
    "ResumeExperience",
    "ResumeProject",
    "ResumeSkillGroup",
    "SanitizedModel",
    "TopicCategory",
    "none_to_empty_dict",
    "none_to_empty_list",
    "pydantic_to_doc_ai_schema",
    "sanitize_stt_keyterms",
    "strip_unsafe_text",
]
