"""HTTP client for hidden FastAPI /internal/interviews/* agent callbacks."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx
from pydantic import ValidationError

from caliber_agent.fixtures import InterviewBrief

logger = logging.getLogger("caliber_agent.api_client")


class InternalApiError(RuntimeError):
    """Base error raised when internal API calls fail."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class AgentRestartedError(InternalApiError):
    """Raised on 409 AGENT_RESTARTED when LiveKit restarted a crashed job mid-call."""


class NotOwnerError(InternalApiError):
    """Raised on 409 NOT_OWNER when a stale or duplicate job does not own the room."""


class InterviewAlreadyCompletedError(InternalApiError):
    """Raised on 409 INTERVIEW_ALREADY_COMPLETED when the interview is already closed."""


def _extract_error_info(response: httpx.Response) -> tuple[str | None, str]:
    try:
        data = response.json()
    except ValueError:
        return None, response.text[:200] or f"HTTP {response.status_code}"
    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, dict):
        code = err.get("code")
        message = err.get("message") or f"HTTP {response.status_code}"
        return (str(code) if code is not None else None), str(message)
    return None, f"HTTP {response.status_code}"


class InternalApiClient:
    """Bounded-timeout, retry-aware client for Caliber AI internal agent endpoints."""

    def __init__(
        self,
        *,
        api_base_url: str,
        internal_api_secret: str,
        timeout_sec: float = 10.0,
        max_retries: int = 2,
        retry_delay_sec: float = 0.5,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = api_base_url.strip().rstrip("/")
        self._secret = internal_api_secret.strip()
        self._timeout_sec = timeout_sec
        self._max_retries = max(0, max_retries)
        self._retry_delay_sec = retry_delay_sec
        self._transport = transport

    def _require_configured(self) -> None:
        if not self._base_url or not self._secret:
            raise InternalApiError(
                "API_BASE_URL and INTERNAL_API_SECRET must be configured for live interviews.",
                code="INTERNAL_CLIENT_NOT_CONFIGURED",
            )

    def _raise_for_status(self, response: httpx.Response) -> None:
        code, message = _extract_error_info(response)
        if response.status_code == 409:
            if code == "AGENT_RESTARTED":
                raise AgentRestartedError(message, status_code=409, code=code)
            if code == "NOT_OWNER":
                raise NotOwnerError(message, status_code=409, code=code)
            if code == "INTERVIEW_ALREADY_COMPLETED":
                raise InterviewAlreadyCompletedError(message, status_code=409, code=code)
        raise InternalApiError(message, status_code=response.status_code, code=code)

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._require_configured()
        headers = {"X-Internal-Secret": self._secret}

        async with httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout_sec,
            transport=self._transport,
        ) as client:
            last_exc: Exception | None = None
            for attempt in range(self._max_retries + 1):
                try:
                    response = await client.request(
                        method,
                        path,
                        params=params,
                        json=json_body,
                        headers=headers,
                    )
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_exc = exc
                    if attempt < self._max_retries:
                        await asyncio.sleep(self._retry_delay_sec * (attempt + 1))
                        continue
                    raise InternalApiError(
                        f"Internal API request failed after retries: {exc}"
                    ) from exc

                if 200 <= response.status_code < 300:
                    try:
                        payload = response.json()
                    except ValueError as exc:
                        raise InternalApiError(
                            "Internal API returned invalid JSON payload.",
                            status_code=response.status_code,
                        ) from exc
                    if not isinstance(payload, dict):
                        raise InternalApiError(
                            "Internal API returned unexpected non-object JSON.",
                            status_code=response.status_code,
                        )
                    return payload

                if response.status_code >= 500 and attempt < self._max_retries:
                    await asyncio.sleep(self._retry_delay_sec * (attempt + 1))
                    continue

                self._raise_for_status(response)

            raise InternalApiError(f"Internal API request failed: {last_exc}")

    async def fetch_interview_context(
        self,
        interview_id: str,
        *,
        room_name: str,
        job_id: str,
        nonce: str,
    ) -> InterviewBrief:
        """Fetch and validate the InterviewBrief for a dispatched live interview room."""
        payload = await self._request_json(
            "GET",
            f"/internal/interviews/{interview_id}/context",
            params={"room_name": room_name, "job_id": job_id, "nonce": nonce},
        )
        raw_brief = payload.get("interview_brief")
        try:
            return InterviewBrief.model_validate(raw_brief)
        except ValidationError as exc:
            raise InternalApiError(
                f"Invalid InterviewBrief returned by internal context API: {exc}",
                code="INVALID_INTERVIEW_BRIEF",
            ) from exc

    async def mark_interview_started(
        self,
        interview_id: str,
        *,
        room_name: str,
        job_id: str,
        nonce: str,
    ) -> dict[str, Any]:
        """Atomically transition ``ready`` -> ``in_progress`` (idempotent per job_id + nonce)."""
        return await self._request_json(
            "POST",
            f"/internal/interviews/{interview_id}/started",
            json_body={"room_name": room_name, "job_id": job_id, "nonce": nonce},
        )

    async def notify_interview_ended(
        self,
        interview_id: str,
        *,
        reason: str,
        room_name: str | None = None,
        duration_sec: float | None = None,
        final_phase: str | None = None,
    ) -> bool:
        """Best-effort notification to transition ``in_progress`` -> ``completed``."""
        body: dict[str, Any] = {"reason": reason}
        if room_name is not None:
            body["room_name"] = room_name
        if duration_sec is not None:
            body["duration_sec"] = max(0.0, float(duration_sec))
        if final_phase is not None:
            body["final_phase"] = final_phase

        try:
            await self._request_json(
                "POST",
                f"/internal/interviews/{interview_id}/ended",
                json_body=body,
            )
            return True
        except Exception as exc:
            logger.warning(
                "Best-effort notify_interview_ended failed for interview %s: %s",
                interview_id,
                exc,
            )
            return False
