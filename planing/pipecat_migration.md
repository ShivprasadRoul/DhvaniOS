# Migration Plan — Custom Pipeline → Pipecat

**Status:** proposed · **Target:** `pipecat-ai` 1.17.x (BSD-2, Python ≥3.11) · **Branch:** `phase1`

## Why

The hand-built `AgentPipeline` covers STT → LLM → TTS but has none of the hard realtime parts Phase 1 still needs: VAD, turn detection, barge-in tuned against real audio, and a media transport (`speech_engine/` and `webrtc_connection/` are empty). Pipecat ships all of these, plus maintained STT/LLM/TTS services for almost every vendor we wrapped. Adopting it deletes ~5–6k lines of adapter/pipeline code (and the ~600 lines of copy-paste found in the audit) and lets Phase 1 focus on the platform: agent API, sessions, persistence.

## Principle change

The tracker rule *"no direct vendor calls in core engine"* becomes:

> **Pipecat is confined to `core/runtime/`.** Agent config, tools, API, storage, sessions **and our own STT/TTS providers** never import `pipecat`. Swapping the runtime later means rewriting one package.

## Extending STT / TTS without touching Pipecat

Adding a vendor must never require knowing Pipecat's frame model. Two paths, one registry:

1. **Pipecat already has the vendor** → add one registry entry mapping the name to the native Pipecat service. Preferred: native services are tuned for Pipecat's turn-taking (interim results, word timestamps, vendor endpointing).
2. **Pipecat doesn't have it** → implement our plain-Python interface (`STTProvider` / `TTSProvider` in `core/providers/`) and register it. A generic **bridge** in `core/runtime/bridge.py` wraps it into a Pipecat service. The bridge is written once and owns frames, audio format/resampling, interruption and cancellation.

```python
# core/providers/tts/base.py — no pipecat import
class TTSProvider(ABC):
    sample_rate: int                       # rate of PCM16 audio we yield
    @abstractmethod
    async def stream(self, text: str, voice: VoiceSettings) -> AsyncIterator[bytes]: ...
    async def cancel(self) -> None: ...    # optional; called on barge-in
    async def close(self) -> None: ...

# core/providers/stt/base.py — no pipecat import
class STTProvider(ABC):
    @abstractmethod
    async def connect(self, config: STTSettings) -> None: ...
    @abstractmethod
    async def send_audio(self, pcm16: bytes) -> None: ...
    @abstractmethod
    def transcripts(self) -> AsyncIterator[Transcript]: ...   # Transcript(text, is_final, confidence, language)
    async def close(self) -> None: ...

# core/runtime/registry.py
TTS = {
    "cartesia": native(CartesiaTTSService),   # Pipecat service
    "murf":     bridged(MurfTTSProvider),     # our provider, wrapped by bridge
}
```

Trade-off: bridged providers get streaming, interruption and transcripts, but not native-only extras (word-timestamp alignment, vendor endpointing) unless the interface grows to carry them. The bridge is for vendors Pipecat lacks, not a replacement for its services.

## Target structure (as built, Phases B–C)

```
core/
  agent/                 # Pipecat-free
    config.py            # AgentConfig + ProviderChoice (serializable; what the API will store)
    tool.py              # @tool decorator + JSON-schema generation
    brain.py             # Brain / BrainRequest / FunctionBrain / HTTPBrain — bring-your-own agent
    agent.py             # VoiceAgent: config + tools + optional brain
  providers/             # Pipecat-free vendor interfaces + vendors Pipecat lacks
    base.py              # STTProvider, TTSProvider, Transcript, STTSettings, VoiceSettings
    murf.py              # Murf Falcon 2.1 streaming TTS (bridged)
    hume.py              # Hume Octave streaming TTS (bridged; not yet tested with a real key)
  runtime/               # the only package that imports pipecat
    registry.py          # provider name -> native Pipecat service OR bridged provider
    bridge.py            # BridgedSTTService / BridgedTTSService
    brain_service.py     # BrainLLMService: runs a Brain in the LLM slot
    tools.py             # Tool -> Pipecat FunctionSchema, per-turn tool-loop cap
    builder.py           # build_pipeline(agent, transport) -> AgentPipeline; build_worker()
    session.py           # run_session(agent, transport): greeting, disconnect, run
  README.md              # runtime + "how to add a provider" docs (replaces ADAPTER_MODULE_DOCS.md)
  agent_orchestration/adapter/
    Storage/             # KEEP (Pipecat has no equivalent)
    VectorStore/         # KEEP (Phase 4)
dev/run_agent.py         # local runner (`--brain rules` for the custom-brain example)
dev/decode-spike/        # structured interview brain driven by a Decode study graph
tests/                   # 75 unit tests, no network
src/
  api/                   # Phase D: agent CRUD, session start, WebRTC offer / WebSocket endpoints
```

