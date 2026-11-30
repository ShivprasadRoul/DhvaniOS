"""Agent configuration (Pipecat-free, serializable).

`AgentConfig` is what the API stores per agent. Provider choices are plain
names resolved by `core.runtime.registry`, so a config never imports a vendor.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class ProviderChoice(BaseModel):
    """Which vendor fills a pipeline slot, plus its settings.

    `provider` is a registry name (e.g. "deepgram", "elevenlabs", "murf").
    `options` carries vendor-specific extras passed through to the service.
    """

    provider: str
    model: Optional[str] = None
    voice: Optional[str] = None
    language: Optional[str] = None
    options: dict[str, Any] = Field(default_factory=dict)


class AgentConfig(BaseModel):
    """Everything needed to run one voice agent."""

    name: str = "assistant"
    prompt: str = "You are a helpful voice assistant. Keep responses concise."
    persona: Optional[str] = None
    greeting: Optional[str] = None
    language: str = "en-US"

    temperature: float = 0.7
    max_tokens: int = 1000
    max_tool_loops: int = Field(default=5, ge=1)

    stt: ProviderChoice = Field(default_factory=lambda: ProviderChoice(provider="deepgram"))
    llm: ProviderChoice = Field(
        default_factory=lambda: ProviderChoice(provider="openai", model="gpt-4o-mini")
    )
    tts: ProviderChoice = Field(default_factory=lambda: ProviderChoice(provider="cartesia"))
