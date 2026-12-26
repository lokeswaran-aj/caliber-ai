"""Offline unit tests for Module 3 intake, extraction, scraping, planning, and demo services."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from firecrawl.v2.utils.error_handler import (
    RateLimitError,
    RequestTimeoutError,
    WebsiteNotSupportedError,
)
from sarvamai.core.api_error import ApiError as SarvamApiError

from caliber_api.errors import APIError
from caliber_api.services import (
    LINKEDIN_ERROR_MESSAGE,
    FirecrawlScraper,
    NonRetryableExtractionError,
    SarvamExtractor,
    TransientExtractionError,
    build_document_gcs_key,
    generate_interview_brief,
    get_demo_preset,
    list_demo_presets,
    normalize_plan_draft_to_brief,
    sanitize_filename,
    validate_jd_url,
    validate_pdf_upload,
)
from caliber_api.services.firecrawl_client import MAX_SCRAPED_JD_CHARS
from caliber_api.services.sarvam_extract import (
    JD_DOC_AI_INSTRUCTIONS,
    JD_TEXT_SYSTEM_PROMPT,
    RESUME_DOC_AI_INSTRUCTIONS,
)
from caliber_shared.schemas import (
    ExtractedJobDescription,
    ExtractedResume,
    InterviewPlanDraft,
    InterviewTopicDraft,
    ResumeBasics,
    ResumeExperience,
)

# ---------------------------------------------------------------------------
# PDF intake & filename sanitization
# ---------------------------------------------------------------------------


def test_validate_pdf_upload_accepts_valid_pdf_and_sanitizes_filename() -> None:
    pdf_bytes = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\n%%EOF"
    validated = validate_pdf_upload(
        filename="..\\..\\Users\\demo\\Aarav\x00  Resume.pdf",
        content_type="application/pdf; charset=binary",
        data=pdf_bytes,
    )
    assert validated.filename == "Aarav Resume.pdf"
    assert "/" not in validated.filename
    assert "\\" not in validated.filename
    assert "\x00" not in validated.filename
    assert validated.size_bytes == len(pdf_bytes)
    assert validated.content_type == "application/pdf"

    # Real NUL byte + excessive filename length must be sanitized and capped at 255 chars.
    long_name = "a" * 300 + "\x00.pdf"
    safe = sanitize_filename(long_name)
    assert len(safe) == 255
    assert safe.endswith(".pdf")
    assert "\x00" not in safe


def test_validate_pdf_upload_rejects_empty_oversize_wrong_type_and_bad_magic() -> None:
    with pytest.raises(APIError) as empty_exc:
        validate_pdf_upload(filename="r.pdf", content_type="application/pdf", data=b"")
    assert empty_exc.value.status_code == 422

    with pytest.raises(APIError) as oversize_exc:
        validate_pdf_upload(
            filename="big.pdf",
            content_type="application/pdf",
            data=b"%PDF-" + b"x" * 100,
            max_bytes=50,
        )
    assert oversize_exc.value.status_code == 413
    assert oversize_exc.value.code == "PAYLOAD_TOO_LARGE"

    with pytest.raises(APIError) as ext_exc:
        validate_pdf_upload(
            filename="resume.docx", content_type="application/pdf", data=b"%PDF-1.4"
        )
    assert ext_exc.value.status_code == 422

    with pytest.raises(APIError) as mime_exc:
        validate_pdf_upload(filename="resume.pdf", content_type="image/png", data=b"%PDF-1.4")
    assert mime_exc.value.status_code == 422

    with pytest.raises(APIError) as magic_exc:
        validate_pdf_upload(
            filename="fake.pdf",
            content_type="application/pdf",
            data=b"<html>not a pdf</html>",
        )
    assert magic_exc.value.status_code == 422


def test_build_document_gcs_key_is_deterministic_and_safe() -> None:
    doc_id = uuid4()
    assert build_document_gcs_key("resumes", "user-123", doc_id) == f"resumes/user-123/{doc_id}.pdf"
    assert (
        build_document_gcs_key("job-descriptions", "user/123", doc_id)
        == f"job-descriptions/user_123/{doc_id}.pdf"
    )


# ---------------------------------------------------------------------------
# JD URL validation (LinkedIn + SSRF host protection)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://jobs.ashbyhq.com/linear/abc-123",
        "https://boards.greenhouse.io/stripe/jobs/42",
        "https://jobs.lever.co/example/role-id",
        "http://careers.sarvam.ai/roles/fullstack",
    ],
)
def test_validate_jd_url_accepts_public_job_boards(url: str) -> None:
    assert validate_jd_url(f"  {url}  ") == url


@pytest.mark.parametrize(
    "linkedin_url",
    [
        "https://www.linkedin.com/jobs/view/1234567890/",
        "https://linkedin.com/jobs/collections/recommended/",
        "https://in.linkedin.com./jobs/view/999",
        "https://LINKEDIN.COM./jobs/view/1",
        "https://lnkd.in/d9xYzAbC",
        "https://www.lnkd.in./abc",
    ],
)
def test_validate_jd_url_rejects_linkedin_variants_with_exact_api_error(
    linkedin_url: str,
) -> None:
    with pytest.raises(APIError) as exc_info:
        validate_jd_url(linkedin_url)
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "UNSUPPORTED_URL"
    assert exc_info.value.message == LINKEDIN_ERROR_MESSAGE


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "not-a-url",
        "ftp://example.com/job.pdf",
        "javascript:alert(1)",
        "http://localhost:8000/health",
        "http://redis:6379/",
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/secret",
        "http://metadata.google.internal/computeMetadata/v1/",
        "https://[foo",
        "https://example.com/" + "a" * 2050,
    ],
)
def test_validate_jd_url_rejects_invalid_and_ssrf_hosts(bad_url: str) -> None:
    with pytest.raises(APIError) as exc_info:
        validate_jd_url(bad_url)
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "INVALID_URL"


# ---------------------------------------------------------------------------
# SarvamExtractor (Doc AI PDF extraction + sarvam-105b text extraction)
# ---------------------------------------------------------------------------


def _make_mock_sarvam_client() -> MagicMock:
    client = MagicMock()
    client.doc_ai = MagicMock()
    client.doc_ai.extract = AsyncMock()
    client.doc_ai.get_status = AsyncMock()
    client.doc_ai.get_results = AsyncMock()
    client.chat = MagicMock()
    client.chat.completions_v2 = AsyncMock()
    return client


async def test_sarvam_extract_pdf_to_resume_and_jd_models() -> None:
    client = _make_mock_sarvam_client()
    client.doc_ai.extract.return_value = SimpleNamespace(job_id="job-1", status="queued")
    client.doc_ai.get_status.side_effect = [
        SimpleNamespace(status="processing", error=None),
        SimpleNamespace(status="completed", error=None),
    ]
    client.doc_ai.get_results.return_value = SimpleNamespace(
        result={
            "basics": {"full_name": "Priya Nair", "email": None},
            "experience": [
                {
                    "company": "Acme",
                    "role": "Backend Engineer",
                    "highlights": ["Built async ARQ workers."],
                }
            ],
            "projects": None,
            "education": None,
            "skills": None,
            "achievements": None,
        }
    )

    extractor = SarvamExtractor(client, poll_interval_sec=0.0, max_poll_attempts=5)
    resume = await extractor.extract_pdf_to_model(
        pdf_bytes=b"%PDF-1.4\n...",
        filename="priya.pdf",
        model_cls=ExtractedResume,
        instructions=RESUME_DOC_AI_INSTRUCTIONS,
        idempotency_key="resume-1",
    )
    assert resume.basics.full_name == "Priya Nair"
    assert resume.experience[0].company == "Acme"
    assert resume.projects == []

    extract_kwargs = client.doc_ai.extract.call_args.kwargs
    assert extract_kwargs["language"] == "en-IN"
    assert extract_kwargs["mode"] == "basic"
    assert extract_kwargs["idempotency_key"] == "resume-1"
    parsed_schema = json.loads(extract_kwargs["schema"])
    assert "$defs" not in parsed_schema
    assert "title" not in parsed_schema

    # Reuse the exact same generic method for JD PDFs.
    client.doc_ai.extract.return_value = SimpleNamespace(job_id="job-2", status="queued")
    client.doc_ai.get_status.side_effect = [
        SimpleNamespace(status="partially_completed", error=None),
    ]
    client.doc_ai.get_results.return_value = SimpleNamespace(
        result={
            "role_title": "Backend Engineer",
            "company_name": "FinTech Corp",
            "required_skills": ["Python", "PostgreSQL"],
            "responsibilities": None,
        }
    )

    jd = await extractor.extract_pdf_to_model(
        pdf_bytes=b"%PDF-1.4\n...",
        filename="jd.pdf",
        model_cls=ExtractedJobDescription,
        instructions=JD_DOC_AI_INSTRUCTIONS,
        idempotency_key="jd-2",
    )
    assert jd.role_title == "Backend Engineer"
    assert jd.required_skills == ["Python", "PostgreSQL"]


async def test_sarvam_extract_pdf_handles_unusable_and_error_classification() -> None:
    client = _make_mock_sarvam_client()
    extractor = SarvamExtractor(client, poll_interval_sec=0.0, max_poll_attempts=3)

    # Unusable (blank/invoice) PDF fails non-retryably even if Doc AI says partially_completed.
    client.doc_ai.extract.return_value = SimpleNamespace(job_id="job-empty", status="queued")
    client.doc_ai.get_status.return_value = SimpleNamespace(
        status="partially_completed", error=None
    )
    client.doc_ai.get_results.return_value = SimpleNamespace(
        result={"basics": {"full_name": "Invoice #123"}, "experience": None}
    )
    with pytest.raises(NonRetryableExtractionError):
        await extractor.extract_pdf_to_model(
            pdf_bytes=b"%PDF-1.4",
            filename="invoice.pdf",
            model_cls=ExtractedResume,
            instructions=RESUME_DOC_AI_INSTRUCTIONS,
            idempotency_key="inv-1",
        )

    # 429 from Sarvam maps to TransientExtractionError (retryable).
    client.doc_ai.extract.side_effect = SarvamApiError(status_code=429, body="rate limit")
    with pytest.raises(TransientExtractionError):
        await extractor.extract_pdf_to_model(
            pdf_bytes=b"%PDF-1.4",
            filename="r.pdf",
            model_cls=ExtractedResume,
            instructions=RESUME_DOC_AI_INSTRUCTIONS,
            idempotency_key="r-429",
        )

    # 400 from Sarvam maps to NonRetryableExtractionError.
    client.doc_ai.extract.side_effect = SarvamApiError(status_code=400, body="bad pdf")
    with pytest.raises(NonRetryableExtractionError):
        await extractor.extract_pdf_to_model(
            pdf_bytes=b"%PDF-1.4",
            filename="r.pdf",
            model_cls=ExtractedResume,
            instructions=RESUME_DOC_AI_INSTRUCTIONS,
            idempotency_key="r-400",
        )

    # 401/403 maps to configuration error (never blaming the user's PDF).
    client.doc_ai.extract.side_effect = SarvamApiError(status_code=403, body="invalid api key")
    with pytest.raises(NonRetryableExtractionError) as auth_exc:
        await extractor.extract_pdf_to_model(
            pdf_bytes=b"%PDF-1.4",
            filename="r.pdf",
            model_cls=ExtractedResume,
            instructions=RESUME_DOC_AI_INSTRUCTIONS,
            idempotency_key="r-403",
        )
    assert "misconfigured" in auth_exc.value.user_message.lower()
    assert "403" in auth_exc.value.detail

    # 'rejected' Doc AI status terminates immediately without polling again.
    client.doc_ai.extract.side_effect = None
    client.doc_ai.extract.return_value = SimpleNamespace(job_id="job-rej", status="queued")
    client.doc_ai.get_status.reset_mock()
    client.doc_ai.get_status.return_value = SimpleNamespace(
        status="rejected", error="Password-protected PDF"
    )
    with pytest.raises(NonRetryableExtractionError) as rej_exc:
        await extractor.extract_pdf_to_model(
            pdf_bytes=b"%PDF-1.4",
            filename="locked.pdf",
            model_cls=ExtractedResume,
            instructions=RESUME_DOC_AI_INSTRUCTIONS,
            idempotency_key="r-rej",
        )
    assert client.doc_ai.get_status.call_count == 1
    assert "rejected" in rej_exc.value.detail

    # Words like 'generate' or 'template' must NOT false-match transient retry hints.
    client.doc_ai.get_status.return_value = SimpleNamespace(
        status="failed", error="Could not generate output from this template"
    )
    with pytest.raises(NonRetryableExtractionError):
        await extractor.extract_pdf_to_model(
            pdf_bytes=b"%PDF-1.4",
            filename="r.pdf",
            model_cls=ExtractedResume,
            instructions=RESUME_DOC_AI_INSTRUCTIONS,
            idempotency_key="r-word-boundary",
        )

    # True transient Doc AI job failure sets bump_idempotency_key=True.
    client.doc_ai.get_status.return_value = SimpleNamespace(
        status="failed", error="Upstream rate limit exceeded"
    )
    with pytest.raises(TransientExtractionError) as transient_job_exc:
        await extractor.extract_pdf_to_model(
            pdf_bytes=b"%PDF-1.4",
            filename="r.pdf",
            model_cls=ExtractedResume,
            instructions=RESUME_DOC_AI_INSTRUCTIONS,
            idempotency_key="r-transient-job",
        )
    assert transient_job_exc.value.bump_idempotency_key is True


async def test_sarvam_extract_text_repair_retry_and_truncation_guard() -> None:
    client = _make_mock_sarvam_client()
    extractor = SarvamExtractor(client)

    # Attempt 1 returns invalid JSON; repair attempt 2 returns fenced valid JSON.
    bad_choice = SimpleNamespace(
        finish_reason="stop",
        message=SimpleNamespace(content='{"role_title": "SWE", "required_skills": 12345}'),
    )
    good_payload = {
        "role_title": "Full-Stack Engineer",
        "company_name": "Linear",
        "required_skills": ["TypeScript", "PostgreSQL"],
    }
    good_choice = SimpleNamespace(
        finish_reason="stop",
        message=SimpleNamespace(content=f"```json\n{json.dumps(good_payload)}\n```"),
    )
    client.chat.completions_v2.side_effect = [
        SimpleNamespace(choices=[bad_choice]),
        SimpleNamespace(choices=[good_choice]),
    ]

    jd = await extractor.extract_text_to_model(
        text="We are hiring a Full-Stack Engineer skilled in TypeScript and PostgreSQL.",
        model_cls=ExtractedJobDescription,
        system_prompt=JD_TEXT_SYSTEM_PROMPT,
        input_tag="job_description",
    )
    assert jd.role_title == "Full-Stack Engineer"
    assert client.chat.completions_v2.call_count == 2
    first_call_kwargs = client.chat.completions_v2.call_args_list[0].kwargs
    assert first_call_kwargs["model"] == "sarvam-105b"
    assert first_call_kwargs["max_tokens"] == 4096
    assert first_call_kwargs["reasoning_effort"] == "low"
    assert first_call_kwargs["response_format"] == {"type": "json_object"}
    assert "<job_description>" in first_call_kwargs["messages"][1]["content"]

    # Truncated finish_reason="length" retries once with higher max_tokens before failing.
    client.chat.completions_v2.reset_mock()
    client.chat.completions_v2.side_effect = None
    client.chat.completions_v2.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason="length",
                message=SimpleNamespace(content='{"role_title": "Truncated'),
            )
        ]
    )
    with pytest.raises(TransientExtractionError) as trunc_exc:
        await extractor.extract_text_to_model(
            text="Some JD text",
            model_cls=ExtractedJobDescription,
            system_prompt=JD_TEXT_SYSTEM_PROMPT,
        )
    assert "truncated" in trunc_exc.value.user_message.lower()
    assert client.chat.completions_v2.call_count == 2
    assert client.chat.completions_v2.call_args_list[0].kwargs["max_tokens"] == 4096
    assert client.chat.completions_v2.call_args_list[1].kwargs["max_tokens"] == 8192

    # Template echo ('<string: ...>') triggers automatic repair retry.
    template_echo = json.dumps(
        {
            "role_title": "<string: Primary job title>",
            "company_name": "<string: Hiring company>",
            "required_skills": ["<string>"],
        }
    )
    client.chat.completions_v2.reset_mock()
    client.chat.completions_v2.side_effect = [
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(content=template_echo),
                )
            ]
        ),
        SimpleNamespace(choices=[good_choice]),
    ]
    repaired_template = await extractor.extract_text_to_model(
        text="We are hiring a Full-Stack Engineer skilled in TypeScript and PostgreSQL.",
        model_cls=ExtractedJobDescription,
        system_prompt=JD_TEXT_SYSTEM_PROMPT,
    )
    assert repaired_template.role_title == "Full-Stack Engineer"
    assert client.chat.completions_v2.call_count == 2

    # Unusable output (e.g. omitted 'topics' on InterviewPlanDraft) triggers repair retry.
    missing_topics = json.dumps(
        {
            "role_title": "Full-Stack Engineer",
            "company_context": "Builds AI tools.",
            "candidate_summary": "3 years experience.",
            "keyterms": ["FastAPI"],
        }
    )
    with_topics = json.dumps(
        {
            "role_title": "Full-Stack Engineer",
            "company_context": "Builds AI tools.",
            "candidate_summary": "3 years experience.",
            "keyterms": ["FastAPI"],
            "topics": [
                {
                    "id": "fastapi-async",
                    "category": "jd_technical",
                    "title": "Async FastAPI Services",
                    "opening_question": "How do you avoid blocking the event loop?",
                    "key_concepts_to_probe": ["async IO"],
                    "nudge_hints": ["What happens with sync DB drivers?"],
                    "target_minutes": 5,
                }
            ],
        }
    )
    client.chat.completions_v2.reset_mock()
    client.chat.completions_v2.side_effect = [
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(content=missing_topics),
                )
            ]
        ),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(content=with_topics),
                )
            ]
        ),
    ]
    repaired_plan = await extractor.extract_text_to_model(
        text="Resume + JD context",
        model_cls=InterviewPlanDraft,
        system_prompt="Generate a plan",
    )
    assert len(repaired_plan.topics) == 1
    assert client.chat.completions_v2.call_count == 2

    # Schema echo ('properties' + 'type': 'object') triggers automatic repair retry.
    schema_echo = json.dumps({"type": "object", "properties": {"role_title": {"type": "string"}}})
    client.chat.completions_v2.reset_mock()
    client.chat.completions_v2.side_effect = [
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(content=schema_echo),
                )
            ]
        ),
        SimpleNamespace(choices=[good_choice]),
    ]
    repaired = await extractor.extract_text_to_model(
        text="We are hiring a Full-Stack Engineer skilled in TypeScript and PostgreSQL.",
        model_cls=ExtractedJobDescription,
        system_prompt=JD_TEXT_SYSTEM_PROMPT,
    )
    assert repaired.role_title == "Full-Stack Engineer"
    assert client.chat.completions_v2.call_count == 2


# ---------------------------------------------------------------------------
# FirecrawlScraper
# ---------------------------------------------------------------------------


async def test_firecrawl_scraper_happy_path_and_truncation() -> None:
    fc_client = MagicMock()
    fc_client.scrape = AsyncMock(
        return_value=SimpleNamespace(
            markdown=("Senior Backend Engineer\x00 " + "FastAPI PostgreSQL " * 3000),
            metadata=SimpleNamespace(status_code=200),
        )
    )
    scraper = FirecrawlScraper(fc_client)
    markdown = await scraper.scrape_jd_markdown("https://jobs.ashbyhq.com/example/123")
    assert "\x00" not in markdown
    assert len(markdown) == MAX_SCRAPED_JD_CHARS
    fc_client.scrape.assert_awaited_once_with(
        "https://jobs.ashbyhq.com/example/123",
        formats=["markdown"],
        only_main_content=True,
    )


async def test_firecrawl_scraper_rejects_403_404_stubs_and_classifies_errors() -> None:
    fc_client = MagicMock()
    scraper = FirecrawlScraper(fc_client)

    # HTTP 403 -> non-retryable.
    fc_client.scrape = AsyncMock(
        return_value=SimpleNamespace(
            markdown="Access denied " * 50,
            metadata=SimpleNamespace(status_code=403),
        )
    )
    with pytest.raises(NonRetryableExtractionError) as err_403:
        await scraper.scrape_jd_markdown("https://example.com/job")
    assert "blocked" in err_403.value.user_message.lower()

    # HTTP 404 -> non-retryable.
    fc_client.scrape = AsyncMock(
        return_value=SimpleNamespace(
            markdown="Page not found " * 50,
            metadata=SimpleNamespace(status_code=404),
        )
    )
    with pytest.raises(NonRetryableExtractionError) as err_404:
        await scraper.scrape_jd_markdown("https://example.com/missing")
    assert "404" in err_404.value.user_message

    # Short bot stub (< 200 chars) on HTTP 200 -> non-retryable.
    fc_client.scrape = AsyncMock(
        return_value=SimpleNamespace(
            markdown="Please enable JavaScript to continue.",
            metadata=SimpleNamespace(status_code=200),
        )
    )
    with pytest.raises(NonRetryableExtractionError) as err_stub:
        await scraper.scrape_jd_markdown("https://indeed.com/job/1")
    assert "copy-paste" in err_stub.value.user_message.lower()

    # HTTP 503 -> transient.
    fc_client.scrape = AsyncMock(
        return_value=SimpleNamespace(
            markdown="",
            metadata=SimpleNamespace(status_code=503),
        )
    )
    with pytest.raises(TransientExtractionError):
        await scraper.scrape_jd_markdown("https://example.com/job")

    # WebsiteNotSupportedError -> non-retryable.
    fc_client.scrape = AsyncMock(side_effect=WebsiteNotSupportedError("unsupported"))
    with pytest.raises(NonRetryableExtractionError):
        await scraper.scrape_jd_markdown("https://example.com/job")

    # RateLimitError / RequestTimeoutError -> transient.
    fc_client.scrape = AsyncMock(side_effect=RateLimitError("429"))
    with pytest.raises(TransientExtractionError):
        await scraper.scrape_jd_markdown("https://example.com/job")

    fc_client.scrape = AsyncMock(side_effect=RequestTimeoutError("timeout"))
    with pytest.raises(TransientExtractionError):
        await scraper.scrape_jd_markdown("https://example.com/job")


# ---------------------------------------------------------------------------
# Two-step planner normalization & generation
# ---------------------------------------------------------------------------


def test_normalize_plan_draft_sanitizes_keyterms_topic_ids_and_minutes() -> None:
    interview_id = uuid4()
    resume = ExtractedResume(
        basics=ResumeBasics(full_name=None),
        experience=[ResumeExperience(company="Acme", role="SWE", highlights=["Built Redis cache"])],
    )
    jd = ExtractedJobDescription(
        role_title="Senior Backend Engineer",
        tech_stack=["FastAPI", "PostgreSQL", "Redis"],
    )
    draft = InterviewPlanDraft(
        role_title=None,
        company_context="High-scale payments platform.",
        candidate_summary="Backend engineer with distributed systems experience.",
        keyterms=[
            "x" * 70,  # exceeds 64 chars -> dropped
            "FastAPI",
            "fastapi",  # case-insensitive duplicate -> dropped
            "PostgreSQL",
            *[f"term-{i}" for i in range(60)],  # > 50 total -> capped at 50
        ],
        topics=[
            InterviewTopicDraft(
                id="Redis Cache",
                category="resume_deep_dive",
                title="Redis Caching",
                opening_question="Walk me through your Redis cache design.",
                key_concepts_to_probe=["eviction", "stampede"],
                nudge_hints=["What happens when a hot key expires?"],
                target_minutes=12,
            ),
            InterviewTopicDraft(
                id="Redis Cache",  # colliding ID -> gets -2 suffix
                category="memory_probe",  # coerced to jd_technical in Module 3
                title="PostgreSQL Indexing",
                opening_question="How do composite indexes work?",
                key_concepts_to_probe=["B-tree", "selectivity"],
                nudge_hints=["Why does column order matter?"],
                target_minutes=12,
            ),
            InterviewTopicDraft(
                id=None,  # missing ID -> slugified from title
                category="jd_technical",
                title="Async Queue Retries!",
                opening_question="How do you handle duplicate job runs?",
                key_concepts_to_probe=["idempotency"],
                nudge_hints=["What if a worker dies mid-job?"],
                target_minutes=12,
            ),
        ],
    )

    brief = normalize_plan_draft_to_brief(
        draft,
        interview_id=interview_id,
        resume=resume,
        job_description=jd,
        target_duration_min=20,
    )
    assert brief.brief_id == str(interview_id)
    assert brief.candidate_name == "Candidate"
    assert brief.role_title == "Senior Backend Engineer"
    assert brief.past_mistakes == []
    assert len(brief.keyterms) == 50
    assert all(1 <= len(k) <= 64 for k in brief.keyterms)
    assert brief.keyterms[0] == "FastAPI"
    assert [t.id for t in brief.topics] == ["redis-cache", "redis-cache-2", "async-queue-retries"]
    assert brief.topics[1].category == "jd_technical"
    assert sum(t.target_minutes for t in brief.topics) == 20
    assert all(1 <= t.target_minutes <= 20 for t in brief.topics)


async def test_generate_interview_brief_end_to_end_with_mocked_extractor() -> None:
    preset = get_demo_preset("fullstack_ai")
    assert preset is not None

    mock_extractor = MagicMock(spec=SarvamExtractor)
    mock_extractor.extract_text_to_model = AsyncMock(
        return_value=InterviewPlanDraft(
            role_title="Full-Stack + AI Engineer",
            company_context="Sarvam AI builds voice & chat agents.",
            candidate_summary="Full-stack engineer experienced in LiveKit and FastAPI.",
            keyterms=["LiveKit", "FastAPI", "Next.js"],
            topics=[
                InterviewTopicDraft(
                    id="voice-scaling",
                    category="resume_deep_dive",
                    title="Voice Agent Scaling",
                    opening_question="How did you isolate voice media from HTTP APIs?",
                    key_concepts_to_probe=["process isolation", "backpressure"],
                    nudge_hints=["What failed first under burst traffic?"],
                    target_minutes=5,
                ),
                InterviewTopicDraft(
                    id="async-workers",
                    category="jd_technical",
                    title="ARQ Worker Reliability",
                    opening_question="How do you avoid stuck background jobs?",
                    key_concepts_to_probe=["timeouts", "retries"],
                    nudge_hints=["What if Redis disconnects right after DB commit?"],
                    target_minutes=5,
                ),
                InterviewTopicDraft(
                    id="postgres-indexing",
                    category="jd_technical",
                    title="PostgreSQL Composite Indexes",
                    opening_question="How do you index user-scoped time-ordered queries?",
                    key_concepts_to_probe=["(user_id, created_at DESC)"],
                    nudge_hints=["Why avoid duplicate standalone user_id indexes?"],
                    target_minutes=5,
                ),
            ],
        )
    )

    resume_with_pii = preset.resume.model_copy(
        update={
            "basics": preset.resume.basics.model_copy(
                update={
                    "email": "aarav.private@example.com",
                    "phone": "+91-9876543210",
                    "location": "Mysuru",
                    "links": ["https://github.com/aarav-private"],
                }
            )
        }
    )

    interview_id = uuid4()
    brief = await generate_interview_brief(
        extractor=mock_extractor,
        interview_id=interview_id,
        resume=resume_with_pii,
        job_description=preset.job_description,
        target_duration_min=15,
    )
    assert brief.brief_id == str(interview_id)
    assert brief.candidate_name == "Aarav Sharma"
    assert sum(t.target_minutes for t in brief.topics) == 15
    assert "LiveKit" in brief.keyterms

    # Verify PII minimization & system prompt placement.
    call_kwargs = mock_extractor.extract_text_to_model.call_args.kwargs
    sent_text = call_kwargs["text"]
    sent_system = call_kwargs["system_prompt"]
    assert "15 minutes" in sent_system
    assert "2-5 word" in sent_system
    assert "never recite resume bullet points" in sent_system.lower()
    assert "aarav.private@example.com" not in sent_text
    assert "+91-9876543210" not in sent_text
    assert "Mysuru" not in sent_text
    assert "aarav-private" not in sent_text


def test_lenient_plan_draft_handles_model_quirks_and_extreme_durations() -> None:
    resume = ExtractedResume(
        basics=ResumeBasics(full_name="Meera Iyer"),
        experience=[ResumeExperience(company="Acme", role="SWE", highlights=["Built APIs"])],
    )
    jd = ExtractedJobDescription(
        role_title="Staff Engineer",
        required_skills=["Python", "PostgreSQL", "Distributed Systems"],
    )

    # 1. Missing nudge_hints, unknown category, null/float/out-of-range minutes, empty hints.
    messy_draft = InterviewPlanDraft.model_validate(
        {
            "role_title": "Staff Engineer",
            "company_context": None,
            "candidate_summary": "",
            "keyterms": ["Python", "PostgreSQL"],
            "topics": [
                {
                    "id": "topic-a",
                    "category": "behavioral",
                    "title": "Architecture Decisions",
                    "opening_question": "Walk me through a major architecture tradeoff.",
                    "key_concepts_to_probe": ["", "tradeoffs"],
                    # nudge_hints omitted intentionally
                    "target_minutes": None,
                },
                {
                    "id": "topic-b",
                    "category": "resume_deep_dive",
                    "title": "API Latency",
                    "opening_question": "How did you debug tail latency?",
                    "key_concepts_to_probe": [],
                    "nudge_hints": ["   "],
                    "target_minutes": 4.5,
                },
                {
                    "id": "topic-c",
                    "category": "jd_technical",
                    "title": "Database Scaling",
                    "opening_question": "How do you scale PostgreSQL writes?",
                    "key_concepts_to_probe": ["partitioning"],
                    "nudge_hints": ["What happens to secondary indexes?"],
                    "target_minutes": 40,
                },
            ],
        }
    )
    brief = normalize_plan_draft_to_brief(
        messy_draft,
        interview_id=uuid4(),
        resume=resume,
        job_description=jd,
        target_duration_min=20,
    )
    assert brief.topics[0].category == "jd_technical"
    assert all(len(t.nudge_hints) >= 1 for t in brief.topics)
    assert all(len(t.key_concepts_to_probe) >= 1 for t in brief.topics)
    assert sum(t.target_minutes for t in brief.topics) == 20

    # 2. 20 topics for 15-min interview -> trimmed so all topics fit within 15 minutes.
    many_topics = InterviewPlanDraft(
        topics=[
            InterviewTopicDraft(
                title=f"Topic {i}",
                opening_question=f"Explain topic {i}?",
                target_minutes=3,
            )
            for i in range(20)
        ]
    )
    short_brief = normalize_plan_draft_to_brief(
        many_topics,
        interview_id=uuid4(),
        resume=resume,
        job_description=jd,
        target_duration_min=15,
    )
    assert len(short_brief.topics) <= 15
    assert sum(t.target_minutes for t in short_brief.topics) == 15

    # 3. 1 topic for 45-min interview -> padded so max 20m/topic still sums to 45m.
    one_topic = InterviewPlanDraft(
        topics=[
            InterviewTopicDraft(
                title="Only Topic",
                opening_question="Explain your primary system?",
                target_minutes=20,
            )
        ]
    )
    long_brief = normalize_plan_draft_to_brief(
        one_topic,
        interview_id=uuid4(),
        resume=resume,
        job_description=jd,
        target_duration_min=45,
    )
    assert len(long_brief.topics) >= 3
    assert sum(t.target_minutes for t in long_brief.topics) == 45
    assert all(1 <= t.target_minutes <= 20 for t in long_brief.topics)


# ---------------------------------------------------------------------------
# Demo presets
# ---------------------------------------------------------------------------


def test_demo_presets_are_valid_and_usable() -> None:
    presets = list_demo_presets()
    assert [p.preset_id for p in presets] == ["fullstack_ai", "backend_swe"]
    for preset in presets:
        assert preset.resume.has_usable_content() is True
        assert preset.job_description.has_usable_content() is True
        assert get_demo_preset(preset.preset_id) is preset

        # Regression: Sarvam STT rejects commas/semicolons inside any keyterm item.
        brief = normalize_plan_draft_to_brief(
            InterviewPlanDraft(
                keyterms=["Sarvam AI, LiveKit; PyAV", "vLLM, Triton"],
                topics=[
                    InterviewTopicDraft(
                        id="core-architecture",
                        category="jd_technical",
                        title="Core System Architecture",
                        opening_question="Walk me through your production architecture.",
                        key_concepts_to_probe=["latency", "reliability"],
                        nudge_hints=["What breaks first under load?"],
                        target_minutes=15,
                    )
                ],
            ),
            interview_id=uuid4(),
            resume=preset.resume,
            job_description=preset.job_description,
            target_duration_min=15,
        )
        assert brief.keyterms
        assert all("," not in k and ";" not in k for k in brief.keyterms)
        assert "Sarvam AI" in brief.keyterms
        assert "LiveKit" in brief.keyterms
        assert "PyAV" in brief.keyterms
    assert get_demo_preset("does-not-exist") is None
