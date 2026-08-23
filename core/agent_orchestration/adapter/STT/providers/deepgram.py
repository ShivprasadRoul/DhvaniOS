"""Deepgram STT provider implementation.

This module provides a concrete implementation of the STTProvider protocol
using the Deepgram speech-to-text API with realtime WebSocket streaming.
"""

import json
from typing import Any, AsyncIterator, Optional

import websockets
import websockets.asyncio.client

from core.agent_orchestration.adapter.STT.sttProvider import STTProvider
from core.agent_orchestration.adapter.schema.stt_types import (
    AudioConfig,
    AudioEncoding,
    EndpointingConfig,
    ErrorEvent,
    CompletedEvent,
    LanguageDetectedEvent,
    STTCapabilities,
    STTConfig,
    STTEvent,
    SpeechEndedEvent,
    SpeechStartedEvent,
    TranscriptAlternative,
    TranscriptFinalEvent,
    TranscriptPartialEvent,
    TranscriptSegment,
    WarningEvent,
    WordTiming,
)


class DeepgramSTTProvider(STTProvider):
    """Deepgram speech-to-text provider implementation.

    Supports both batch and streaming transcription via Deepgram's REST
    and WebSocket APIs. Optimized for realtime voice applications.
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = api_key
        self.base_url = base_url or "wss://api.deepgram.com/v1/listen"
        self._config: Optional[STTConfig] = None
        self._ws: Optional[websockets.asyncio.client.ClientConnection] = None
        self._event_queue: asyncio.Queue[STTEvent] = asyncio.Queue()
        self._receive_task: Optional[asyncio.Task] = None
        self._connected = False

    def _build_ws_url(self, config: STTConfig) -> str:
        params: dict[str, str] = {
            "model": config.model or "nova-2",
            "interim_results": str(config.interim_results).lower(),
            "punctuate": str(config.punctuation).lower(),
            "diarize": str(config.diarization).lower(),
            "encoding": config.audio_config.encoding.value,
            "sample_rate": str(config.audio_config.sample_rate),
            "channels": str(config.audio_config.channels),
        }

        if config.language and config.language != "auto":
            params["language"] = config.language

        if config.word_timestamps:
            params["timestamps"] = "true"
            params["word_timestamps"] = "true"

        if config.endpointing:
            ep = config.endpointing
            if ep.silence_duration_ms is not None:
                params["endpointing"] = str(ep.silence_duration_ms)
            if ep.speech_threshold is not None:
                params["vad_turnoff"] = str(ep.speech_threshold)

        if config.keyterms:
            params["keywords"] = "|".join(config.keyterms)

        if config.custom_vocabulary:
            params["search"] = "|".join(config.custom_vocabulary)

        param_str = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{self.base_url}?{param_str}"

    async def _receive_messages(self):
        try:
            async for message in self._ws:
                if isinstance(message, bytes):
                    continue

                data = json.loads(message)
                event = self._parse_event(data)
                if event:
                    await self._event_queue.put(event)

                if data.get("is_final") and data.get("speech_final"):
                    await self._event_queue.put(SpeechEndedEvent())

        except websockets.exceptions.ConnectionClosed:
            await self._event_queue.put(CompletedEvent())
        except Exception as e:
            await self._event_queue.put(ErrorEvent(error=str(e)))

    def _parse_event(self, data: dict) -> Optional[STTEvent]:
        if "error" in data:
            return ErrorEvent(
                error=data["error"].get("message", str(data["error"])),
                code=data["error"].get("code"),
            )

        if data.get("type") == "Metadata":
            return None

        if data.get("channel"):
            alternatives = data["channel"].get("alternatives", [])
            if not alternatives:
                return None

            alt_data = alternatives[0]
            transcript = alt_data.get("transcript", "")
            confidence = alt_data.get("confidence", 0.0)

            words = []
            for w in alt_data.get("words", []):
                words.append(WordTiming(
                    word=w.get("word", ""),
                    start_ms=int(w.get("start", 0) * 1000),
                    end_ms=int(w.get("end", 0) * 1000),
                    confidence=w.get("confidence", 1.0),
                    speaker=w.get("speaker"),
                ))

            alternatives_list = [
                TranscriptAlternative(
                    text=a.get("transcript", ""),
                    confidence=a.get("confidence", 0.0),
                )
                for a in alternatives
            ]

            is_final = data.get("is_final", False)
            speech_final = data.get("speech_final", False)
            start_ms = int(data.get("start", 0) * 1000)
            duration_ms = int(data.get("duration", 0) * 1000)

            if speech_final or (is_final and transcript):
                return TranscriptFinalEvent(
                    transcript=transcript,
                    alternatives=alternatives_list,
                    segments=[
                        TranscriptSegment(
                            text=transcript,
                            start_ms=start_ms,
                            end_ms=start_ms + duration_ms,
                            confidence=confidence,
                            words=words,
                            is_final=True,
                        )
                    ],
                    timestamp_ms=start_ms,
                    duration_ms=duration_ms,
                    is_final=True,
                )
            elif transcript:
                return TranscriptPartialEvent(
                    transcript=transcript,
                    alternatives=alternatives_list,
                    timestamp_ms=start_ms,
                    duration_ms=duration_ms,
                )

        return None

    async def connect(self, config: STTConfig) -> None:
        self._config = config
        url = self._build_ws_url(config)

        self._ws = await websockets.asyncio.client.connect(
            url,
            extra_headers={"Authorization": f"Token {self.api_key}"},
        )
        self._connected = True
        self._receive_task = asyncio.create_task(self._receive_messages())

    async def send_audio(self, audio_chunk: bytes) -> None:
        if not self._connected or not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")
        await self._ws.send(audio_chunk)

    async def flush(self) -> None:
        if not self._connected or not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")
        await self._ws.send(json.dumps({"type": "Flush"}))

    async def end_input(self) -> None:
        if not self._connected or not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")
        await self._ws.send(json.dumps({"type": "Close"}))

    async def events(self) -> AsyncIterator[STTEvent]:
        while True:
            event = await self._event_queue.get()
            yield event
            if isinstance(event, (CompletedEvent, ErrorEvent)):
                break

    def get_capabilities(self) -> STTCapabilities:
        return STTCapabilities(
            streaming=True,
            batch=True,
            partial_transcripts=True,
            word_timestamps=True,
            confidence=True,
            language_detection=True,
            multilingual=True,
            code_switching=True,
            diarization=True,
            endpointing=True,
            custom_vocabulary=True,
            keyterms=True,
            supported_encodings=[
                AudioEncoding.PCM16,
                AudioEncoding.MULAW,
                AudioEncoding.OPUS,
                AudioEncoding.FLAC,
                AudioEncoding.WAV,
            ],
            supported_sample_rates=[8000, 16000, 22050, 44100, 48000],
            supported_languages=[
                "en-US", "en-GB", "en-AU", "en-IN",
                "hi-IN", "es-ES", "fr-FR", "de-DE",
                "ja-JP", "ko-KR", "zh-CN", "pt-BR",
                "ar-SA", "ru-RU", "it-IT", "nl-NL",
            ],
            supported_models=["nova-2", "nova", "base", "enhanced"],
        )

    async def health_check(self) -> bool:
        try:
            async with websockets.connect(
                "wss://api.deepgram.com/v1/listen",
                extra_headers={"Authorization": f"Token {self.api_key}"},
                close_timeout=5,
            ):
                return True
        except Exception:
            return False

    async def close(self) -> None:
        self._connected = False
        if self._receive_task:
            self._receive_task.cancel()
            try:
                await self._receive_task
            except asyncio.CancelledError:
                pass
        if self._ws:
            await self._ws.close()
            self._ws = None


import asyncio
