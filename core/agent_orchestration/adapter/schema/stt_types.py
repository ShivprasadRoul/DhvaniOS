"""STT adapter schemas for DhvaniOS.

This module defines the normalized types for realtime STT interactions,
ensuring provider-agnostic behavior across Deepgram, Sarvam, OpenAI, etc.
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
    WEBM = "webm"
    OGG = "ogg"


class TranscriptMode(str, Enum):
    INTERIM = "interim"
    FINAL = "final"
    BOTH = "both"


# ---------------------------------------------------------------------------
# Audio configuration
# ---------------------------------------------------------------------------

@dataclass
class AudioConfig:
    """Audio input configuration."""

    encoding: AudioEncoding = AudioEncoding.PCM16
    sample_rate: int = 16000
    channels: int = 1
    bit_depth: int = 16


# ---------------------------------------------------------------------------
# Endpointing / Turn Detection
# ---------------------------------------------------------------------------

@dataclass
class EndpointingConfig:
    """Configuration for speech endpointing / turn detection."""

    silence_duration_ms: Optional[int] = None
    speech_threshold: Optional[float] = None
    min_speech_duration_ms: Optional[int] = None
    max_speech_duration_ms: Optional[int] = None
    punctuate: bool = True


# ---------------------------------------------------------------------------
# Request / Config
# ---------------------------------------------------------------------------

@dataclass
class STTConfig:
    """Normalized STT session configuration — provider-agnostic."""

    model: str = ""
    language: Optional[str] = None
    languages: list[str] = field(default_factory=list)

    interim_results: bool = True
    punctuation: bool = True
    diarization: bool = False
    word_timestamps: bool = False
    confidence: bool = True

    endpointing: Optional[EndpointingConfig] = None

    keyterms: list[str] = field(default_factory=list)
    custom_vocabulary: list[str] = field(default_factory=list)

    audio_config: AudioConfig = field(default_factory=AudioConfig)

    metadata: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Transcript data
# ---------------------------------------------------------------------------

@dataclass
class WordTiming:
    """Timestamp for a single word."""

    word: str
    start_ms: int
    end_ms: int
    confidence: float = 1.0
    speaker: Optional[int] = None


@dataclass
class TranscriptSegment:
    """A segment of transcript with timing information."""

    text: str
    start_ms: int = 0
    end_ms: int = 0
    confidence: float = 1.0
    speaker: Optional[int] = None
    words: list[WordTiming] = field(default_factory=list)
    language: Optional[str] = None
    is_final: bool = True


@dataclass
class TranscriptAlternative:
    """An alternative transcript hypothesis."""

    text: str
    confidence: float = 1.0
    words: list[WordTiming] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------

@dataclass
class SpeechStartedEvent:
    """Speech activity detected."""
    type: str = "speech.started"
    timestamp_ms: int = 0
    language: Optional[str] = None


@dataclass
class TranscriptPartialEvent:
    """Partial (interim) transcript."""
    type: str = "transcript.partial"
    transcript: str = ""
    alternatives: list[TranscriptAlternative] = field(default_factory=list)
    language: Optional[str] = None
    timestamp_ms: int = 0
    duration_ms: int = 0


@dataclass
class TranscriptFinalEvent:
    """Final (committed) transcript."""
    type: str = "transcript.final"
    transcript: str = ""
    alternatives: list[TranscriptAlternative] = field(default_factory=list)
    segments: list[TranscriptSegment] = field(default_factory=list)
    language: Optional[str] = None
    timestamp_ms: int = 0
    duration_ms: int = 0
    is_final: bool = True


@dataclass
class SpeechEndedEvent:
    """Speech activity ended."""
    type: str = "speech.ended"
    timestamp_ms: int = 0
    duration_ms: int = 0
    transcript: str = ""


@dataclass
class LanguageDetectedEvent:
    """Language auto-detection result."""
    type: str = "language.detected"
    language: str = ""
    confidence: float = 0.0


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


@dataclass
class CompletedEvent:
    """Session completed."""
    type: str = "completed"
    total_duration_ms: int = 0
    total_segments: int = 0


STTEvent = Union[
    SpeechStartedEvent,
    TranscriptPartialEvent,
    TranscriptFinalEvent,
    SpeechEndedEvent,
    LanguageDetectedEvent,
    WarningEvent,
    ErrorEvent,
    CompletedEvent,
]


# ---------------------------------------------------------------------------
# Capabilities
# ---------------------------------------------------------------------------

@dataclass
class STTCapabilities:
    """Advertises what a provider supports."""

    streaming: bool = True
    batch: bool = True

    partial_transcripts: bool = True
    word_timestamps: bool = False
    confidence: bool = True

    language_detection: bool = False
    multilingual: bool = False
    code_switching: bool = False

    diarization: bool = False
    endpointing: bool = True

    custom_vocabulary: bool = False
    keyterms: bool = False

    max_concurrent_sessions: int = 1
    supported_encodings: list[AudioEncoding] = field(
        default_factory=lambda: [AudioEncoding.PCM16, AudioEncoding.MULAW]
    )
    supported_sample_rates: list[int] = field(
        default_factory=lambda: [8000, 16000, 22050, 44100, 48000]
    )
    supported_languages: list[str] = field(default_factory=list)
    supported_models: list[str] = field(default_factory=list)
