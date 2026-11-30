# DhvaniOS Adapter Module Documentation

> **Status:** Implemented
> **Last Updated:** August 2026

---

## Overview

The Adapter Module is the **provider abstraction layer** for DhvaniOS. It implements the hexagonal architecture pattern where the core orchestration logic depends only on protocols (interfaces), never on concrete provider implementations.

**Core Principle:**
> Audio in → Normalized Events out

This ensures DhvaniOS can swap OpenAI for Deepgram, ElevenLabs for Azure, or any other provider without changing a single line of orchestration code.

---

## Architecture

```
core/agent_orchestration/adapter/
│
├── __init__.py                    # Package exports
├── factory.py                     # AdapterRegistry + AdapterFactory
├── examples.py                    # Usage examples
│
├── LLM/                           # Large Language Model adapter
│   ├── llmProvider.py             # Protocol interface
│   ├── llmService.py              # Service wrapper
│   └── providers/
│       └── openai.py              # OpenAI implementation
│
├── STT/                           # Speech-to-Text adapter
│   ├── sttProvider.py             # Protocol interface
│   ├── sttService.py              # Service wrapper
│   └── providers/
│       ├── deepgram.py            # Deepgram implementation
│       ├── openai.py              # OpenAI Whisper
│       ├── elevenlabs.py          # ElevenLabs Scribe
│       ├── assemblyai.py          # AssemblyAI
│       └── speechmatics.py        # Speechmatics
│
├── TTS/                           # Text-to-Speech adapter
│   ├── ttsProvider.py             # Protocol interface
│   ├── ttsService.py              # Service wrapper
│   └── providers/
│       ├── elevenlabs.py          # ElevenLabs
│       ├── cartesia.py            # Cartesia
│       ├── openai.py              # OpenAI TTS
│       ├── deepgram_aura.py       # Deepgram Aura
│       ├── google.py              # Google Cloud TTS
│       ├── azure.py               # Azure AI Speech
│       ├── amazon_polly.py        # Amazon Polly
│       ├── hume_ai.py             # Hume AI
│       ├── rime.py                # Rime
│       ├── murf_ai.py             # Murf AI 🇮🇳
│       ├── smallest_ai.py         # Smallest AI 🇮🇳
│       └── sarvam_ai.py           # Sarvam AI 🇮🇳
│
├── Storage/                       # Object Storage adapter
│   ├── storageProvider.py         # Protocol interface
│   └── storageService.py          # Service wrapper
│
├── VectorStore/                   # Vector Database adapter
│   ├── vectorStoreProvider.py     # Protocol interface
│   └── vectorStoreService.py      # Service wrapper
│
└── schema/                        # Normalized types
    ├── llm_types.py               # LLMRequest, LLMResponse, LLMEvent, etc.
    ├── stt_types.py               # STTConfig, STTEvent, STTCapabilities, etc.
    ├── tts_types.py               # TTSConfig, TTSEvent, TTSCapabilities, etc.
    ├── llm_adapter_schema.py      # Legacy config schema (kept for compatibility)
    ├── stt_adapter_schema.py      # Legacy config schema
    ├── tts_adapter_schema.py      # Legacy config schema
    ├── storage_adapter_schema.py  # Storage config schema
    └── vector_store_adapter_schema.py  # VectorStore config schema
```

---

## LLM Adapter

### Interface

```python
class LLMProvider:
    async def generate(request: LLMRequest) -> LLMResponse
    async def stream(request: LLMRequest) -> AsyncIterator[LLMEvent]
    async def cancel(request_id: str) -> bool
    def get_capabilities() -> LLMCapabilities
    async def health_check() -> bool
    async def close()
```

### Normalized Types

| Type | Description |
|------|-------------|
| `LLMRequest` | Normalized request (model, messages, tools, response_schema, etc.) |
| `LLMResponse` | Normalized response (content, tool_calls, usage, finish_reason) |
| `LLMEvent` | Streaming event union type |
| `LLMCapabilities` | Provider feature advertisement |
| `ToolDefinition` | Tool name, description, input_schema |
| `ToolCall` | Tool id, name, arguments |
| `ToolResult` | Tool call_id, content, is_error |
| `ToolChoice` | auto/none/required/forced |
| `Message` | SystemMessage, UserMessage, AssistantMessage, ToolMessage |

