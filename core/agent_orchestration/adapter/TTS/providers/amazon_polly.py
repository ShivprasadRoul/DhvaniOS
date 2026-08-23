"""Amazon Polly TTS provider implementation.

This module provides a concrete implementation of the TTSProvider protocol
using Amazon Polly text-to-speech service.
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


class AmazonPollyProvider(TTSProvider):
    """Amazon Polly text-to-speech provider implementation.

    Supports Standard, Neural, and Long-form Polly engines.
    Requires AWS credentials (access key + secret key).
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None, region: str = "us-east-1"):
        self.api_key = api_key
        self.region = region
        self.base_url = base_url or f"https://polly.{region}.amazonaws.com"
        self._client: Optional[httpx.AsyncClient] = None
        self._active_requests: dict[str, bool] = {}

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "Content-Type": "application/json",
                },
                timeout=60,
            )
        return self._client

    def _build_payload(self, request: TTSRequest) -> dict:
        config = request.config or TTSConfig()
        voice = config.voice

        payload: dict = {
            "Text": request.text,
            "OutputFormat": self._map_format(config),
            "VoiceId": voice.voice_id or "Joanna",
            "Engine": config.model or "neural",
        }

        if voice.language:
            payload["LanguageCode"] = self._map_language(voice.language)

        if voice.speaking_rate != 1.0:
            payload["SpeechRate"] = str(max(0.5, min(2.0, voice.speaking_rate)))

        if voice.pitch != 0.0:
            payload["Pitch"] = str(max(-50, min(50, int(voice.pitch * 25))))

        return payload

    def _map_format(self, config: TTSConfig) -> str:
        mapping = {
            AudioEncoding.MP3: "mp3",
            AudioEncoding.WAV: "pcm",
            AudioEncoding.PCM16: "pcm",
            AudioEncoding.OGG: "ogg-vorbis",
        }
        return mapping.get(config.output_config.encoding, "pcm")

    def _map_language(self, language: str) -> str:
        lang_map = {
            "en-US": "en-US", "en-GB": "en-GB", "en-AU": "en-AU",
            "hi-IN": "hi-IN", "es-ES": "es-ES", "fr-FR": "fr-FR",
            "de-DE": "de-DE", "ja-JP": "ja-JP", "zh-CN": "cmn-CN",
            "pt-BR": "pt-BR", "it-IT": "it-IT", "ko-KR": "ko-KR",
        }
        return lang_map.get(language, language)

    async def synthesize(self, request: TTSRequest) -> bytes:
        client = self._get_client()
        payload = self._build_payload(request)

        response = await client.post("/v1/speech", json=payload)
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

            async with client.stream("POST", "/v1/speech", json=payload) as response:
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
            max_text_length=3000,
            supported_output_formats=[
                OutputFormat.MP3,
                OutputFormat.WAV,
                OutputFormat.OGG,
            ],
            supported_sample_rates=[8000, 16000, 22050, 24000],
            supported_languages=[
                "en-US", "en-GB", "en-AU", "hi-IN", "es-ES", "fr-FR",
                "de-DE", "ja-JP", "zh-CN", "pt-BR", "it-IT", "ko-KR",
                "ar-SA", "ru-RU", "pl-PL", "nl-NL", "sv-SE", "da-DK",
            ],
            supported_models=["standard", "neural", "long-form", "generative"],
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
