"""Job description URL validation with upfront LinkedIn and SSRF-host rejection."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from caliber_api.errors import APIError
from caliber_shared.schemas.common import strip_unsafe_text

MAX_JD_URL_LENGTH = 2048

LINKEDIN_ERROR_MESSAGE = (
    "LinkedIn job links can't be extracted automatically — please copy-paste "
    "the job description text or upload a PDF instead."
)

_BLOCKED_HOST_SUFFIXES: tuple[str, ...] = (".local", ".internal", ".localhost")


def _is_linkedin_host(host: str) -> bool:
    return (
        host == "linkedin.com"
        or host.endswith(".linkedin.com")
        or host == "lnkd.in"
        or host.endswith(".lnkd.in")
    )


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def validate_jd_url(raw_url: str) -> str:
    """Validate and normalize a JD URL, raising ``APIError(422)`` directly on rejection.

    Raises ``APIError`` directly (instead of a Pydantic validator) so the exact
    ``UNSUPPORTED_URL`` code and LinkedIn guidance reach the frontend intact.
    """
    cleaned = strip_unsafe_text(raw_url).strip()
    if not cleaned:
        raise APIError(
            status_code=422,
            code="INVALID_URL",
            message="Please enter a valid job posting URL.",
        )

    if len(cleaned) > MAX_JD_URL_LENGTH:
        raise APIError(
            status_code=422,
            code="INVALID_URL",
            message=f"Job URL must be {MAX_JD_URL_LENGTH} characters or fewer.",
        )

    try:
        parsed = urlsplit(cleaned)
        hostname = parsed.hostname
    except ValueError as exc:
        raise APIError(
            status_code=422,
            code="INVALID_URL",
            message="Please enter a valid http:// or https:// job posting URL.",
        ) from exc

    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not hostname:
        raise APIError(
            status_code=422,
            code="INVALID_URL",
            message="Please enter a valid http:// or https:// job posting URL.",
        )

    # Strip trailing DNS root dot so `linkedin.com.` cannot bypass host checks.
    host = hostname.lower().rstrip(".")

    if _is_linkedin_host(host):
        raise APIError(
            status_code=422,
            code="UNSUPPORTED_URL",
            message=LINKEDIN_ERROR_MESSAGE,
        )

    if _is_ip_literal(host) or "." not in host or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise APIError(
            status_code=422,
            code="INVALID_URL",
            message="Please enter a public website URL for the job posting.",
        )

    return cleaned