Still to come: `observers.py` (transcripts/usage -> Postgres + OTel, Phase D).

## Custom agents in the LLM slot ("brains")

Anyone can replace the LLM step with their own agent; the runtime still does speech, turn-taking and interruptions.

| Way | How | When |
|---|---|---|
| Python function | `VoiceAgent(brain=my_fn)` — async generator, async fn or sync fn returning text | quick logic, rules, wrappers |
| `Brain` subclass | implement `respond(request) -> AsyncIterator[str]` (+ optional `setup`/`close`) | LangGraph/CrewAI/RAG agents, stateful clients |
| HTTP | `llm=ProviderChoice(provider="http", options={"url": ...})` or `HTTPBrain(url)` | agent in another language/service; config-only, so it works from the API |

`BrainRequest` carries the composed system prompt (`instructions`), the user/assistant history (`messages`), the agent's `tools` (callable by the brain via `await tool.execute(args)`), `session_id` and `metadata`. Text is streamed: speech starts on the first sentence; an interruption cancels the generator. With a brain, native LLM tool-calling is off (the brain owns tool use). HTTP contract: `POST {instructions, messages, session_id, metadata}` → `text/plain` (streamed) or `{"text": "..."}`.

## What happens to existing code (done in Phase C)

| Current | Action | Replaced by |
|---|---|---|
| `pipeline/pipeline.py`, `pipeline/types.py` | **Delete** | Pipecat `Pipeline` + `PipelineWorker` + frames |
| `pipeline/speech_chunker.py` | **Delete** | Pipecat TTS sentence aggregation |
| `pipeline/examples.py` | **Delete** | `runtime/` example bot |
| `adapter/STT/sttProvider.py` | **Slim down & move** | `providers/stt/base.py` (interface for bridged vendors) |
| `adapter/STT/providers/*` (5) | **Delete** | native `pipecat.services.{deepgram,assemblyai,speechmatics,openai,elevenlabs}` |
| `adapter/STT/sttService.py` | **Delete** | `runtime/bridge.py` |
| `adapter/LLM/**` (OpenAI + base/service) | **Delete** | `pipecat.services.openai.llm` (Anthropic, Google, Groq etc. come free) |
| `adapter/TTS/ttsProvider.py` | **Slim down & move** | `providers/tts/base.py` |
| `adapter/TTS/providers/{murf_ai,hume_ai}.py` | **Port** to the slim interface | `providers/tts/{murf,hume}.py`, run via bridge |
| `adapter/TTS/providers/*` (other 10) | **Delete** | native `pipecat.services.*` TTS |
| `adapter/TTS/ttsService.py` | **Delete** | `runtime/bridge.py` |
| `adapter/schema/{llm,stt,tts}_types.py` | **Delete**; keep only small `Transcript` / `VoiceSettings` / `STTSettings` in `providers/` | Pipecat frames / settings |
| `adapter/schema/*_adapter_schema.py` | **Fold into** `agent/config.py` as provider-choice models | — |
| `adapter/factory.py` | **Replace** | `runtime/registry.py` |
| `adapter/Storage`, `adapter/VectorStore` | **Keep** (fix factory `config` arg mismatch) | — |
| `agent_orchestration/agent/*` | **Delete** (Phase C) | `core/agent/*` (ported in Phase B) |
| `ADAPTER_MODULE_DOCS.md` | **Rewrite** as runtime/provider docs | — |
| `speech_engine/`, `webrtc_connection/` (empty) | **Remove** | Pipecat `SmallWebRTCTransport` / FastAPI WebSocket transport |

Delete on a branch only after Phase B passes; the code stays in git history.

## Provider coverage (checked against pipecat `main`)

