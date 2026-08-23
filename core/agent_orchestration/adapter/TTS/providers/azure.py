"""Microsoft Azure Speech TTS provider implementation.

This module provides a concrete implementation of the TTSProvider protocol
using Azure AI Speech / Neural TTS services.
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


class AzureTTSProvider(TTSProvider):
    """Microsoft Azure Neural TTS provider implementation.

    Supports Azure Neural voices, custom neural voices, and multilingual models.
    Requires Azure Speech Services subscription key and region.
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None, region: str = "eastus"):
        self.api_key = api_key
        self.region = region
        self.base_url = base_url or f"https://{region}.tts.speech.microsoft.com"
        self._client: Optional[httpx.AsyncClient] = None
        self._active_requests: dict[str, bool] = {}

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "Ocp-Apim-Subscription-Key": self.api_key,
                    "Content-Type": "application/ssml+xml",
                },
                timeout=60,
            )
        return self._client

    def _build_ssml(self, request: TTSRequest) -> str:
        config = request.config or TTSConfig()
        voice = config.voice

        lang = voice.language or "en-US"
        voice_name = voice.voice_id or "en-US-JennyNeural"

        prosody_attrs = []
        if voice.speaking_rate != 1.0:
            rate_pct = int((voice.speaking_rate - 1.0) * 100)
            prosody_attrs.append(f'rate="{rate_pct:+d}%"')
        if voice.pitch != 0.0:
            pitch_semitones = int(voice.pitch)
            prosody_attrs.append(f'pitch="{pitch_semitones:+d}st"')

        prosody_str = " ".join(prosody_attrs)
        prosody_open = f'<prosody {prosody_str}>' if prosody_str else "<prosody>"
        prosody_close = "</prosody>" if prosody_str else ""

        return (
            '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{}">'
            '<voice name="{}">{}{}{}</voice>'
            "</speak>"
        ).format(lang, voice_name, prosody_open, request.text, prosody_close)

    def _get_output_format(self, config: TTSConfig) -> str:
        mapping = {
            AudioEncoding.MP3: "audio-24khz-96kbitrate-mono-mp3",
            AudioEncoding.WAV: "riff-24khz-16bit-mono-pcm",
            AudioEncoding.PCM16: "raw-24khz-16bit-mono-pcm",
            AudioEncoding.OGG: "ogg-24khz-16bit-mono-opus",
            AudioEncoding.FLAC: "flac-24khz-16bit-mono",
            AudioEncoding.MULAW: "raw-8khz-8bit-mono-mulaw",
        }
        return mapping.get(config.output_config.encoding, "riff-24khz-16bit-mono-pcm")

    async def synthesize(self, request: TTSRequest) -> bytes:
        client = self._get_client()
        ssml = self._build_ssml(request)

        response = await client.post(
            "/cognitiveservices/v1",
            content=ssml,
            headers={
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": self._get_output_format(request.config or TTSConfig()),
            },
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
            ssml = self._build_ssml(request)

            async with client.stream(
                "POST",
                "/cognitiveservices/v1",
                content=ssml,
                headers={
                    "Content-Type": "application/ssml+xml",
                    "X-Microsoft-OutputFormat": self._get_output_format(request.config or TTSConfig()),
                },
            ) as response:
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
            style=True,
            emotion=True,
            multi_voice=False,
            sound_effects=False,
            music_generation=False,
            max_text_length=10000,
            supported_output_formats=[
                OutputFormat.MP3,
                OutputFormat.WAV,
                OutputFormat.OGG,
                OutputFormat.FLAC,
            ],
            supported_sample_rates=[8000, 16000, 22050, 24000, 44100, 48000],
            supported_languages=[
                "en-US", "en-GB", "en-AU", "hi-IN", "es-ES", "fr-FR",
                "de-DE", "ja-JP", "ko-KR", "zh-CN", "pt-BR", "it-IT",
                "ar-SA", "ru-RU", "pl-PL", "nl-NL", "sv-SE", "da-DK",
            ],
            supported_models=["neural", "standard", "custom"],
        )

    async def health_check(self) -> bool:
        try:
            client = self._get_client()
            response = await client.get("/cognitiveservices/voices/list")
            return response.status_code == 200
        except Exception:
            return False

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
