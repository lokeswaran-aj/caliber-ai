"""Shared pytest fixtures for Caliber AI API tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest


class FakeDbSession:
    """Minimal async DB session double for unit testing health and error paths."""

    def __init__(self, *, error: Exception | None = None) -> None:
        self._error = error

    async def execute(self, statement: Any) -> Any:
        if self._error is not None:
            raise self._error
        return 1


@pytest.fixture
async def api_client() -> AsyncIterator[httpx.AsyncClient]:
    """Return an AsyncClient bound to the FastAPI app with dependency overrides cleared after."""
    from caliber_api.main import app

    try:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
    finally:
        app.dependency_overrides.clear()
