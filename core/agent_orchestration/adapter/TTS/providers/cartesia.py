"""Cartesia TTS provider implementation.

This module provides a concrete implementation of the TTSProvider protocol
using Cartesia's ultra-low-latency text-to-speech API.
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


class CartesiaTTSProvider(TTSProvider):
    """Cartesia text-to-speech provider implementation.

    Known for extremely low-latency TTS, ideal for real-time voice agents.
    Supports Sonic and Sonic Turbo models.
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = api_key
        self.base_url = base_url or "https://api.cartesia.ai"
        self._client: Optional[httpx.AsyncClient] = None
        self._active_requests: dict[str, bool] = {}

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "X-API-Key": self.api_key,
                    "Cartesia-Version": "2024-06-10",
                    "Content-Type": "application/json",
                },
                timeout=60,
            )
        return self._client

    def _build_payload(self, request: TTSRequest, stream: bool = False) -> dict:
        config = request.config or TTSConfig()
        voice = config.voice
        output = config.output_config

        payload: dict = {
            "model_id": config.model or "sonic-2",
            "transcript": request.text,
            "voice": {
                "mode": "id",
                "id": voice.voice_id or "default",
            },
            "output_format": {
                "container": "raw",
                "encoding": "pcm_f32le" if output.encoding == AudioEncoding.PCM16 else output.encoding.value,
                "sample_rate": output.sample_rate,
            },
        }

        if voice.speaking_rate != 1.0:
            payload["speed"] = max(0.5, min(2.0, voice.speaking_rate))

        if voice.pitch != 0.0:
            payload["experimental_controls"] = {"pitch": voice.pitch}

        return payload

    async def synthesize(self, request: TTSRequest) -> bytes:
        client = self._get_client()
        payload = self._build_payload(request, stream=False)

        response = await client.post("/tts/samples", json=payload)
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
            payload = self._build_payload(request, stream=True)

            async with client.stream("POST", "/tts/samples", json=payload) as response:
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
            pitch=True,
            volume=False,
            style=False,
            emotion=False,
            multi_voice=False,
            sound_effects=False,
            music_generation=False,
            max_text_length=10000,
            supported_output_formats=[
                OutputFormat.PCM16,
                OutputFormat.MP3,
            ],
            supported_sample_rates=[24000, 44100],
            supported_languages=["en", "es", "fr", "de", "it", "pt", "nl", "ja", "ko", "zh"],
            supported_models=["sonic-2", "sonic-turbo-2"],
        )

    async def health_check(self) -> bool:
        try:
            client = self._get_client()
            response = await client.get("/tts/voices", params={"limit": 1})
            return response.status_code == 200
        except Exception:
            return False

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
