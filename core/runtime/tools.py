"""Expose our `Tool`s to Pipecat LLM services, with a per-turn tool-loop cap."""

from __future__ import annotations

import json
from typing import Any, Iterable

from loguru import logger
from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
from pipecat.services.llm_service import FunctionCallParams

from core.agent.tool import Tool


def tool_rounds_this_turn(messages: Iterable[Any], current_call_id: str | None = None) -> int:
    """Count tool-call rounds since the last user message, excluding the current call."""
    rounds = 0
    for m in messages:
        if not isinstance(m, dict):
            continue
        if m.get("role") == "user":
            rounds = 0
        elif m.get("role") == "assistant" and m.get("tool_calls"):
            ids = {tc.get("id") for tc in m["tool_calls"] if isinstance(tc, dict)}
            if current_call_id not in ids:
                rounds += 1
    return rounds


def as_result(value: Any) -> Any:
    """Pipecat JSON-encodes tool results itself: hand it data, not a JSON string."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def to_pipecat_function(tool: Tool, *, max_tool_loops: int = 5) -> FunctionSchema:
    schema = tool.definition.input_schema

    async def handler(params: FunctionCallParams) -> None:
        messages = params.context.get_messages() if getattr(params, "context", None) else []
        if tool_rounds_this_turn(messages, getattr(params, "tool_call_id", None)) >= max_tool_loops:
            logger.warning(f"tool loop limit ({max_tool_loops}) reached; refusing {tool.name}")
            await params.result_callback(
                {"error": "Tool limit reached for this turn. Answer the user without calling tools."}
            )
            return
        try:
            result = as_result(await tool.execute(dict(params.arguments or {})))
        except Exception as e:
            logger.exception(f"tool {tool.name} failed")
            result = {"error": f"{tool.name} failed: {e}"}
        await params.result_callback(result)

    return FunctionSchema(
        name=tool.name,
        description=tool.description,
        properties=schema.get("properties", {}),
        required=schema.get("required", []),
        handler=handler,
    )


def to_tools_schema(tools: list[Tool], *, max_tool_loops: int = 5) -> ToolsSchema | None:
    if not tools:
        return None
    return ToolsSchema(standard_tools=[to_pipecat_function(t, max_tool_loops=max_tool_loops) for t in tools])
