"""Structured job description schema shared across URL, PDF, and text intake modes."""

from __future__ import annotations

from pydantic import Field

from caliber_shared.schemas.common import CleanStringList, OptionalText, SanitizedModel


class ExtractedJobDescription(SanitizedModel):
    """Structured job description extracted via Sarvam Document AI or sarvam-105b."""

    role_title: OptionalText = Field(
        default=None,
        description="Job title or role name (e.g., Full-Stack Software Engineer).",
    )
    company_name: OptionalText = Field(
        default=None,
        description="Hiring company or organization name if stated.",
    )
    company_summary: OptionalText = Field(
        default=None,
        description="Short description of the company, team, or product mission.",
    )
    location: OptionalText = Field(
        default=None,
        description="Work location or remote/hybrid policy if stated.",
    )
    experience_level: OptionalText = Field(
        default=None,
        description="Seniority or years of experience requested (e.g., 2-5 years, Senior).",
    )
    employment_type: OptionalText = Field(
        default=None,
        description="Employment type such as Full-time, Internship, or Contract if stated.",
    )
    role_summary: OptionalText = Field(
        default=None,
        description="Concise summary of the role and what the engineer will own.",
    )
    responsibilities: CleanStringList = Field(
        default_factory=list,
        description="Key day-to-day responsibilities and ownership areas.",
    )
    required_skills: CleanStringList = Field(
        default_factory=list,
        description="Required technical skills, languages, frameworks, and qualifications.",
    )
    preferred_skills: CleanStringList = Field(
        default_factory=list,
        description="Nice-to-have or preferred qualifications and skills.",
    )
    tech_stack: CleanStringList = Field(
        default_factory=list,
        description="Specific technologies, databases, cloud tools, or AI frameworks mentioned.",
    )
    interview_focus_areas: CleanStringList = Field(
        default_factory=list,
        description="Core technical domains and engineering topics important to evaluate.",
    )

    def has_usable_content(self) -> bool:
        """Return True when extraction captured real JD signal (not an error or stub page)."""
        if self.responsibilities or self.required_skills or self.tech_stack:
            return True
        return bool(
            self.role_title
            and (
                (self.role_summary and len(self.role_summary) >= 20)
                or self.preferred_skills
                or self.interview_focus_areas
            )
        )
