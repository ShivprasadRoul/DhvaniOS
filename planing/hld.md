# High-Level Design — Voice Agent Platform

Status: draft, reflects current thinking. Items marked **(future)** or **(TBD)** are intentionally not implemented yet but are placed in the diagram so the design isn't blindsided later.

> **Companion docs:**
> - [Platform Research](platform_research.md) — cross-platform research across ElevenAgents, LiveKit, Vapi, Retell, Bland, Pipecat, Deepgram, and OpenAI Realtime-style architectures: layers, ~18 technical subsystems, granular capability breakdowns, comparison matrix, and P0/P1/P2/P3 priorities.
> - [Feature Modules](feature_modules.md) — the full platform-wide capability map: Agent Runtime, Conversation/Turn Manager, every tool type (function, webhook, client, system, MCP, provider, code-execution), Handoff + Human Transfer, Knowledge/RAG, Memory, Workflow, Guardrails, Evaluation, Telephony, Events, Provider Abstraction, and P0/P1/P2 priorities.
> - [Engineering Modules](engineering_modules.md) — the thinkable/testable decomposition of Agent Orchestration / Tool Runtime into implementable modules with ownership boundaries.
>
> Keep **Agent Runtime, Tool Engine, Provider Adapters, Transport, and Control Plane as separate architectural boundaries** so the platform never becomes tightly coupled to ElevenLabs/LiveKit/Vapi concepts.

---

## 1. Architecture Diagram

```mermaid
flowchart TB
    Client["External Client"]

    subgraph Edge["Edge / Entry"]
        Gateway["API Gateway<br/>(public/private key auth)"]
        TurnStun["TURN / STUN Servers<br/>(TBD — NAT traversal for WebRTC)"]
        LB["Load Balancer<br/>(TBD — routes to WebRTC Server instances)"]
    end

    subgraph Control["Control Plane"]
        BackendAPI["Backend Server API"]
        DB[("Database - PostgreSQL")]
        ObjStore[("Object Storage")]
        Queue[["Queue - RabbitMQ"]]
        W1["Transcript Worker"]
        W2["Audio Stitch Worker"]
        W3["Analytics Worker"]
        WN["... more workers<br/>(celery-style, horizontally scaled)"]
    end

    subgraph RealTime["Real-Time Plane"]
        WebRTC["WebRTC Server"]
        Redis[("Redis Session Manager")]
        AgentOrch["Agent Orchestration"]
        STT["STT Provider"]
        LLM["LLM Provider"]
        TTS["TTS Provider"]
        ToolRuntime["Tool Runtime"]
        ClientTools["Client Tools<br/>(signal client to act — e.g. ElevenLabs-style)"]
        SystemTools["System Tools"]
        Memory[("Memory Engine<br/>(optional, per-agent, session-scoped)")]
    end

    subgraph FutureNotBuilt["Not Implemented Yet — Diagram Only"]
        VectorDB[("Vector Store")]
        Telemetry["Telemetry / Observability<br/>(SigNoz-style collector)"]
    end

    Client -->|"REST calls"| Gateway
    Gateway --> BackendAPI

    Client ==>|"webrtc signaling + media"| TurnStun
    TurnStun --> LB
    LB --> WebRTC

    BackendAPI --> DB
    BackendAPI --> ObjStore
    BackendAPI --> Queue

    Queue --> W1
    Queue --> W2
    Queue --> W3
    Queue --> WN
    W1 -->|"store transcript"| DB
    W2 -->|"store stitched audio file"| ObjStore
    W3 -->|"store computed metrics"| DB

    WebRTC -->|"on session start: fetch agent prompt + config by agent_id"| DB
    WebRTC --> Redis
    WebRTC --> AgentOrch
    WebRTC -->|"push audio chunks + transcript pieces"| Queue

    AgentOrch --> STT
    AgentOrch --> LLM
    AgentOrch --> TTS
    AgentOrch --> ToolRuntime
    ToolRuntime --> ClientTools
    ToolRuntime --> SystemTools
    ClientTools -.->|"signal to perform client-side action"| Client

    AgentOrch -.->|"if memory enabled for agent"| Memory
    Memory -.-> DB
    AgentOrch -.->|"future — RAG lookup"| VectorDB

    WebRTC -.-> Telemetry
    BackendAPI -.-> Telemetry
    AgentOrch -.-> Telemetry
```

---

## 2. Session Lifecycle (step by step)

