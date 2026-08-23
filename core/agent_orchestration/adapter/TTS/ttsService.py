"""TTS service wrapper for provider-agnostic text-to-speech.

The orchestration code depends only on this service, never on a concrete
provider implementation. Text in → normalized audio events out.
"""

from typing import AsyncIterator, Optional

from core.agent_orchestration.adapter.TTS.ttsProvider import TTSProvider
from core.agent_orchestration.adapter.schema.tts_types import (
    AudioChunk,
    TTSCapabilities,
    TTSConfig,
    TTSEvent,
    TTSRequest,
)


class TTSService:
    """Provider-agnostic entry point for TTS interactions.

    Wraps a concrete TTSProvider and provides a clean interface
    for the DhwaniOS runtime.
    """

    def __init__(self, provider: TTSProvider):
        self.provider = provider

    async def synthesize(
        self,
        text: str,
        config: Optional[TTSConfig] = None,
        request_id: Optional[str] = None,
    ) -> bytes:
        """Synthesize speech from text (batch mode).

        Args:
            text: Text to synthesize.
            config: Optional config override.
            request_id: Optional request ID for tracking.

        Returns:
            Complete audio data.
        """
        request = TTSRequest(text=text, config=config, request_id=request_id)
        return await self.provider.synthesize(request)

    async def synthesize_stream(
        self,
        text: str,
        config: Optional[TTSConfig] = None,
        request_id: Optional[str] = None,
    ) -> AsyncIterator[TTSEvent]:
        """Synthesize speech from text (streaming mode).

        Args:
            text: Text to synthesize.
            config: Optional config override.
            request_id: Optional request ID for tracking.

        Yields:
            TTSEvent instances (AudioChunkEvent, SynthesisCompletedEvent, etc.)
        """
        request = TTSRequest(text=text, config=config, request_id=request_id)
        async for event in self.provider.synthesize_stream(request):
            yield event

    async def cancel(self, request_id: str) -> bool:
        """Cancel an in-progress synthesis."""
        return await self.provider.cancel(request_id)

    def get_capabilities(self) -> TTSCapabilities:
        """Return the capabilities of this provider."""
        return self.provider.get_capabilities()

    async def health_check(self) -> bool:
        """Check if the provider is reachable and healthy."""
        return await self.provider.health_check()

    async def close(self) -> None:
        """Close any resources used by the provider."""
        await self.provider.close()
