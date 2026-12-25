"""Structured resume schema aligned with Sarvam Document AI extraction."""

from __future__ import annotations

from typing import Annotated

from pydantic import BeforeValidator, Field

from caliber_shared.schemas.common import (
    CleanStringList,
    OptionalText,
    SanitizedModel,
    none_to_empty_dict,
    none_to_empty_list,
)


class ResumeBasics(SanitizedModel):
    """Candidate contact details and top-level summary."""

    full_name: OptionalText = Field(default=None, description="Candidate's full name.")
    headline: OptionalText = Field(
        default=None,
        description="Short professional headline or current role title if stated.",
    )
    email: OptionalText = Field(default=None, description="Email address if present.")
    phone: OptionalText = Field(default=None, description="Phone number if present.")
    location: OptionalText = Field(
        default=None,
        description="City, state, or country if present.",
    )
    summary: OptionalText = Field(
        default=None,
        description="Professional summary or objective paragraph if present.",
    )
    links: CleanStringList = Field(
        default_factory=list,
        description="Profile URLs or handles such as GitHub, LinkedIn, or portfolio.",
    )


class ResumeExperience(SanitizedModel):
    """Single work experience entry with individual accomplishment bullets."""

    company: OptionalText = Field(default=None, description="Company or organization name.")
    role: OptionalText = Field(default=None, description="Job title or role held.")
    location: OptionalText = Field(
        default=None,
        description="Job location or Remote if stated.",
    )
    start_date: OptionalText = Field(
        default=None,
        description="Start date as written on the resume (e.g., Jan 2022).",
    )
    end_date: OptionalText = Field(
        default=None,
        description="End date as written on the resume (e.g., Present, Dec 2024).",
    )
    highlights: CleanStringList = Field(
        default_factory=list,
        description=(
            "Each individual accomplishment or responsibility bullet point under this role."
        ),
    )

    def has_content(self) -> bool:
        return bool(self.company or self.role or self.highlights)


class ResumeProject(SanitizedModel):
    """Single technical or personal project entry."""

    name: OptionalText = Field(default=None, description="Project name.")
    role_or_context: OptionalText = Field(
        default=None,
        description="Role, timeframe, hackathon, or course context if stated.",
    )
    technologies: CleanStringList = Field(
        default_factory=list,
        description="Technologies, frameworks, or languages used in this project.",
    )
    highlights: CleanStringList = Field(
        default_factory=list,
        description="Individual bullet points describing what was built and its impact.",
    )
    url: OptionalText = Field(
        default=None,
        description="Project URL or source repository link if present.",
    )

    def has_content(self) -> bool:
        return bool(self.name or self.highlights)


class ResumeEducation(SanitizedModel):
    """Single academic education entry."""

    institution: OptionalText = Field(
        default=None,
        description="University, college, or school name.",
    )
    degree: OptionalText = Field(
        default=None,
        description="Degree or program name (e.g., B.Tech in Computer Science).",
    )
    start_date: OptionalText = Field(default=None, description="Start date if stated.")
    end_date: OptionalText = Field(
        default=None,
        description="Graduation or expected end date if stated.",
    )
    gpa_or_score: OptionalText = Field(
        default=None,
        description="GPA, CGPA, or percentage if stated.",
    )
    highlights: CleanStringList = Field(
        default_factory=list,
        description="Honors, relevant coursework, or notable academic bullets.",
    )

    def has_content(self) -> bool:
        return bool(self.institution or self.degree)


class ResumeSkillGroup(SanitizedModel):
    """Logical group of technical or domain skills."""

    category: OptionalText = Field(
        default=None,
        description="Skill category name (e.g., Languages, Frameworks, Cloud & Infra).",
    )
    items: CleanStringList = Field(
        default_factory=list,
        description="Individual skills listed under this category.",
    )


class ExtractedResume(SanitizedModel):
    """Section-by-section structured resume extracted from a candidate PDF."""

    basics: Annotated[ResumeBasics, BeforeValidator(none_to_empty_dict)] = Field(
        default_factory=ResumeBasics,
        description="Candidate basic contact details and summary.",
    )
    experience: Annotated[list[ResumeExperience], BeforeValidator(none_to_empty_list)] = Field(
        default_factory=list,
        description=(
            "Work experience entries in reverse chronological order with each "
            "company, role, dates, and individual bullet points."
        ),
    )
    projects: Annotated[list[ResumeProject], BeforeValidator(none_to_empty_list)] = Field(
        default_factory=list,
        description="Technical or personal projects with technologies and bullet points.",
    )
    education: Annotated[list[ResumeEducation], BeforeValidator(none_to_empty_list)] = Field(
        default_factory=list,
        description="Academic education entries.",
    )
    skills: Annotated[list[ResumeSkillGroup], BeforeValidator(none_to_empty_list)] = Field(
        default_factory=list,
        description="Grouped technical and domain skills.",
    )
    achievements: CleanStringList = Field(
        default_factory=list,
        description="Awards, certifications, publications, hackathon wins, or honors.",
    )

    def has_usable_content(self) -> bool:
        """Return True when extraction captured real resume signal (not blank or an invoice)."""
        if any(entry.has_content() for entry in self.experience):
            return True
        if any(project.has_content() for project in self.projects):
            return True
        if any(edu.has_content() for edu in self.education):
            return True
        total_skills = sum(len(group.items) for group in self.skills)
        if total_skills >= 2:
            return True
        return bool(
            self.basics.summary
            and len(self.basics.summary) >= 20
            and (self.basics.full_name or self.achievements)
        )
