"""AssemblyAI STT provider implementation.

This module provides a concrete implementation of the STTProvider protocol
using the AssemblyAI speech-to-text API with realtime WebSocket streaming.
"""

import asyncio
import json
from typing import Any, AsyncIterator, Optional

import httpx
import websockets
import websockets.asyncio.client

from core.agent_orchestration.adapter.STT.sttProvider import STTProvider, BatchSTTProvider
from core.agent_orchestration.adapter.schema.stt_types import (
    AudioConfig,
    AudioEncoding,
    ErrorEvent,
    CompletedEvent,
    STTCapabilities,
    STTConfig,
    STTEvent,
    TranscriptAlternative,
    TranscriptFinalEvent,
    TranscriptPartialEvent,
    TranscriptSegment,
    WordTiming,
)


class AssemblyAISTTProvider(STTProvider, BatchSTTProvider):
    """AssemblyAI speech-to-text provider implementation.

    Supports real-time streaming, word timestamps, speaker diarization,
    and punctuation via AssemblyAI's streaming WebSocket.
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = api_key
        self.base_url = base_url or "https://api.assemblyai.com/v2"
        self._config: Optional[STTConfig] = None
        self._http_client: Optional[httpx.AsyncClient] = None
        self._ws: Optional[websockets.asyncio.client.ClientConnection] = None
        self._event_queue: asyncio.Queue[STTEvent] = asyncio.Queue()
        self._receive_task: Optional[asyncio.Task] = None
        self._connected = False

    def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={"Authorization": self.api_key},
                timeout=30,
            )
        return self._http_client

    def _build_ws_url(self, config: STTConfig) -> str:
        sample_rate = config.audio_config.sample_rate
        encoding = config.audio_config.encoding

        encoding_map = {
            AudioEncoding.PCM16: "pcm_s16le",
            AudioEncoding.MULAW: "pcm_mulaw",
            AudioEncoding.OPUS: "opus",
        }

        params = {
            "sample_rate": str(sample_rate),
            "encoding": encoding_map.get(encoding, "pcm_s16le"),
        }

        if config.language and config.language != "auto":
            params["language_code"] = config.language

        param_str = "&".join(f"{k}={v}" for k, v in params.items())
        return f"wss://streaming.assemblyai.com/v3/ws?{param_str}"

    async def _receive_messages(self):
        try:
            async for message in self._ws:
                if isinstance(message, bytes):
                    continue

                data = json.loads(message)
                msg_type = data.get("type")

                if msg_type == "transcript":
                    text = data.get("transcript", "")
                    is_final = data.get("end_of_turn", False)
                    confidence = data.get("confidence", 0.0)

                    if is_final and text:
                        await self._event_queue.put(TranscriptFinalEvent(
                            transcript=text,
                            alternatives=[TranscriptAlternative(text=text, confidence=confidence)],
                            is_final=True,
                        ))
                    elif text:
                        await self._event_queue.put(TranscriptPartialEvent(
                            transcript=text,
                            alternatives=[TranscriptAlternative(text=text, confidence=confidence)],
                        ))

                elif msg_type == "error":
                    await self._event_queue.put(ErrorEvent(
                        error=data.get("message", "Unknown error"),
                    ))

        except websockets.exceptions.ConnectionClosed:
            await self._event_queue.put(CompletedEvent())
        except Exception as e:
            await self._event_queue.put(ErrorEvent(error=str(e)))

    async def connect(self, config: STTConfig) -> None:
        self._config = config
        url = self._build_ws_url(config)

        self._ws = await websockets.asyncio.client.connect(
            url,
            extra_headers={"Authorization": self.api_key},
        )

        begin_config: dict[str, Any] = {
            "type": "begin",
            "format_text": True,
        }

        if config.language and config.language != "auto":
            begin_config["language_code"] = config.language

        if config.punctuation:
            begin_config["punctuate"] = True

        if config.diarization:
            begin_config["speaker_labels"] = True

        await self._ws.send(json.dumps(begin_config))
        self._connected = True
        self._receive_task = asyncio.create_task(self._receive_messages())

    async def send_audio(self, audio_chunk: bytes) -> None:
        if not self._connected or not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")
        await self._ws.send(audio_chunk)

    async def flush(self) -> None:
        if not self._connected or not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")
        await self._ws.send(json.dumps({"type": "flush"}))

    async def end_input(self) -> None:
        if not self._connected or not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")
        await self._ws.send(json.dumps({"type": "end_turn"}))

    async def events(self) -> AsyncIterator[STTEvent]:
        while True:
            event = await self._event_queue.get()
            yield event
            if isinstance(event, (CompletedEvent, ErrorEvent)):
                break

    async def transcribe_batch(
        self,
        audio_data: bytes,
        config: Optional[STTConfig] = None,
    ) -> str:
        client = self._get_http_client()

        upload_response = await client.post("/upload", content=audio_data)
        upload_response.raise_for_status()
        upload_url = upload_response.json()["upload_url"]

        cfg = config or self._config
        transcript_config: dict[str, Any] = {
            "audio_url": upload_url,
            "language_code": cfg.language if cfg and cfg.language and cfg.language != "auto" else "en",
        }

        if cfg and cfg.punctuation:
            transcript_config["punctuate"] = True

        if cfg and cfg.diarization:
            transcript_config["speaker_labels"] = True

        response = await client.post("/transcript", json=transcript_config)
        response.raise_for_status()
        transcript_id = response.json()["id"]

        while True:
            status_response = await client.get(f"/transcript/{transcript_id}")
            status_response.raise_for_status()
            status_data = status_response.json()

            if status_data["status"] == "completed":
                return status_data.get("text", "")
            elif status_data["status"] == "error":
                raise RuntimeError(f"AssemblyAI error: {status_data.get('error', 'Unknown')}")

            await asyncio.sleep(0.5)

    async def transcribe_batch_with_segments(
        self,
        audio_data: bytes,
        config: Optional[STTConfig] = None,
    ) -> tuple[str, list[dict]]:
        client = self._get_http_client()

        upload_response = await client.post("/upload", content=audio_data)
        upload_response.raise_for_status()
        upload_url = upload_response.json()["upload_url"]

        cfg = config or self._config
        transcript_config: dict[str, Any] = {
            "audio_url": upload_url,
            "language_code": cfg.language if cfg and cfg.language and cfg.language != "auto" else "en",
            "word_timestamps": True,
        }

        if cfg and cfg.punctuation:
            transcript_config["punctuate"] = True

        if cfg and cfg.diarization:
            transcript_config["speaker_labels"] = True

        response = await client.post("/transcript", json=transcript_config)
        response.raise_for_status()
        transcript_id = response.json()["id"]

        while True:
            status_response = await client.get(f"/transcript/{transcript_id}")
            status_response.raise_for_status()
            status_data = status_response.json()

            if status_data["status"] == "completed":
                return status_data.get("text", ""), status_data.get("words", [])
            elif status_data["status"] == "error":
                raise RuntimeError(f"AssemblyAI error: {status_data.get('error', 'Unknown')}")

            await asyncio.sleep(0.5)

    def get_capabilities(self) -> STTCapabilities:
        return STTCapabilities(
            streaming=True,
            batch=True,
            partial_transcripts=True,
            word_timestamps=True,
            confidence=True,
            language_detection=True,
            multilingual=True,
            code_switching=False,
            diarization=True,
            endpointing=True,
            custom_vocabulary=True,
            keyterms=False,
            supported_encodings=[
                AudioEncoding.PCM16,
                AudioEncoding.MULAW,
                AudioEncoding.OPUS,
            ],
            supported_sample_rates=[8000, 16000, 22050, 44100, 48000],
            supported_languages=[
                "en", "es", "fr", "de", "it", "pt", "nl",
                "ja", "ko", "zh", "hi", "ar", "ru", "pl",
            ],
            supported_models=["best", "nano"],
        )

    async def health_check(self) -> bool:
        try:
            client = self._get_http_client()
            response = await client.get("/transcript")
            return response.status_code == 200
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
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None
