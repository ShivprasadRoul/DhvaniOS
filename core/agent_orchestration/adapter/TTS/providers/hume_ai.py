"""Hume AI TTS provider implementation.

This module provides a concrete implementation of the TTSProvider protocol
using Hume AI's expressive text-to-speech API.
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


class HumeAITTSProvider(TTSProvider):
    """Hume AI text-to-speech provider implementation.

    Supports emotionally expressive and prosody-aware TTS
    with Hume's Empathic Voice models.
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = api_key
        self.base_url = base_url or "https://api.hume.ai/v0"
        self._client: Optional[httpx.AsyncClient] = None
        self._active_requests: dict[str, bool] = {}

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "X-API-Key": self.api_key,
                    "Content-Type": "application/json",
                },
                timeout=60,
            )
        return self._client

    def _build_payload(self, request: TTSRequest) -> dict:
        config = request.config or TTSConfig()
        voice = config.voice

        payload: dict = {
            "utterances": [
                {
                    "text": request.text,
                    "voice": {
                        "id": voice.voice_id or "default",
                    },
                }
            ],
        }

        if config.model:
            payload["model"] = config.model

        prosody = {}
        if voice.speaking_rate != 1.0:
            prosody["speed"] = max(0.5, min(2.0, voice.speaking_rate))
        if voice.pitch != 0.0:
            prosody["pitch"] = max(-1.0, min(1.0, voice.pitch))
        if voice.emotion:
            prosody["emotion"] = voice.emotion
        if prosody:
            payload["utterances"][0]["prosody"] = prosody

        return payload

    async def synthesize(self, request: TTSRequest) -> bytes:
        client = self._get_client()
        payload = self._build_payload(request)

        response = await client.post("/tts/speech", json=payload)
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

            async with client.stream("POST", "/tts/speech", json=payload) as response:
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
            style=True,
            emotion=True,
            multi_voice=False,
            sound_effects=False,
            music_generation=False,
            max_text_length=5000,
            supported_output_formats=[
                OutputFormat.PCM16,
                OutputFormat.MP3,
                OutputFormat.WAV,
            ],
            supported_sample_rates=[24000, 44100],
            supported_languages=["en", "es", "fr", "de", "it", "pt", "nl"],
            supported_models=["empathic-v1", "empathic-v2"],
        )

    async def health_check(self) -> bool:
        try:
            client = self._get_client()
            response = await client.get("/models")
            return response.status_code == 200
        except Exception:
            return False

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
