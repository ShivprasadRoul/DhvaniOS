"""OpenAI LLM provider implementation.

This module provides a concrete implementation of the LLMProvider protocol
using the OpenAI API (and compatible endpoints).
"""

from typing import Any, AsyncIterator, Optional

import openai

from core.agent_orchestration.adapter.LLM.llmProvider import LLMProvider
from core.agent_orchestration.adapter.schema.llm_types import (
    AssistantMessage,
    CompletedEvent,
    ErrorEvent,
    FinishReason,
    LLMCapabilities,
    LLMEvent,
    LLMRequest,
    LLMResponse,
    Message,
    MessageRole,
    Modalities,
    ReasoningConfig,
    ReasoningDeltaEvent,
    ReasoningEffort,
    SystemMessage,
    TextCompletedEvent,
    TextDeltaEvent,
    TokenUsage,
    ToolCall,
    ToolCallCompletedEvent,
    ToolCallDeltaEvent,
    ToolCallStartedEvent,
    ToolDefinition,
    ToolMessage,
    ToolResult,
    UsageEvent,
    UserMessage,
)


class OpenAILLMProvider(LLMProvider):
    """OpenAI LLM provider implementation.

    Supports both OpenAI's hosted API and compatible endpoints (e.g., Azure,
    local LLM servers) via base_url configuration.
    """

    def __init__(self, model: str = "gpt-4", api_key: Optional[str] = None, base_url: Optional[str] = None, timeout: int = 30):
        self.model = model
        self.api_key = api_key
        self.base_url = base_url
        self.timeout = timeout
        self._client: Optional[openai.AsyncOpenAI] = None
        self._active_requests: dict[str, Any] = {}

    def _get_client(self) -> openai.AsyncOpenAI:
        if self._client is None:
            self._client = openai.AsyncOpenAI(
                api_key=self.api_key,
                base_url=self.base_url,
                timeout=self.timeout,
            )
        return self._client

    def _build_messages(self, request: LLMRequest) -> list[dict[str, Any]]:
        messages = []
        for msg in request.messages:
            if isinstance(msg, SystemMessage):
                messages.append({"role": "system", "content": msg.content})
            elif isinstance(msg, UserMessage):
                user_content: Any = msg.content
                if msg.images or msg.audio:
                    content_parts = []
                    if msg.content:
                        content_parts.append({"type": "text", "text": msg.content})
                    for img in msg.images:
                        content_parts.append({
                            "type": "image_url",
                            "image_url": {"url": img},
                        })
                    for _ in msg.audio:
                        content_parts.append({
                            "type": "input_audio",
                            "input_audio": {"data": "base64_encoded_audio", "format": "wav"},
                        })
                    user_content = content_parts
                messages.append({"role": "user", "content": user_content})
            elif isinstance(msg, AssistantMessage):
                assistant_msg: dict[str, Any] = {"role": "assistant"}
                if msg.content:
                    assistant_msg["content"] = msg.content
                if msg.tool_calls:
                    assistant_msg["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": tc.arguments,
                            },
                        }
                        for tc in msg.tool_calls
                    ]
                messages.append(assistant_msg)
            elif isinstance(msg, ToolMessage):
                messages.append({
                    "role": "tool",
                    "content": msg.content,
                    "tool_call_id": msg.tool_call_id,
                })
        return messages

    def _build_tools(self, request: LLMRequest) -> Optional[list[dict[str, Any]]]:
        if not request.tools:
            return None
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.input_schema,
                    **({"strict": t.strict} if t.strict else {}),
                },
            }
            for t in request.tools
        ]

    def _build_tool_choice(self, request: LLMRequest) -> Optional[Any]:
        if not request.tool_choice:
            return None
        tc = request.tool_choice
        if tc.name:
            return {"type": "function", "function": {"name": tc.name}}
        return tc.type.value

    def _build_response_format(self, request: LLMRequest) -> Optional[dict[str, Any]]:
        if request.response_schema:
            return {
                "type": "json_schema",
                "json_schema": {
                    "name": "response",
                    "strict": True,
                    "schema": request.response_schema,
                },
            }
        if request.response_format:
            return {"type": request.response_format}
        return None

    def _map_finish_reason(self, reason: Optional[str]) -> FinishReason:
        mapping = {
            "stop": FinishReason.STOP,
            "length": FinishReason.LENGTH,
            "tool_calls": FinishReason.TOOL_CALLS,
            "content_filter": FinishReason.CONTENT_FILTER,
        }
        return mapping.get(reason or "", FinishReason.STOP)

    def _parse_tool_call(self, tc: Any) -> ToolCall:
        return ToolCall(
            id=tc.id or "",
            name=tc.function.name if tc.function else "",
            arguments=tc.function.arguments if tc.function else "{}",
            index=getattr(tc, "index", 0),
        )

    def _get_capabilities(self) -> LLMCapabilities:
        model_lower = self.model.lower()
        is_reasoning = any(m in model_lower for m in ("o1", "o3", "o4", "reasoning"))
        is_vision = any(m in model_lower for m in ("gpt-4", "gpt-4o", "gpt-4v", "o1", "o3"))
        supports_tools = not is_reasoning or "mini" in model_lower

        return LLMCapabilities(
            streaming=True,
            tool_calling=supports_tools,
            parallel_tool_calls=supports_tools,
            structured_output=True,
            json_schema=True,
            vision=is_vision,
            audio_input=False,
            reasoning=is_reasoning,
            reasoning_streaming=False,
            seed=True,
            cancellation=True,
            system_prompt=not is_reasoning,
            multi_turn=True,
            max_context_window=128000,
            max_output_tokens=16384,
            supported_modalities=[Modalities.TEXT] + ([Modalities.IMAGE] if is_vision else []),
            supported_parameters=[
                "temperature", "top_p", "max_tokens", "stop", "seed",
                "frequency_penalty", "presence_penalty", "tools", "tool_choice",
                "response_format", "reasoning_config",
            ],
        )

    async def generate(self, request: LLMRequest) -> LLMResponse:
        client = self._get_client()
        params: dict[str, Any] = {
            "model": request.model or self.model,
            "messages": self._build_messages(request),
            "stream": False,
        }

        if request.temperature is not None:
            params["temperature"] = request.temperature
        if request.top_p is not None:
            params["top_p"] = request.top_p
        if request.max_tokens is not None:
            params["max_tokens"] = request.max_tokens
        if request.stop:
            params["stop"] = request.stop
        if request.seed is not None:
            params["seed"] = request.seed
        if request.frequency_penalty is not None:
            params["frequency_penalty"] = request.frequency_penalty
        if request.presence_penalty is not None:
            params["presence_penalty"] = request.presence_penalty

        tools = self._build_tools(request)
        if tools:
            params["tools"] = tools
        tool_choice = self._build_tool_choice(request)
        if tool_choice:
            params["tool_choice"] = tool_choice

        response_format = self._build_response_format(request)
        if response_format:
            params["response_format"] = response_format

        response = await client.chat.completions.create(**params)

        choice = response.choices[0] if response.choices else None
        content = choice.message.content if choice and choice.message else None
        tool_calls = [
            self._parse_tool_call(tc)
            for tc in (choice.message.tool_calls if choice and choice.message else [])
        ]

        usage = TokenUsage()
        if response.usage:
            usage = TokenUsage(
                prompt_tokens=response.usage.prompt_tokens or 0,
                completion_tokens=response.usage.completion_tokens or 0,
                total_tokens=response.usage.total_tokens or 0,
            )

        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=self._map_finish_reason(choice.finish_reason if choice else None),
            usage=usage,
            model=response.model,
            request_id=request.request_id,
        )

    async def stream(self, request: LLMRequest) -> AsyncIterator[LLMEvent]:
        client = self._get_client()
        params: dict[str, Any] = {
            "model": request.model or self.model,
            "messages": self._build_messages(request),
            "stream": True,
            "stream_options": {"include_usage": True},
        }

        if request.temperature is not None:
            params["temperature"] = request.temperature
        if request.top_p is not None:
            params["top_p"] = request.top_p
        if request.max_tokens is not None:
            params["max_tokens"] = request.max_tokens
        if request.stop:
            params["stop"] = request.stop
        if request.seed is not None:
            params["seed"] = request.seed
        if request.frequency_penalty is not None:
            params["frequency_penalty"] = request.frequency_penalty
        if request.presence_penalty is not None:
            params["presence_penalty"] = request.presence_penalty

        tools = self._build_tools(request)
        if tools:
            params["tools"] = tools
        tool_choice = self._build_tool_choice(request)
        if tool_choice:
            params["tool_choice"] = tool_choice

        response_format = self._build_response_format(request)
        if response_format:
            params["response_format"] = response_format

        request_id = request.request_id or ""
        self._active_requests[request_id] = True

        try:
            stream = await client.chat.completions.create(**params)
            accumulated_tool_calls: dict[int, dict[str, str]] = {}

            async for chunk in stream:
                if request_id in self._active_requests and not self._active_requests.get(request_id, True):
                    break

                if hasattr(chunk, "usage") and chunk.usage:
                    yield UsageEvent(
                        usage=TokenUsage(
                            prompt_tokens=chunk.usage.prompt_tokens or 0,
                            completion_tokens=chunk.usage.completion_tokens or 0,
                            total_tokens=chunk.usage.total_tokens or 0,
                        )
                    )

                if not chunk.choices:
                    continue

                choice = chunk.choices[0]
                delta = choice.delta

                if delta and delta.content:
                    yield TextDeltaEvent(delta=delta.content)

                if delta and delta.tool_calls:
                    for tc_delta in delta.tool_calls:
                        idx = tc_delta.index or 0
                        if idx not in accumulated_tool_calls:
                            accumulated_tool_calls[idx] = {
                                "id": tc_delta.id or "",
                                "name": tc_delta.function.name if tc_delta.function and tc_delta.function.name else "",
                                "arguments": "",
                            }
                            yield ToolCallStartedEvent(
                                tool_call=ToolCall(
                                    id=accumulated_tool_calls[idx]["id"],
                                    name=accumulated_tool_calls[idx]["name"],
                                    arguments="",
                                    index=idx,
                                )
                            )

                        if tc_delta.id:
                            accumulated_tool_calls[idx]["id"] = tc_delta.id
                        if tc_delta.function and tc_delta.function.name:
                            accumulated_tool_calls[idx]["name"] = tc_delta.function.name
                        if tc_delta.function and tc_delta.function.arguments:
                            accumulated_tool_calls[idx]["arguments"] += tc_delta.function.arguments

                        yield ToolCallDeltaEvent(
                            tool_call=ToolCall(
                                id=accumulated_tool_calls[idx]["id"],
                                name=accumulated_tool_calls[idx]["name"],
                                arguments=accumulated_tool_calls[idx]["arguments"],
                                index=idx,
                            )
                        )

                if choice.finish_reason:
                    for idx in sorted(accumulated_tool_calls.keys()):
                        tc_data = accumulated_tool_calls[idx]
                        yield ToolCallCompletedEvent(
                            tool_call=ToolCall(
                                id=tc_data["id"],
                                name=tc_data["name"],
                                arguments=tc_data["arguments"],
                                index=idx,
                            )
                        )

                    yield CompletedEvent(
                        response=LLMResponse(
                            finish_reason=self._map_finish_reason(choice.finish_reason),
                            model=chunk.model if hasattr(chunk, "model") else "",
                            request_id=request_id,
                        )
                    )

        except Exception as e:
            yield ErrorEvent(error=str(e))
        finally:
            self._active_requests.pop(request_id, None)

    async def cancel(self, request_id: str) -> bool:
        if request_id in self._active_requests:
            self._active_requests[request_id] = False
            return True
        return False

    def get_capabilities(self) -> LLMCapabilities:
        return self._get_capabilities()

    async def health_check(self) -> bool:
        try:
            client = self._get_client()
            await client.models.list()
            return True
        except Exception:
            return False

    async def close(self):
        if self._client is not None:
            await self._client.close()
            self._client = None
        self._active_requests.clear()
