"""The end-call tool: the agent says goodbye, then hangs up.

The handler queues the goodbye as speech and then an `EndWorkerFrame`, both
downstream from the LLM, so the pipeline flushes the goodbye audio to the
caller before it ends. The model is not run again after the call.
"""

from __future__ import annotations

from loguru import logger
from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.frames.frames import EndWorkerFrame, FunctionCallResultProperties, TTSSpeakFrame
from pipecat.services.llm_service import FunctionCallParams

from core.agent.config import EndCallToolSpec

END_REASON = "ended_by_agent"


class EndCall:
    """Per-session end-call tool. `requested` tells the host the agent hung up."""

    def __init__(self, spec: EndCallToolSpec):
        self.spec = spec
        self.requested = False

    @property
    def name(self) -> str:
        return self.spec.name

    def function_schema(self) -> FunctionSchema:
        return FunctionSchema(
            name=self.spec.name,
            description=self.spec.description,
            properties={
                "goodbye": {
                    "type": "string",
                    "description": "Closing words, spoken to the user just before the call ends.",
                }
            },
            required=["goodbye"],
            handler=self._handle,
        )

    async def _handle(self, params: FunctionCallParams) -> None:
        done = FunctionCallResultProperties(run_llm=False)
        if self.requested:  # a second call while already hanging up
            await params.result_callback({"ok": True, "status": "already ending"}, properties=done)
            return
        self.requested = True
        goodbye = str((params.arguments or {}).get("goodbye") or "").strip()
        logger.info(f"agent is ending the call (goodbye: {goodbye!r})")
        await params.result_callback({"ok": True, "status": "call ending"}, properties=done)
        if goodbye:
            await params.llm.push_frame(TTSSpeakFrame(goodbye))
        await params.llm.push_frame(EndWorkerFrame(reason=END_REASON))
