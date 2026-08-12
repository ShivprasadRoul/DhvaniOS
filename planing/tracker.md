# Feature Planning — Voice Agent Platform

Tracking doc for build-out across phases. Check items off as they land.

---

## Phase 1 — MVP

**Goal:** A functional, self-hostable voice platform.

### Agent Management
- [ ] `POST /agents` — create agent
- [ ] `GET /agents/{id}` — fetch agent
- [ ] `PATCH /agents/{id}` — update agent
- [ ] `DELETE /agents/{id}` — delete agent
- [ ] `GET /agents` — list agents
- [ ] Agent config schema (prompt, voice, model, provider selection)

### Session Manager
- [ ] Session creation tied to Agent ID
- [ ] WebSocket auth on session start
- [ ] Session lifecycle (start / active / ended)
- [ ] Runtime metadata tracking

### Conversation Engine
- [ ] Audio ingestion over WebSocket
- [ ] Voice Activity Detection (VAD)
- [ ] STT integration (Deepgram default)
- [ ] LLM integration (OpenAI default)
- [ ] TTS integration (ElevenLabs default)
- [ ] Streaming response back to client
- [ ] Conversation persistence to PostgreSQL

### Infra
- [ ] PostgreSQL schema (workspaces, agents, sessions, messages)
- [ ] Redis for ephemeral session/runtime state
- [ ] `StorageProvider` interface + one implementation (S3 or MinIO)
- [ ] Docker Compose for local self-host (Postgres, Redis, API)
- [ ] Basic OpenTelemetry tracing on the conversation pipeline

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

- [ ] Provider interfaces stay abstract — no direct vendor calls in core engine
- [ ] `<500ms` median pipeline latency (excl. model inference) maintained
- [ ] Test coverage on each new provider implementation
- [ ] API docs kept in sync with actual endpoints
- [ ] Self-host deploy guide updated per phase