"""Tests for Better Auth EdDSA JWKS verification and GET /api/me."""

from __future__ import annotations

import inspect
import json
import time
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jwt import PyJWKClient, PyJWKClientConnectionError
from jwt.algorithms import OKPAlgorithm

from caliber_api.auth import get_current_user, get_jwk_client
from caliber_api.config import ApiSettings, get_settings

ISSUER = "http://localhost:3000"
KEY_ID = "test-ed25519-kid-1"


def _make_ed25519_keypair(kid: str = KEY_ID) -> tuple[Ed25519PrivateKey, dict[str, Any]]:
    private_key = Ed25519PrivateKey.generate()
    public_jwk = json.loads(OKPAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = kid
    public_jwk["alg"] = "EdDSA"
    return private_key, public_jwk


def _sign_token(
    private_key: Ed25519PrivateKey,
    *,
    kid: str = KEY_ID,
    overrides: dict[str, Any] | None = None,
    omit: set[str] | None = None,
) -> str:
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": "usr_test_123",
        "email": "candidate@caliber.ai",
        "name": "Ada Lovelace",
        "iss": ISSUER,
        "aud": ISSUER,
        "iat": now,
        "exp": now + 900,
    }
    if overrides:
        payload.update(overrides)
    for key in omit or set():
        payload.pop(key, None)
    return jwt.encode(payload, private_key, algorithm="EdDSA", headers={"kid": kid})


@pytest.fixture
def jwks_env(monkeypatch: pytest.MonkeyPatch) -> tuple[Ed25519PrivateKey, dict[str, Any]]:
    """Configure ApiSettings and stub PyJWKClient.fetch_data with an ephemeral Ed25519 JWKS."""
    private_key, public_jwk = _make_ed25519_keypair()
    jwks_payload = {"keys": [public_jwk]}

    get_settings.cache_clear()
    get_jwk_client.cache_clear()
    settings = ApiSettings(
        _env_file=None,
        better_auth_url=ISSUER,
        better_auth_jwks_url=f"{ISSUER}/api/auth/jwks",
    )
    monkeypatch.setattr("caliber_api.auth.get_settings", lambda: settings)
    monkeypatch.setattr(PyJWKClient, "fetch_data", lambda self: jwks_payload)

    yield private_key, jwks_payload

    get_jwk_client.cache_clear()
    get_settings.cache_clear()


def test_get_current_user_is_sync_for_threadpool_execution() -> None:
    assert not inspect.iscoroutinefunction(get_current_user)


async def test_me_returns_200_with_verified_eddsa_jwt(
    api_client: httpx.AsyncClient,
    jwks_env: tuple[Ed25519PrivateKey, dict[str, Any]],
) -> None:
    private_key, _ = jwks_env
    token = _sign_token(private_key)

    response = await api_client.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {
        "user_id": "usr_test_123",
        "email": "candidate@caliber.ai",
        "name": "Ada Lovelace",
    }


async def test_me_rejects_missing_or_malformed_authorization_header(
    api_client: httpx.AsyncClient,
    jwks_env: tuple[Ed25519PrivateKey, dict[str, Any]],
) -> None:
    del jwks_env
    for headers in [{}, {"Authorization": "Basic dXNlcjpwYXNz"}, {"Authorization": "Bearer "}]:
        response = await api_client.get("/api/me", headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHORIZED"


async def test_me_rejects_expired_token(
    api_client: httpx.AsyncClient,
    jwks_env: tuple[Ed25519PrivateKey, dict[str, Any]],
) -> None:
    private_key, _ = jwks_env
    token = _sign_token(private_key, overrides={"exp": int(time.time()) - 60})

    response = await api_client.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


async def test_me_rejects_bad_signature(
    api_client: httpx.AsyncClient,
    jwks_env: tuple[Ed25519PrivateKey, dict[str, Any]],
) -> None:
    del jwks_env
    wrong_key, _ = _make_ed25519_keypair(kid=KEY_ID)
    token = _sign_token(wrong_key, kid=KEY_ID)

    response = await api_client.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


async def test_me_rejects_wrong_algorithm(
    api_client: httpx.AsyncClient,
    jwks_env: tuple[Ed25519PrivateKey, dict[str, Any]],
) -> None:
    del jwks_env
    now = int(time.time())
    hs256_token = jwt.encode(
        {
            "sub": "usr_test_123",
            "iss": ISSUER,
            "aud": ISSUER,
            "exp": now + 900,
        },
        "shared-secret-value-at-least-32-bytes",
        algorithm="HS256",
        headers={"kid": KEY_ID},
    )

    response = await api_client.get(
        "/api/me",
        headers={"Authorization": f"Bearer {hs256_token}"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


@pytest.mark.parametrize(
    "overrides",
    [
        {"iss": "http://evil.example.com"},
        {"aud": "http://other.example.com"},
        {"sub": "   "},
    ],
)
async def test_me_rejects_invalid_claims(
    api_client: httpx.AsyncClient,
    jwks_env: tuple[Ed25519PrivateKey, dict[str, Any]],
    overrides: dict[str, Any],
) -> None:
    private_key, _ = jwks_env
    token = _sign_token(private_key, overrides=overrides)

    response = await api_client.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


@pytest.mark.parametrize("missing_claim", ["exp", "sub", "iss", "aud"])
async def test_me_rejects_missing_required_claims(
    api_client: httpx.AsyncClient,
    jwks_env: tuple[Ed25519PrivateKey, dict[str, Any]],
    missing_claim: str,
) -> None:
    private_key, _ = jwks_env
    token = _sign_token(private_key, omit={missing_claim})

    response = await api_client.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


async def test_me_rejects_unknown_kid_with_401(
    api_client: httpx.AsyncClient,
    jwks_env: tuple[Ed25519PrivateKey, dict[str, Any]],
) -> None:
    private_key, _ = jwks_env
    token = _sign_token(private_key, kid="unknown-kid-999")

    response = await api_client.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


async def test_me_returns_503_when_jwks_endpoint_is_unreachable(
    api_client: httpx.AsyncClient,
    jwks_env: tuple[Ed25519PrivateKey, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, _ = jwks_env
    token = _sign_token(private_key)

    def _connection_failed(_self: PyJWKClient) -> dict[str, Any]:
        raise PyJWKClientConnectionError("Connection refused")

    get_jwk_client.cache_clear()
    monkeypatch.setattr(PyJWKClient, "fetch_data", _connection_failed)

    response = await api_client.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


async def test_me_returns_503_when_jwks_returns_empty_keyset(
    api_client: httpx.AsyncClient,
    jwks_env: tuple[Ed25519PrivateKey, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, _ = jwks_env
    token = _sign_token(private_key)

    get_jwk_client.cache_clear()
    monkeypatch.setattr(PyJWKClient, "fetch_data", lambda _self: {"keys": []})

    response = await api_client.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


async def test_me_returns_503_when_jwks_returns_non_json(
    api_client: httpx.AsyncClient,
    jwks_env: tuple[Ed25519PrivateKey, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, _ = jwks_env
    token = _sign_token(private_key)

    def _invalid_json(_self: PyJWKClient) -> dict[str, Any]:
        raise json.JSONDecodeError("Expecting value", "<html>502</html>", 0)

    get_jwk_client.cache_clear()
    monkeypatch.setattr(PyJWKClient, "fetch_data", _invalid_json)

    response = await api_client.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