### Streaming Events

```
TextDeltaEvent          # Partial text chunk
TextCompletedEvent      # Full text completed
ReasoningDeltaEvent     # Reasoning/thinking chunk
ToolCallStartedEvent    # New tool call started
ToolCallDeltaEvent      # Partial tool call arguments
ToolCallCompletedEvent  # Tool call finished
UsageEvent              # Token usage info
CompletedEvent          # Generation completed
ErrorEvent              # Error occurred
```

### Capabilities

```python
@dataclass
class LLMCapabilities:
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
    supported_modalities: list[Modalities]
    supported_parameters: list[str]
```

### Usage Example

```python
from core.agent_orchestration.adapter.LLM.providers.openai import OpenAILLMProvider
from core.agent_orchestration.adapter import LLMService, LLMRequest, SystemMessage, UserMessage

provider = OpenAILLMProvider(model="gpt-4", api_key="sk-...")
llm_service = LLMService(provider=provider)

request = LLMRequest(
    model="gpt-4",
    messages=[
        SystemMessage(content="You are a helpful assistant."),
        UserMessage(content="What is the capital of France?"),
    ],
    temperature=0.7,
    stream=True,
)

async for event in llm_service.stream(request):
    if isinstance(event, TextDeltaEvent):
        print(event.delta, end="", flush=True)
```

---

## STT Adapter

### Interface

```python
class STTProvider:
    async def connect(config: STTConfig) -> None
    async def send_audio(audio_chunk: bytes) -> None
    async def flush() -> None
    async def end_input() -> None
    async def events() -> AsyncIterator[STTEvent]
    def get_capabilities() -> STTCapabilities
    async def health_check() -> bool
    async def close() -> None
```

### Normalized Types

| Type | Description |
|------|-------------|
| `STTConfig` | Session configuration (model, language, endpointing, keyterms, etc.) |
| `STTEvent` | Streaming event union type |
| `STTCapabilities` | Provider feature advertisement |
| `AudioConfig` | encoding, sample_rate, channels, bit_depth |
| `EndpointingConfig` | silence_duration, speech_threshold, min/max speech |
| `WordTiming` | Word timestamp with confidence |
| `TranscriptSegment` | Text segment with timing and speaker info |
| `TranscriptAlternative` | Alternative hypothesis with confidence |

### Streaming Events

```
speech.started          # Speech activity detected
transcript.partial      # Interim transcript
transcript.final        # Committed transcript
speech.ended            # Speech activity ended
language.detected       # Language auto-detection result
warning / error / completed
```

### Capabilities

```python
@dataclass
class STTCapabilities:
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
    supported_encodings: list[AudioEncoding]
    supported_sample_rates: list[int]
    supported_languages: list[str]
    supported_models: list[str]
```

### Usage Example

```python
from core.agent_orchestration.adapter.STT.providers.deepgram import DeepgramSTTProvider
from core.agent_orchestration.adapter import STTService, STTConfig, AudioConfig

provider = DeepgramSTTProvider(api_key="your-key")
stt_service = STTService(provider=provider)

config = STTConfig(
    model="nova-2",
    language="en-US",
    interim_results=True,
    diarization=True,
    audio_config=AudioConfig(sample_rate=16000),
)

await stt_service.connect(config)

# Send audio chunks
await stt_service.send_audio(audio_chunk)

# Receive events
async for event in stt_service.events():
    if isinstance(event, TranscriptFinalEvent):
        print(f"Final: {event.transcript}")
```

---

## TTS Adapter

### Interface

```python
class TTSProvider:
    async def synthesize(request: TTSRequest) -> bytes
    async def synthesize_stream(request: TTSRequest) -> AsyncIterator[TTSEvent]
    async def cancel(request_id: str) -> bool
    def get_capabilities() -> TTSCapabilities
    async def health_check() -> bool
    async def close() -> None
```

### Normalized Types

