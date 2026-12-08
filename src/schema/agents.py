"""Agent API models. The agent body is core.agent.AgentConfig, so the API and runtime share one schema."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field

from core.agent.config import AgentConfig, ProviderChoice, ToolSpec


class AgentCreate(AgentConfig):
    workspace_id: Optional[str] = None
    """Defaults to the server's default workspace."""


class AgentUpdate(BaseModel):
    """Partial update: only the fields sent change. A provider choice or the tools list is replaced whole."""

    name: Optional[str] = None
    prompt: Optional[str] = None
    persona: Optional[str] = None
    greeting: Optional[str] = None
    language: Optional[str] = None
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    max_tool_loops: Optional[int] = Field(default=None, ge=1)
    stt: Optional[ProviderChoice] = None
    llm: Optional[ProviderChoice] = None
    tts: Optional[ProviderChoice] = None
    tools: Optional[list[ToolSpec]] = None
    """Replaces the whole list."""


class AgentRead(AgentConfig):
    id: str
    workspace_id: str
    created_at: datetime
    updated_at: datetime


class AgentList(BaseModel):
    items: list[AgentRead]
    total: int


def config_fields(model: BaseModel) -> dict[str, Any]:
    """Only the AgentConfig fields of a request body, as JSON-ready data."""
    data = model.model_dump(mode="json")
    return {k: v for k, v in data.items() if k in AgentConfig.model_fields}
