"""Runs a custom `Brain` in the pipeline's LLM slot.

Subclasses Pipecat's LLMService so the rest of the pipeline (context
aggregators, TTS, RTVI client events, metrics) treats it like any model. An
interruption cancels frame processing, which cancels the brain's generator.
"""

from __future__ import annotations

import asyncio
from typing import Any, Iterable, Optional

from loguru import logger
from pipecat.frames.frames import (
    CancelFrame,
    EndFrame,
    Frame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    StartFrame,
)
from pipecat.processors.frame_processor import FrameDirection
from pipecat.services.llm_service import LLMService
from pipecat.services.settings import LLMSettings

from core.agent.brain import Brain, BrainRequest, Message
from core.agent.tool import Tool


def context_to_messages(raw_messages: Iterable[Any]) -> list[Message]:
    """Plain user/assistant turns from a Pipecat context (drops system, tool and empty turns)."""
    messages: list[Message] = []
    for m in raw_messages:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        content = m.get("content")
        if isinstance(content, list):
            content = " ".join(
                part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text"
            )
        if isinstance(content, str) and content.strip():
            messages.append(Message(role=m["role"], content=content))
    return messages


class BrainLLMService(LLMService):
    def __init__(
        self,
        brain: Brain,
        *,
        instructions: str,
        tools: Optional[list[Tool]] = None,
        session_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
        **kwargs,
    ):
        super().__init__(
            # Sampling settings don't apply to a brain; set them explicitly so
            # Pipecat's completeness check stays quiet.
            settings=LLMSettings(
                model=f"brain:{type(brain).__name__}",
                system_instruction=None,
                temperature=None,
                max_tokens=None,
                top_p=None,
                top_k=None,
                frequency_penalty=None,
                presence_penalty=None,
                seed=None,
                filter_incomplete_user_turns=False,
                user_turn_completion_config=None,
            ),
            **kwargs,
        )
        self._brain = brain
        self._instructions = instructions
        self._tools = tools or []
        self._session_id = session_id
        self._metadata = metadata or {}

    @property
    def brain(self) -> Brain:
        return self._brain

    def can_generate_metrics(self) -> bool:
        return True

    async def start(self, frame: StartFrame):
        await super().start(frame)
        await self._brain.setup()

    async def stop(self, frame: EndFrame):
        await super().stop(frame)
        await self._brain.close()

    async def cancel(self, frame: CancelFrame):
        await super().cancel(frame)
        await self._brain.close()

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if not isinstance(frame, LLMContextFrame):
            await self.push_frame(frame, direction)
            return
        if getattr(frame, "speculation", False):
            return  # brains answer committed turns only

        request = BrainRequest(
            instructions=self._instructions,
            messages=context_to_messages(frame.context.get_messages()),
            tools=self._tools,
            session_id=self._session_id,
            metadata=self._metadata,
        )

        await self.push_frame(LLMFullResponseStartFrame())
        await self.start_processing_metrics()
        await self.start_ttfb_metrics()
        try:
            async for chunk in self._brain.respond(request):
                if chunk:
                    await self.stop_ttfb_metrics()
                    await self.push_frame(LLMTextFrame(chunk))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.exception(f"{self}: brain {type(self._brain).__name__} failed")
            await self.push_error(error_msg=f"Brain error: {e}", exception=e)
        finally:
            await self.stop_processing_metrics()
        await self.push_frame(LLMFullResponseEndFrame())
