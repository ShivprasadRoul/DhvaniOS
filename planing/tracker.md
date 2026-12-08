# Feature Planning — Voice Agent Platform

Tracking doc for build-out across phases. Check items off as they land.

---

## Phase 1 — MVP

**Goal:** A functional, self-hostable voice platform.

### Agent Management
- [x] `POST /agents` — create agent
- [x] `GET /agents/{id}` — fetch agent
- [x] `PATCH /agents/{id}` — update agent
- [x] `DELETE /agents/{id}` — delete agent
- [x] `GET /agents` — list agents
- [x] Agent config schema (prompt, voice, model, provider selection) — `core/agent/config.py`, stored as JSON

### Session Manager
- [x] Session creation tied to Agent ID — `POST /sessions`, config snapshot per session
- [ ] WebSocket auth on session start — no auth yet (Phase 2: API keys); WebRTC only so far
- [x] Session lifecycle (start / active / ended) — plus `failed`, end reasons, `POST /sessions/{id}/end`
- [x] Runtime metadata tracking — live state in Redis (status, host, turns)

### Conversation Engine
- [ ] Audio ingestion over WebSocket — WebRTC works (Pipecat SmallWebRTC); WebSocket transport pending
- [x] Voice Activity Detection (VAD) — Silero + smart-turn v3 via Pipecat
- [x] STT integration (Deepgram default) — Deepgram, ElevenLabs, OpenAI
- [x] LLM integration (OpenAI default) — plus custom brains (function / class / HTTP)
- [x] TTS integration (ElevenLabs default) — also Cartesia, OpenAI, Murf, Hume
- [x] Streaming response back to client — streamed TTS with barge-in
- [x] Conversation persistence to PostgreSQL — `messages` table from the conversation context (typed and spoken turns)

### Infra
- [x] PostgreSQL schema (workspaces, agents, sessions, messages) — `create_all` for now; Alembic later
- [x] Redis for ephemeral session/runtime state — in-memory fallback without `REDIS_URL`
- [ ] `StorageProvider` interface + one implementation (S3 or MinIO)
- [x] Docker Compose for local self-host (Postgres, Redis, API) — not yet run (Docker engine was off)
- [x] Several workers: registry in Redis, placement by free slots, signalling forwarded to the owning worker, drain on SIGTERM / `POST /worker/drain`, lost-worker cleanup, `GET /cluster` for autoscaling (verified live with two workers and real Redis; not yet on Kubernetes)
- [ ] Load test: calls per core with real providers
- [x] Session tokens: `POST /sessions` returns a signed per-session token the front end sends as `Authorization: Bearer` to connect or hang up (cookie for the prebuilt UI); verified live with the test page and the prebuilt client
- [ ] API keys for the management API (agents, creating and reading sessions)
- [x] Basic OpenTelemetry tracing on the conversation pipeline — Pipecat tracing via OTLP when `OTEL_EXPORTER_OTLP_ENDPOINT` is set; not yet run against a collector

---

## Phase 2 — Developer Platform

**Goal:** Make it usable by other developers, not just via raw API calls.

### SDKs
- [ ] Python SDK (WebSocket abstraction, agent CRUD helpers)
- [ ] JavaScript / TypeScript SDK
- [ ] SDK docs + quickstart examples

### Dashboard
- [ ] Workspace view
- [ ] Agent creation UI
- [ ] Conversation history viewer
- [ ] Prompt editor
- [ ] Provider configuration UI

### Auth & Multi-tenancy
- [ ] API key issuance / management
- [ ] Workspace-scoped auth
- [ ] Multi-workspace support

---

## Phase 3 — Enterprise Features

- [ ] RBAC (roles: admin, developer, viewer)
- [ ] Audit logs
- [ ] Secrets management (provider credentials encrypted at rest)
- [ ] Usage quotas per workspace
- [ ] Analytics dashboard (latency, cost, token usage, success rate)
- [ ] Cost tracking per agent / provider

---

## Phase 4 — Intelligence

### Knowledge Engine (RAG)
- [ ] Document ingestion (PDF, Markdown, websites, APIs)
- [ ] Chunking pipeline (RabbitMQ worker)
- [ ] Embedding pipeline
- [ ] `VectorStore` interface — pgvector default
- [ ] Qdrant / Weaviate / Milvus implementations
- [ ] Retrieval integration into conversation pipeline

### Memory Engine
- [ ] Short-term (session-scoped) memory
- [ ] Long-term memory (cross-session)
- [ ] Semantic search over memory
- [ ] Session history summarization

### Tool Runtime
- [ ] Built-in tool library
- [ ] Custom Python tool support
- [ ] HTTP tool support
- [x] Client tools (run by the caller's app over RTVI; stored on the agent; test page at `/agents/{id}/tools-client`); see [client_tools.md](client_tools.md)
- [x] End-call tool (`{"type": "end_call"}`: goodbye spoken, then hang up; `end_reason: ended_by_agent`)
- [ ] Tool call logging / analytics

> Tool System spec (common `ToolDefinition` interface, per-type modules, executor lifecycle, execution policies) is defined in [Engineering Modules](engineering_modules.md); the full tool-type map plus P0/P1/P2 priorities are in [Feature Modules](feature_modules.md); granular capability research is in [Platform Research](platform_research.md).

### Agent Personas & Prompting
- [ ] Prompt versioning
- [ ] Persona templates

---

## Phase 5 — Ecosystem

- [ ] Plugin marketplace (design + hosting)
- [ ] Community provider submission process
- [ ] Community tool submission process
- [ ] MCP server integration for tools
- [ ] Agent templates library
- [ ] Public provider/tool registry docs

> MCP Tool module — client, connection, discovery, adapter, executor — is specified in [Engineering Modules](engineering_modules.md#7-mcp-tool).

---

## Cross-Cutting (ongoing, all phases)

- [x] Provider interfaces stay abstract — no direct vendor calls in core engine (registry in `core/runtime/registry.py`)
- [ ] `<500ms` median pipeline latency (excl. model inference) maintained
- [ ] Test coverage on each new provider implementation
- [ ] API docs kept in sync with actual endpoints
- [ ] Self-host deploy guide updated per phase