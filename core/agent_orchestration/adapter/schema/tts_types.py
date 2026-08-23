"""TTS adapter schemas for DhvaniOS.

This module defines the normalized types for TTS interactions,
ensuring provider-agnostic behavior across all TTS providers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Union


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class AudioEncoding(str, Enum):
    PCM16 = "pcm16"
    MULAW = "mulaw"
    OPUS = "opus"
    FLAC = "flac"
    MP3 = "mp3"
    WAV = "wav"
    OGG = "ogg"


class OutputFormat(str, Enum):
    PCM16 = "pcm16"
    MP3 = "mp3"
    WAV = "wav"
    OGG = "ogg"
    FLAC = "flac"


# ---------------------------------------------------------------------------
# Audio output configuration
# ---------------------------------------------------------------------------

@dataclass
class AudioOutputConfig:
    """Audio output configuration for TTS."""

    encoding: AudioEncoding = AudioEncoding.PCM16
    sample_rate: int = 24000
    channels: int = 1
    bit_depth: int = 16


# ---------------------------------------------------------------------------
# Voice configuration
# ---------------------------------------------------------------------------

@dataclass
class VoiceConfig:
    """Voice/speaker configuration."""

    voice_id: str = ""
    language: str = "en-US"
    speaking_rate: float = 1.0
    pitch: float = 0.0
    volume: float = 1.0
    style: Optional[str] = None
    emotion: Optional[str] = None


# ---------------------------------------------------------------------------
# Request / Config
# ---------------------------------------------------------------------------

@dataclass
class TTSConfig:
    """Normalized TTS configuration — provider-agnostic."""

    model: str = ""
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    output_config: AudioOutputConfig = field(default_factory=AudioOutputConfig)

    stream: bool = True
    chunk_size_ms: Optional[int] = None

    SSML: bool = False
    normalize_text: bool = True

    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class TTSRequest:
    """Normalized TTS request — provider-agnostic."""

    text: str
    config: Optional[TTSConfig] = None
    request_id: Optional[str] = None


# ---------------------------------------------------------------------------
# Audio chunk
# ---------------------------------------------------------------------------

@dataclass
class AudioChunk:
    """A chunk of synthesized audio."""

    data: bytes
    chunk_index: int = 0
    is_final: bool = False
    duration_ms: int = 0
    timestamp_ms: int = 0


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------

@dataclass
class SynthesisStartedEvent:
    """Synthesis has started."""
    type: str = "synthesis.started"
    request_id: str = ""
    text_length: int = 0


@dataclass
class AudioChunkEvent:
    """An audio chunk is available."""
    type: str = "audio.chunk"
    chunk: AudioChunk = field(default_factory=lambda: AudioChunk(data=b""))
    request_id: str = ""


@dataclass
class SynthesisCompletedEvent:
    """Synthesis completed successfully."""
    type: str = "synthesis.completed"
    request_id: str = ""
    total_chunks: int = 0
    total_duration_ms: int = 0
    audio_data: Optional[bytes] = None


@dataclass
class SynthesisCancelledEvent:
    """Synthesis was cancelled."""
    type: str = "synthesis.cancelled"
    request_id: str = ""


@dataclass
class WarningEvent:
    """Non-fatal warning."""
    type: str = "warning"
    message: str = ""
    code: Optional[str] = None


@dataclass
class ErrorEvent:
    """Fatal error."""
    type: str = "error"
    error: str = ""
    code: Optional[str] = None
    request_id: Optional[str] = None


TTSEvent = Union[
    SynthesisStartedEvent,
    AudioChunkEvent,
    SynthesisCompletedEvent,
    SynthesisCancelledEvent,
    WarningEvent,
    ErrorEvent,
]


# ---------------------------------------------------------------------------
# Capabilities
# ---------------------------------------------------------------------------

@dataclass
class TTSCapabilities:
    """Advertises what a provider supports."""

    streaming: bool = True
    batch: bool = True

    ssml: bool = False
    normalize_text: bool = True

    word_timestamps: bool = False
    sentence_timestamps: bool = False

    prosody_control: bool = False
    speaking_rate: bool = False
    pitch: bool = False
    volume: bool = False
    style: bool = False
    emotion: bool = False

    multi_voice: bool = False
    sound_effects: bool = False
    music_generation: bool = False

    max_text_length: int = 5000
    max_chunk_size_ms: Optional[int] = None
    min_chunk_size_ms: Optional[int] = None

    supported_output_formats: list[OutputFormat] = field(
        default_factory=lambda: [OutputFormat.PCM16, OutputFormat.MP3, OutputFormat.WAV]
    )
    supported_sample_rates: list[int] = field(
        default_factory=lambda: [8000, 16000, 22050, 24000, 44100, 48000]
    )
    supported_languages: list[str] = field(default_factory=list)
    supported_models: list[str] = field(default_factory=list)
    supported_voices: list[str] = field(default_factory=list)
