"""OpenAI STT provider implementation.

This module provides a concrete implementation of the STTProvider protocol
using the OpenAI Whisper speech-to-text API.
"""

import asyncio
import json
from typing import Any, AsyncIterator, Optional

import httpx

from core.agent_orchestration.adapter.STT.sttProvider import STTProvider, BatchSTTProvider
from core.agent_orchestration.adapter.schema.stt_types import (
    AudioConfig,
    AudioEncoding,
    ErrorEvent,
    CompletedEvent,
    STTCapabilities,
    STTConfig,
    STTEvent,
    TranscriptAlternative,
    TranscriptFinalEvent,
    TranscriptPartialEvent,
    TranscriptSegment,
    WordTiming,
)


class OpenAISTTProvider(STTProvider, BatchSTTProvider):
    """OpenAI speech-to-text provider implementation.

    Supports Whisper models (whisper-1, whisper-large-v3) for batch
    and real-time transcription via OpenAI's API.
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = api_key
        self.base_url = base_url or "https://api.openai.com/v1"
        self._config: Optional[STTConfig] = None
        self._client: Optional[httpx.AsyncClient] = None
        self._audio_buffer: bytearray = bytearray()
        self._event_queue: asyncio.Queue[STTEvent] = asyncio.Queue()
        self._connected = False

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=self._config.metadata.get("timeout", 30) if self._config else 30,
            )
        return self._client

    async def connect(self, config: STTConfig) -> None:
        self._config = config
        self._connected = True
        self._audio_buffer = bytearray()

    async def send_audio(self, audio_chunk: bytes) -> None:
        if not self._connected:
            raise RuntimeError("Not connected. Call connect() first.")
        self._audio_buffer.extend(audio_chunk)

    async def flush(self) -> None:
        if not self._connected:
            raise RuntimeError("Not connected. Call connect() first.")
        if self._audio_buffer:
            await self._transcribe_buffer()

    async def end_input(self) -> None:
        if not self._connected:
            raise RuntimeError("Not connected. Call connect() first.")
        await self._transcribe_buffer()
        await self._event_queue.put(CompletedEvent())

    async def _transcribe_buffer(self) -> None:
        if not self._audio_buffer:
            return

        audio_data = bytes(self._audio_buffer)
        self._audio_buffer = bytearray()

        try:
            client = self._get_client()
            model = self._config.model if self._config else "whisper-1"

            files = {"file": ("audio.wav", audio_data, "audio/wav")}
            data: dict[str, Any] = {"model": model}

            if self._config and self._config.language and self._config.language != "auto":
                data["language"] = self._config.language

            response = await client.post(
                f"{self.base_url}/audio/transcriptions",
                files=files,
                data=data,
            )
            response.raise_for_status()
            result = response.json()

            transcript = result.get("text", "")
            if transcript:
                await self._event_queue.put(TranscriptFinalEvent(
                    transcript=transcript,
                    is_final=True,
                ))

        except Exception as e:
            await self._event_queue.put(ErrorEvent(error=str(e)))

    async def events(self) -> AsyncIterator[STTEvent]:
        while True:
            event = await self._event_queue.get()
            yield event
            if isinstance(event, (CompletedEvent, ErrorEvent)):
                break

    async def transcribe_batch(
        self,
        audio_data: bytes,
        config: Optional[STTConfig] = None,
    ) -> str:
        client = self._get_client()
        cfg = config or self._config
        model = cfg.model if cfg else "whisper-1"

        files = {"file": ("audio.wav", audio_data, "audio/wav")}
        data: dict[str, Any] = {"model": model}

        if cfg and cfg.language and cfg.language != "auto":
            data["language"] = cfg.language

        response = await client.post(
            f"{self.base_url}/audio/transcriptions",
            files=files,
            data=data,
        )
        response.raise_for_status()
        return response.json().get("text", "")

    async def transcribe_batch_with_segments(
        self,
        audio_data: bytes,
        config: Optional[STTConfig] = None,
    ) -> tuple[str, list[dict]]:
        client = self._get_client()
        cfg = config or self._config
        model = cfg.model if cfg else "whisper-1"

        files = {"file": ("audio.wav", audio_data, "audio/wav")}
        data: dict[str, Any] = {
            "model": model,
            "response_format": "verbose_json",
        }

        if cfg and cfg.language and cfg.language != "auto":
            data["language"] = cfg.language

        response = await client.post(
            f"{self.base_url}/audio/transcriptions",
            files=files,
            data=data,
        )
        response.raise_for_status()
        result = response.json()
        return result.get("text", ""), result.get("segments", [])

    def get_capabilities(self) -> STTCapabilities:
        return STTCapabilities(
            streaming=False,
            batch=True,
            partial_transcripts=False,
            word_timestamps=True,
            confidence=True,
            language_detection=True,
            multilingual=True,
            code_switching=False,
            diarization=False,
            endpointing=False,
            custom_vocabulary=False,
            keyterms=False,
            supported_encodings=[
                AudioEncoding.PCM16,
                AudioEncoding.MP3,
                AudioEncoding.WAV,
                AudioEncoding.FLAC,
                AudioEncoding.WEBM,
                AudioEncoding.OGG,
            ],
            supported_sample_rates=[8000, 16000, 22050, 44100, 48000],
            supported_languages=[
                "en", "es", "fr", "de", "it", "pt", "nl",
                "ja", "ko", "zh", "hi", "ar", "ru", "pl",
                "tr", "vi", "th", "id", "ms", "sv", "da",
                "fi", "no", "nb", "uk", "cs", "ro", "hu",
                "el", "he", "fa", "te", "ta", "bn", "ur",
            ],
            supported_models=["whisper-1", "whisper-large-v3", "whisper-large-v3-turbo"],
        )

    async def health_check(self) -> bool:
        try:
            client = self._get_client()
            response = await client.get(f"{self.base_url}/models")
            return response.status_code == 200
        except Exception:
            return False

    async def close(self) -> None:
        self._connected = False
        if self._client:
            await self._client.aclose()
            self._client = None
