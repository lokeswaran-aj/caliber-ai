"""Domain services for PDF/URL intake, Sarvam extraction, Firecrawl scraping, and planning."""

from caliber_api.services.debrief_tts import (
    DEFAULT_DEBRIEF_MODEL,
    DEFAULT_DEBRIEF_SPEAKER,
    DebriefScriptRejectedError,
    DebriefSynthesizer,
    SynthesizedDebrief,
    build_debrief_gcs_key,
    build_fallback_debrief_segments,
    build_score_verdict_opener,
    concatenate_wav_chunks,
    normalize_debrief_segments,
    resolve_debrief_segments,
    sanitize_debrief_segment,
)
from caliber_api.services.demo_presets import (
    DemoPresetDefinition,
    get_demo_preset,
    list_demo_presets,
)
from caliber_api.services.errors import (
    ExtractionError,
    NonRetryableExtractionError,
    TransientExtractionError,
)
from caliber_api.services.evaluator import (
    EventRecord,
    TurnRecord,
    check_evaluation_eligibility,
    evaluate_interview_transcript,
    normalize_report_draft,
)
from caliber_api.services.firecrawl_client import FirecrawlScraper
from caliber_api.services.livekit_service import (
    LiveKitService,
    LiveKitServiceDep,
    LiveKitUnavailableError,
    get_livekit_service,
)
from caliber_api.services.memory_service import (
    MemorySyncSummary,
    are_topics_similar,
    load_active_memory_probes,
    normalize_memory_topic,
    sync_memories_from_report,
)
from caliber_api.services.pdf_intake import (
    ValidatedPdfUpload,
    build_document_gcs_key,
    sanitize_filename,
    validate_pdf_upload,
)
from caliber_api.services.planner import generate_interview_brief, normalize_plan_draft_to_brief
from caliber_api.services.sarvam_extract import SarvamExtractor
from caliber_api.services.url_validation import LINKEDIN_ERROR_MESSAGE, validate_jd_url

__all__ = [
    "DEFAULT_DEBRIEF_MODEL",
    "DEFAULT_DEBRIEF_SPEAKER",
    "DebriefScriptRejectedError",
    "DebriefSynthesizer",
    "DemoPresetDefinition",
    "EventRecord",
    "ExtractionError",
    "FirecrawlScraper",
    "LINKEDIN_ERROR_MESSAGE",
    "LiveKitService",
    "LiveKitServiceDep",
    "LiveKitUnavailableError",
    "MemorySyncSummary",
    "NonRetryableExtractionError",
    "SarvamExtractor",
    "SynthesizedDebrief",
    "TransientExtractionError",
    "TurnRecord",
    "ValidatedPdfUpload",
    "are_topics_similar",
    "build_debrief_gcs_key",
    "build_document_gcs_key",
    "build_fallback_debrief_segments",
    "build_score_verdict_opener",
    "check_evaluation_eligibility",
    "concatenate_wav_chunks",
    "evaluate_interview_transcript",
    "generate_interview_brief",
    "get_demo_preset",
    "get_livekit_service",
    "list_demo_presets",
    "load_active_memory_probes",
    "normalize_debrief_segments",
    "normalize_memory_topic",
    "normalize_plan_draft_to_brief",
    "normalize_report_draft",
    "resolve_debrief_segments",
    "sanitize_debrief_segment",
    "sanitize_filename",
    "sync_memories_from_report",
    "validate_jd_url",
    "validate_pdf_upload",
]
