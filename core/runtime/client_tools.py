"""Client tools: the model calls them, the caller's app runs them.

Wire protocol is Pipecat's RTVI, so stock Pipecat clients work unchanged:

    model calls show_product      -> client gets `llm-function-call-in-progress`
                                     {tool_call_id, function_name, arguments}
    app runs it                   -> client sends `llm-function-call-result`
                                     {tool_call_id, function_name, arguments, result}

Pipecat's RTVIProcessor turns that answer into a `FunctionCallResultFrame` and
pushes it straight down the pipeline, past the LLM service, so the service would
never see the call finish (no timeout, no tool-loop cap). `ClientToolResultCatcher`
takes those frames off the pipeline and hands the result to the waiting handler,
which reports it through the normal `result_callback`.
"""

from __future__ import annotations

import asyncio
from typing import Any, Iterable

from loguru import logger
from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.frames.frames import Frame, FunctionCallResultFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.frameworks.rtvi import RTVIFunctionCallReportLevel
from pipecat.services.llm_service import FunctionCallParams

from core.agent.config import ClientToolSpec
from core.runtime.tools import tool_rounds_this_turn


class ClientToolBridge:
    """Per-session: turns client tool specs into LLM functions and matches answers to calls."""

    def __init__(self, specs: Iterable[ClientToolSpec], *, max_tool_loops: int = 5):
        self.specs = {s.name: s for s in specs}
        self.max_tool_loops = max_tool_loops
        self._pending: dict[str, asyncio.Future[Any]] = {}
        self._early: dict[str, Any] = {}  # answers that beat their handler
        self._finished: set[str] = set()  # answered, timed out or cancelled

    def __bool__(self) -> bool:
        return bool(self.specs)

    @property
    def names(self) -> set[str]:
        return set(self.specs)

    def owns(self, function_name: str) -> bool:
        return function_name in self.specs

    @property
    def pending(self) -> set[str]:
        return set(self._pending)

    # -- LLM side -------------------------------------------------------------

    def function_schemas(self) -> list[FunctionSchema]:
        return [self._schema(spec) for spec in self.specs.values()]

    def report_levels(self) -> dict[str, RTVIFunctionCallReportLevel]:
        """Client tools need name + arguments on the wire; everything else stays id-only."""
        levels = {"*": RTVIFunctionCallReportLevel.NONE}
        levels.update({name: RTVIFunctionCallReportLevel.ARGUMENTS for name in self.specs})
        return levels

    def _schema(self, spec: ClientToolSpec) -> FunctionSchema:
        async def handler(params: FunctionCallParams) -> None:
            await params.result_callback(await self._call(spec, params))

        return FunctionSchema(
            name=spec.name,
            description=spec.description,
            properties=spec.parameters.get("properties", {}),
            required=spec.parameters.get("required", []),
            handler=handler,
        )

    async def _call(self, spec: ClientToolSpec, params: FunctionCallParams) -> Any:
        call_id = params.tool_call_id
        messages = params.context.get_messages() if getattr(params, "context", None) else []
        if tool_rounds_this_turn(messages, call_id) >= self.max_tool_loops:
            logger.warning(f"tool loop limit ({self.max_tool_loops}) reached; refusing {spec.name}")
            return {"error": "Tool limit reached for this turn. Answer the user without calling tools."}
        if call_id in self._early:
            self._finished.add(call_id)
            return self._early.pop(call_id)

        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[call_id] = future
        try:
            return await asyncio.wait_for(future, timeout=spec.timeout_secs)
        except asyncio.TimeoutError:
            logger.warning(f"client tool {spec.name} [{call_id}] got no answer in {spec.timeout_secs}s")
            return {
                "error": f"The user's app did not respond, so {spec.name} did not happen. "
                "Don't call it again this turn: tell the user briefly and carry on."
            }
        finally:
            self._pending.pop(call_id, None)
            self._finished.add(call_id)

    # -- client side ------------------------------------------------------------

    def resolve(self, tool_call_id: str, result: Any) -> bool:
        """Deliver the app's answer. False if nothing is waiting: too late (dropped) or early (kept)."""
        if tool_call_id in self._finished:
            logger.warning(f"client tool answer for [{tool_call_id}] came after the call ended; dropped")
            return False
        future = self._pending.get(tool_call_id)
        if future is None:
            self._early[tool_call_id] = result
            return False
        if not future.done():
            future.set_result(result)
        return True

    def cancel_all(self) -> None:
        """The session is ending: stop waiting on the app."""
        for future in self._pending.values():
            if not future.done():
                future.cancel()
        self._pending.clear()
        self._early.clear()

    def catcher(self) -> "ClientToolResultCatcher":
        return ClientToolResultCatcher(self)


class ClientToolResultCatcher(FrameProcessor):
    """Takes client-tool answers off the pipeline and hands them to the bridge.

    Sits right after the transport input. Only downstream frames for client tools
    are caught; the LLM service's own result frames (and everything else) pass.
    """

    def __init__(self, bridge: ClientToolBridge, **kwargs: Any):
        super().__init__(**kwargs)
        self._bridge = bridge

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if (
            direction == FrameDirection.DOWNSTREAM
            and isinstance(frame, FunctionCallResultFrame)
            and self._bridge.owns(frame.function_name)
        ):
            self._bridge.resolve(frame.tool_call_id, frame.result)
            return
        await self.push_frame(frame, direction)
