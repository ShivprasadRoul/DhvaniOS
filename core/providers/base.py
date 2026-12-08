"""Minimal STT/TTS provider interfaces (Pipecat-free).

Implement these to add a vendor Pipecat doesn't support. The runtime's bridge
(`core.runtime.bridge`) wraps them as Pipecat services, so implementers never
deal with frames, resampling, interruption plumbing or turn-taking.

Audio is always raw PCM16 little-endian mono.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Optional


@dataclass
class VoiceSettings:
    """What a TTS provider needs to speak: voice, model, language, extras."""

    voice: Optional[str] = None
    model: Optional[str] = None
    language: Optional[str] = None
    options: dict[str, Any] = field(default_factory=dict)


@dataclass
class STTSettings:
    """What an STT provider needs to listen."""

    sample_rate: int = 16000
    model: Optional[str] = None
    language: Optional[str] = None
    options: dict[str, Any] = field(default_factory=dict)


@dataclass
class Transcript:
    """A transcription result. Interim results may be revised; final ones won't."""

    text: str
    is_final: bool
    confidence: Optional[float] = None
    language: Optional[str] = None


class TTSProvider(ABC):
    """Streaming text-to-speech."""

    sample_rate: int = 24000
    """Sample rate of the PCM16 audio `stream()` yields. The bridge resamples as needed."""

    @abstractmethod
    def stream(self, text: str, voice: VoiceSettings) -> AsyncIterator[bytes]:
        """Yield PCM16 audio chunks for `text` as they arrive. Async generator."""

    async def cancel(self) -> None:
        """Stop in-flight synthesis (called when the user interrupts). Optional."""

    async def close(self) -> None:
        """Release clients/connections when the session ends. Optional."""


class STTProvider(ABC):
    """Streaming speech-to-text."""

    @abstractmethod
    async def connect(self, settings: STTSettings) -> None:
        """Open the session/connection."""

    @abstractmethod
    async def send_audio(self, pcm16: bytes) -> None:
        """Send a chunk of caller audio at `settings.sample_rate`."""

    @abstractmethod
    def transcripts(self) -> AsyncIterator[Transcript]:
        """Yield transcripts until the connection closes. Async generator."""

    async def flush(self) -> None:
        """The caller paused: finalize any pending text if the vendor supports it. Optional."""

    async def close(self) -> None:
        """Close the connection. Optional."""
