"""Pluggable "brain": bring your own agent for the LLM slot (Pipecat-free).

By default the LLM slot is a native model service (OpenAI etc.) driven by the
agent's prompt and tools. A `Brain` replaces it with any code you like: a
LangGraph/CrewAI agent, a rules engine, a RAG chain, or a service in another
language behind HTTP. The runtime handles speech, turn-taking and
interruptions; the brain only turns conversation into reply text.

    class EchoBrain(Brain):
        async def respond(self, request):
            yield f"You said: {request.last_user_text}"

    agent = VoiceAgent(name="echo", brain=EchoBrain())

Reply text is streamed: yield it in pieces as it is generated and speech
starts on the first sentence. If the caller interrupts, the async generator is
cancelled (`asyncio.CancelledError` is raised inside it).
"""

from __future__ import annotations

import inspect
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable, Optional, Union, cast

from core.agent.tool import Tool


@dataclass
class Message:
    """One conversation turn. `role` is "user" or "assistant"."""

    role: str
    content: str


@dataclass
class BrainRequest:
    """What a brain receives for each user turn."""

    instructions: str
    """The agent's composed system prompt (persona + prompt + language rule)."""

    messages: list[Message]
    """Conversation so far, oldest first; the last item is the new user turn."""

    tools: list[Tool] = field(default_factory=list)
    """The agent's tools. A brain may call them itself via `await tool.execute(args)`."""

    session_id: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def last_user_text(self) -> str:
        for message in reversed(self.messages):
            if message.role == "user":
                return message.content
        return ""


class Brain(ABC):
    """Base class for a custom agent in the LLM slot."""

    async def setup(self) -> None:
        """Called once when the session starts (open clients, warm caches)."""

    @abstractmethod
    def respond(self, request: BrainRequest) -> AsyncIterator[str]:
        """Yield reply text for the latest user turn. Must be an async generator."""

    async def close(self) -> None:
        """Called once when the session ends."""


BrainFn = Callable[[BrainRequest], Union[AsyncIterator[str], Awaitable[str], str]]


class FunctionBrain(Brain):
    """Adapts a plain function into a Brain.

    The function may be an async generator (streamed), an async function
    returning the full reply, or a sync function returning a string.
    """

    def __init__(self, fn: BrainFn):
        self.fn = fn

    async def respond(self, request: BrainRequest) -> AsyncIterator[str]:
        result = self.fn(request)
        if inspect.isasyncgen(result):
            async for chunk in cast(AsyncIterator[str], result):
                yield chunk
            return
        if inspect.isawaitable(result):
            result = await result
        if result:
            yield str(result)


class HTTPBrain(Brain):
    """Calls an external agent over HTTP, so brains can live in any language.

    Request: `POST url` with JSON
    `{"instructions", "messages": [{"role", "content"}], "session_id", "metadata"}`.

    Response, either:
    - `text/plain` (optionally chunked/streamed): the reply text as it arrives, or
    - `application/json`: `{"text": "..."}`.
    """

    def __init__(
        self,
        url: str,
        *,
        headers: Optional[dict[str, str]] = None,
        timeout: float = 30.0,
        transport: Any = None,
    ):
        self.url = url
        self.headers = headers or {}
        self.timeout = timeout
        self._transport = transport  # httpx transport, injectable for tests
        self._client = None

    async def setup(self) -> None:
        import httpx

        self._client = httpx.AsyncClient(headers=self.headers, timeout=self.timeout, transport=self._transport)

    async def respond(self, request: BrainRequest) -> AsyncIterator[str]:
        if self._client is None:
            await self.setup()
        assert self._client is not None
        payload = {
            "instructions": request.instructions,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "session_id": request.session_id,
            "metadata": request.metadata,
        }
        async with self._client.stream("POST", self.url, json=payload) as response:
            response.raise_for_status()
            if response.headers.get("content-type", "").startswith("application/json"):
                body = json.loads(await response.aread())
                if body.get("text"):
                    yield body["text"]
                return
            async for chunk in response.aiter_text():
                if chunk:
                    yield chunk

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


def as_brain(value: Union[Brain, BrainFn]) -> Brain:
    """Accept a Brain instance or a plain function."""
    if isinstance(value, Brain):
        return value
    if callable(value):
        return FunctionBrain(value)
    raise TypeError(f"Expected a Brain or a callable, got {type(value).__name__}")
