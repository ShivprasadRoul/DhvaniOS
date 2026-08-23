"""LLM adapter schemas for DhvaniOS.

This module defines the normalized types for LLM interactions, ensuring
provider-agnostic behavior across OpenAI, Anthropic, Gemini, and others.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Union


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class MessageRole(str, Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ToolChoiceType(str, Enum):
    AUTO = "auto"
    NONE = "none"
    REQUIRED = "required"
    ANY = "any"


class FinishReason(str, Enum):
    STOP = "stop"
    LENGTH = "length"
    TOOL_CALLS = "tool_calls"
    CONTENT_FILTER = "content_filter"
    MAX_TOKENS = "max_tokens"
    CANCELLED = "cancelled"
    ERROR = "error"


class Modalities(str, Enum):
    TEXT = "text"
    AUDIO = "audio"
    IMAGE = "image"


class ReasoningEffort(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


# ---------------------------------------------------------------------------
# Tool types
# ---------------------------------------------------------------------------

@dataclass
class ToolDefinition:
    """Normalized tool/function definition."""

    name: str
    description: str
    input_schema: dict[str, Any]
    strict: bool = False


@dataclass
class ToolCall:
    """A single tool call from the model."""

    id: str
    name: str
    arguments: str
    index: int = 0


@dataclass
class ToolResult:
    """Result of a tool execution to send back to the model."""

    tool_call_id: str
    content: str
    is_error: bool = False


@dataclass
class ToolChoice:
    """Tool selection strategy."""

    type: ToolChoiceType = ToolChoiceType.AUTO
    name: Optional[str] = None  # For forced tool choice


# ---------------------------------------------------------------------------
# Message types
# ---------------------------------------------------------------------------

@dataclass
class SystemMessage:
    role: MessageRole = MessageRole.SYSTEM
    content: str = ""


@dataclass
class UserMessage:
    role: MessageRole = MessageRole.USER
    content: str = ""
    images: list[str] = field(default_factory=list)  # base64 or URLs
    audio: list[bytes] = field(default_factory=list)


@dataclass
class AssistantMessage:
    role: MessageRole = MessageRole.ASSISTANT
    content: Optional[str] = None
    tool_calls: list[ToolCall] = field(default_factory=list)


@dataclass
class ToolMessage:
    role: MessageRole = MessageRole.TOOL
    content: str = ""
    tool_call_id: str = ""


Message = Union[SystemMessage, UserMessage, AssistantMessage, ToolMessage]


# ---------------------------------------------------------------------------
# Request / Response
# ---------------------------------------------------------------------------

@dataclass
class ReasoningConfig:
    """Configuration for reasoning/thinking models."""

    effort: ReasoningEffort = ReasoningEffort.MEDIUM
    budget_tokens: Optional[int] = None


@dataclass
class LLMRequest:
    """Normalized LLM request — provider-agnostic."""

    model: str
    messages: list[Message]
    stream: bool = True

    temperature: Optional[float] = None
    top_p: Optional[float] = None
    max_tokens: Optional[int] = None
    stop: Optional[list[str]] = None
    seed: Optional[int] = None

    frequency_penalty: Optional[float] = None
    presence_penalty: Optional[float] = None

    tools: Optional[list[ToolDefinition]] = None
    tool_choice: Optional[ToolChoice] = None

    response_schema: Optional[dict[str, Any]] = None
    response_format: Optional[str] = None  # "json_object" or "json_schema"

    reasoning_config: Optional[ReasoningConfig] = None
    modalities: list[Modalities] = field(default_factory=lambda: [Modalities.TEXT])

    metadata: dict[str, Any] = field(default_factory=dict)
    request_id: Optional[str] = None


@dataclass
class TokenUsage:
    """Token usage statistics."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    reasoning_tokens: int = 0


@dataclass
class LLMResponse:
    """Normalized LLM response — provider-agnostic."""

    content: Optional[str] = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: FinishReason = FinishReason.STOP

    usage: TokenUsage = field(default_factory=TokenUsage)

    model: str = ""
    request_id: Optional[str] = None

    reasoning_content: Optional[str] = None


# ---------------------------------------------------------------------------
# Streaming events
# ---------------------------------------------------------------------------

@dataclass
class TextDeltaEvent:
    """A chunk of text content."""
    type: str = "text.delta"
    delta: str = ""


@dataclass
class TextCompletedEvent:
    """Full text content completed."""
    type: str = "text.completed"
    content: str = ""


@dataclass
class ReasoningDeltaEvent:
    """A chunk of reasoning/thinking content."""
    type: str = "reasoning.delta"
    delta: str = ""


@dataclass
class ToolCallStartedEvent:
    """A new tool call has started."""
    type: str = "tool_call.started"
    tool_call: ToolCall = field(default_factory=lambda: ToolCall(id="", name="", arguments=""))


@dataclass
class ToolCallDeltaEvent:
    """Partial tool call arguments arriving."""
    type: str = "tool_call.delta"
    tool_call: ToolCall = field(default_factory=lambda: ToolCall(id="", name="", arguments=""))


@dataclass
class ToolCallCompletedEvent:
    """A tool call has completed."""
    type: str = "tool_call.completed"
    tool_call: ToolCall = field(default_factory=lambda: ToolCall(id="", name="", arguments=""))


@dataclass
class UsageEvent:
    """Token usage information."""
    type: str = "usage"
    usage: TokenUsage = field(default_factory=TokenUsage)


@dataclass
class CompletedEvent:
    """Generation completed."""
    type: str = "completed"
    response: Optional[LLMResponse] = None


@dataclass
class ErrorEvent:
    """An error occurred."""
    type: str = "error"
    error: str = ""
    code: Optional[str] = None


LLMEvent = Union[
    TextDeltaEvent,
    TextCompletedEvent,
    ReasoningDeltaEvent,
    ToolCallStartedEvent,
    ToolCallDeltaEvent,
    ToolCallCompletedEvent,
    UsageEvent,
    CompletedEvent,
    ErrorEvent,
]


# ---------------------------------------------------------------------------
# Capabilities
# ---------------------------------------------------------------------------

@dataclass
class LLMCapabilities:
    """Advertises what a provider/model combination supports."""

    streaming: bool = True
    tool_calling: bool = False
    parallel_tool_calls: bool = False
    structured_output: bool = False
    json_schema: bool = False
    vision: bool = False
    audio_input: bool = False
    reasoning: bool = False
    reasoning_streaming: bool = False
    seed: bool = False
    cancellation: bool = False
    system_prompt: bool = True
    multi_turn: bool = True

    max_context_window: Optional[int] = None
    max_output_tokens: Optional[int] = None

    supported_modalities: list[Modalities] = field(
        default_factory=lambda: [Modalities.TEXT]
    )
    supported_parameters: list[str] = field(default_factory=list)
