"""Agent configuration (Pipecat-free, serializable).

`AgentConfig` is what the API stores per agent. Provider choices are plain
names resolved by `core.runtime.registry`, so a config never imports a vendor.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator

TOOL_NAME = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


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


class ClientToolSpec(BaseModel):
    """A tool the model calls and the caller's app runs (e.g. "show this product").

    The call goes to the app over the session's connection (Pipecat RTVI
    `llm-function-call-in-progress`); the app answers with
    `llm-function-call-result`. No answer within `timeout_secs` gives the model
    an error it can recover from.
    """

    type: Literal["client"] = "client"
    name: str
    description: str
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    """JSON schema of the arguments (an object)."""
    timeout_secs: float = Field(default=10, ge=1, le=120)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not TOOL_NAME.match(v):
            raise ValueError("tool name must be 1-64 letters, digits, '_' or '-'")
        return v

    @field_validator("parameters")
    @classmethod
    def _parameters(cls, v: dict[str, Any]) -> dict[str, Any]:
        if v.get("type", "object") != "object":
            raise ValueError("parameters must be a JSON schema of type 'object'")
        if not isinstance(v.get("properties", {}), dict) or not isinstance(v.get("required", []), list):
            raise ValueError("parameters.properties must be an object and parameters.required a list")
        return {"type": "object", "properties": {}, **v}


END_CALL_DESCRIPTION = (
    "End the call. Use it once the conversation is over: the user said goodbye, asked to hang up, "
    "or everything is done. Put your closing words in `goodbye`; they are spoken before hanging up."
)


class EndCallToolSpec(BaseModel):
    """Lets the agent hang up: it speaks `goodbye`, then the call ends.

    `description` tells the model when to use it; override it for your use case
    (e.g. "after the last interview question has been answered").
    """

    type: Literal["end_call"] = "end_call"
    name: str = "end_call"
    description: str = END_CALL_DESCRIPTION

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not TOOL_NAME.match(v):
            raise ValueError("tool name must be 1-64 letters, digits, '_' or '-'")
        return v


ToolSpec = Annotated[Union[ClientToolSpec, EndCallToolSpec], Field(discriminator="type")]
"""Stored tool definitions, told apart by `type`. Webhook tools will join this union."""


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

    tools: list[ToolSpec] = Field(default_factory=list)
    """Stored tools: client tools and the end-call tool. Python tools are added on `VoiceAgent` instead."""

    @model_validator(mode="after")
    def _unique_tool_names(self) -> "AgentConfig":
        names = [t.name for t in self.tools]
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            raise ValueError(f"duplicate tool names: {', '.join(dupes)}")
        if sum(isinstance(t, EndCallToolSpec) for t in self.tools) > 1:
            raise ValueError("only one end_call tool is allowed")
        return self

    @property
    def client_tools(self) -> list[ClientToolSpec]:
        return [t for t in self.tools if isinstance(t, ClientToolSpec)]

    @property
    def end_call_tool(self) -> Optional[EndCallToolSpec]:
        return next((t for t in self.tools if isinstance(t, EndCallToolSpec)), None)