| Ours | In Pipecat | Notes |
|---|---|---|
| STT: Deepgram, AssemblyAI, Speechmatics, OpenAI, ElevenLabs | ✅ all | Also Gladia, Soniox, Google, Azure, AWS, Whisper (local) |
| LLM: OpenAI | ✅ | Anthropic, Google, Groq, Mistral, OpenRouter, Ollama, … |
| TTS: Cartesia, Deepgram Aura, ElevenLabs, OpenAI, Rime, Sarvam, Smallest, Google, Azure | ✅ | |
| TTS: Amazon Polly | ✅ via `aws` | |
| TTS: **Murf AI** | ❌ | Port to `providers/tts/murf.py`; runs through the bridge (first bridged provider) |
| TTS: **Hume AI** | ❌ (checked v1.17.0: Hume exists only as an audio *classifier*, `pipecat/classifiers/hume`, not TTS) | Port to `providers/tts/hume.py`; runs through the bridge |

## Mapping our features to Pipecat

| Need | Pipecat piece |
|---|---|
| VAD | `SileroVADAnalyzer` (passed in `LLMUserAggregatorParams`) |
| Turn-taking / end-of-turn | user aggregator turn strategies + `smart_turn` analyzer (local model) |
| Barge-in / interruptions | built into the frame pipeline; tune via interruption config |
| Conversation context | `LLMContext` + `LLMContextAggregatorPair`; summarizer for long sessions |
| Tools | `LLMContext(tools=...)` / `llm.register_function`; `@tool` functions wrapped so they don't need `FunctionCallParams` |
| `max_tool_loops` | enforce in the `runtime/tools.py` wrapper (count calls per user turn) |
| Greeting | `on_client_connected` → `TTSSpeakFrame(greeting)` or `LLMRunFrame` |
| Transport | `SmallWebRTCTransport` (browser, self-host) and FastAPI WebSocket (telephony); Daily/LiveKit optional later |
| Metrics / tracing | `enable_metrics`, `enable_usage_metrics`, `tracing` extra (OpenTelemetry) — covers tracker Infra item |
| Persistence | custom observer that writes user/assistant turns to Postgres |

## Phases

**A — Spike — status: ✅ done (2026-11-30).** Live voice test passed (ElevenLabs STT/TTS + OpenAI): smart-turn end-of-turn, barge-in, tool round-trip. Found: Eleven v3/v4 TTS models need the Text-to-Dialogue service. Spike code removed after Phase B; superseded by `dev/run_agent.py`. Installed `pipecat-ai[deepgram,openai,webrtc,runner]==1.17.*` (Silero VAD, smart-turn v3 and Cartesia need no extra). Verified offline: our `VoiceAgent` prompt + `@tool` functions convert to Pipecat `FunctionSchema`s and execute; the full pipeline builds; the dev runner serves the WebRTC client at `/client`. Pipecat's default turn strategies already are VAD/transcription start + `LocalSmartTurnAnalyzerV3` stop, so no turn config was needed. Still to check live: barge-in, end-of-turn feel, tool call round-trip, latency.

Original scope (½–1 day): Add `pipecat-ai[deepgram,openai,cartesia,silero,webrtc,websocket]`. One script: SmallWebRTC + Deepgram + OpenAI + Cartesia + one `@tool`. Confirm barge-in, smart-turn and tool calls by talking to it. Check Hume/Murf coverage. *Exit:* a working voice conversation.

**B — status: ✅ done (2026-11-30).** Built `core/agent`, `core/providers`, `core/runtime` as above, plus custom brains. 46 unit tests pass; pyright clean for the new packages. Verified live in the browser client: model-driven agent (OpenAI + tool, ElevenLabs v4 TTS) and a custom rules brain calling the agent's tool itself. Bridged TTS verified with a fake provider in the pipeline and Murf against a mocked HTTP endpoint; **real Murf audio is untested (no MURF_API_KEY)**.

Original scope (2–3 days): Build `core/providers/` (slim `STTProvider` / `TTSProvider`) and `core/runtime/` (`registry.py`, `bridge.py`, `tools.py`, `builder.py`, `session.py`). Port Murf to the slim interface and run it through the bridge in the spike bot. Slim `VoiceAgent` to config + tools. Unit tests (no network):
- registry builds native and bridged services from `AgentConfig`;
- bridge: a fake `TTSProvider` yields audio frames in order, stops on interruption and calls `cancel()`; a fake `STTProvider`'s finals reach the user aggregator as transcription frames;
- tool wrapper produces the right schema and enforces the loop limit;
- builder assembles the pipeline in the right order.

*Exit:* `VoiceAgent(...)` → running Pipecat session, with one native and one bridged TTS working.

