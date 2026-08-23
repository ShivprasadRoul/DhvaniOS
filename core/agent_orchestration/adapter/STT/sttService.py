"""STT service wrapper for provider-agnostic realtime speech-to-text.

The orchestration code depends only on this service, never on a concrete
provider implementation. Audio in → normalized STT events out.
"""

from typing import AsyncIterator, Optional

from core.agent_orchestration.adapter.STT.sttProvider import STTProvider
from core.agent_orchestration.adapter.schema.stt_types import (
    STTCapabilities,
    STTConfig,
    STTEvent,
)


class STTService:
    """Provider-agnostic entry point for realtime STT interactions.

    Wraps a concrete STTProvider and provides a clean interface
    for the DhwaniOS runtime.
    """

    def __init__(self, provider: STTProvider):
        self.provider = provider
        self._connected = False

    async def connect(self, config: STTConfig) -> None:
        """Connect to the provider and start a session."""
        await self.provider.connect(config)
        self._connected = True

    async def send_audio(self, audio_chunk: bytes) -> None:
        """Send an audio chunk to the provider."""
        if not self._connected:
            raise RuntimeError("STTService not connected. Call connect() first.")
        await self.provider.send_audio(audio_chunk)

    async def flush(self) -> None:
        """Flush buffered audio data."""
        if not self._connected:
            raise RuntimeError("STTService not connected. Call connect() first.")
        await self.provider.flush()

    async def end_input(self) -> None:
        """Signal end of audio input."""
        if not self._connected:
            raise RuntimeError("STTService not connected. Call connect() first.")
        await self.provider.end_input()

    async def events(self) -> AsyncIterator[STTEvent]:
        """Yield normalized STT events."""
        async for event in self.provider.events():
            yield event

    def get_capabilities(self) -> STTCapabilities:
        """Return the capabilities of this provider."""
        return self.provider.get_capabilities()

    async def health_check(self) -> bool:
        """Check if the provider is reachable and healthy."""
        return await self.provider.health_check()

    async def close(self) -> None:
        """Close the connection and clean up."""
        if self._connected:
            await self.provider.close()
            self._connected = False

    @property
    def is_connected(self) -> bool:
        """Check if the service is currently connected."""
        return self._connected
