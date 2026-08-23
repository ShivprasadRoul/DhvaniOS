"""LLM service wrapper for provider-agnostic LLM interactions.

The orchestration code depends only on this service, never on a concrete
provider implementation. All requests and responses are normalized.
"""

from typing import AsyncIterator, Optional

from core.agent_orchestration.adapter.LLM.llmProvider import LLMProvider
from core.agent_orchestration.adapter.schema.llm_types import (
    LLMCapabilities,
    LLMEvent,
    LLMRequest,
    LLMResponse,
)


class LLMService:
    """Provider-agnostic entry point for LLM interactions.

    Wraps a concrete LLMProvider and provides a clean interface
    for the DhwaniOS runtime.
    """

    def __init__(self, provider: LLMProvider):
        self.provider = provider

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Generate a complete response for the given request."""
        return await self.provider.generate(request)

    async def stream(self, request: LLMRequest) -> AsyncIterator[LLMEvent]:
        """Stream normalized events as generation progresses."""
        if not request.stream:
            request.stream = True

        async for event in self.provider.stream(request):
            yield event

    async def cancel(self, request_id: str) -> bool:
        """Cancel an in-progress generation."""
        return await self.provider.cancel(request_id)

    def get_capabilities(self) -> LLMCapabilities:
        """Return the capabilities of this provider/model."""
        return self.provider.get_capabilities()

    async def health_check(self) -> bool:
        """Check if the provider is reachable and healthy."""
        return await self.provider.health_check()

    async def close(self):
        """Close any resources used by the provider."""
        await self.provider.close()
