"""Three-phase LiveKit interview agents: Intro -> Technical -> WrapUp.

State transitions live in InterviewState (code-owned). Each agent carries only the instructions
and tools needed for its current phase, keeping LLM context small and voice latency low.
"""

from __future__ import annotations

from livekit.agents import Agent, ChatContext, RunContext, function_tool

from caliber_agent.prompts import (
    build_intro_instructions,
    build_technical_instructions,
    build_wrap_up_instructions,
)
from caliber_agent.state import InterviewState


class IntroAgent(Agent):
    """Phase 1: Brief welcome, format expectations, and handoff into technical probing."""

    def __init__(self, state: InterviewState, chat_ctx: ChatContext | None = None) -> None:
        super().__init__(
            instructions=build_intro_instructions(state),
            chat_ctx=chat_ctx,
        )

    async def on_enter(self) -> None:
        await self.session.generate_reply(
            instructions=(
                "Greet the candidate warmly in two or three short spoken sentences, mention "
                "the role and interview format briefly, and ask if they are ready to start."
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

    async def on_enter(self) -> None:
        topic = self.session.userdata.current_topic
        if topic is None:
            return
        await self.session.generate_reply(
            instructions=(
                f"Transition smoothly in one brief phrase into topic 1 ({topic.title}) and "
                "ask the opening question naturally in plain speech."
            )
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
            f"Advanced to topic {state.current_topic_number} of {state.total_topics}: "
            f"{next_topic.title}. Opening question: {next_topic.opening_question}"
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
                "Thank the candidate warmly in two or three short spoken sentences, note that "
                "the interview is complete and their detailed feedback report will be ready "
                "shortly, and ask if they have any quick closing question."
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
