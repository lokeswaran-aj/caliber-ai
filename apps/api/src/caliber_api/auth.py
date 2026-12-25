"""Stateless Better Auth EdDSA JWKS verification for FastAPI."""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient, PyJWKClientConnectionError, PyJWKSetError, PyJWTError
from pydantic import BaseModel

from caliber_api.config import get_settings
from caliber_api.errors import APIError

logger = logging.getLogger("caliber_api")

_bearer_scheme = HTTPBearer(auto_error=False)
_BEARER_HEADERS = {"WWW-Authenticate": "Bearer"}


class AuthenticatedUser(BaseModel):
    """Verified user identity extracted from a Better Auth EdDSA JWT."""

    user_id: str
    email: str | None = None
    name: str | None = None


@lru_cache(maxsize=4)
def get_jwk_client(jwks_url: str) -> PyJWKClient:
    """Return a cached PyJWKClient using time-bounded JWK Set caching (no unbounded key cache)."""
    return PyJWKClient(jwks_url, timeout=5, lifespan=300)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
) -> AuthenticatedUser:
    """Verify the Bearer JWT via Better Auth JWKS.

    Defined as a regular `def` (not `async def`) so FastAPI runs PyJWKClient's synchronous
    HTTP fetch in its worker threadpool without blocking the asyncio event loop.
    """
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise APIError(
            status_code=401,
            code="UNAUTHORIZED",
            message="Missing or invalid Authorization header.",
            headers=_BEARER_HEADERS,
        )

    token = credentials.credentials.strip()
    settings = get_settings()
    jwk_client = get_jwk_client(settings.resolved_jwks_url)

    try:
        signing_key = jwk_client.get_signing_key_from_jwt(token)
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["EdDSA"],
            issuer=settings.better_auth_url,
            audience=settings.better_auth_url,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except (PyJWKClientConnectionError, PyJWKSetError, json.JSONDecodeError) as exc:
        logger.warning(
            "Failed to fetch Better Auth JWKS from %s: %s", settings.resolved_jwks_url, exc
        )
        raise APIError(
            status_code=503,
            code="SERVICE_UNAVAILABLE",
            message="Authentication service is temporarily unavailable.",
        ) from exc
    except PyJWTError as exc:
        raise APIError(
            status_code=401,
            code="UNAUTHORIZED",
            message="Invalid or expired authentication token.",
            headers=_BEARER_HEADERS,
        ) from exc

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise APIError(
            status_code=401,
            code="UNAUTHORIZED",
            message="Invalid or expired authentication token.",
            headers=_BEARER_HEADERS,
        )

    email = payload.get("email")
    name = payload.get("name")
    return AuthenticatedUser(
        user_id=sub,
        email=email if isinstance(email, str) else None,
        name=name if isinstance(name, str) else None,
    )


CurrentUserDep = Annotated[AuthenticatedUser, Depends(get_current_user)]
