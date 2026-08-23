"""Rime TTS provider implementation.

This module provides a concrete implementation of the TTSProvider protocol
using Rime's ultra-realistic text-to-speech API.
"""

import asyncio
import uuid
from typing import AsyncIterator, Optional

import httpx

from core.agent_orchestration.adapter.TTS.ttsProvider import TTSProvider
from core.agent_orchestration.adapter.schema.tts_types import (
    AudioChunk,
    AudioChunkEvent,
    AudioEncoding,
    ErrorEvent,
    OutputFormat,
    SynthesisCancelledEvent,
    SynthesisCompletedEvent,
    SynthesisStartedEvent,
    TTSCapabilities,
    TTSConfig,
    TTSEvent,
    TTSRequest,
)


class RimeTTSProvider(TTSProvider):
    """Rime text-to-speech provider implementation.

    Known for ultra-realistic, human-like voices with low latency.
    Supports Mist, Arcana, and other Rime voice models.
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = api_key
        self.base_url = base_url or "https://api.rime.ai"
        self._client: Optional[httpx.AsyncClient] = None
        self._active_requests: dict[str, bool] = {}

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                timeout=60,
            )
        return self._client

    def _build_payload(self, request: TTSRequest) -> dict:
        config = request.config or TTSConfig()
        voice = config.voice

        payload: dict = {
            "text": request.text,
            "speaker": voice.voice_id or "mist",
            "modelId": config.model or "rime-1",
        }

        if config.output_config.sample_rate:
            payload["sampleRate"] = config.output_config.sample_rate

        if config.output_config.encoding:
            format_map = {
                AudioEncoding.PCM16: "pcm",
                AudioEncoding.MP3: "mp3",
                AudioEncoding.WAV: "wav",
            }
            payload["audioFormat"] = format_map.get(config.output_config.encoding, "pcm")

        if voice.speaking_rate != 1.0:
            payload["speed"] = max(0.5, min(2.0, voice.speaking_rate))

        return payload

    async def synthesize(self, request: TTSRequest) -> bytes:
        client = self._get_client()
        payload = self._build_payload(request)

        response = await client.post("/v1/synthesize", json=payload)
        response.raise_for_status()
        return response.content

    async def synthesize_stream(self, request: TTSRequest) -> AsyncIterator[TTSEvent]:
        request_id = request.request_id or str(uuid.uuid4())
        self._active_requests[request_id] = True

        yield SynthesisStartedEvent(
            request_id=request_id,
            text_length=len(request.text),
        )

        try:
            client = self._get_client()
            payload = self._build_payload(request)

            async with client.stream("POST", "/v1/synthesize", json=payload) as response:
                response.raise_for_status()

                chunk_index = 0
                async for chunk in response.aiter_bytes(chunk_size=4096):
                    if not self._active_requests.get(request_id, True):
                        yield SynthesisCancelledEvent(request_id=request_id)
                        return

                    yield AudioChunkEvent(
                        chunk=AudioChunk(
                            data=chunk,
                            chunk_index=chunk_index,
                            is_final=False,
                        ),
                        request_id=request_id,
                    )
                    chunk_index += 1

            yield SynthesisCompletedEvent(
                request_id=request_id,
                total_chunks=chunk_index,
            )

        except httpx.HTTPStatusError as e:
            yield ErrorEvent(
                error=f"HTTP error: {e.response.status_code}",
                code=str(e.response.status_code),
                request_id=request_id,
            )
        except Exception as e:
            yield ErrorEvent(error=str(e), request_id=request_id)
        finally:
            self._active_requests.pop(request_id, None)

    async def cancel(self, request_id: str) -> bool:
        if request_id in self._active_requests:
            self._active_requests[request_id] = False
            return True
        return False

    def get_capabilities(self) -> TTSCapabilities:
        return TTSCapabilities(
            streaming=True,
            batch=True,
            ssml=False,
            normalize_text=True,
            word_timestamps=False,
            sentence_timestamps=False,
            prosody_control=True,
            speaking_rate=True,
            pitch=False,
            volume=False,
            style=False,
            emotion=False,
            multi_voice=False,
            sound_effects=False,
            music_generation=False,
            max_text_length=5000,
            supported_output_formats=[
                OutputFormat.PCM16,
                OutputFormat.MP3,
                OutputFormat.WAV,
            ],
            supported_sample_rates=[22050, 24000, 44100],
            supported_languages=["en", "es", "fr", "de", "it", "pt"],
            supported_models=["rime-1", "arcana"],
            supported_voices=["mist", "arcana", "穴", "海"],
        )

    async def health_check(self) -> bool:
        try:
            client = self._get_client()
            response = await client.get("/v1/voices")
            return response.status_code == 200
        except Exception:
            return False

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
