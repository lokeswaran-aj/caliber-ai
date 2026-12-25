"""Tests for API settings, GET /health, consistent error envelopes, and CORS on 500s."""

from __future__ import annotations

import httpx
import pytest
from conftest import FakeDbSession
from fastapi import FastAPI, Request
from pydantic import BaseModel, field_validator
from sqlalchemy.exc import OperationalError

from caliber_api.config import ApiSettings
from caliber_api.db import get_db_session
from caliber_api.errors import register_error_handlers
from caliber_api.main import app, lifespan


def test_settings_normalize_urls_cors_and_empty_jwks_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@127.0.0.1:5432/caliber_ai")
    monkeypatch.setenv("BETTER_AUTH_URL", "http://localhost:3000/")
    monkeypatch.setenv("BETTER_AUTH_JWKS_URL", "")
    monkeypatch.setenv("API_CORS_ORIGINS", "http://localhost:3000/, http://127.0.0.1:3000 ")

    settings = ApiSettings(_env_file=None)

    assert settings.sqlalchemy_database_url == (
        "postgresql+psycopg://user:pass@127.0.0.1:5432/caliber_ai"
    )
    assert settings.better_auth_url == "http://localhost:3000"
    assert settings.resolved_jwks_url == "http://localhost:3000/api/auth/jwks"
    assert settings.api_cors_origins == ["http://localhost:3000", "http://127.0.0.1:3000"]


def test_settings_keep_explicit_jwks_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BETTER_AUTH_URL", "https://app.caliber.ai/")
    monkeypatch.setenv("BETTER_AUTH_JWKS_URL", "http://web-internal:3000/api/auth/jwks/")

    settings = ApiSettings(_env_file=None)

    assert settings.resolved_jwks_url == "http://web-internal:3000/api/auth/jwks"


async def test_health_returns_200_when_database_is_reachable(
    api_client: httpx.AsyncClient,
) -> None:
    async def _override_db() -> FakeDbSession:
        return FakeDbSession()

    app.dependency_overrides[get_db_session] = _override_db

    response = await api_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_health_returns_503_envelope_when_database_fails(
    api_client: httpx.AsyncClient,
) -> None:
    async def _override_db() -> FakeDbSession:
        return FakeDbSession(
            error=OperationalError("SELECT 1", {}, Exception("connection refused"))
        )

    app.dependency_overrides[get_db_session] = _override_db

    response = await api_client.get("/health")

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "SERVICE_UNAVAILABLE",
            "message": "Database is unavailable.",
        }
    }


async def test_unknown_route_uses_consistent_error_envelope(
    api_client: httpx.AsyncClient,
) -> None:
    response = await api_client.get("/does-not-exist")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert isinstance(body["error"]["message"], str)


async def test_unhandled_500_returns_envelope_with_cors_header(
    api_client: httpx.AsyncClient,
) -> None:
    async def _boom_db() -> FakeDbSession:
        return FakeDbSession(error=RuntimeError("unexpected crash"))

    app.dependency_overrides[get_db_session] = _boom_db

    response = await api_client.get(
        "/health",
        headers={"Origin": "http://localhost:3000"},
    )

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected error occurred.",
        }
    }
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"


class _SecretPayload(BaseModel):
    password: str
    retries: int

    @field_validator("password")
    @classmethod
    def _reject_weak(cls, value: str) -> str:
        raise ValueError("weak password")


async def test_validation_error_sanitizes_input_and_handles_value_error() -> None:
    test_app = FastAPI()
    register_error_handlers(test_app)

    @test_app.post("/validate")
    async def _validate(payload: _SecretPayload) -> _SecretPayload:
        return payload

    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/validate",
            json={"password": "hunter2-secret-value", "retries": "not-an-int"},
        )

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert "hunter2-secret-value" not in response.text
    assert "not-an-int" not in response.text
    details = body["error"]["details"]
    assert len(details) == 2
    assert {tuple(item["loc"]) for item in details} == {
        ("body", "password"),
        ("body", "retries"),
    }
    assert all(set(item.keys()) == {"loc", "msg", "type"} for item in details)


