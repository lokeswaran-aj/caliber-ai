"""HTTP client for hidden FastAPI /internal/interviews/* agent callbacks."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from pathlib import Path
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


_STREAM_CHUNK_BYTES = 256 * 1024


async def _iter_file_chunks(
    path: Path, chunk_size: int = _STREAM_CHUNK_BYTES
) -> AsyncIterator[bytes]:
    """Stream a recording file from disk in fixed-size chunks without buffering the full file."""
    with path.open("rb") as fh:
        while True:
            chunk = await asyncio.to_thread(fh.read, chunk_size)
            if not chunk:
                break
            yield chunk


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
        storage_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = api_base_url.strip().rstrip("/")
        self._secret = internal_api_secret.strip()
        self._timeout_sec = timeout_sec
        self._max_retries = max(0, max_retries)
        self._retry_delay_sec = retry_delay_sec
        self._transport = transport
        self._storage_transport = storage_transport if storage_transport is not None else transport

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

    async def upload_interview_recording(
        self,
        interview_id: str,
        audio_path: Path,
        *,
        room_name: str | None = None,
        upload_timeout_sec: float = 120.0,
    ) -> bool:
        """Stream call audio directly to GCS via signed upload URL, then finalize metadata."""
        if not audio_path.is_file():
            return False
        if not room_name or not room_name.strip():
            logger.warning("Skipping recording upload for %s: missing room_name", interview_id)
            return False
        try:
            file_size = await asyncio.to_thread(lambda: audio_path.stat().st_size)
        except OSError as exc:
            logger.warning("Could not stat recording %s for upload: %s", audio_path, exc)
            return False
        if file_size <= 0:
            return False

        content_type = "audio/ogg" if audio_path.suffix.lower() == ".ogg" else "audio/mpeg"

        try:
            upload_spec = await self._request_json(
                "POST",
                f"/internal/interviews/{interview_id}/recording/upload-url",
                json_body={
                    "room_name": room_name,
                    "content_type": content_type,
                    "expected_size_bytes": file_size,
                },
            )
        except Exception as exc:
            logger.warning(
                "Could not obtain signed upload URL for interview %s: %s",
                interview_id,
                exc,
            )
            return False

        upload_url = str(upload_spec.get("upload_url") or "").strip()
        upload_method = str(upload_spec.get("upload_method") or "PUT").strip().upper()
        object_key = str(upload_spec.get("object_key") or "").strip()
        raw_headers = upload_spec.get("upload_headers")
        upload_headers: dict[str, str] = (
            {str(k): str(v) for k, v in raw_headers.items()}
            if isinstance(raw_headers, dict)
            else {}
        )
        upload_headers.setdefault("Content-Type", content_type)
        upload_headers["Content-Length"] = str(file_size)

        if not upload_url or not object_key:
            logger.warning("Invalid signed upload response for interview %s", interview_id)
            return False

        uploaded = False
        try:
            async with httpx.AsyncClient(
                timeout=upload_timeout_sec,
                transport=self._storage_transport,
            ) as storage_client:
                for attempt in range(self._max_retries + 1):
                    try:
                        response = await storage_client.request(
                            upload_method,
                            upload_url,
                            content=_iter_file_chunks(audio_path),
                            headers=upload_headers,
                        )
                    except (httpx.TimeoutException, httpx.TransportError) as exc:
                        if attempt < self._max_retries:
                            await asyncio.sleep(self._retry_delay_sec * (attempt + 1))
                            continue
                        logger.warning(
                            "Direct recording upload failed for interview %s after retries: %s",
                            interview_id,
                            exc,
                        )
                        return False

                    if 200 <= response.status_code < 300:
                        uploaded = True
                        break
                    if response.status_code >= 500 and attempt < self._max_retries:
                        await asyncio.sleep(self._retry_delay_sec * (attempt + 1))
                        continue

                    logger.warning(
                        "Direct recording upload rejected for interview %s (HTTP %s): %s",
                        interview_id,
                        response.status_code,
                        response.text[:200],
                    )
                    return False
        except Exception as exc:
            logger.warning(
                "Unexpected direct recording upload failure for interview %s: %s",
                interview_id,
                exc,
            )
            return False

        if not uploaded:
            return False

        try:
            await self._request_json(
                "POST",
                f"/internal/interviews/{interview_id}/recording/finalize",
                json_body={
                    "room_name": room_name,
                    "object_key": object_key,
                    "content_type": content_type,
                },
            )
            return True
        except Exception as exc:
            logger.warning(
                "Failed to finalize uploaded recording for interview %s: %s",
                interview_id,
                exc,
            )
            return False

    async def complete_interview(
        self,
        interview_id: str,
        *,
        payload: dict[str, Any],
        reason: str = "completed",
        room_name: str | None = None,
    ) -> bool:
        """Post timestamped turns, events, and duration to trigger post-call evaluation."""
        body: dict[str, Any] = {
            "reason": reason,
            "room_name": room_name or payload.get("room_name"),
            "duration_sec": payload.get("duration_sec"),
            "final_phase": payload.get("final_phase"),
            "completed": bool(payload.get("completed", False)),
            "topic_summaries": payload.get("topic_summaries") or {},
            "events": payload.get("events") or [],
            "turns": payload.get("turns") or [],
        }
        try:
            await self._request_json(
                "POST",
                f"/internal/interviews/{interview_id}/complete",
                json_body=body,
            )
            return True
        except Exception as exc:
            logger.warning(
                "Failed to post complete_interview payload for interview %s: %s",
                interview_id,
                exc,
            )
            return False
