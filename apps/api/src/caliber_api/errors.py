"""Consistent API error envelope handlers and CORS-safe 500 middleware."""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger("caliber_api")


_CANONICAL_HTTP_CODES: dict[int, str] = {
    413: "CONTENT_TOO_LARGE",
    422: "UNPROCESSABLE_CONTENT",
}


def _http_error_code(status_code: int) -> str:
    if status_code in _CANONICAL_HTTP_CODES:
        return _CANONICAL_HTTP_CODES[status_code]
    try:
        return HTTPStatus(status_code).name
    except ValueError:
        return "HTTP_ERROR"


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class APIError(Exception):
    """Domain/HTTP error serialized into the consistent API error envelope."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: Any | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


def build_error_payload(
    code: str,
    message: str,
    details: Any | None = None,
) -> dict[str, Any]:
    """Build the standardized JSON error payload."""
    return ErrorResponse(error=ErrorDetail(code=code, message=message, details=details)).model_dump(
        exclude_none=True
    )


class _BodyTooLargeError(Exception):
    """Internal signal raised by MaxBodySizeMiddleware when streamed body exceeds limit."""


class MaxBodySizeMiddleware:
    """Reject oversized HTTP request bodies early with a uniform 413 JSON envelope.

    Mounted inside CORSMiddleware so browsers still receive CORS headers on 413 errors.
    """

    def __init__(self, app: ASGIApp, *, max_body_bytes: int = 11 * 1024 * 1024) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    def _build_413_response(self) -> JSONResponse:
        return JSONResponse(
            status_code=413,
            content=build_error_payload(
                "PAYLOAD_TOO_LARGE",
                "Request body exceeds the maximum allowed upload size.",
            ),
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        for header_name, header_value in scope.get("headers", ()):
            if header_name.lower() == b"content-length":
                try:
                    content_length = int(header_value.decode("ascii").strip())
                except (UnicodeDecodeError, ValueError):
                    break
                if content_length > self.max_body_bytes:
                    response = self._build_413_response()
                    await response(scope, receive, send)
                    return
                break

        received_bytes = 0
        exceeded = False
        response_started = False

        async def _limited_receive() -> Message:
            nonlocal received_bytes, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_body_bytes:
                    exceeded = True
                    raise _BodyTooLargeError()
            return message

        async def _send_wrapper(message: Message) -> None:
            nonlocal response_started
            if exceeded:
                # Suppress any downstream 400/500 emitted after a parser
                # swallowed _BodyTooLargeError.
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, _limited_receive, _send_wrapper)
        except _BodyTooLargeError:
            exceeded = True
        except Exception:
            if not exceeded:
                raise

        if exceeded:
            if response_started:
                return
            response = self._build_413_response()
            await response(scope, receive, send)


class ErrorEnvelopeMiddleware:
    """Catch unhandled exceptions inside CORSMiddleware so 500s preserve CORS headers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def _send_wrapper(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, _send_wrapper)
        except Exception:
            if response_started:
                raise
            logger.exception("Unhandled exception while serving request")
            response = JSONResponse(
                status_code=500,
                content=build_error_payload(
                    "INTERNAL_SERVER_ERROR",
                    "An unexpected error occurred.",
                ),
            )
            await response(scope, receive, send)


def register_error_handlers(app: FastAPI) -> None:
    """Register consistent JSON envelope handlers on the FastAPI app."""

    @app.exception_handler(APIError)
    async def _handle_api_error(_request: Request, exc: APIError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(exc.code, exc.message, exc.details),
            headers=exc.headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_exception(
        _request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        code = _http_error_code(exc.status_code)
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(code, message),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        details = [{key: err[key] for key in ("loc", "msg", "type")} for err in exc.errors()]
        return JSONResponse(
            status_code=422,
            content=build_error_payload(
                "VALIDATION_ERROR",
                "Request validation failed.",
                details=details,
            ),
        )