async def test_cors_preflight_allows_browser_authorization_header(
    api_client: httpx.AsyncClient,
) -> None:
    response = await api_client.options(
        "/api/me",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        },
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
    allowed_headers = {
        h.strip().lower()
        for h in response.headers.get("access-control-allow-headers", "").split(",")
    }
    assert {"authorization", "content-type"}.issubset(allowed_headers)


async def test_lifespan_initializes_session_factory_and_disposes_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    disposed = False

    class _DummyEngine:
        async def dispose(self) -> None:
            nonlocal disposed
            disposed = True

    dummy_engine = _DummyEngine()
    dummy_factory = object()
    monkeypatch.setattr("caliber_api.main.create_db_engine", lambda _settings: dummy_engine)
    monkeypatch.setattr("caliber_api.main.create_session_factory", lambda _engine: dummy_factory)

    test_app = FastAPI()
    async with lifespan(test_app):
        assert test_app.state.session_factory is dummy_factory
        assert test_app.state.storage is not None
        assert test_app.state.job_queue is not None
        assert disposed is False

    assert disposed is True


async def test_lifespan_boots_cleanly_even_when_storage_emulator_is_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from caliber_shared.storage import StorageError

    class _DummyEngine:
        async def dispose(self) -> None:
            return None

    class _OfflineStorage:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        async def ensure_bucket(self) -> None:
            raise StorageError("connection refused")

    monkeypatch.setattr("caliber_api.main.create_db_engine", lambda _settings: _DummyEngine())
    monkeypatch.setattr("caliber_api.main.create_session_factory", lambda _engine: object())
    monkeypatch.setattr("caliber_api.main.ObjectStorage", _OfflineStorage)
    monkeypatch.setattr("caliber_api.main.settings.storage_emulator_host", "http://127.0.0.1:4443")

    test_app = FastAPI()
    async with lifespan(test_app):
        assert test_app.state.storage is not None


async def test_max_body_size_middleware_returns_413_envelope_with_cors_headers() -> None:
    from fastapi.middleware.cors import CORSMiddleware

    from caliber_api.errors import ErrorEnvelopeMiddleware, MaxBodySizeMiddleware

    test_app = FastAPI()
    test_app.add_middleware(MaxBodySizeMiddleware, max_body_bytes=64)
    test_app.add_middleware(ErrorEnvelopeMiddleware)
    test_app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @test_app.post("/upload")
    async def _upload(request: Request) -> dict[str, int]:
        body = await request.body()
        return {"size": len(body)}

    @test_app.post("/upload-form")
    async def _upload_form(request: Request) -> dict[str, int]:
        form = await request.form()
        return {"fields": len(form)}

    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Content-Length fast-path rejection.
        resp_cl = await client.post(
            "/upload",
            content=b"x" * 100,
            headers={"Origin": "http://localhost:3000"},
        )
        assert resp_cl.status_code == 413
        assert resp_cl.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
        assert resp_cl.headers.get("access-control-allow-origin") == "http://localhost:3000"

        # 2. Chunked streaming rejection (no Content-Length header).
        async def _chunked_body():
            yield b"a" * 40
            yield b"b" * 40

        resp_stream = await client.post(
            "/upload",
            content=_chunked_body(),
            headers={"Origin": "http://localhost:3000"},
        )
        assert resp_stream.status_code == 413
        assert resp_stream.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
        assert resp_stream.headers.get("access-control-allow-origin") == "http://localhost:3000"

        # 3. Chunked multipart/form-data rejection (Starlette multipart parser).
        async def _chunked_multipart():
            boundary = b"----TestBoundary123"
            yield (
                b"--"
                + boundary
                + b'\r\nContent-Disposition: form-data; name="file"; filename="big.pdf"\r\n'
                b"Content-Type: application/pdf\r\n\r\n"
            )
            yield b"%PDF-1.4" + b"z" * 120
            yield b"\r\n--" + boundary + b"--\r\n"

        resp_mp = await client.post(
            "/upload-form",
            content=_chunked_multipart(),
            headers={
                "Origin": "http://localhost:3000",
                "Content-Type": "multipart/form-data; boundary=----TestBoundary123",
            },
        )
        assert resp_mp.status_code == 413
        assert resp_mp.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
        assert resp_mp.headers.get("access-control-allow-origin") == "http://localhost:3000"
