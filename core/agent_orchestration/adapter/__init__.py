"""Provider adapter layer for the Dhvani voice agent platform.

This package implements the provider abstraction pattern, allowing the core
orchestration logic to remain decoupled from specific provider implementations.
"""

from core.agent_orchestration.adapter.LLM.llmProvider import LLMProvider
from core.agent_orchestration.adapter.LLM.llmService import LLMService
from core.agent_orchestration.adapter.STT.sttProvider import STTProvider, BatchSTTProvider
from core.agent_orchestration.adapter.STT.sttService import STTService
from core.agent_orchestration.adapter.TTS.ttsProvider import TTSProvider
from core.agent_orchestration.adapter.TTS.ttsService import TTSService
from core.agent_orchestration.adapter.Storage.storageProvider import StorageProvider
from core.agent_orchestration.adapter.Storage.storageService import StorageService
from core.agent_orchestration.adapter.VectorStore.vectorStoreProvider import (
    VectorDocument,
    SearchResult,
    VectorStoreProvider,
)
from core.agent_orchestration.adapter.VectorStore.vectorStoreService import VectorStoreService
from core.agent_orchestration.adapter.factory import AdapterRegistry, AdapterFactory
from core.agent_orchestration.adapter.schema.llm_types import (
    LLMRequest,
    LLMResponse,
    LLMEvent,
    LLMCapabilities,
    ToolDefinition,
    ToolCall,
    ToolResult,
    ToolChoice,
    Message,
    SystemMessage,
    UserMessage,
    AssistantMessage,
    ToolMessage,
    TokenUsage,
    FinishReason,
    Modalities,
    ReasoningConfig,
    TextDeltaEvent,
    TextCompletedEvent,
    ReasoningDeltaEvent,
    ToolCallStartedEvent,
    ToolCallDeltaEvent,
    ToolCallCompletedEvent,
    UsageEvent,
    CompletedEvent,
    ErrorEvent,
)
from core.agent_orchestration.adapter.schema.stt_types import (
    STTConfig,
    STTEvent,
    STTCapabilities,
    AudioConfig,
    AudioEncoding,
    EndpointingConfig,
    TranscriptSegment,
    TranscriptAlternative,
    WordTiming,
    SpeechStartedEvent,
    TranscriptPartialEvent,
    TranscriptFinalEvent,
    SpeechEndedEvent,
    LanguageDetectedEvent,
)

__all__ = [
    "AdapterRegistry",
    "AdapterFactory",
    "LLMProvider",
    "LLMService",
    "STTProvider",
    "BatchSTTProvider",
    "STTService",
    "TTSProvider",
    "TTSService",
    "StorageProvider",
    "StorageService",
    "VectorDocument",
    "SearchResult",
    "VectorStoreProvider",
    "VectorStoreService",
    "LLMRequest",
    "LLMResponse",
    "LLMEvent",
    "LLMCapabilities",
    "ToolDefinition",
    "ToolCall",
    "ToolResult",
    "ToolChoice",
    "Message",
    "SystemMessage",
    "UserMessage",
    "AssistantMessage",
    "ToolMessage",
    "TokenUsage",
    "FinishReason",
    "Modalities",
    "ReasoningConfig",
    "TextDeltaEvent",
    "TextCompletedEvent",
    "ReasoningDeltaEvent",
    "ToolCallStartedEvent",
    "ToolCallDeltaEvent",
    "ToolCallCompletedEvent",
    "UsageEvent",
    "CompletedEvent",
    "ErrorEvent",
    "STTConfig",
    "STTEvent",
    "STTCapabilities",
    "AudioConfig",
    "AudioEncoding",
    "EndpointingConfig",
    "TranscriptSegment",
    "TranscriptAlternative",
    "WordTiming",
    "SpeechStartedEvent",
    "TranscriptPartialEvent",
    "TranscriptFinalEvent",
    "SpeechEndedEvent",
    "LanguageDetectedEvent",
]
