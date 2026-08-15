#  Voice Agent Platform

**The best open-source, self-hosted platform for creating, deploying, and managing production-grade AI voice agents.**

Developers shouldn't have to think about streaming, orchestration, memory, tool execution, or infrastructure — they should only define *what their agent should do*. This platform handles everything else.

---

## Table of Contents

- [Vision](#vision)
- [Why This Project Exists](#why-this-project-exists)
- [Why Not Just Use Vapi / ElevenLabs / etc.?](#why-not-just-use-vapi--elevenlabs--etc)
- [Product Principles](#product-principles)
- [Core User Flow](#core-user-flow)
- [Architecture](#architecture)
  - [Core Components](#core-components)
  - [Infrastructure Stack](#infrastructure-stack)
  - [Provider Abstraction](#provider-abstraction)
- [Dashboard](#dashboard)
- [Public APIs](#public-apis)
- [SDKs (Planned)](#sdks-planned)
- [Roadmap](#roadmap)
- [Non-Goals (v1)](#non-goals-v1)
- [Success Metrics](#success-metrics)
- [Tech Stack](#tech-stack)
- [Getting Started](#getting-started)
- [Contributing](#contributing)

---

## Vision

Enable developers and companies to self-host a complete voice AI platform — agent management, real-time conversations, tool calling, knowledge bases, memory, analytics, SDKs, and APIs — inside their own infrastructure.

## Why This Project Exists

This is more than a portfolio project. The goal is to build infrastructure that demonstrates production-grade backend engineering, real-time systems, distributed architecture, and AI orchestration — building on prior experience with production voice RAG systems, FastAPI, asynchronous Python, observability, and enterprise AI backends.

If successful, this becomes a recognized open-source foundation for voice AI infrastructure, not another wrapper around existing APIs.

## Why Not Just Use Vapi / ElevenLabs / etc.?

Existing platforms are excellent SaaS products, but they aren't ideal for organizations that need:

- Self-hosting
- Full control over infrastructure
- Provider independence
- Custom orchestration
- Enterprise deployment
- Deep extensibility

This project aims to be the open-source infrastructure layer for voice AI.

## Product Principles

1. **Self-Hosted First** — Everything runs inside the customer's infrastructure. No vendor lock-in.
2. **API First** — Every feature is accessible through APIs; the dashboard consumes the same public APIs developers use.
3. **Provider Agnostic** — Swap STT, LLM, TTS, embeddings, vector DB, or storage providers without changing application logic.
4. **Developer Experience First** — Creating an agent should take only a few API calls (and eventually, a few SDK lines).
5. **Production Ready** — Retries, observability, metrics, authentication, scalability, and reliability from day one — not just demos.

## Core User Flow

1. **Deploy the platform** (self-hosted, Docker-based).
2. **Create an Agent** — `POST /agents` → receive an `Agent ID`.
3. **Open a session** — Frontend opens a WebSocket connection, authenticates, and starts a session using the Agent ID.
4. **Platform auto-loads** the agent's prompt, voice, model, tools, memory, knowledge base, and provider configuration.
5. **Conversation begins.**

## Architecture

### Core Components

| Component | Responsibility |
|---|---|
| **Agent Management** | Agent creation, prompt management, voice configuration, provider selection, tool configuration, knowledge attachment |
| **Session Manager** | Temporary runtime sessions — conversation state, authentication, runtime metadata, session lifecycle |
| **Conversation Engine** | The core pipeline: Audio → VAD → STT → Conversation State → LLM → Tool Execution → Memory Update → TTS → Streaming Response |
| **Knowledge Engine** | Ingests PDFs, documents, websites, markdown, and APIs; automatically chunks, embeds, stores, and retrieves |
| **Memory Engine** | Short-term memory, long-term memory, semantic search, session history |
| **Tool Runtime** | Built-in tools, custom Python tools, HTTP tools, MCP servers (future) |
| **Analytics** | Conversation duration, latency, token usage, cost, tool usage, errors, success rate |

### Infrastructure Stack

The MVP storage stack is kept intentionally small — every extra dependency makes self-hosting harder.

| Component | Default | Pluggable |
|---|---|---|
| Database | PostgreSQL | Future support if needed |
| Cache | Redis | No |
| Message Queue | RabbitMQ | Future |
| Object Storage | S3-compatible API | ✅ |
| Vector Store | None (MVP) | pgvector, Qdrant, Weaviate |
| LLM | OpenAI | ✅ |
| STT | Deepgram | ✅ |
| TTS | ElevenLabs | ✅ |

**PostgreSQL** is the source of truth for workspaces, users, agents, sessions, messages, API keys, provider configurations, tool definitions, and analytics metadata.

**Redis** is used only for ephemeral runtime state: active WebSocket sessions, conversation state, streaming buffers, rate limiting, distributed locks, and pub/sub.

**RabbitMQ** handles asynchronous jobs — document processing, audio uploads, transcript generation, analytics aggregation, notifications, and cleanup tasks — via reliable delivery, acknowledgements, dead letter queues, retries, and topic/fanout routing. The real-time conversation path never goes through RabbitMQ; it stays on low-latency WebSockets.

```
Upload Document
      │
      ▼
  RabbitMQ
      │
      ▼
Knowledge Worker
      │
      ▼
    Chunk → Embed → Store
```

**Object Storage** is defined behind a provider interface so the platform isn't tied to AWS:

```python
class StorageProvider:
    async def upload(...)
    async def download(...)
    async def delete(...)
    async def presigned_url(...)
```

Implementations: AWS S3, MinIO, Cloudflare R2, Backblaze B2, DigitalOcean Spaces, Wasabi. Configured purely via endpoint:

```yaml
storage:
  provider: s3
  endpoint: https://minio.company.local
  bucket: voice-platform
  access_key: xxxx
  secret_key: xxxx
```

**Vector Database** is deferred to Phase 2 (RAG), introduced behind its own abstraction:

```python
class VectorStore:
    async def upsert(...)
    async def search(...)
    async def delete(...)
```

Supported backends: pgvector (default), Qdrant, Weaviate, Milvus.

### Provider Abstraction

Every integration — not just storage — is a provider interface. The core orchestration engine has no knowledge of AWS, OpenAI, Deepgram, or ElevenLabs; it only depends on interfaces. This is the same pattern used by mature infrastructure projects and makes the platform easier for the open-source community to extend.

```
providers/
├── llm/
├── stt/
├── tts/
├── storage/
├── vector/
├── auth/
├── transport/
└── telemetry/
```

## Dashboard

A web dashboard for:

- Workspace management
- Agent creation
- Conversation history
- Prompt editing
- Knowledge management
- Tool management
- API keys
- Analytics
- Logs
- Provider configuration

## Public APIs

- Create / Update / Delete Agent
- Upload Knowledge
- List Conversations
- Session APIs
- Analytics APIs
- Tool APIs
- API Key Management

## SDKs (Planned)

- Python
- JavaScript / TypeScript
- Go
- Java
- C#

SDKs will abstract away WebSocket management and provide a clean developer interface.

## Roadmap

### Phase 1 — MVP
Agent CRUD, WebSocket conversations, STT, LLM, TTS, conversation persistence.

### Phase 2 — Developer Platform
SDK, dashboard, authentication, API keys, multi-workspace support.

### Phase 3 — Enterprise Features
RBAC, audit logs, secrets management, usage quotas, analytics, cost tracking.

### Phase 4 — Intelligence
RAG, memory, tool calling, agent personas, prompt versioning.

### Phase 5 — Ecosystem
Plugin marketplace, community providers, community tools, MCP integration, agent templates.

## Non-Goals (v1)

Not building initially — planned for later:

- Visual workflow builder / no-code editor
- Telephony (SIP/Twilio)
- Multi-agent orchestration
- Video avatars
- Emotion detection
- Fine-tuning pipelines

## Success Metrics

**Technical**
- <500ms median voice pipeline latency (excluding model inference)
- Stable WebSocket streaming
- Provider abstraction for all major components
- Easy self-host deployment with Docker

**Developer Experience**
- Create an agent in under 2 minutes
- Start a conversation in under 5 minutes
- Well-documented APIs
- Sample applications for common use cases

**Community**
- Active contributors
- GitHub stars and forks
- Third-party provider integrations
- Community-built plugins

## Tech Stack

- **Language / Framework:** Python 3.11, FastAPI
- **Database:** PostgreSQL
- **Cache / Runtime State:** Redis
- **Message Queue:** RabbitMQ
- **Object Storage:** S3-compatible (AWS S3, MinIO, R2, B2, Spaces, Wasabi)
- **Vector Store (Phase 2):** pgvector (default), Qdrant, Weaviate, Milvus
- **Observability:** OpenTelemetry
- Async-first architecture designed for high concurrency and low-latency streaming

## Getting Started

Clone the repo and run locally with Python and `uvicorn`.

```bash
git clone https://github.com/ShivprasadRoul/DhvaniOS
cd DhvaniOS
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install uvicorn
```

If the app is later exposed as a FastAPI or ASGI app in `main.py`, start the development server with:

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

If the project is still a simple script, run:

```bash
python main.py
```

## Contributing

This project is in active early development. Contribution guidelines, issue templates, and a roadmap board will be added as the MVP stabilizes. Star/watch the repo to follow progress.

---

*Built to be the open-source infrastructure layer for production-grade voice AI — self-hosted, provider-agnostic, and API-first from day one.*
