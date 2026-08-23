"""TTS provider protocol for DhvaniOS.

Defines the normalized interface that all TTS providers must implement.
The runtime depends only on this protocol, never on provider SDKs directly.

Core principle: Text in → normalized audio events out
"""

from typing import AsyncIterator, Optional, Protocol, runtime_checkable

from core.agent_orchestration.adapter.schema.tts_types import (
    AudioChunk,
    TTSCapabilities,
    TTSConfig,
    TTSEvent,
    TTSRequest,
)


@runtime_checkable
class TTSProvider(Protocol):
    """Every concrete TTS provider implements this interface.

    The contract is:
        synthesize(request) → AudioChunk Stream → completed

    or for batch:
        synthesize(request) → bytes

    ElevenLabs, Cartesia, OpenAI, Deepgram Aura, Google, Azure, Amazon Polly,
    Hume AI, Rime, Murf AI, Smallest AI, Sarvam AI, etc.
    are just implementations underneath.
    """

    async def synthesize(self, request: TTSRequest) -> bytes:
        """Synthesize speech from text (batch mode).

        Args:
            request: Normalized TTS request.

        Returns:
            Complete audio data.
        """
        ...

    async def synthesize_stream(self, request: TTSRequest) -> AsyncIterator[TTSEvent]:
        """Synthesize speech from text (streaming mode).

        Events are emitted in order:
            synthesis.started → audio.chunk → synthesis.completed

        Args:
            request: Normalized TTS request.

        Yields:
            TTSEvent instances (AudioChunkEvent, SynthesisCompletedEvent, etc.)
        """
        ...

    async def cancel(self, request_id: str) -> bool:
        """Cancel an in-progress synthesis.

        Args:
            request_id: The ID of the request to cancel.

        Returns:
            True if cancellation was successful, False otherwise.
        """
        ...

    def get_capabilities(self) -> TTSCapabilities:
        """Return the capabilities of this provider.

        The runtime uses this to decide behavior:
            Agent requests SSML support
            → capabilities.ssml check
            → Supported? execute normally : fallback provider

        Returns:
            TTSCapabilities describing supported features.
        """
        ...

    async def health_check(self) -> bool:
        """Check if the provider is reachable and healthy.

        Returns:
            True if healthy, False otherwise.
        """
        ...

    async def close(self) -> None:
        """Close any resources used by the provider."""
        ...
