"""LLM provider protocol for DhvaniOS.

Defines the normalized interface that all LLM providers must implement.
The runtime depends only on this protocol, never on provider SDKs directly.
"""

from typing import AsyncIterator, Optional, Protocol, runtime_checkable

from core.agent_orchestration.adapter.schema.llm_types import (
    LLMCapabilities,
    LLMEvent,
    LLMRequest,
    LLMResponse,
)


@runtime_checkable
class LLMProvider(Protocol):
    """Every concrete LLM provider implements this interface.

    The contract is:
        Message → Event Stream → Tool Calls → Completion

    OpenAI, Anthropic, Gemini, Groq, Sarvam, Ollama, vLLM, etc.
    are just implementations underneath.
    """

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Generate a complete response for the given request.

        Args:
            request: Normalized LLM request.

        Returns:
            Normalized LLM response with content, tool calls, and usage.
        """
        ...

    async def stream(self, request: LLMRequest) -> AsyncIterator[LLMEvent]:
        """Stream normalized events as generation progresses.

        Events are emitted in order:
            text.delta / reasoning.delta / tool_call.delta
            → text.completed / tool_call.completed
            → usage
            → completed

        Args:
            request: Normalized LLM request.

        Yields:
            LLMEvent instances (TextDeltaEvent, ToolCallDeltaEvent, etc.)
        """
        ...

    async def cancel(self, request_id: str) -> bool:
        """Cancel an in-progress generation.

        Args:
            request_id: The ID of the request to cancel.

        Returns:
            True if cancellation was successful, False otherwise.
        """
        ...

    def get_capabilities(self) -> LLMCapabilities:
        """Return the capabilities of this provider/model combination.

        The runtime uses this to decide behavior:
            Agent requests parallel tools
            → capabilities.parallel_tool_calls check
            → Supported? execute normally : fallback / sequential

        Returns:
            LLMCapabilities describing supported features.
        """
        ...

    async def health_check(self) -> bool:
        """Check if the provider is reachable and healthy.

        Returns:
            True if healthy, False otherwise.
        """
        ...

    async def close(self):
        """Close any resources used by the provider."""
        ...
