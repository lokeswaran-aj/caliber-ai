"""Three-phase LiveKit interview agents: Intro -> Technical -> WrapUp.

State transitions live in InterviewState (code-owned). Each agent carries only the instructions
and tools needed for its current phase, keeping LLM context small and voice latency low.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from livekit.agents import Agent, ChatContext, ChatMessage, RunContext, function_tool

from caliber_agent.prompts import (
    INTERVIEWER_NAME,
    build_intro_instructions,
    build_technical_instructions,
    build_wrap_up_instructions,
    resolve_interviewer_title,
)
from caliber_agent.state import InterviewState


class IntroAgent(Agent):
    """Phase 1: Brief welcome, format expectations, and handoff into technical probing."""

    def __init__(
        self,
        state: InterviewState,
        chat_ctx: ChatContext | None = None,
        on_ready: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        super().__init__(
            instructions=build_intro_instructions(state),
            chat_ctx=chat_ctx,
        )
        self._state = state
        self._on_ready = on_ready

    async def on_enter(self) -> None:
        if self._on_ready is not None:
            await self._on_ready()
        interviewer_title = resolve_interviewer_title(self._state.brief.role_title)
        await self.session.generate_reply(
            instructions=(
                "Greet the candidate warmly in two very short spoken sentences (under 25 words "
                f"total): introduce yourself as {INTERVIEWER_NAME}, a {interviewer_title} (do NOT "
                "call yourself a 'technical interviewer' or 'AI interviewer'), briefly say we'll "
                "chat through a few projects and technical scenarios without reciting the full "
                "formal job title or company summary, and ask if they are ready to start."
            )
        )

    @function_tool()
    async def start_technical_round(
        self,
        context: RunContext[InterviewState],
    ) -> TechnicalInterviewerAgent:
        """Start the technical interview as soon as the candidate signals readiness.

        Do not call this before greeting the candidate, and do not wait for exact wording once
        the candidate says they are ready to begin.
        """
        state = context.userdata
        state.start_technical()
        return TechnicalInterviewerAgent(
            state=state,
            chat_ctx=self.chat_ctx.copy(exclude_instructions=True),
        )


class TechnicalInterviewerAgent(Agent):
    """Phase 2: Probing active topic one at a time, nudging when vague, advancing cleanly."""

    def __init__(self, state: InterviewState, chat_ctx: ChatContext | None = None) -> None:
        super().__init__(
            instructions=build_technical_instructions(state),
            chat_ctx=chat_ctx,
        )
        self._state = state
        self._budget_notified_topics: set[str] = set()
        self._last_advance_speech_handle: object | None = None

    async def on_enter(self) -> None:
        topic = self._state.current_topic
        if topic is None:
            return
        await self.session.generate_reply(
            instructions=(
                "Start topic 1 naturally in 1 or 2 short spoken sentences (under 25 words total). "
                "Use only a brief 2 to 5 word cue from your active topic notes and ask ONE crisp "
                "opening question — do NOT read out the full topic title, resume bullets, "
                "metrics, or internal angle verbatim."
            )
        )

    async def on_user_turn_completed(
        self,
        turn_ctx: ChatContext,
        new_message: ChatMessage,
    ) -> None:
        """Inject a one-time pacing reminder once the active topic exceeds its time budget."""
        topic = self._state.current_topic
        if (
            topic is None
            or not self._state.is_over_topic_budget
            or topic.id in self._budget_notified_topics
        ):
            return

        self._budget_notified_topics.add(topic.id)
        elapsed_min = self._state.topic_elapsed_seconds / 60.0
        turn_ctx.add_message(
            role="system",
            content=(
                f"Pacing notice: ~{elapsed_min:.1f} minutes have elapsed on topic "
                f"'{topic.title}' (target: {topic.target_minutes} min). Wrap up this topic "
                "now by calling `advance_topic(outcome_summary)`."
            ),
        )

    @function_tool()
    async def advance_topic(
        self,
        context: RunContext[InterviewState],
        outcome_summary: str,
    ) -> WrapUpAgent | str:
        """Finish the active topic and fetch the next topic (or hand off to wrap-up).

        MANDATORY: Call this tool BEFORE switching to any new topic or wrapping up — never invent
        or ask a new topic on your own without calling advance_topic first.
        Call ONLY after probing the candidate with follow-ups and either they covered the key
        concepts, remained stuck after nudging, or the topic time budget elapsed.
        Do NOT call this after a single vague answer or an off-topic remark.
        """
        speech_handle = getattr(context, "speech_handle", None)
        if speech_handle is not None and speech_handle is self._last_advance_speech_handle:
            return (
                "Topic already advanced in this turn. Ask the active topic's opening question "
                "before calling advance_topic again."
            )
        self._last_advance_speech_handle = speech_handle

        state = context.userdata
        has_next = state.advance_topic(outcome_summary)
        if not has_next:
            return WrapUpAgent(
                state=state,
                chat_ctx=self.chat_ctx.copy(exclude_instructions=True),
            )

        await self.update_instructions(build_technical_instructions(state))
        next_topic = state.current_topic
        assert next_topic is not None
        return (
            f"Advanced to topic {state.current_topic_number} of {state.total_topics} "
            f"(internal label: {next_topic.title}; internal angle: {next_topic.opening_question}). "
            "Pivot with a 2 to 5 word cue and ONE short spoken question under 25 words — do NOT "
            "recite the label, resume bullets, metrics, or internal angle verbatim."
        )


class WrapUpAgent(Agent):
    """Phase 3: Warm closing with graceful session shutdown via end_interview."""

    def __init__(self, state: InterviewState, chat_ctx: ChatContext | None = None) -> None:
        super().__init__(
            instructions=build_wrap_up_instructions(state),
            chat_ctx=chat_ctx,
        )

    async def on_enter(self) -> None:
        await self.session.generate_reply(
            instructions=(
                "Thank the candidate warmly in two or three short spoken sentences, confirm that "
                "their interview is complete, and ask if they have any quick closing question "
                "before wrapping up."
            )
        )

    @function_tool()
    async def end_interview(self, context: RunContext[InterviewState]) -> str:
        """Gracefully end the interview call once the candidate has no more questions or says bye.

        Do NOT call this if the candidate just asked a closing question — answer briefly first,
        and only call end_interview once they are ready to finish.
        """
        context.disallow_interruptions()
        self.session.shutdown(drain=True)
        return "Interview session will close after your brief final goodbye."
