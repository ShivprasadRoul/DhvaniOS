"""Google Cloud TTS provider implementation.

This module provides a concrete implementation of the TTSProvider protocol
using Google Cloud Text-to-Speech API (including Chirp-family models).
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


class GoogleTTSProvider(TTSProvider):
    """Google Cloud Text-to-Speech provider implementation.

    Supports Standard, WaveNet, Neural2, and Chirp-family voices.
    Requires Google Cloud credentials (GOOGLE_APPLICATION_CREDENTIALS).
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = api_key
        self.base_url = base_url or "https://texttospeech.googleapis.com/v1"
        self._client: Optional[httpx.AsyncClient] = None
        self._active_requests: dict[str, bool] = {}

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                params={"key": self.api_key},
                timeout=60,
            )
        return self._client

    def _build_payload(self, request: TTSRequest) -> dict:
        config = request.config or TTSConfig()
        voice = config.voice

        voice_params: dict = {
            "languageCode": voice.language or "en-US",
        }

        if voice.voice_id:
            if "/" in voice.voice_id:
                voice_params["name"] = voice.voice_id
            else:
                voice_params["name"] = f"projects/-/locations/-/voices/{voice.voice_id}"

        if config.model and "chirp" in config.model.lower():
            voice_params["model"] = "chirp"
        elif config.model:
            voice_params["model"] = config.model

        audio_config: dict = {
            "audioEncoding": self._map_encoding(config),
        }

        if config.output_config.sample_rate:
            audio_config["sampleRateHertz"] = config.output_config.sample_rate

        if voice.speaking_rate != 1.0:
            audio_config["speakingRate"] = max(0.25, min(4.0, voice.speaking_rate))

        if voice.pitch != 0.0:
            audio_config["pitch"] = max(-20.0, min(20.0, voice.pitch))

        return {
            "input": {"text": request.text},
            "voice": voice_params,
            "audioConfig": audio_config,
        }

    def _map_encoding(self, config: TTSConfig) -> str:
        mapping = {
            AudioEncoding.MP3: "MP3",
            AudioEncoding.WAV: "LINEAR16",
            AudioEncoding.PCM16: "LINEAR16",
            AudioEncoding.OGG: "OGG_OPUS",
            AudioEncoding.FLAC: "FLAC",
            AudioEncoding.MULAW: "MULAW",
        }
        return mapping.get(config.output_config.encoding, "LINEAR16")

    async def synthesize(self, request: TTSRequest) -> bytes:
        client = self._get_client()
        payload = self._build_payload(request)

        response = await client.post("/text:synthesize", json=payload)
        response.raise_for_status()

        import base64
        result = response.json()
        return base64.b64decode(result["audioContent"])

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

            async with client.stream("POST", "/text:synthesizeStream", json=payload) as response:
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
            ssml=True,
            normalize_text=True,
            word_timestamps=True,
            sentence_timestamps=True,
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
                OutputFormat.OGG,
                OutputFormat.FLAC,
            ],
            supported_sample_rates=[8000, 16000, 22050, 24000, 44100],
            supported_languages=[
                "en-US", "en-GB", "en-AU", "hi-IN", "es-ES", "fr-FR",
                "de-DE", "ja-JP", "ko-KR", "zh-CN", "pt-BR", "it-IT",
            ],
            supported_models=["standard", "wavenet", "neural2", "chirp", "chirp3"],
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
