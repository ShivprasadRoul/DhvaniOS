"""ElevenLabs TTS provider implementation.

This module provides a concrete implementation of the TTSProvider protocol
using the ElevenLabs text-to-speech API.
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
    WarningEvent,
)


class ElevenLabsTTSProvider(TTSProvider):
    """ElevenLabs text-to-speech provider implementation.

    Supports expressive and multilingual TTS with voice cloning.
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = api_key
        self.base_url = base_url or "https://api.elevenlabs.io/v1"
        self._client: Optional[httpx.AsyncClient] = None
        self._active_requests: dict[str, bool] = {}

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "xi-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                timeout=60,
            )
        return self._client

    def _build_payload(self, request: TTSRequest, stream: bool = False) -> dict:
        config = request.config or TTSConfig()
        voice = config.voice

        payload: dict = {
            "text": request.text,
            "model_id": config.model or "eleven_multilingual_v2",
            "voice_settings": {
                "stability": 0.5,
                "similarity_boost": 0.75,
            },
        }

        if voice.voice_id:
            payload["voice_id"] = voice.voice_id

        if voice.speaking_rate != 1.0:
            payload["voice_settings"]["speed"] = max(0.5, min(2.0, voice.speaking_rate))

        if voice.style:
            payload["voice_settings"]["style"] = voice.style

        if stream:
            payload["stream"] = True

        return payload

    def _map_format(self, config: TTSConfig) -> str:
        format_map = {
            AudioEncoding.PCM16: "pcm",
            AudioEncoding.MP3: "mp3_44100_128",
            AudioEncoding.WAV: "pcm",
            AudioEncoding.OGG: "ogg_vorbis",
            AudioEncoding.FLAC: "flac",
        }
        return format_map.get(config.output_config.encoding, "pcm_24000")

    async def synthesize(self, request: TTSRequest) -> bytes:
        client = self._get_client()
        payload = self._build_payload(request, stream=False)

        voice_id = payload.pop("voice_id", "default")

        response = await client.post(
            f"/text-to-speech/{voice_id}",
            json=payload,
        )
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

            voice_id = payload.pop("voice_id", "default")

            async with client.stream(
                "POST",
                f"/text-to-speech/{voice_id}/stream",
                json=payload,
            ) as response:
                response.raise_for_status()

                chunk_index = 0
                audio_buffer = bytearray()

                async for chunk in response.aiter_bytes(chunk_size=4096):
                    if not self._active_requests.get(request_id, True):
                        yield SynthesisCancelledEvent(request_id=request_id)
                        return

                    audio_buffer.extend(chunk)

                    if len(audio_buffer) >= 4096:
                        yield AudioChunkEvent(
                            chunk=AudioChunk(
                                data=bytes(audio_buffer),
                                chunk_index=chunk_index,
                                is_final=False,
                            ),
                            request_id=request_id,
                        )
                        audio_buffer = bytearray()
                        chunk_index += 1

                if audio_buffer:
                    yield AudioChunkEvent(
                        chunk=AudioChunk(
                            data=bytes(audio_buffer),
                            chunk_index=chunk_index,
                            is_final=True,
                        ),
                        request_id=request_id,
                    )

            yield SynthesisCompletedEvent(
                request_id=request_id,
                total_chunks=chunk_index + 1,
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
            style=True,
            emotion=False,
            multi_voice=True,
            sound_effects=False,
            music_generation=False,
            max_text_length=5000,
            supported_output_formats=[
                OutputFormat.PCM16,
                OutputFormat.MP3,
                OutputFormat.OGG,
            ],
            supported_sample_rates=[22050, 24000, 44100],
            supported_languages=[
                "en", "es", "fr", "de", "it", "pt", "nl",
                "ja", "ko", "zh", "hi", "ar", "ru", "pl",
            ],
            supported_models=["eleven_multilingual_v2", "eleven_turbo_v2_5", "eleven_monolingual_v1"],
        )

    async def health_check(self) -> bool:
        try:
            client = self._get_client()
            response = await client.get("/user")
            return response.status_code == 200
        except Exception:
            return False

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
