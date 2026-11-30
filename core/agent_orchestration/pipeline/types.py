"""Pipeline types for DhvaniOS Agent Pipeline.

Defines the normalized types for the realtime STT → LLM → TTS execution loop.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Union


# ---------------------------------------------------------------------------
# Pipeline States
# ---------------------------------------------------------------------------

class PipelineState(str, Enum):
    """States of the AgentPipeline state machine."""

    READY = "ready"
    LISTENING = "listening"
    PROCESSING = "processing"
    GENERATING = "generating"
    SPEAKING = "speaking"
    INTERRUPTED = "interrupted"
    STOPPED = "stopped"
    ERROR = "error"


# ---------------------------------------------------------------------------
# Audio
# ---------------------------------------------------------------------------

@dataclass
class AudioFrame:
    """A frame of audio data with metadata."""

    data: bytes
    sample_rate: int = 16000
    channels: int = 1
    encoding: str = "pcm16"
    timestamp_ms: int = 0
    duration_ms: int = 0


@dataclass
class AudioChunk:
    """A chunk of synthesized audio ready for playback."""

    data: bytes
    chunk_index: int = 0
    is_final: bool = False
    duration_ms: int = 0
    sample_rate: int = 24000


# ---------------------------------------------------------------------------
# Pipeline Configuration
# ---------------------------------------------------------------------------

@dataclass
class PipelineConfig:
    """Configuration for an AgentPipeline instance."""

    # STT Config
    stt_model: str = "nova-2"
    stt_language: str = "en-US"
    stt_interim_results: bool = True
    stt_endpointing_ms: int = 300

    # LLM Config
    llm_model: str = "gpt-4"
    llm_temperature: float = 0.7
    llm_max_tokens: int = 1000
    llm_system_prompt: Optional[str] = None
    llm_tools: list[dict[str, Any]] = field(default_factory=list)

    # TTS Config
    tts_model: str = ""
    tts_voice_id: str = ""
    tts_language: str = "en-US"
    tts_speaking_rate: float = 1.0
    tts_sample_rate: int = 24000

    # Pipeline Config
    max_tool_loops: int = 5
    interrupt_cooldown_ms: int = 200
    silence_timeout_ms: int = 5000
    max_context_turns: int = 20

    # Audio Config
    input_sample_rate: int = 16000
    output_sample_rate: int = 24000


# ---------------------------------------------------------------------------
# Transcript
# ---------------------------------------------------------------------------

@dataclass
class Transcript:
    """A transcript result from STT."""

    text: str
    is_final: bool = True
    confidence: float = 1.0
    language: Optional[str] = None
    timestamp_ms: int = 0
    duration_ms: int = 0


@dataclass
class TranscriptDelta:
    """A partial transcript update."""

    text: str
    is_final: bool = False
    timestamp_ms: int = 0


# ---------------------------------------------------------------------------
# Agent Response
# ---------------------------------------------------------------------------

@dataclass
class AgentResponse:
    """A response from the LLM/agent."""

    content: Optional[str] = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str = "stop"
    usage: Optional[TokenUsage] = None


@dataclass
class ToolCall:
    """A tool call from the LLM."""

    id: str
    name: str
    arguments: str
    index: int = 0


@dataclass
class ToolResult:
    """Result of a tool execution."""

    tool_call_id: str
    content: str
    is_error: bool = False


@dataclass
class TokenUsage:
    """Token usage statistics."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


# ---------------------------------------------------------------------------
# Pipeline Events
# ---------------------------------------------------------------------------

@dataclass
class PipelineStartedEvent:
    """Pipeline has started."""
    type: str = "pipeline.started"
    session_id: str = ""


@dataclass
class ListeningStartedEvent:
    """Pipeline is now listening for audio."""
    type: str = "listening.started"


@dataclass
class TranscriptPartialEvent:
    """Partial transcript received."""
    type: str = "transcript.partial"
    transcript: str = ""
    timestamp_ms: int = 0


@dataclass
class TranscriptFinalEvent:
    """Final transcript received."""
    type: str = "transcript.final"
    transcript: str = ""
    confidence: float = 1.0
    timestamp_ms: int = 0


@dataclass
class ProcessingStartedEvent:
    """Agent is processing the transcript."""
    type: str = "processing.started"
    transcript: str = ""


@dataclass
class LLMStartedEvent:
    """LLM generation has started."""
    type: str = "llm.started"
    model: str = ""


@dataclass
class LLMDeltaEvent:
    """Partial LLM response."""
    type: str = "llm.delta"
    delta: str = ""


@dataclass
class LLMCompletedEvent:
    """LLM generation completed."""
    type: str = "llm.completed"
    finish_reason: str = ""


@dataclass
class ToolCallStartedEvent:
    """Tool call execution started."""
    type: str = "tool.started"
    tool_name: str = ""
    tool_call_id: str = ""


@dataclass
class ToolCallCompletedEvent:
    """Tool call execution completed."""
    type: str = "tool.completed"
    tool_name: str = ""
    tool_call_id: str = ""
    is_error: bool = False


@dataclass
class SpeakingStartedEvent:
    """TTS synthesis and playback started."""
    type: str = "speaking.started"


@dataclass
class AudioChunkEvent:
    """Audio chunk ready for playback."""
    type: str = "audio.chunk"
    chunk: AudioChunk = field(default_factory=lambda: AudioChunk(data=b""))
    timestamp_ms: int = 0


@dataclass
class SpeakingCompletedEvent:
    """TTS synthesis and playback completed."""
    type: str = "speaking.completed"
    duration_ms: int = 0


@dataclass
class InterruptedEvent:
    """Pipeline was interrupted (barge-in)."""
    type: str = "pipeline.interrupted"
    reason: str = "user_speech"
    timestamp_ms: int = 0


@dataclass
class PipelineStoppedEvent:
    """Pipeline has stopped."""
    type: str = "pipeline.stopped"
    reason: str = ""


@dataclass
class PipelineErrorEvent:
    """Pipeline error occurred."""
    type: str = "pipeline.error"
    error: str = ""
    code: Optional[str] = None
    stage: Optional[str] = None


@dataclass
class StateChangedEvent:
    """Pipeline state changed."""
    type: str = "state.changed"
    old_state: str = ""
    new_state: str = ""


PipelineEvent = Union[
    PipelineStartedEvent,
    ListeningStartedEvent,
    TranscriptPartialEvent,
    TranscriptFinalEvent,
    ProcessingStartedEvent,
    LLMStartedEvent,
    LLMDeltaEvent,
    LLMCompletedEvent,
    ToolCallStartedEvent,
    ToolCallCompletedEvent,
    SpeakingStartedEvent,
    AudioChunkEvent,
    SpeakingCompletedEvent,
    InterruptedEvent,
    PipelineStoppedEvent,
    PipelineErrorEvent,
    StateChangedEvent,
]
