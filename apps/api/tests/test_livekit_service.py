"""Unit tests for LiveKitService token grants, dispatch config, and RoomService calls."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiohttp
import jwt
import pytest
from livekit import api

from caliber_api.config import ApiSettings
from caliber_api.errors import APIError
from caliber_api.services.livekit_service import LiveKitService, LiveKitUnavailableError


def _configured_settings(**overrides: object) -> ApiSettings:
    defaults: dict[str, object] = {
        "livekit_url": "wss://caliber.livekit.cloud/",
        "livekit_api_key": "APIkeytest123",
        "livekit_api_secret": "super-secret-livekit-signing-key-32bytes!",
        "livekit_agent_name": "caliber-interviewer",
        "livekit_agent_deployment": "local",
        "reconnect_grace_seconds": 60,
    }
    defaults.update(overrides)
    return ApiSettings(_env_file=None, **defaults)  # type: ignore[arg-type]


class _FakeLiveKitAPI:
    def __init__(self, *, list_rooms_fn=None, delete_room_fn=None) -> None:
        self.room = SimpleNamespace(
            list_rooms=list_rooms_fn or AsyncMock(return_value=SimpleNamespace(rooms=[])),
            delete_room=delete_room_fn or AsyncMock(return_value=None),
        )

    async def __aenter__(self) -> _FakeLiveKitAPI:
        return self

    async def __aexit__(self, *_args: object) -> bool:
        return False


def test_unconfigured_livekit_service_fails_with_503() -> None:
    settings = ApiSettings(
        _env_file=None,
        livekit_url=None,
        livekit_api_key=None,
        livekit_api_secret=None,
    )
    service = LiveKitService(settings)
    assert service.is_configured is False

    with pytest.raises(APIError) as exc_info:
        service.mint_interview_token(
            room_name="interview-123",
            user_id="user-1",
            user_name="Aarav",
        )
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "LIVEKIT_NOT_CONFIGURED"


def test_mint_interview_token_with_dispatch_enforces_ttl_grants_and_deployment() -> None:
    settings = _configured_settings(
        livekit_agent_deployment="local",
        reconnect_grace_seconds=60,
    )
    service = LiveKitService(settings)

    token_str = service.mint_interview_token(
        room_name="interview-abc-12345678",
        user_id="user-42",
        user_name="Aarav Mehta",
        interview_id="11111111-1111-1111-1111-111111111111",
        agent_name=settings.livekit_agent_name,
    )

    claims = jwt.decode(
        token_str,
        settings.livekit_api_secret,
        algorithms=["HS256"],
        options={"verify_aud": False},
    )
    assert claims["sub"] == "user-42"
    assert claims["name"] == "Aarav Mehta"
    assert claims["exp"] - claims["nbf"] == 300

    video = claims["video"]
    assert video["roomJoin"] is True
    assert video["room"] == "interview-abc-12345678"
    assert video["canPublish"] is True
    assert video["canSubscribe"] is True
    assert video["canPublishData"] is False
    assert video["canPublishSources"] == ["microphone"]

    room_config = claims["roomConfig"]
    assert room_config["emptyTimeout"] == 120
    assert room_config["departureTimeout"] == 90
    assert room_config["maxParticipants"] == 2
    assert len(room_config["agents"]) == 1
    agent_cfg = room_config["agents"][0]
    assert agent_cfg["agentName"] == "caliber-interviewer"
    assert agent_cfg["deployment"] == "local"
    assert json.loads(agent_cfg["metadata"]) == {
        "interview_id": "11111111-1111-1111-1111-111111111111",
        "candidate_user_id": "user-42",
    }


def test_mint_rejoin_token_omits_room_config_dispatch() -> None:
    settings = _configured_settings()
    service = LiveKitService(settings)

    token_str = service.mint_interview_token(
        room_name="interview-abc-12345678",
        user_id="user-42",
        user_name="Aarav Mehta",
    )

    claims = jwt.decode(
        token_str,
        settings.livekit_api_secret,
        algorithms=["HS256"],
        options={"verify_aud": False},
    )
    assert "roomConfig" not in claims
    assert claims["video"]["canPublishData"] is False
    assert claims["video"]["canPublishSources"] == ["microphone"]


async def test_is_room_active_returns_true_false_and_maps_errors_to_503() -> None:
    settings = _configured_settings()

    active_client = _FakeLiveKitAPI(
        list_rooms_fn=AsyncMock(
            return_value=SimpleNamespace(rooms=[SimpleNamespace(name="room-alive")])
        )
    )
    svc_active = LiveKitService(settings, api_factory=lambda: active_client)
    assert await svc_active.is_room_active("room-alive") is True

    empty_client = _FakeLiveKitAPI(list_rooms_fn=AsyncMock(return_value=SimpleNamespace(rooms=[])))
    svc_empty = LiveKitService(settings, api_factory=lambda: empty_client)
    assert await svc_empty.is_room_active("room-gone") is False

    failing_client = _FakeLiveKitAPI(
        list_rooms_fn=AsyncMock(side_effect=aiohttp.ClientConnectionError("network down"))
    )
    svc_fail = LiveKitService(settings, api_factory=lambda: failing_client)
    with pytest.raises(LiveKitUnavailableError) as exc_info:
        await svc_fail.is_room_active("room-alive")
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "LIVEKIT_UNAVAILABLE"


async def test_delete_room_ignores_not_found_and_maps_other_errors() -> None:
    settings = _configured_settings()

    ok_delete = AsyncMock(return_value=None)
    svc_ok = LiveKitService(settings, api_factory=lambda: _FakeLiveKitAPI(delete_room_fn=ok_delete))
    await svc_ok.delete_room("room-1")
    ok_delete.assert_awaited_once()

    not_found_err = api.TwirpError(api.TwirpErrorCode.NOT_FOUND, "room not found", status=404)
    svc_nf = LiveKitService(
        settings,
        api_factory=lambda: _FakeLiveKitAPI(delete_room_fn=AsyncMock(side_effect=not_found_err)),
    )
    await svc_nf.delete_room("room-already-gone")

    server_err = api.TwirpError(api.TwirpErrorCode.INTERNAL, "internal", status=500)
    svc_err = LiveKitService(
        settings,
        api_factory=lambda: _FakeLiveKitAPI(delete_room_fn=AsyncMock(side_effect=server_err)),
    )
    with pytest.raises(LiveKitUnavailableError):
        await svc_err.delete_room("room-err")