| Type | Description |
|------|-------------|
| `TTSRequest` | Normalized request (text, config, request_id) |
| `TTSConfig` | Configuration (model, voice, output_config, etc.) |
| `TTSEvent` | Streaming event union type |
| `TTSCapabilities` | Provider feature advertisement |
| `VoiceConfig` | voice_id, language, speaking_rate, pitch, style, emotion |
| `AudioOutputConfig` | encoding, sample_rate, channels, bit_depth |
| `AudioChunk` | Audio data with index and duration |

### Streaming Events

```
synthesis.started       # Synthesis has started
audio.chunk             # Audio chunk available
synthesis.completed     # Synthesis completed
synthesis.cancelled     # Synthesis was cancelled
warning / error
```

### Capabilities

```python
@dataclass
class TTSCapabilities:
    streaming: bool = True
    batch: bool = True
    ssml: bool = False
    normalize_text: bool = True
    word_timestamps: bool = False
    prosody_control: bool = False
    speaking_rate: bool = False
    pitch: bool = False
    volume: bool = False
    style: bool = False
    emotion: bool = False
    multi_voice: bool = False
    max_text_length: int = 5000
    supported_output_formats: list[OutputFormat]
    supported_sample_rates: list[int]
    supported_languages: list[str]
    supported_models: list[str]
    supported_voices: list[str]
```

### Usage Example

```python
from core.agent_orchestration.adapter.TTS.providers.elevenlabs import ElevenLabsTTSProvider
from core.agent_orchestration.adapter import TTSService, TTSConfig, VoiceConfig

provider = ElevenLabsTTSProvider(api_key="your-key")
tts_service = TTSService(provider=provider)

# Batch synthesis
audio = await tts_service.synthesize(
    text="Hello, welcome to DhvaniOS!",
    config=TTSConfig(voice=VoiceConfig(voice_id="pNInz6obpgDQGcFmaJgB")),
)

# Streaming synthesis
async for event in tts_service.synthesize_stream("Hello world"):
    if isinstance(event, AudioChunkEvent):
        play_audio(event.chunk.data)
```

---

## Supported Providers

### LLM Providers

| Provider | Models | Status |
|----------|--------|--------|
| OpenAI | GPT-4, GPT-4o, o1, o3 | ✅ Implemented |
| Anthropic | Claude 3.5, Claude 4 | 🔜 Planned |
| Google | Gemini 1.5, Gemini 2 | 🔜 Planned |

### STT Providers

| Provider | Models | Streaming | Batch |
|----------|--------|-----------|-------|
| Deepgram | Nova-2 | ✅ | ✅ |
| OpenAI | Whisper | ❌ | ✅ |
| ElevenLabs | Scribe | ❌ | ✅ |
| AssemblyAI | Best, Nano | ✅ | ✅ |
| Speechmatics | Default, Enhanced | ✅ | ✅ |

### TTS Providers

| Provider | Models | Streaming | Languages |
|----------|--------|-----------|-----------|
| ElevenLabs | Multilingual v2, Turbo v2.5 | ✅ | 14+ |
| Cartesia | Sonic 2, Sonic Turbo | ✅ | 10+ |
| OpenAI | tts-1, tts-1-hd | ✅ | 10+ |
| Deepgram Aura | Aura family | ✅ | English |
| Google Cloud | Standard, WaveNet, Neural2, Chirp | ✅ | 12+ |
| Azure | Neural, Standard | ✅ | 18+ |
| Amazon Polly | Standard, Neural, Long-form | ✅ | 18+ |
| Hume AI | Empathic v1, v2 | ✅ | 7+ |
| Rime | Rime-1, Arcana | ✅ | 7+ |
| Murf AI | Default, Professional | ✅ | 18+ |
| Smallest AI | Lightning, Standard | ✅ | 8+ |
| Sarvam AI | Bulbul v3 | ✅ | 12+ 🇮🇳 |

---

## Adapter Registry & Factory

### Registration

```python
from core.agent_orchestration.adapter import AdapterRegistry

AdapterRegistry.register_llm("openai", OpenAILLMProvider)
AdapterRegistry.register_stt("deepgram", DeepgramSTTProvider)
AdapterRegistry.register_tts("elevenlabs", ElevenLabsTTSProvider)
```

### Listing Providers

