"""Speechmatics STT provider implementation.

This module provides a concrete implementation of the STTProvider protocol
using the Speechmatics speech-to-text API with realtime WebSocket streaming.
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
    WordTiming,
)


class SpeechmaticsSTTProvider(STTProvider, BatchSTTProvider):
    """Speechmatics speech-to-text provider implementation.

    Supports batch and real-time transcription with speaker diarization,
    custom vocabulary, and punctuation.
    """

    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = api_key
        self.base_url = base_url or "https://peech-saas-api.ppeech.io"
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
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=30,
            )
        return self._http_client

    def _build_transcription_config(self, config: STTConfig) -> dict[str, Any]:
        lang = config.language or "en"

        tc: dict[str, Any] = {
            "language": lang,
            "punctuation": {"style": "default"} if config.punctuation else {"style": "none"},
            "operating_point": "standard",
        }

        if config.diarization:
            tc["diarization"] = {"speaker_labels_count": 2}

        if config.keyterms:
            tc["additional_vocab"] = [{"word": w} for w in config.keyterms]

        return tc

    async def _receive_messages(self):
        try:
            async for message in self._ws:
                if isinstance(message, bytes):
                    continue

                data = json.loads(message)
                msg_type = data.get("message")

                if msg_type == "result":
                    for result in data.get("results", []):
                        text = result.get("text", "")
                        is_final = result.get("is_final", False)

                        if is_final and text:
                            await self._event_queue.put(TranscriptFinalEvent(
                                transcript=text,
                                alternatives=[TranscriptAlternative(text=text)],
                                is_final=True,
                            ))
                        elif text:
                            await self._event_queue.put(TranscriptPartialEvent(
                                transcript=text,
                            ))

                elif msg_type == "error":
                    await self._event_queue.put(ErrorEvent(
                        error=data.get("error", "Unknown error"),
                    ))

        except websockets.exceptions.ConnectionClosed:
            await self._event_queue.put(CompletedEvent())
        except Exception as e:
            await self._event_queue.put(ErrorEvent(error=str(e)))

    async def connect(self, config: STTConfig) -> None:
        self._config = config

        client = self._get_http_client()
        token_response = await client.get("/v2/ws/auth", params={"ttl": 3600})
        token_response.raise_for_status()
        token_data = token_response.json()

        ws_url = token_data.get("ws_url", f"{self.base_url}/v2/ws")
        token = token_data.get("token", self.api_key)

        sample_rate = config.audio_config.sample_rate
        encoding_map = {
            AudioEncoding.PCM16: "pcm_s16le",
            AudioEncoding.MULAW: "pcm_mulaw",
            AudioEncoding.OPUS: "opus",
        }
        encoding = encoding_map.get(config.audio_config.encoding, "pcm_s16le")

        ws_url_with_token = f"{ws_url}?token={token}&sample_rate={sample_rate}&encoding={encoding}"

        self._ws = await websockets.asyncio.client.connect(ws_url_with_token)

        start_config = {
            "message": "start",
            "config": {
                "transcription_config": self._build_transcription_config(config),
            },
        }

        await self._ws.send(json.dumps(start_config))
        self._connected = True
        self._receive_task = asyncio.create_task(self._receive_messages())

    async def send_audio(self, audio_chunk: bytes) -> None:
        if not self._connected or not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")
        await self._ws.send(audio_chunk)

    async def flush(self) -> None:
        pass

    async def end_input(self) -> None:
        if not self._connected or not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")
        await self._ws.send(json.dumps({"message": "stop"}))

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
        cfg = config or self._config

        upload_response = await client.post("/v2/upload", content=audio_data)
        upload_response.raise_for_status()
        file_id = upload_response.json()["id"]

        job_config = self._build_transcription_config(cfg or STTConfig())
        job_config["type"] = "transcription"

        job_response = await client.post("/v2/jobs", json={**job_config, "file_id": file_id})
        job_response.raise_for_status()
        job_id = job_response.json()["id"]

        while True:
            status_response = await client.get(f"/v2/jobs/{job_id}")
            status_response.raise_for_status()
            status_data = status_response.json()

            if status_data.get("status") == "done":
                break
            elif status_data.get("status") == "failed":
                raise RuntimeError(f"Speechmatics error: {status_data.get('error', 'Unknown')}")

            await asyncio.sleep(0.5)

        transcript_response = await client.get(f"/v2/jobs/{job_id}/transcript", params={"format": "txt"})
        transcript_response.raise_for_status()
        return transcript_response.text

    async def transcribe_batch_with_segments(
        self,
        audio_data: bytes,
        config: Optional[STTConfig] = None,
    ) -> tuple[str, list[dict]]:
        client = self._get_http_client()
        cfg = config or self._config

        upload_response = await client.post("/v2/upload", content=audio_data)
        upload_response.raise_for_status()
        file_id = upload_response.json()["id"]

        job_config = self._build_transcription_config(cfg or STTConfig())
        job_config["type"] = "transcription"

        job_response = await client.post("/v2/jobs", json={**job_config, "file_id": file_id})
        job_response.raise_for_status()
        job_id = job_response.json()["id"]

        while True:
            status_response = await client.get(f"/v2/jobs/{job_id}")
            status_response.raise_for_status()
            status_data = status_response.json()

            if status_data.get("status") == "done":
                break
            elif status_data.get("status") == "failed":
                raise RuntimeError(f"Speechmatics error: {status_data.get('error', 'Unknown')}")

            await asyncio.sleep(0.5)

        transcript_response = await client.get(f"/v2/jobs/{job_id}/transcript", params={"format": "json"})
        transcript_response.raise_for_status()
        result = transcript_response.json()

        full_text = " ".join(r.get("text", "") for r in result.get("results", []))
        return full_text, result.get("results", [])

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
                AudioEncoding.MP3,
                AudioEncoding.WAV,
            ],
            supported_sample_rates=[8000, 16000, 22050, 44100, 48000],
            supported_languages=[
                "en", "es", "fr", "de", "it", "pt", "nl",
                "ja", "ko", "zh", "hi", "ar", "ru", "pl",
                "tr", "vi", "th", "id", "ms", "sv", "da",
            ],
            supported_models=["default", "enhanced"],
        )

    async def health_check(self) -> bool:
        try:
            client = self._get_http_client()
            response = await client.get("/v2/jobs")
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