**C — status: ✅ done (2026-12-04).** Deleted `agent_orchestration/{agent,pipeline}`, `adapter/{LLM,STT,TTS}`, `factory.py`, `adapter/examples.py`, the llm/stt/tts schemas and `ADAPTER_MODULE_DOCS.md`; removed the empty `speech_engine/` and `webrtc_connection/`. `adapter/` now exports only Storage + VectorStore. Ported Hume to `core/providers/hume.py` (Octave `/v0/tts/stream/file`, PCM 48 kHz, registered as bridged `hume`); **its request shape is unverified: Hume's docs were unreachable and there is no HUME_API_KEY**, so try it live before relying on it. Wrote `core/README.md`. 75 tests pass; pyright clean for all of `core/`. `pyproject.toml` needed no change (nothing removed was a dependency); `langchain` is still unused (open decision).

Original scope (½ day): Remove `core/agent_orchestration/agent` (ported), `pipeline/`, `adapter/LLM`, the STT/TTS provider files Pipecat covers natively, the services, the `*_types.py` schemas and `factory.py`; port Hume TTS to `providers/hume.py`; update `pyproject.toml`, `ADAPTER_MODULE_DOCS.md` (rewrite as "how to add a provider": native entry vs bridged class), `tracker.md`. *Exit:* everything imports, pyright clean for `core/`, tests pass.

**D — status: ✅ first cut done (2026-12-04).** FastAPI app in `src/` (see `src/README.md`): agent CRUD and sessions in Postgres via async SQLAlchemy (SQLite locally and in tests); WebRTC signalling at `/sessions/{id}/api/offer` using Pipecat's contract, so Pipecat clients and the prebuilt UI work unchanged (`/agents/{id}/client`); `SessionManager` runs each call, writes the transcript from the conversation context (typed and spoken turns) and records status/end reason; live state in Redis; per-process session cap; Dockerfile + docker-compose; optional OTel tracing. `run_session` gained `SessionHooks` and `SessionControl`; the registry gained `check_service` for a pre-flight key check. 92 tests pass; pyright clean for `core/`, `src/`, `dev/`. Verified live in the browser: agent created via API, call over WebRTC, greeting + two typed turns stored in order, hang-up → `ended/completed`, `POST /end` on a live call → `ended_by_api`. **Not yet run:** Postgres/Redis containers (Docker engine off; Postgres DDL compiles), an OTLP collector, spoken input through the API (pane has no mic). Still open: WebSocket transport (telephony), auth (Phase 2), Alembic migrations.

Original scope: FastAPI app in `src/`: agent CRUD → Postgres; `POST /sessions` → WebRTC offer/answer (or WebSocket) that loads the agent and calls `run_session`; transcript observer → `messages` table; Redis for live session state; docker-compose.

## Risks

- **API churn:** Pipecat moves fast (1.x renamed task→worker, added `Settings` objects). Pin a minor version and keep all imports inside `core/runtime/`.
- **Two concurrency models:** Pipecat runs one worker per session; plan per-process session limits and horizontal scaling in Phase D.
- **Smart-turn model** runs locally on CPU — measure latency against the `<500ms` tracker target during the spike.
- **Lost custom behaviour:** our `SpeechChunker` and tool-loop cap need equivalents (Pipecat aggregation; wrapper counter).
- **Bridge drift:** the bridge is the one place that tracks Pipecat's service internals; pin the version and cover it with the Phase B tests so upgrades fail loudly.

## Decisions

- ✅ Murf and Hume are kept as bridged providers (Hume only if Pipecat lacks it).
- ✅ New STT/TTS vendors: native registry entry if Pipecat has one, otherwise our interface + bridge.
- ✅ **No fork of Pipecat.** Depend on upstream `pipecat-ai` pinned to a minor version (`==1.17.*`) and extend only from outside, inside `core/runtime/`: subclassed services, custom `FrameProcessor`s, observers, turn strategies, registered functions, and the bridge. Never edit or monkey-patch Pipecat internals. If something can't be done from outside, work around it in our own subclass/processor, open an upstream issue or PR, and remove the workaround once it lands. Upgrade the pin deliberately, one minor version at a time, gated by the Phase B tests.

## Open decisions

1. Default transport for v1: SmallWebRTC only, or WebSocket too (needed for telephony)?
2. Keep LangChain in `pyproject.toml`? Nothing uses it today.