```python
AdapterRegistry.list_llm_providers()    # ["openai"]
AdapterRegistry.list_stt_providers()    # ["deepgram"]
AdapterRegistry.list_tts_providers()    # ["elevenlabs"]
```

### Factory Creation

```python
from core.agent_orchestration.adapter import AdapterFactory

llm_service = AdapterFactory.create_llm_service(provider)
stt_service = AdapterFactory.create_stt_service(config, provider)
tts_service = AdapterFactory.create_tts_service(config, provider)
```

---

## Provider Abstraction Pattern

All adapters follow the same pattern:

```
Protocol (Interface)
    ↓
Service (Wrapper)
    ↓
Provider (Implementation)
```

### Why This Matters

1. **Runtime never depends on provider SDKs** — only on the Protocol
2. **Providers are swappable** — change from OpenAI to Deepgram with one line
3. **Capabilities are queryable** — runtime decides behavior based on features
4. **Events are normalized** — no provider-specific chunks leak into orchestration

### Adding a New Provider

1. Create a new file in `providers/`
2. Implement the Protocol interface
3. Register with `AdapterRegistry.register_*()`
4. Done — runtime can use it immediately

---

# Agent Orchestration — What's Required

The Adapter Module is complete. The next layer is **Agent Orchestration**, which depends on these adapters.

## Required Modules

```
agent_orchestration/
│
├── adapter/                         # ✅ COMPLETE
│
├── pipeline/                        # 🔲 TODO — Conversation Pipeline
│   ├── __init__.py
│   ├── pipeline.py                  # Main STT → LLM → TTS loop
│   ├── audio_stream.py              # Audio stream management
│   └── text_stream.py               # Text stream management
│
├── agent_runtime/                   # 🔲 TODO — Agent Lifecycle
│   ├── __init__.py
│   ├── runtime.py                   # Agent session lifecycle
│   ├── session.py                   # Session management
│   ├── state.py                     # Agent state machine
│   └── context.py                   # Conversation context
│
├── conversation/                    # 🔲 TODO — Conversation Management
│   ├── __init__.py
│   ├── turn/
│   │   ├── detector.py              # Turn detection (VAD + endpointing)
│   │   └── manager.py              # Turn management
│   ├── interruption/
│   │   ├── detector.py              # Interruption detection
│   │   └── handler.py              # Interruption handling
│   ├── context/
│   │   ├── manager.py              # Context window management
│   │   ├── truncation.py           # Message truncation
│   │   └── summarization.py        # Context summarization
│   └── history/
│       └── manager.py              # Conversation history
│
├── tool_engine/                     # 🔲 TODO — Tool System
│   ├── __init__.py
│   ├── registry.py                  # Tool registry
│   ├── executor.py                  # Tool execution engine
│   ├── validator.py                 # Argument validation
│   ├── permissions.py               # Permission checks
│   ├── timeout.py                   # Timeout handling
│   ├── retry.py                     # Retry logic
│   ├── cancellation.py              # Cancellation handling
│   └── result_processor.py          # Result normalization
│   │
│   ├── function/                    # Function tools
│   │   ├── decorator.py            # @tool decorator
│   │   └── schema.py              # JSON schema generation
│   │
│   ├── http/                        # HTTP/webhook tools
│   │   ├── definition.py
│   │   └── executor.py
│   │
│   ├── client/                      # Client-side tools
│   │   ├── definition.py
│   │   └── dispatcher.py
│   │
│   ├── system/                      # System tools (end_call, transfer, etc.)
│   │   ├── end_call.py
│   │   └── transfer.py
│   │
│   └── mcp/                         # MCP (Model Context Protocol) tools
│       ├── client.py
│       ├── discovery.py
│       └── executor.py
│
├── handoff/                         # 🔲 TODO — Agent Handoff
│   ├── __init__.py
│   ├── manager.py                   # Handoff orchestration
│   ├── router.py                    # Agent routing
│   ├── context_transfer.py          # Context transfer
│   └── policies.py                  # Handoff policies
│
├── knowledge/                       # 🔲 TODO — RAG/Knowledge Engine
│   ├── __init__.py
│   ├── ingestion/                   # Document ingestion
│   ├── parsing/                     # Document parsing
│   ├── chunking/                    # Text chunking
│   ├── embedding/                   # Vector embeddings
│   ├── retrieval/                   # Similarity search
│   ├── reranking/                   # Result reranking
│   └── stores/                      # Vector store backends
│
├── memory/                          # 🔲 TODO — Memory Engine
│   ├── __init__.py
│   ├── short_term.py                # Session memory
│   ├── long_term.py                 # Persistent memory
│   └── retrieval.py                 # Memory retrieval
│
├── guardrails/                      # 🔲 TODO — Guardrail Engine
│   ├── __init__.py
│   ├── content_filter.py            # Content moderation
│   ├── pii_detector.py              # PII detection
│   ├── topic_guard.py               # Topic restrictions
│   └── rate_limiter.py              # Rate limiting
│
├── workflow/                        # 🔲 TODO — Workflow Engine
│   ├── __init__.py
│   ├── engine.py                    # Workflow execution
│   ├── step.py                      # Workflow steps
│   └── state.py                     # Workflow state
│
└── events/                          # 🔲 TODO — Event Manager
    ├── __init__.py
    ├── emitter.py                   # Event emission
    ├── handler.py                   # Event handling
    └── logger.py                    # Event logging
```

