"""Murf AI streaming TTS (Falcon 2.1) — bridged into Pipecat via core.runtime.bridge.

API: POST {base_url}/v1/speech/stream with header `api-key`; body
{text, voiceId, model, format: "PCM", sampleRate, locale}; response is raw PCM16.
Docs: https://murf.ai/api/docs/text-to-speech/streaming
"""

from __future__ import annotations

from typing import AsyncIterator, Optional

import httpx

from core.providers.base import TTSProvider, VoiceSettings

GLOBAL_URL = "https://global.api.murf.ai"
DEFAULT_MODEL = "falcon-2.1"
DEFAULT_VOICE = "Gordon"


class MurfTTSProvider(TTSProvider):
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = GLOBAL_URL,
        sample_rate: int = 24000,
        timeout: float = 30.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.sample_rate = sample_rate
        self._timeout = timeout
        self._transport = transport  # injectable for tests
        self._client: Optional[httpx.AsyncClient] = None
        self._cancelled = False

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={"api-key": self.api_key},
                timeout=self._timeout,
                transport=self._transport,
            )
        return self._client

    def build_payload(self, text: str, voice: VoiceSettings) -> dict:
        payload = {
            "text": text,
            "voiceId": voice.voice or DEFAULT_VOICE,
            "model": voice.model or DEFAULT_MODEL,
            "format": "PCM",
            "sampleRate": self.sample_rate,
        }
        if voice.language:
            payload["locale"] = voice.language
        payload.update(voice.options)
        return payload

    async def stream(self, text: str, voice: VoiceSettings) -> AsyncIterator[bytes]:
        self._cancelled = False
        client = self._get_client()
        async with client.stream("POST", "/v1/speech/stream", json=self.build_payload(text, voice)) as r:
            if r.status_code != 200:
                detail = (await r.aread()).decode(errors="replace")[:300]
                raise RuntimeError(f"Murf TTS error {r.status_code}: {detail}")
            async for chunk in r.aiter_bytes(4096):
                if self._cancelled:
                    return
                if chunk:
                    yield chunk

    async def cancel(self) -> None:
        self._cancelled = True

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
