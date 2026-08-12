from typing import Any, AsyncIterator, Optional, Protocol


class LLMProvider(Protocol):
    """Every concrete LLM provider implements this interface."""

    async def generate(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        """Generate a complete response for the given prompt."""
        ...

    async def generate_stream(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        """Stream generated tokens or text chunks as they arrive."""
        ...

    async def close(self):
        """Close any resources used by the provider."""
        ...
