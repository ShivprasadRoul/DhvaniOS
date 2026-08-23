"""Sarvam AI Bulbul v3 TTS provider implementation.

This module provides a concrete implementation of the TTSProvider protocol
using Sarvam AI's Bulbul v3 text-to-speech API for Indian languages.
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


class SarvamAITTSProvider(TTSProvider):
    """Sarvam AI Bulbul v3 text-to-speech provider implementation.

    Specialized for Indian languages (Hindi, Tamil, Telugu, Bengali, etc.)
    with natural-sounding voices optimized for Indian accents and prosody.
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = api_key
        self.base_url = base_url or "https://api.sarvam.ai"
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
            "speaker": voice.voice_id or "meera",
            "model": config.model or "bulbul-v3",
        }

        if voice.language:
            lang_map = {
                "hi-IN": "hi-IN", "bn-IN": "bn-IN", "ta-IN": "ta-IN",
                "te-IN": "te-IN", "ml-IN": "ml-IN", "kn-IN": "kn-IN",
                "mr-IN": "mr-IN", "gu-IN": "gu-IN", "pa-IN": "pa-IN",
                "or-IN": "or-IN", "as-IN": "as-IN", "en-IN": "en-IN",
            }
            payload["language"] = lang_map.get(voice.language, voice.language)

        if config.output_config.sample_rate:
            payload["sample_rate"] = config.output_config.sample_rate

        if config.output_config.encoding:
            format_map = {
                AudioEncoding.MP3: "mp3",
                AudioEncoding.WAV: "wav",
                AudioEncoding.PCM16: "pcm",
            }
            payload["audio_format"] = format_map.get(config.output_config.encoding, "wav")

        if voice.speaking_rate != 1.0:
            payload["speed"] = max(0.5, min(2.0, voice.speaking_rate))

        if voice.pitch != 0.0:
            payload["pitch"] = max(-1.0, min(1.0, voice.pitch))

        return payload

    async def synthesize(self, request: TTSRequest) -> bytes:
        client = self._get_client()
        payload = self._build_payload(request)

        response = await client.post("/text-to-speech", json=payload)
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

            async with client.stream("POST", "/text-to-speech", json=payload) as response:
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
            max_text_length=5000,
            supported_output_formats=[
                OutputFormat.MP3,
                OutputFormat.WAV,
            ],
            supported_sample_rates=[8000, 16000, 22050, 24000],
            supported_languages=[
                "hi-IN", "bn-IN", "ta-IN", "te-IN", "ml-IN", "kn-IN",
                "mr-IN", "gu-IN", "pa-IN", "or-IN", "as-IN", "en-IN",
            ],
            supported_models=["bulbul-v3"],
            supported_voices=["meera", "arvind", "kavya", "vikram"],
        )

    async def health_check(self) -> bool:
        try:
            client = self._get_client()
            response = await client.get("/text-to-speech/voices")
            return response.status_code == 200
        except Exception:
            return False

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
