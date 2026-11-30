"""Voice Agent types for DhvaniOS.

Defines the high-level configuration for a voice agent: identity, language,
persona, LLM behavior, voice, and conversation tuning.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class VoiceSettings:
    """TTS voice configuration for the agent."""

    voice_id: str = ""
    model: str = ""
    speaking_rate: float = 1.0
    sample_rate: int = 24000
    language: Optional[str] = None


@dataclass
class AgentConfig:
    """High-level configuration for a VoiceAgent.

    This is the single source of truth for the agent's identity and behavior.
    It gets mapped onto a PipelineConfig when the agent connects to a pipeline.
    """

    # Identity
    name: str = "assistant"
    language: str = "en-US"
    prompt: str = "You are a helpful voice assistant. Keep responses concise."
    persona: Optional[str] = None
    greeting: Optional[str] = None

    # LLM behavior
    temperature: float = 0.7
    max_tokens: int = 1000
    max_tool_loops: int = 5

    # Voice (TTS)
    voice: VoiceSettings = field(default_factory=VoiceSettings)

    # STT tuning
    endpointing_ms: int = 300
    interim_results: bool = True

    # Conversation tuning
    silence_timeout_ms: int = 5000
    max_context_turns: int = 20