---

## Pipeline Module (P0 — Critical)

The Pipeline is the core **STT → LLM → TTS loop**.

```
Audio Input
    ↓
STT (Realtime Transcription)
    ↓
Transcript Events
    ↓
Turn Detection
    ↓
Context Assembly
    ↓
LLM (Streaming Generation)
    ↓
Tool Calls (if any)
    ↓
TTS (Streaming Synthesis)
    ↓
Audio Output
```

### Key Responsibilities

- Connect STT, LLM, and TTS adapters
- Manage audio streams
- Handle interruption/cancellation
- Emit pipeline events
- Coordinate provider fallbacks

---

## Agent Runtime (P0 — Critical)

Manages the lifecycle of an agent during a conversation.

### Key Responsibilities

- Create/destroy agent sessions
- Maintain agent state
- Connect adapters with pipeline
- Handle agent interruption
- Emit runtime events
- Coordinate agent handoffs

---

## Conversation Engine (P0 — Critical)

Decides **who is speaking, whether the turn is complete, what context belongs to the next model call, and what happens when someone interrupts.**

### Sub-modules

| Module | Responsibility |
|--------|----------------|
| Turn Detector | Detects when user starts/stops speaking |
| Turn Manager | Manages turn-taking logic |
| Interruption Detector | Detects when user interrupts |
| Interruption Handler | Handles interruption (cancel LLM, TTS) |
| Context Manager | Manages context window |
| Truncation | Truncates messages to fit context |
| Summarization | Summarizes old context |
| History Manager | Manages conversation history |

---

## Tool Engine (P0 — Critical)

Allows the LLM/agent to perform actions outside of language generation.

### Tool Types

| Type | Location | Example |
|------|----------|---------|
| Function | Agent process | `get_customer(id)` |
| HTTP | External API | POST to `/api/tickets` |
| Client | User's browser | `open_checkout()` |
| System | DhwaniOS runtime | `end_call()`, `transfer()` |
| MCP | External MCP server | Jira, GitHub, Slack |

### Tool Lifecycle

```
TOOL_DISCOVERED → TOOL_REGISTERED → TOOL_SELECTED
    → TOOL_CALL_RECEIVED → ARGUMENT_VALIDATED
    → PERMISSION_CHECKED → TOOL_STARTED
    → TOOL_EXECUTING → TOOL_COMPLETED
    → RESULT_PROCESSED → LLM
```

---

## Handoff Manager (P1 — Phase 2)

Transfer conversation from one AI agent to another.

### Must Transfer

- Conversation history
- Session ID
- User variables
- Memory
- Current task
- Metadata

### Can Change

- System prompt
- LLM model
- Voice
- Tools
- Knowledge base
- Guardrails

---

## Knowledge Engine (P1 — Phase 2)

RAG (Retrieval-Augmented Generation) system.

```
Document → Parser → Chunker → Embedding → Vector Store
    → Retriever → Reranker → Context → LLM
```

---

## Module Dependencies

