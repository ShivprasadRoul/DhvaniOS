"""Wrap our Pipecat-free STT/TTS providers as Pipecat services.

This is the one place that knows Pipecat's service contracts for bridged
vendors: frames, sample rates, interruption and lifecycle. Provider authors
implement `core.providers.base` and never touch this file.
"""

from __future__ import annotations

import asyncio
from typing import AsyncGenerator, Optional

from loguru import logger
from pipecat.frames.frames import (
    CancelFrame,
    EndFrame,
    ErrorFrame,
    Frame,
    InterimTranscriptionFrame,
    StartFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.services.settings import STTSettings as PipecatSTTSettings
from pipecat.services.settings import TTSSettings as PipecatTTSSettings
from pipecat.services.stt_service import STTService
from pipecat.services.tts_service import TTSService
from pipecat.utils.time import time_now_iso8601

from core.providers.base import STTProvider, STTSettings, TTSProvider, VoiceSettings


class BridgedTTSService(TTSService):
    """Runs any `TTSProvider` as a Pipecat TTS service."""

    def __init__(self, provider: TTSProvider, voice: VoiceSettings, **kwargs):
        super().__init__(
            push_start_frame=True,
            push_stop_frames=True,
            settings=PipecatTTSSettings(model=voice.model, voice=voice.voice, language=None),
            **kwargs,
        )
        self._provider = provider
        self._voice = voice

    @property
    def provider(self) -> TTSProvider:
        return self._provider

    def can_generate_metrics(self) -> bool:
        return True

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame | None, None]:
        try:
            await self.start_tts_usage_metrics(text)
            async for chunk in self._provider.stream(text, self._voice):
                if chunk:
                    await self.stop_ttfb_metrics()
                    # Carries the provider's rate; the base class resamples for playback.
                    yield TTSAudioRawFrame(chunk, self._provider.sample_rate, 1, context_id=context_id)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"{self}: {type(self._provider).__name__} failed: {e}")
            yield ErrorFrame(error=f"{type(self._provider).__name__} TTS error: {e}")

    async def on_audio_context_interrupted(self, context_id: str):
        await self._provider.cancel()
        await super().on_audio_context_interrupted(context_id)

    async def stop(self, frame: EndFrame):
        await super().stop(frame)
        await self._provider.close()

    async def cancel(self, frame: CancelFrame):
        await super().cancel(frame)
        await self._provider.close()


class BridgedSTTService(STTService):
    """Runs any `STTProvider` as a streaming Pipecat STT service."""

    def __init__(self, provider: STTProvider, settings: STTSettings, **kwargs):
        super().__init__(
            sample_rate=settings.sample_rate,
            settings=PipecatSTTSettings(model=settings.model, language=None),
            **kwargs,
        )
        self._provider = provider
        self._stt_settings = settings
        self._reader: Optional[asyncio.Task] = None

    @property
    def provider(self) -> STTProvider:
        return self._provider

    async def start(self, frame: StartFrame):
        await super().start(frame)
        self._stt_settings.sample_rate = self.sample_rate
        await self._provider.connect(self._stt_settings)
        self._reader = self.create_task(self._read_transcripts())

    async def _read_transcripts(self):
        try:
            async for t in self._provider.transcripts():
                if not t.text:
                    continue
                if t.is_final:
                    await self.push_frame(
                        TranscriptionFrame(t.text, self._user_id, time_now_iso8601(), None)
                    )
                else:
                    await self.push_frame(
                        InterimTranscriptionFrame(t.text, self._user_id, time_now_iso8601(), None)
                    )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"{self}: {type(self._provider).__name__} transcript stream failed: {e}")
            await self.push_error(error_msg=f"{type(self._provider).__name__} STT error: {e}", exception=e)

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame | None, None]:
        await self._provider.send_audio(audio)
        yield None

    async def _handle_vad_user_stopped_speaking(self, frame: VADUserStoppedSpeakingFrame):
        await super()._handle_vad_user_stopped_speaking(frame)
        await self._provider.flush()

    async def _shutdown(self):
        if self._reader is not None:
            await self.cancel_task(self._reader)
            self._reader = None
        await self._provider.close()

    async def stop(self, frame: EndFrame):
        await super().stop(frame)
        await self._shutdown()

    async def cancel(self, frame: CancelFrame):
        await super().cancel(frame)
        await self._shutdown()
