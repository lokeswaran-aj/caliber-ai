"""Async Firecrawl client for scraping public job description URLs to clean Markdown."""

from __future__ import annotations

import httpx
from firecrawl import AsyncFirecrawl
from firecrawl.v2.utils.error_handler import (
    BadRequestError,
    DNSResolutionError,
    FirecrawlError,
    InternalServerError,
    PaymentRequiredError,
    ProviderTermsRequiredError,
    RateLimitError,
    RequestTimeoutError,
    TLSError,
    UnauthorizedError,
    WebsiteNotSupportedError,
)

from caliber_api.services.errors import (
    NonRetryableExtractionError,
    TransientExtractionError,
)
from caliber_shared.schemas.common import strip_unsafe_text

MIN_SCRAPED_JD_CHARS = 200
MAX_SCRAPED_JD_CHARS = 40_000


class FirecrawlScraper:
    """Thin async wrapper around ``AsyncFirecrawl`` with status and stub validation."""

    def __init__(self, client: AsyncFirecrawl) -> None:
        self.client = client

    async def scrape_jd_markdown(self, url: str) -> str:
        """Scrape a job posting URL to sanitized Markdown capped at 40,000 characters."""
        try:
            doc = await self.client.scrape(
                url,
                formats=["markdown"],
                only_main_content=True,
            )
        except WebsiteNotSupportedError as exc:
            raise NonRetryableExtractionError(
                "This job board does not allow automated extraction — please copy-paste "
                "the job description text or upload a PDF instead.",
                detail=str(exc),
            ) from exc
        except (BadRequestError, DNSResolutionError, TLSError) as exc:
            raise NonRetryableExtractionError(
                "Could not reach that job posting URL. Please check the link or paste "
                "the job description text directly.",
                detail=str(exc),
            ) from exc
        except (UnauthorizedError, PaymentRequiredError, ProviderTermsRequiredError) as exc:
            raise NonRetryableExtractionError(
                "Automated job URL scraping is temporarily unavailable — please copy-paste "
                "the job description text or upload a PDF instead.",
                detail=str(exc),
            ) from exc
        except (
            RateLimitError,
            RequestTimeoutError,
            InternalServerError,
            httpx.HTTPError,
            TimeoutError,
            OSError,
        ) as exc:
            raise TransientExtractionError(
                "The job page took too long to respond. Please try again shortly.",
                detail=str(exc),
            ) from exc
        except FirecrawlError as exc:
            status_code = getattr(exc, "status_code", None)
            if status_code is None or status_code == 429 or status_code >= 500:
                raise TransientExtractionError(
                    "Temporary error while reading the job posting URL. Please try again.",
                    detail=str(exc),
                ) from exc
            raise NonRetryableExtractionError(
                "Could not extract that job posting URL — please copy-paste the job "
                "description text or upload a PDF instead.",
                detail=str(exc),
            ) from exc

        metadata = getattr(doc, "metadata", None)
        status_code = getattr(metadata, "status_code", None)
        if isinstance(status_code, int) and not (200 <= status_code < 300):
            if status_code == 429 or status_code >= 500:
                raise TransientExtractionError(
                    "The job site returned a temporary server error. Please try again shortly.",
                    detail=f"Firecrawl target HTTP status {status_code}",
                )
            if status_code == 403:
                raise NonRetryableExtractionError(
                    "This website blocked automated extraction — please copy-paste the job "
                    "description text or upload a PDF instead.",
                    detail="Firecrawl target HTTP status 403",
                )
            if status_code == 404:
                raise NonRetryableExtractionError(
                    "That job posting link returned 404 (not found). Please check the URL "
                    "or paste the job description text.",
                    detail="Firecrawl target HTTP status 404",
                )
            raise NonRetryableExtractionError(
                "Could not read that job posting page — please copy-paste the job description "
                "text or upload a PDF instead.",
                detail=f"Firecrawl target HTTP status {status_code}",
            )

        markdown = strip_unsafe_text(getattr(doc, "markdown", None) or "").strip()
        if len(markdown) < MIN_SCRAPED_JD_CHARS:
            raise NonRetryableExtractionError(
                "We couldn't extract enough job description content from that page (it may "
                "require sign-in or block bots). Please copy-paste the text or upload a PDF.",
                detail=f"Scraped markdown too short ({len(markdown)} chars)",
            )

        return markdown[:MAX_SCRAPED_JD_CHARS]
