"""Deepgram Aura TTS provider implementation.

This module provides a concrete implementation of the TTSProvider protocol
using Deepgram's Aura TTS models, designed for conversational voice applications.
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


class DeepgramAuraTTSProvider(TTSProvider):
    """Deepgram Aura text-to-speech provider implementation.

    Optimized for conversational AI and voice agent use cases.
    Supports Aura family voices (aura-asteria-en, aura-athena-en, etc.).
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = api_key
        self.base_url = base_url or "https://api.deepgram.com"
        self._client: Optional[httpx.AsyncClient] = None
        self._active_requests: dict[str, bool] = {}

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "Authorization": f"Token {self.api_key}",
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
            "model": config.model or "aura-asteria-en",
        }

        if voice.voice_id:
            payload["voice"] = voice.voice_id

        if config.output_config.sample_rate:
            payload["sample_rate"] = config.output_config.sample_rate

        if config.output_config.encoding:
            encoding_map = {
                AudioEncoding.PCM16: "linear16",
                AudioEncoding.MULAW: "mulaw",
                AudioEncoding.OPUS: "opus",
            }
            payload["encoding"] = encoding_map.get(config.output_config.encoding, "linear16")

        return payload

    async def synthesize(self, request: TTSRequest) -> bytes:
        client = self._get_client()
        payload = self._build_payload(request)

        response = await client.post("/v1/speak", json=payload)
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

            async with client.stream("POST", "/v1/speak", json=payload) as response:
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
            prosody_control=False,
            speaking_rate=False,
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
            ],
            supported_sample_rates=[16000, 22050, 24000],
            supported_languages=["en"],
            supported_models=["aura-asteria-en", "aura-athena-en", "aura-luna-en", "aura-stella-en"],
        )

    async def health_check(self) -> bool:
        try:
            client = self._get_client()
            response = await client.get("/v1/speak", params={"model": "aura-asteria-en"})
            return response.status_code in (200, 405)
        except Exception:
            return False

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
