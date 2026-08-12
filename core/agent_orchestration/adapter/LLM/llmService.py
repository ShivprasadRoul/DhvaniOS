from typing import Any, AsyncIterator, Optional

from core.agent_orchestration.adapter.LLM.llmProvider import LLMProvider
from core.agent_orchestration.adapter.schema.llm_adapter_schema import LLMAdapterSchema


class LLMService:
    """Provider-agnostic entry point for LLM interactions."""

    def __init__(self, config: LLMAdapterSchema, provider: LLMProvider):
        self.config = config
        self.provider = provider

    async def generate(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        """Generate a full response for the given prompt."""
        return await self.provider.generate(
            prompt,
            system_prompt=system_prompt or self.config.system_prompt,
            **kwargs,
        )

    async def generate_stream(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        """Stream generated output as it becomes available."""
        if not self.config.stream:
            raise ValueError("generate_stream called but config.stream=False for this adapter.")

        async for chunk in self.provider.generate_stream(
            prompt,
            system_prompt=system_prompt or self.config.system_prompt,
            **kwargs,
        ):
            yield chunk
