from typing import AsyncIterator

from core.agent_orchestration.adapter.TTS.ttsProvider import TTSProvider
from core.agent_orchestration.adapter.schema.tts_adapter_schema import TTSAdapterSchema


class TTSService:
    """Provider-agnostic entry point for text-to-speech. Orchestration code depends
    only on this class, never on a concrete provider implementation."""

    def __init__(self, config: TTSAdapterSchema, provider: TTSProvider):
        self.config = config
        self.provider = provider

    async def synthesize(self, text: str) -> bytes:
        """Synthesize speech from the given text."""
        return await self.provider.synthesize(text)

    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        """Stream synthesized speech as it becomes available."""
        if not self.config.stream:
            raise ValueError("synthesize_stream called but config.stream=False for this adapter.")

        async for chunk in self.provider.synthesize_stream(text):
            yield chunk
