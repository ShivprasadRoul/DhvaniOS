from typing import AsyncIterator
from core.agent_orchestration.adapter.schema.stt_adapter_schema import STTAdapterSchema
from core.agent_orchestration.adapter.STT.sttProvider import STTProvider

class STTService:
    """Provider-agnostic entry point for speech-to-text. Orchestration code depends
    only on this class, never on a concrete provider implementation."""

    def __init__(self, config: STTAdapterSchema, provider: STTProvider):
        self.config = config
        self.provider = provider

    async def transcribe(self, audio_data: bytes) -> str:
        """Transcribe a complete audio buffer using the configured STT provider."""
        return await self.provider.transcribe(audio_data)

    async def transcribe_stream(self, audio_chunks: AsyncIterator[bytes]) -> AsyncIterator[str]:
        """Stream transcription results as audio chunks arrive. Only valid when
        config.stream is True; raises otherwise so misconfiguration fails loudly."""
        if not self.config.stream:
            raise ValueError("transcribe_stream called but config.stream=False for this adapter.")
        async for piece in self.provider.transcribe_stream(audio_chunks):
            yield piece
