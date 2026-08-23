"""STT provider protocol for DhvaniOS.

Defines the normalized realtime interface that all STT providers must implement.
The runtime depends only on this protocol, never on provider SDKs directly.

Core principle: Audio in → normalized STT events out
"""

from typing import AsyncIterator, Optional, Protocol, runtime_checkable

from core.agent_orchestration.adapter.schema.stt_types import (
    STTCapabilities,
    STTConfig,
    STTEvent,
)


@runtime_checkable
class STTProvider(Protocol):
    """Every concrete STT provider implements this interface.

    The contract is:
        connect() → send_audio() → STTEvent Stream → close()

    Deepgram, Sarvam, OpenAI, AssemblyAI, Google, Azure, Speechmatics, etc.
    are just implementations underneath.
    """

    async def connect(self, config: STTConfig) -> None:
        """Connect to the STT provider and initialize a session.

        Args:
            config: Normalized STT configuration.
        """
        ...

    async def send_audio(self, audio_chunk: bytes) -> None:
        """Send an audio chunk to the provider.

        Args:
            audio_chunk: Raw audio data (encoding/format from config).
        """
        ...

    async def flush(self) -> None:
        """Flush any buffered audio data to the provider."""
        ...

    async def end_input(self) -> None:
        """Signal end of audio input (triggers final transcription)."""
        ...

    async def events(self) -> AsyncIterator[STTEvent]:
        """Yield normalized STT events as transcription progresses.

        Events are emitted in order:
            speech.started → transcript.partial → transcript.final
            → speech.ended → completed

        Yields:
            STTEvent instances (TranscriptPartialEvent, TranscriptFinalEvent, etc.)
        """
        ...

    def get_capabilities(self) -> STTCapabilities:
        """Return the capabilities of this provider.

        The runtime uses this to decide behavior:
            Agent requests code-switching
            → capabilities.code_switching check
            → Supported? execute normally : fallback provider

        Returns:
            STTCapabilities describing supported features.
        """
        ...

    async def health_check(self) -> bool:
        """Check if the provider is reachable and healthy.

        Returns:
            True if healthy, False otherwise.
        """
        ...

    async def close(self) -> None:
        """Close the connection and clean up resources."""
        ...


class BatchSTTProvider(Protocol):
    """Optional protocol for batch (non-streaming) transcription.

    Providers that support both streaming and batch implement both protocols.
    """

    async def transcribe_batch(
        self,
        audio_data: bytes,
        config: Optional[STTConfig] = None,
    ) -> str:
        """Transcribe a complete audio buffer.

        Args:
            audio_data: Complete audio file/buffer.
            config: Optional override for session config.

        Returns:
            Final transcript text.
        """
        ...

    async def transcribe_batch_with_segments(
        self,
        audio_data: bytes,
        config: Optional[STTConfig] = None,
    ) -> tuple[str, list[dict]]:
        """Transcribe with full segment/word detail.

        Args:
            audio_data: Complete audio file/buffer.
            config: Optional override for session config.

        Returns:
            Tuple of (transcript_text, segments_list).
        """
        ...
