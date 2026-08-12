# Feature Specification

## Project Overview

Voice Agent Platform is a self-hosted, open-source system for creating, deploying, and managing production-grade AI voice agents. It focuses on developer-first workflows, provider abstraction, and a secure, scalable backend architecture.

## Key Features

- Agent creation and configuration
- Real-time voice conversations over WebSocket
- STT integration for incoming audio
- LLM orchestration for conversational reasoning
- TTS integration for streaming audio responses
- Knowledge ingestion and retrieval
- Session and conversation state management
- Tool runtime support for built-in and custom tools
- Analytics for latency, usage, costs, and errors
- Provider-agnostic interfaces for LLM, STT, TTS, storage, and vector search

## Primary Goals

- Self-hosted deployment with minimal external lock-in
- API-first architecture
- Provider-independence for key integrations
- Developer experience centered on easy agent creation
- Production-grade reliability, observability, and scalability

## MVP Scope

### Core Capabilities

- Agent CRUD API
- WebSocket session management
- Audio capture → VAD → STT → LLM → TTS pipeline
- Conversation persistence
- Basic provider abstraction

### Infrastructure

- PostgreSQL as the source of truth
- Redis for ephemeral runtime state
- RabbitMQ for asynchronous jobs
- S3-compatible object storage support

## Planned Phases

1. **Phase 1 — MVP**
   - Agent CRUD
   - WebSocket conversations
   - STT, LLM, TTS
   - Conversation persistence

2. **Phase 2 — Developer Platform**
   - SDKs for Python, JavaScript, Go, Java, C#
   - Dashboard
   - Authentication and API key management
   - Multi-workspace support

3. **Phase 3 — Enterprise Features**
   - RBAC
   - Audit logging
   - Secrets management
   - Quotas and usage controls
   - Advanced analytics

4. **Phase 4 — Intelligence**
   - RAG and memory
   - Tool calling
   - Agent personas
   - Prompt versioning

> See [Platform Research](platform_research.md) for the cross-platform technical-primitive deep dive, [Feature Modules](feature_modules.md) for the platform-wide module map (Agent Runtime, Conversation/Turn Manager, all tool types, Handoff, Knowledge, Memory, Workflow, Guardrails, Telephony, Provider Abstraction), and [Engineering Modules](engineering_modules.md) for the implementable module spec of the Tool System, Agent Handoff, Knowledge Engine, and Conversation Engine.

5. **Phase 5 — Ecosystem**
   - Plugin marketplace
   - Community providers and tools
   - Agent templates

## Non-Goals for v1

- Visual workflow builder / no-code editor
- Telephony (SIP/Twilio)
- Multi-agent orchestration
- Video avatars
- Emotion detection
- Model fine-tuning pipelines

## Success Metrics

- <500ms median voice pipeline latency (excluding model inference)
- Stable WebSocket streaming
- Provider abstraction across major components
- Easy self-host deployment with Docker
- Create an agent in under 2 minutes
- Start a conversation in under 5 minutes
- Clear public APIs and sample applications

## Tech Stack

- Python 3.11
- FastAPI
- PostgreSQL
- Redis
- RabbitMQ
- S3-compatible object storage
- OpenTelemetry

## Notes

This feature document is derived from the README vision and roadmap, and it is intended to guide implementation planning, architecture decisions, and development priorities.
