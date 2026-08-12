# Code Structure

## 1. Backend API (src)
- Provide RESTful endpoints for all main operations.
- CRUD for sessions, tools, agents, and metadata.
- Session lifecycle management: create, update, delete, and query session state.
- Tool creation and registration interface for adding new capabilities.
- Authentication/authorization and request validation.
- Expose health checks and metrics endpoints.

## 2. WebRTC Server (speech_engine)
- Handle signaling, SDP exchange, and ICE candidate relay.
- Manage peer connections and media session state.
- Support audio/data channels for real-time interaction.
- Integrate with backend session metadata and user session mapping.
- Scale across deployments with connection affinity or session routing.

## 3. Workers
- Use RabbitMQ as the task queue broker.
- Use Celery for asynchronous processing and background jobs.
- Worker responsibilities:
  - audio transcription and preprocessing
  - model inference and response generation
  - tool execution and orchestration tasks
  - session cleanup, retries, and error handling
- Ensure worker tasks are idempotent and observable.

## 4. Shared Core
- Agent orchestration layer shared by API, workers, and WebRTC flows.
- Centralized session state and context management.
- Tool orchestration and plugin dispatch.
- Communication layer for routing events between components.
- Shared models, schemas, and utilities used by all modules.

> Module-level ownership boundaries (Agent Runtime, Tool System, Conversation Engine, Handoff, Knowledge Engine) are specified in [Engineering Modules](engineering_modules.md); the platform-wide module map and P0/P1/P2 priorities are in [Feature Modules](feature_modules.md); the research-backed `core/` structure (§52) is in [Platform Research](platform_research.md).

## 5. Cross-cutting concerns
- Logging, monitoring, and tracing across API, workers, and WebRTC.
- Configuration management for environments and secrets.
- Scalability and fault tolerance with queue-backed workers.
- Clear separation between realtime media handling and backend orchestration.


