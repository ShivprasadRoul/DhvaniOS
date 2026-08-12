# core/agent_orchestration/adapter/TTS/ttsProvider.py
from typing import AsyncIterator, Protocol

class TTSProvider(Protocol):
    """Every concrete TTS provider (Google Cloud, Amazon Polly, Azure Speech...) implements this."""

    async def synthesize(self, text: str) -> bytes:
        """Synthesize speech from the given text."""
        pass

    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        """Stream synthesized speech as it becomes available."""
        pass

    async def close(self):
        """Close any resources used by the provider."""
        pass

    