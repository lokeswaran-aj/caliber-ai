"""LiveKit room token minting and RoomService management for Caliber AI."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import timedelta
from typing import Annotated, Any

import aiohttp
from fastapi import Depends, Request
from livekit import api

from caliber_api.config import ApiSettings, get_settings
from caliber_api.errors import APIError

INTERVIEW_TOKEN_TTL = timedelta(minutes=5)
ROOM_EMPTY_TIMEOUT_SECONDS = 120
ROOM_MAX_PARTICIPANTS = 2


class LiveKitUnavailableError(APIError):
    """Raised when LiveKit RoomService API calls fail or time out."""

    def __init__(
        self,
        message: str = "Live interview service is temporarily unavailable. Please try again.",
    ) -> None:
        super().__init__(
            status_code=503,
            code="LIVEKIT_UNAVAILABLE",
            message=message,
        )


class LiveKitService:
    """Issues restricted candidate LiveKit tokens and manages active room lifecycle."""

    def __init__(
        self,
        settings: ApiSettings,
        *,
        api_factory: Callable[[], Any] | None = None,
        timeout_sec: float = 5.0,
    ) -> None:
        self._url = (settings.livekit_url or "").strip().rstrip("/") or None
        self._api_key = (settings.livekit_api_key or "").strip() or None
        self._api_secret = (settings.livekit_api_secret or "").strip() or None
        self._agent_name = settings.livekit_agent_name
        self._agent_deployment = settings.livekit_agent_deployment
        self._reconnect_grace_seconds = settings.reconnect_grace_seconds
        self._api_factory = api_factory
        self._timeout_sec = timeout_sec

    @property
    def is_configured(self) -> bool:
        """Return True when LiveKit URL, API key, and API secret are all configured."""
        return bool(self._url and self._api_key and self._api_secret)

    @property
    def server_url(self) -> str:
        """Return the configured LiveKit server URL or raise 503 LIVEKIT_NOT_CONFIGURED."""
        self._require_configured()
        assert self._url is not None
        return self._url

    @property
    def agent_name(self) -> str:
        return self._agent_name

    @property
    def agent_deployment(self) -> str:
        return self._agent_deployment

    @property
    def reconnect_grace_seconds(self) -> int:
        return self._reconnect_grace_seconds

    def _require_configured(self) -> None:
        if not self.is_configured:
            raise APIError(
                status_code=503,
                code="LIVEKIT_NOT_CONFIGURED",
                message="Live interview rooms are not configured on this server.",
            )

    def _create_client(self) -> Any:
        self._require_configured()
        if self._api_factory is not None:
            return self._api_factory()
        return api.LiveKitAPI(
            url=self._url,
            api_key=self._api_key,
            api_secret=self._api_secret,
            timeout=aiohttp.ClientTimeout(total=self._timeout_sec),
        )

    def mint_interview_token(
        self,
        *,
        room_name: str,
        user_id: str,
        user_name: str,
        interview_id: str | None = None,
        agent_name: str | None = None,
        agent_deployment: str | None = None,
        reconnect_grace_seconds: int | None = None,
    ) -> str:
        """Mint a 5-minute microphone-only LiveKit AccessToken for a candidate.

        When ``agent_name`` and ``interview_id`` are provided (initial ``ready`` join),
        attaches a ``RoomConfiguration`` dispatching the voice interviewer agent.
        Omit them on ``in_progress`` rejoin so no duplicate agent dispatch occurs.
        """
        self._require_configured()
        token = (
            api.AccessToken(self._api_key, self._api_secret)
            .with_identity(user_id)
            .with_name(user_name or user_id)
            .with_ttl(INTERVIEW_TOKEN_TTL)
            .with_grants(
                api.VideoGrants(
                    room_join=True,
                    room=room_name,
                    can_publish=True,
                    can_subscribe=True,
                    can_publish_data=False,
                    can_publish_sources=["microphone"],
                )
            )
        )

        if agent_name and interview_id:
            grace = (
                self._reconnect_grace_seconds
                if reconnect_grace_seconds is None
                else reconnect_grace_seconds
            )
            deployment = self._agent_deployment if agent_deployment is None else agent_deployment
            metadata = json.dumps(
                {
                    "interview_id": interview_id,
                    "candidate_user_id": user_id,
                }
            )
            room_config = api.RoomConfiguration(
                empty_timeout=ROOM_EMPTY_TIMEOUT_SECONDS,
                departure_timeout=grace + 30,
                max_participants=ROOM_MAX_PARTICIPANTS,
                agents=[
                    api.RoomAgentDispatch(
                        agent_name=agent_name,
                        deployment=deployment,
                        metadata=metadata,
                    )
                ],
            )
            token = token.with_room_config(room_config)

        return token.to_jwt()

    async def is_room_active(self, room_name: str) -> bool:
        """Return True if ``room_name`` currently exists on LiveKit; raise 503 on error."""
        self._require_configured()
        try:
            async with self._create_client() as lk:
                response = await asyncio.wait_for(
                    lk.room.list_rooms(api.ListRoomsRequest(names=[room_name])),
                    timeout=self._timeout_sec,
                )
        except (aiohttp.ClientError, api.TwirpError, TimeoutError, OSError) as exc:
            raise LiveKitUnavailableError() from exc

        return any(room.name == room_name for room in response.rooms)

    async def delete_room(self, room_name: str) -> None:
        """Delete ``room_name`` from LiveKit, ignoring NOT_FOUND cleanly."""
        self._require_configured()
        try:
            async with self._create_client() as lk:
                await asyncio.wait_for(
                    lk.room.delete_room(api.DeleteRoomRequest(room=room_name)),
                    timeout=self._timeout_sec,
                )
        except api.TwirpError as exc:
            if exc.code == api.TwirpErrorCode.NOT_FOUND or exc.status == 404:
                return
            raise LiveKitUnavailableError() from exc
        except (aiohttp.ClientError, TimeoutError, OSError) as exc:
            raise LiveKitUnavailableError() from exc


def get_livekit_service(request: Request) -> LiveKitService:
    """FastAPI dependency returning the app-level LiveKitService instance."""
    service: LiveKitService | None = getattr(request.app.state, "livekit_service", None)
    if service is None:
        service = LiveKitService(get_settings())
    return service


LiveKitServiceDep = Annotated[LiveKitService, Depends(get_livekit_service)]
