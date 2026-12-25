"""Tests for API settings, GET /health, consistent error envelopes, and CORS on 500s."""

from __future__ import annotations

import httpx
import pytest
from conftest import FakeDbSession
from fastapi import FastAPI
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
        assert disposed is False

    assert disposed is True
