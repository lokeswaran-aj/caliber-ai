"""Reconnect grace window and hard max-duration controller for live interview rooms."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from livekit import rtc

from caliber_agent.state import InterviewState

logger = logging.getLogger("caliber_agent.reconnect")


def _consume_future_exception(fut: asyncio.Future[Any]) -> None:
    if fut.cancelled():
        return
    exc = fut.exception()
    if exc is not None:
        logger.debug("Ignored async interrupt future error: %s", exc)


class ReconnectGraceController:
    """Manages candidate disconnect grace window, topic timer pause, and call duration cap.

    Attach handlers BEFORE ``ctx.connect()`` / ``/started`` and call ``activate()`` right after
    ``/started`` succeeds so zero disconnect events are lost during startup.
    """

    def __init__(
        self,
        *,
        room: Any,
        session: Any,
        state: InterviewState,
        candidate_identity: str,
        grace_seconds: float = 60.0,
        max_duration_seconds: float = 1800.0,
    ) -> None:
        self._room = room
        self._session = session
        self._state = state
        self._candidate_identity = candidate_identity
        self._grace_seconds = max(0.0, float(grace_seconds))
        self._max_duration_seconds = max(0.0, float(max_duration_seconds))

        self.active = False
        self.closing = False
        self.grace_task: asyncio.Task[None] | None = None
        self.max_duration_task: asyncio.Task[None] | None = None
        self.welcome_back_task: asyncio.Task[None] | None = None

    def attach(self) -> None:
        """Register room and session lifecycle listeners (dormant until ``activate()``)."""
        self._room.on("participant_disconnected", self._on_participant_disconnected)
        self._room.on("participant_connected", self._on_participant_connected)
        self._room.on("disconnected", self._on_room_disconnected)
        self._session.on("close", self._on_session_close)

    def _is_room_connected(self) -> bool:
        is_connected = getattr(self._room, "isconnected", None)
        if callable(is_connected):
            return bool(is_connected())
        return True

    def _is_candidate_present(self) -> bool:
        participants = getattr(self._room, "remote_participants", None)
        if not participants:
            return False
        if isinstance(participants, dict):
            if self._candidate_identity in participants:
                return True
            return any(
                getattr(p, "identity", None) == self._candidate_identity
                for p in participants.values()
            )
        return any(getattr(p, "identity", None) == self._candidate_identity for p in participants)

    def activate(self) -> None:
        """Enable reconnect handling, arm max-duration cap, and check immediate presence."""
        if self.closing:
            return
        self.active = True

        if self._max_duration_seconds > 0 and self.max_duration_task is None:
            self.max_duration_task = asyncio.create_task(self._run_max_duration_cap())

        if not self._is_room_connected():
            self.shutdown_immediately(reason="room_disconnected_before_start")
            return

        if not self._is_candidate_present():
            logger.info(
                "Candidate %s already absent right after /started; starting %ss grace timer",
                self._candidate_identity,
                self._grace_seconds,
            )
            self._start_grace_window()

    def _safe_interrupt(self) -> None:
        try:
            result = self._session.interrupt(force=True)
            if isinstance(result, asyncio.Future):
                result.add_done_callback(_consume_future_exception)
        except Exception as exc:
            logger.debug("Ignoring session.interrupt(force=True) failure: %s", exc)

    def _start_grace_window(self) -> None:
        self._state.pause_topic_timer()
        # Schedule the grace timeout FIRST so an interrupt() error never strands the room.
        if self.grace_task is None or self.grace_task.done():
            self.grace_task = asyncio.create_task(self._run_grace_timeout())
        self._safe_interrupt()

    async def _run_grace_timeout(self) -> None:
        try:
            await asyncio.sleep(self._grace_seconds)
        except asyncio.CancelledError:
            return
        if self.closing:
            return
        logger.info(
            "Candidate %s did not reconnect within %.1fs; closing live interview session",
            self._candidate_identity,
            self._grace_seconds,
        )
        self.shutdown_immediately(reason="reconnect_grace_expired")

    async def _run_max_duration_cap(self) -> None:
        try:
            await asyncio.sleep(self._max_duration_seconds)
        except asyncio.CancelledError:
            return
        if self.closing:
            return
        logger.warning(
            "Max interview duration (%.1fs) reached for %s; closing session",
            self._max_duration_seconds,
            self._candidate_identity,
        )
        self.shutdown_immediately(reason="max_duration_exceeded")

    async def _send_welcome_back(self) -> None:
        if self.closing:
            return
        try:
            await self._session.generate_reply(
                instructions=(
                    "Welcome the candidate back briefly in one warm spoken sentence now that "
                    "their connection is restored, and continue naturally where you left off."
                )
            )
        except Exception as exc:
            logger.warning("Welcome-back reply skipped after reconnect: %s", exc)

    def _on_participant_disconnected(self, participant: Any) -> None:
        if not self.active or self.closing:
            return
        if getattr(participant, "identity", None) != self._candidate_identity:
            return

        reason = getattr(participant, "disconnect_reason", None)
        if reason == rtc.DisconnectReason.ROOM_DELETED:
            logger.info("Room deleted while candidate %s disconnected; shutting down", reason)
            self.shutdown_immediately(reason="room_deleted")
            return

        logger.info(
            "Candidate %s disconnected (reason=%s); pausing topic timer for %.1fs grace",
            self._candidate_identity,
            reason,
            self._grace_seconds,
        )
        self._start_grace_window()

    def _on_participant_connected(self, participant: Any) -> None:
        if not self.active or self.closing:
            return
        if getattr(participant, "identity", None) != self._candidate_identity:
            return
        if self.grace_task is None or self.grace_task.done():
            return

        logger.info(
            "Candidate %s reconnected within grace window; resuming interview",
            self._candidate_identity,
        )
        self.grace_task.cancel()
        self.grace_task = None
        self._state.resume_topic_timer()
        self.welcome_back_task = asyncio.create_task(self._send_welcome_back())

    def _on_room_disconnected(self, *_args: Any) -> None:
        if not self.active or self.closing:
            return
        self.shutdown_immediately(reason="room_disconnected")

    def _on_session_close(self, _ev: Any = None) -> None:
        self.closing = True
        self.cancel_timers()

    def shutdown_immediately(self, *, reason: str) -> None:
        """Mark closing, cancel all timers, and request immediate session shutdown."""
        if self.closing:
            return
        self.closing = True
        self.cancel_timers()
        logger.info("Shutting down live interview session (%s)", reason)
        try:
            self._session.shutdown(drain=False)
        except Exception as exc:
            logger.debug("Ignoring session.shutdown(drain=False) error: %s", exc)

    def cancel_timers(self) -> None:
        """Cancel any pending grace, max-duration, or welcome-back background tasks."""
        for task_attr in ("grace_task", "max_duration_task", "welcome_back_task"):
            task = getattr(self, task_attr, None)
            if task is not None and not task.done():
                task.cancel()
            setattr(self, task_attr, None)
