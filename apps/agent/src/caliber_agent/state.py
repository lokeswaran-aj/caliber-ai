"""Code-owned interview state machine stored in LiveKit AgentSession.userdata."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal
from uuid import uuid4

from caliber_agent.fixtures import InterviewBrief, InterviewTopic

InterviewPhase = Literal["intro", "technical", "wrap_up"]
EventType = Literal["phase_change", "topic_start", "topic_end"]


@dataclass(slots=True)
class TopicEvent:
    """Timestamped phase or topic boundary logged by Python code (never the LLM)."""

    event_type: EventType
    timestamp: float
    phase: InterviewPhase
    topic_id: str | None = None
    summary: str = ""


@dataclass
class InterviewState:
    """Mutable interview progression state shared across Intro, Technical, and WrapUp agents."""

    brief: InterviewBrief
    session_id: str = field(default_factory=lambda: uuid4().hex[:12])
    interview_id: str | None = None
    clock: Callable[[], float] = field(default=time.time, repr=False)
    phase: InterviewPhase = "intro"
    current_topic_index: int = 0
    started_at: float = field(init=False)
    current_topic_started_at: float | None = None
    _topic_paused_at: float | None = field(default=None, init=False, repr=False)
    _topic_paused_total: float = field(default=0.0, init=False, repr=False)
    topic_summaries: dict[str, str] = field(default_factory=dict)
    events: list[TopicEvent] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.started_at = self.clock()
        self.events.append(
            TopicEvent(
                event_type="phase_change",
                timestamp=self.started_at,
                phase="intro",
            )
        )

    @property
    def total_topics(self) -> int:
        return len(self.brief.topics)

    @property
    def current_topic(self) -> InterviewTopic | None:
        if self.phase != "technical":
            return None
        if 0 <= self.current_topic_index < self.total_topics:
            return self.brief.topics[self.current_topic_index]
        return None

    @property
    def current_topic_number(self) -> int:
        return self.current_topic_index + 1 if self.current_topic is not None else 0

    @property
    def topic_elapsed_seconds(self) -> float:
        if self.current_topic_started_at is None:
            return 0.0
        end = self._topic_paused_at if self._topic_paused_at is not None else self.clock()
        return max(0.0, (end - self.current_topic_started_at) - self._topic_paused_total)

    def pause_topic_timer(self) -> None:
        """Pause elapsed topic timing while a candidate is temporarily disconnected."""
        if self._topic_paused_at is not None:
            return
        self._topic_paused_at = self.clock()

    def resume_topic_timer(self) -> None:
        """Resume elapsed topic timing after the candidate reconnects."""
        if self._topic_paused_at is None:
            return
        if self.current_topic_started_at is not None:
            self._topic_paused_total += max(0.0, self.clock() - self._topic_paused_at)
        self._topic_paused_at = None

    @property
    def is_over_topic_budget(self) -> bool:
        topic = self.current_topic
        if topic is None:
            return False
        return self.topic_elapsed_seconds >= topic.target_minutes * 60

    def start_technical(self) -> InterviewTopic:
        """Transition from intro into the first technical topic (idempotent once started)."""
        if self.phase == "wrap_up":
            raise RuntimeError("Cannot start technical round after wrap_up has begun.")
        if self.phase == "technical" and self.current_topic is not None:
            return self.current_topic

        now = self.clock()
        self.phase = "technical"
        self.current_topic_index = 0
        self.current_topic_started_at = now
        self._topic_paused_total = 0.0
        if self._topic_paused_at is not None:
            # Stay paused if the candidate is still disconnected during transition.
            self._topic_paused_at = now
        first_topic = self.brief.topics[0]

        self.events.append(
            TopicEvent(
                event_type="phase_change",
                timestamp=now,
                phase="technical",
            )
        )
        self.events.append(
            TopicEvent(
                event_type="topic_start",
                timestamp=now,
                phase="technical",
                topic_id=first_topic.id,
            )
        )
        return first_topic

    def advance_topic(self, outcome_summary: str) -> bool:
        """Close the active topic and advance to the next one, or enter wrap_up when done.

        Returns True if another technical topic is now active, or False when moving to wrap_up
        (or when called outside the technical phase).
        """
        topic = self.current_topic
        if topic is None:
            return False

        now = self.clock()
        cleaned_summary = outcome_summary.strip()
        self.topic_summaries[topic.id] = cleaned_summary
        self.events.append(
            TopicEvent(
                event_type="topic_end",
                timestamp=now,
                phase="technical",
                topic_id=topic.id,
                summary=cleaned_summary,
            )
        )

        next_index = self.current_topic_index + 1
        if next_index < self.total_topics:
            self.current_topic_index = next_index
            self.current_topic_started_at = now
            self._topic_paused_total = 0.0
            if self._topic_paused_at is not None:
                # Stay paused if a tool call finished while the candidate was disconnected.
                self._topic_paused_at = now
            next_topic = self.brief.topics[next_index]
            self.events.append(
                TopicEvent(
                    event_type="topic_start",
                    timestamp=now,
                    phase="technical",
                    topic_id=next_topic.id,
                )
            )
            return True

        self.phase = "wrap_up"
        self.current_topic_started_at = None
        self._topic_paused_at = None
        self._topic_paused_total = 0.0
        self.events.append(
            TopicEvent(
                event_type="phase_change",
                timestamp=now,
                phase="wrap_up",
            )
        )
        return False