1. **Client authenticates** — via API Gateway using a public/private key pair (client holds public key; platform validates). *(Design still open — see §4.)*
2. **Client requests a session**, passing an `agent_id`.
3. **WebRTC connection is established** — signaling + media negotiated through TURN/STUN, routed to a WebRTC Server instance (directly, or via a load balancer once there's more than one instance).
4. **WebRTC Server fetches agent config** — on session start, it looks up the `agent_id` in the Database to load the agent's prompt, voice, model, tool config, and memory setting. Nothing is cached ahead of time; this happens per session.
5. **Redis Session Manager** tracks the live session's runtime state for the duration of the call.
6. **Agent Orchestration runs the pipeline** — STT → LLM → TTS, with the LLM able to invoke:
   - **Client Tools** — signal the *client* to perform an action (e.g. open a UI panel, trigger a client-side function — same pattern as ElevenLabs' client tools).
   - **System Tools** — executed on the platform side.
7. **Memory Engine (optional)** — if the agent has memory enabled, Agent Orchestration reads/writes memory scoped to that agent across its sessions, so the agent can self-heal / recall context from prior conversations. Off by default per-agent.
8. **During/after the call**, audio chunks and transcript pieces are pushed to the **Queue**, consumed by multiple independent workers:
   - **Transcript Worker** — assembles the full transcript, writes to DB.
   - **Audio Stitch Worker** — merges chunked audio into a single file, writes to Object Storage.
   - **Analytics Worker** (and future workers) — computes per-session metrics, writes to DB.
   These are not one monolithic worker — they're separate consumers off the same queue (celery-style), so they scale and fail independently.

---

## 3. Component Notes

| Component | Status | Notes |
|---|---|---|
| API Gateway | Open design question | Leaning toward client-supplied public key + platform-held private key, rather than a traditional API-key-only gateway. Not finalized. |
| TURN/STUN | **To research** | Needed for WebRTC to work when either side is behind NAT (which is most real networks). See §4 for a plain explanation. |
| Load Balancer | **To research / TBD** | Only becomes necessary once you run more than one WebRTC Server instance and need to route a client to the right one, or spread load. |
| Redis Session Manager | Implemented in design | Ephemeral, per-session runtime state only. |
| Agent Orchestration | Implemented in design | Owns the STT→LLM→TTS loop and tool dispatch. Decomposed into Agent Runtime, Session/Conversation/Turn/Context managers, Tool Engine, Handoff Manager, Workflow, and more — see [Feature Modules](feature_modules.md) and [Engineering Modules](engineering_modules.md). |
| Tool Runtime | Implemented in design | Tool System conforms to a common `ToolDefinition` interface. Types: **function** (in-process), **http/webhook** (external service), **client** (signal the user's browser/app — does *not* execute), **system** (control the conversation), **MCP** (external MCP server), plus future **provider** and **code-execution** tools. Shared executor handles validation, permission, approval, timeout, retry, cancellation, async/background, and result processing — see [Feature Modules](feature_modules.md#3-tool-system) and [Engineering Modules](engineering_modules.md#2-tool-system). |
| Memory Engine | Implemented in design, opt-in | Scoped per agent, spans multiple sessions, enabled per-agent by the user. |
| Vector Store | **Diagram only — not building yet** | Placeholder for future RAG/knowledge base work. Marked explicitly so it's not forgotten, but adds no weight to MVP. |
| Queue + Workers | Implemented in design | Multiple worker types (transcript, audio-stitch, analytics, and room for more), not a single worker process. |
| Telemetry/Observability | **Diagram only — not priority** | Plan is to eventually post logs/traces to something like SigNoz, but this is deferred, not MVP-blocking. |

---

## 4. Two Concepts to Learn (plain-language primer)

**TURN / STUN — why WebRTC needs them**
WebRTC tries to connect two peers (client ↔ your WebRTC server) directly over the internet. Almost everyone sits behind a NAT/router, which hides their real network address. **STUN** is a lightweight server that tells a peer "here's the public IP:port the outside world sees you as" — it helps most connections punch through NAT directly, cheaply. **TURN** is the fallback: when a direct connection genuinely can't be established (symmetric NATs, strict corporate firewalls), a TURN server relays the actual media traffic between the two peers. STUN is cheap (just a lookup); TURN is expensive (it carries real audio bandwidth). In practice you run/rent both — STUN first, TURN as the fallback path — or use a managed service (e.g. Twilio STUN/TURN, coturn self-hosted).

**Load Balancer — when you'd actually need one**
A load balancer sits in front of multiple instances of the same service and decides which instance handles each new connection (round-robin, least-loaded, etc.). For your WebRTC Server specifically, it's trickier than a normal HTTP load balancer because a session is a long-lived, stateful connection — once a client is talking to WebRTC-Server-2, it needs to *keep* talking to that same instance for the whole call (this is why Redis holds session state — so any instance could theoretically pick it up, but you still need something deciding initial placement and handling reconnects). Until you're running more than one WebRTC Server instance, you don't need this yet — single-instance is fine for MVP.

---

## 5. Explicitly Deferred / Not MVP-Blocking

- Vector Store / RAG — shown in diagram, not implemented.
- Full telemetry pipeline (SigNoz or equivalent) — shown in diagram, not implemented; basic logging is fine for now.
- Load balancing across multiple WebRTC Server instances — not needed until horizontal scaling of that service is required.
- TURN/STUN — needs research before implementation; MVP may work on networks that don't need it, but this will block real-world usage (mobile networks, corporate NATs) if skipped entirely.