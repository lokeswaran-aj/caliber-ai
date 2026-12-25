"""Typed extraction exceptions distinguishing retryable vs permanent failures."""

from __future__ import annotations


class ExtractionError(RuntimeError):
    """Base error for background document extraction, scraping, and planning."""

    def __init__(self, user_message: str, *, detail: str | None = None) -> None:
        super().__init__(detail or user_message)
        self.user_message = user_message
        self.detail = detail or user_message


class NonRetryableExtractionError(ExtractionError):
    """Permanent failure that should mark the DB row ``failed`` immediately without retry."""


class TransientExtractionError(ExtractionError):
    """Temporary upstream failure (timeout, 429, 5xx, network) eligible for ARQ retry."""

    def __init__(
        self,
        user_message: str,
        *,
        detail: str | None = None,
        bump_idempotency_key: bool = False,
    ) -> None:
        super().__init__(user_message, detail=detail)
        self.bump_idempotency_key = bump_idempotency_key
