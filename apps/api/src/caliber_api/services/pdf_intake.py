"""Shared PDF upload validation and GCS key builder for Resume and JD flows."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal
from uuid import UUID

from caliber_api.errors import APIError
from caliber_shared.schemas.common import strip_unsafe_text

MAX_PDF_UPLOAD_BYTES_DEFAULT = 10 * 1024 * 1024
MAX_FILENAME_LENGTH = 255
PDF_MAGIC_HEADER = b"%PDF-"

_ALLOWED_PDF_MIME_TYPES: frozenset[str] = frozenset(
    {
        "",
        "application/pdf",
        "application/x-pdf",
        "application/octet-stream",
    }
)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class ValidatedPdfUpload:
    """Sanitized and verified PDF upload payload ready for GCS storage."""

    filename: str
    data: bytes
    size_bytes: int
    content_type: str = "application/pdf"


def sanitize_filename(filename: str | None, *, fallback: str = "document.pdf") -> str:
    """Strip directory paths/control characters and cap filename length at 255 chars."""
    if not filename:
        return fallback

    cleaned = strip_unsafe_text(filename)
    # Strip both POSIX and Windows directory components safely.
    cleaned = PureWindowsPath(PurePosixPath(cleaned).name).name
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip().lstrip(".")
    if not cleaned:
        return fallback

    if len(cleaned) <= MAX_FILENAME_LENGTH:
        return cleaned

    stem, dot, ext = cleaned.rpartition(".")
    if dot and ext and len(ext) <= 16:
        max_stem = MAX_FILENAME_LENGTH - len(ext) - 1
        return f"{stem[:max_stem]}.{ext}"
    return cleaned[:MAX_FILENAME_LENGTH]


def validate_pdf_upload(
    *,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    max_bytes: int = MAX_PDF_UPLOAD_BYTES_DEFAULT,
) -> ValidatedPdfUpload:
    """Validate uploaded PDF extension, MIME type, size cap, and ``%PDF-`` magic bytes."""
    if not data:
        raise APIError(
            status_code=422,
            code="INVALID_PDF",
            message="The uploaded file is empty. Please upload a valid PDF document.",
        )

    if len(data) > max_bytes:
        max_mb = max_bytes // (1024 * 1024)
        raise APIError(
            status_code=413,
            code="PAYLOAD_TOO_LARGE",
            message=f"PDF file exceeds the maximum allowed size of {max_mb} MB.",
        )

    safe_name = sanitize_filename(filename, fallback="")
    if not safe_name or not safe_name.lower().endswith(".pdf"):
        raise APIError(
            status_code=422,
            code="INVALID_PDF",
            message="Only PDF (.pdf) files are supported.",
        )

    normalized_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_mime not in _ALLOWED_PDF_MIME_TYPES:
        raise APIError(
            status_code=422,
            code="INVALID_PDF",
            message="Only PDF documents (application/pdf) are supported.",
        )

    if not data.startswith(PDF_MAGIC_HEADER):
        raise APIError(
            status_code=422,
            code="INVALID_PDF",
            message="The uploaded file does not appear to be a valid PDF document.",
        )

    return ValidatedPdfUpload(
        filename=safe_name,
        data=data,
        size_bytes=len(data),
        content_type="application/pdf",
    )


def build_document_gcs_key(
    prefix: Literal["resumes", "job-descriptions"],
    user_id: str,
    doc_id: UUID,
) -> str:
    """Build a deterministic, server-owned GCS object key for a PDF upload."""
    safe_user = user_id.strip().replace("/", "_")
    if not safe_user:
        raise ValueError("user_id must be non-empty.")
    return f"{prefix}/{safe_user}/{doc_id}.pdf"
