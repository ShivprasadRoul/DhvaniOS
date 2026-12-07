import asyncio

import httpx
import pytest
from pipecat.frames.frames import (
    InputAudioRawFrame,
    InterimTranscriptionFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
)
from pipecat.tests.utils import SleepFrame, run_test

from core.providers.base import STTProvider, STTSettings, Transcript, TTSProvider, VoiceSettings
from core.providers.murf import MurfTTSProvider
from core.runtime.bridge import BridgedSTTService, BridgedTTSService


class FakeTTS(TTSProvider):
    sample_rate = 24000

    def __init__(self):
        self.texts: list[str] = []
        self.cancelled = False
        self.closed = False

    async def stream(self, text, voice):
        self.texts.append(text)
        for _ in range(2):
            yield b"\x00\x01" * 240

    async def cancel(self):
        self.cancelled = True

    async def close(self):
        self.closed = True


class FakeSTT(STTProvider):
    def __init__(self):
        self.settings = None
        self.audio = bytearray()
        self.flushed = False
        self.closed = False
        self._queue: asyncio.Queue = asyncio.Queue()

    async def connect(self, settings):
        self.settings = settings

    async def send_audio(self, pcm16):
        first = not self.audio
        self.audio.extend(pcm16)
        if first:
            await self._queue.put(Transcript("hel", is_final=False))
            await self._queue.put(Transcript("hello there", is_final=True))

    async def transcripts(self):
        while True:
            yield await self._queue.get()

    async def flush(self):
        self.flushed = True

    async def close(self):
        self.closed = True


async def test_bridged_tts_speaks_provider_audio():
    provider = FakeTTS()
    service = BridgedTTSService(provider, VoiceSettings(voice="v"))
    down, _ = await run_test(service, frames_to_send=[TTSSpeakFrame("Hello there."), SleepFrame(sleep=0.3)])
    audio = [f for f in down if isinstance(f, TTSAudioRawFrame)]
    assert provider.texts and provider.texts[0].strip() == "Hello there."
    assert len(audio) >= 2 and all(f.num_channels == 1 for f in audio)
    assert provider.closed


async def test_bridged_tts_interrupt_cancels_provider():
    provider = FakeTTS()
    service = BridgedTTSService(provider, VoiceSettings())
    await service.on_audio_context_interrupted("ctx")
    assert provider.cancelled


async def test_bridged_stt_forwards_audio_and_pushes_transcripts():
    provider = FakeSTT()
    service = BridgedSTTService(provider, STTSettings(sample_rate=16000))
    audio = InputAudioRawFrame(audio=b"\x00\x00" * 160, sample_rate=16000, num_channels=1)
    down, _ = await run_test(service, frames_to_send=[audio, SleepFrame(sleep=0.2)])
    assert provider.settings.sample_rate == 16000 and len(provider.audio) > 0
    assert [f.text for f in down if isinstance(f, InterimTranscriptionFrame)] == ["hel"]
    assert [f.text for f in down if isinstance(f, TranscriptionFrame)] == ["hello there"]
    assert provider.closed


def _murf(handler) -> MurfTTSProvider:
    return MurfTTSProvider("k", transport=httpx.MockTransport(handler))


async def test_murf_streams_pcm_with_documented_request():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers["api-key"]
        seen["body"] = request.read()
        return httpx.Response(200, content=b"\x01\x02" * 3000)

    provider = _murf(handler)
    chunks = [c async for c in provider.stream("Hi", VoiceSettings(voice="Natalie", language="en-IN"))]
    assert b"".join(chunks) == b"\x01\x02" * 3000
    assert seen["url"] == "https://global.api.murf.ai/v1/speech/stream" and seen["key"] == "k"
    body = httpx.Response(200, content=seen["body"]).json()
    assert body == {
        "text": "Hi",
        "voiceId": "Natalie",
        "model": "falcon-2.1",
        "format": "PCM",
        "sampleRate": 24000,
        "locale": "en-IN",
    }
    await provider.close()


async def test_murf_error_is_raised_with_detail():
    provider = _murf(lambda r: httpx.Response(401, text="invalid api key"))
    with pytest.raises(RuntimeError, match="401: invalid api key"):
        _ = [c async for c in provider.stream("Hi", VoiceSettings())]
    await provider.close()


# -- Hume (Octave) -----------------------------------------------------------

from core.providers.hume import HumeTTSProvider  # noqa: E402


def _hume(handler) -> HumeTTSProvider:
    return HumeTTSProvider("k", transport=httpx.MockTransport(handler))


async def test_hume_streams_pcm_with_named_voice():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers["x-hume-api-key"]
        seen["body"] = httpx.Response(200, content=request.read()).json()
        return httpx.Response(200, content=b"\x03\x04" * 3000)

    provider = _hume(handler)
    voice = VoiceSettings(voice="Kora", model="2", options={"description": "calm, warm", "speed": 1.1})
    chunks = [c async for c in provider.stream("Hello", voice)]
    assert b"".join(chunks) == b"\x03\x04" * 3000
    assert seen["url"] == "https://api.hume.ai/v0/tts/stream/file" and seen["key"] == "k"
    assert seen["body"] == {
        "utterances": [
            {"text": "Hello", "voice": {"name": "Kora", "provider": "HUME_AI"}, "description": "calm, warm", "speed": 1.1}
        ],
        "format": {"type": "pcm"},
        "instant_mode": True,
        "version": "2",
    }
    assert provider.sample_rate == 48000
    await provider.close()


def test_hume_voice_id_and_overrides():
    provider = HumeTTSProvider("k")
    voice_id = "5bb7de05-c8fe-426a-8fcc-ba4fc4ce9f9c"
    body = provider.build_payload("Hi", VoiceSettings(voice=voice_id, options={"provider": "CUSTOM_VOICE", "instant_mode": False}))
    assert body["utterances"][0]["voice"] == {"id": voice_id}
    assert body["instant_mode"] is False and "provider" not in body


async def test_hume_error_is_raised_with_detail():
    provider = _hume(lambda r: httpx.Response(422, text="voice not found"))
    with pytest.raises(RuntimeError, match="422: voice not found"):
        _ = [c async for c in provider.stream("Hi", VoiceSettings())]
    await provider.close()
