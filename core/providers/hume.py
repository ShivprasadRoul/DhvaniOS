"""Hume AI Octave TTS — bridged into Pipecat via core.runtime.bridge.

API: POST {base_url}/v0/tts/stream/file with header `X-Hume-Api-Key`; body
{utterances: [{text, voice?, description?, speed?}], format: {type: "pcm"},
instant_mode}; the response streams raw PCM16 mono audio.

Not yet verified against a live key: Hume's public docs were unreachable when
this was written. Every request field can be overridden through
`ProviderChoice.options` (merged into the body), and the sample rate is a
constructor argument, so a mismatch is a config change, not a code change.

Choice mapping:
- voice: a Hume voice name (Voice Library or your own) or a voice id (UUID)
- model: sent as "version" (e.g. "1" or "2") when set
- options: "description" (acting instructions), "speed", "provider"
  ("HUME_AI" for library voices, "CUSTOM_VOICE" for yours), or any top-level body field
"""

from __future__ import annotations

import re
from typing import Any, AsyncIterator, Optional

import httpx

from core.providers.base import TTSProvider, VoiceSettings

BASE_URL = "https://api.hume.ai"
DEFAULT_VOICE = "Ava Song"
SAMPLE_RATE = 48000

_UUID = re.compile(r"^[0-9a-fA-F-]{36}$")
_UTTERANCE_FIELDS = {"description", "speed", "trailing_silence"}


class HumeTTSProvider(TTSProvider):
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = BASE_URL,
        sample_rate: int = SAMPLE_RATE,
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
                headers={"X-Hume-Api-Key": self.api_key},
                timeout=self._timeout,
                transport=self._transport,
            )
        return self._client

    def build_payload(self, text: str, voice: VoiceSettings) -> dict[str, Any]:
        options = dict(voice.options)
        name = voice.voice or DEFAULT_VOICE
        voice_ref: dict[str, Any] = {"id": name} if _UUID.match(name) else {"name": name}
        if "id" not in voice_ref:
            voice_ref["provider"] = options.pop("provider", "HUME_AI")
        else:
            options.pop("provider", None)

        utterance: dict[str, Any] = {"text": text, "voice": voice_ref}
        for key in _UTTERANCE_FIELDS & options.keys():
            utterance[key] = options.pop(key)

        payload: dict[str, Any] = {
            "utterances": [utterance],
            "format": {"type": "pcm"},
            "instant_mode": True,  # lowest latency; needs a voice, which we always send
        }
        if voice.model:
            payload["version"] = voice.model
        payload.update(options)
        return payload

    async def stream(self, text: str, voice: VoiceSettings) -> AsyncIterator[bytes]:
        self._cancelled = False
        client = self._get_client()
        async with client.stream("POST", "/v0/tts/stream/file", json=self.build_payload(text, voice)) as r:
            if r.status_code != 200:
                detail = (await r.aread()).decode(errors="replace")[:300]
                raise RuntimeError(f"Hume TTS error {r.status_code}: {detail}")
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
