# core/agent_orchestration/adapter/STT/provider.py
from typing import AsyncIterator, Protocol

class STTProvider(Protocol):
    """Every concrete STT provider (Deepgram, Whisper, AssemblyAI...) implements this."""

    async def transcribe(self, audio_data: bytes) -> str:
        """Batch transcription of a complete audio buffer."""
        pass

    async def transcribe_stream(self, audio_chunks: AsyncIterator[bytes]) -> AsyncIterator[str]:
        """Streaming transcription; yields interim/final transcript pieces as audio arrives."""
        pass