```
Agent Runtime
      │
      ├───────────────┐
      ▼               ▼
Conversation       Tool Engine
      │               │
      ▼               ▼
Turn Manager      Tool Executor
      │               │
      └───────┬───────┘
              ▼
             LLM (Adapter)
              │
              ▼
             TTS (Adapter)
```

---

## Priority Order

| Priority | Module | Status |
|----------|--------|--------|
| P0 | Adapter Layer | ✅ Complete |
| P0 | Pipeline (STT → LLM → TTS) | 🔲 TODO |
| P0 | Agent Runtime | 🔲 TODO |
| P0 | Conversation Engine | 🔲 TODO |
| P0 | Tool Engine | 🔲 TODO |
| P1 | Handoff Manager | 🔲 TODO |
| P1 | Knowledge Engine | 🔲 TODO |
| P1 | Memory Engine | 🔲 TODO |
| P1 | Guardrails | 🔲 TODO |
| P2 | Workflow Engine | 🔲 TODO |
| P2 | Event Manager | 🔲 TODO |

---

## Implementation Guidelines

### 1. Provider-Agnostic Rule

**Never import provider SDKs in orchestration code.**

```python
# ✅ CORRECT
from core.agent_orchestration.adapter import LLMService, LLMRequest

# ❌ WRONG
import openai
from openai import OpenAI
```

### 2. Event-Driven Rule

**All adapters emit normalized events. Orchestration consumes events.**

```python
async for event in stt_service.events():
    if isinstance(event, TranscriptFinalEvent):
        # Process transcript
        pass
```

### 3. Cancellation Rule

**Voice agents must handle interruptions gracefully.**

```python
# User interrupts → cancel everything
await llm_service.cancel(request_id)
await tts_service.cancel(request_id)
# STT continues receiving new audio
```

### 4. Capabilities Rule

**Check provider capabilities before using features.**

```python
caps = stt_service.get_capabilities()
if caps.code_switching:
    # Use code-switching
else:
    # Fallback to fixed language
```

---

## File Structure Summary

### Completed (Adapter Module)

| File | Lines | Purpose |
|------|-------|---------|
| `schema/llm_types.py` | ~250 | LLM normalized types |
| `schema/stt_types.py` | ~200 | STT normalized types |
| `schema/tts_types.py` | ~180 | TTS normalized types |
| `LLM/llmProvider.py` | ~80 | LLM Protocol |
| `LLM/llmService.py` | ~60 | LLM Service |
| `LLM/providers/openai.py` | ~350 | OpenAI LLM |
| `STT/sttProvider.py` | ~90 | STT Protocol |
| `STT/sttService.py` | ~70 | STT Service |
| `STT/providers/*.py` | ~500 each | 5 STT providers |
| `TTS/ttsProvider.py` | ~80 | TTS Protocol |
| `TTS/ttsService.py` | ~60 | TTS Service |
| `TTS/providers/*.py` | ~300 each | 12 TTS providers |
| `Storage/*.py` | ~200 each | Storage adapter |
| `VectorStore/*.py` | ~200 each | VectorStore adapter |
| `factory.py` | ~150 | Registry + Factory |

### TODO (Agent Orchestration)

| Module | Estimated Lines | Complexity |
|--------|-----------------|------------|
| Pipeline | ~500 | High |
| Agent Runtime | ~400 | High |
| Conversation Engine | ~600 | High |
| Tool Engine | ~800 | High |
| Handoff Manager | ~300 | Medium |
| Knowledge Engine | ~500 | Medium |
| Memory Engine | ~300 | Medium |
| Guardrails | ~400 | Medium |
| Workflow Engine | ~400 | Low |
| Event Manager | ~200 | Low |

---

## Next Steps

1. **Implement Pipeline Module** — The STT → LLM → TTS loop
2. **Implement Agent Runtime** — Session lifecycle management
3. **Implement Conversation Engine** — Turn detection, interruption handling
4. **Implement Tool Engine** — Function tools first, then MCP
5. **Implement Handoff Manager** — Agent-to-agent transfer
6. **Implement Knowledge Engine** — RAG pipeline
7. **Implement Memory Engine** — Short-term and long-term memory
8. **Implement Guardrails** — Content filtering, PII detection
