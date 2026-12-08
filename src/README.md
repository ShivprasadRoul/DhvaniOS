# src — DhvaniOS API

FastAPI service that stores agents and runs voice sessions for them on the
`core` runtime (Pipecat). Interactive docs at `/docs`.

## Run

```bash
uv run uvicorn src.main:app --reload          # SQLite file + in-memory live state
```

With Postgres and Redis (Docker):

```bash
docker compose up -d postgres redis
DATABASE_URL=postgresql://dhvani:dhvani@localhost:5432/dhvani REDIS_URL=redis://localhost:6379/0 \
  uv run uvicorn src.main:app --reload
```

Or everything in containers: `docker compose up -d` (put provider keys in `.env`). WebRTC
media is UDP straight to the API, so on Docker Desktop run the API on the host for browser
tests, or configure a TURN server in `ICE_SERVERS`.

Provider keys (`OPENAI_API_KEY`, `ELEVENLABS_API_KEY`, `DEEPGRAM_API_KEY`, ...) come from
the environment; locally `dev/dev.env` and `.env` are loaded if present.

| Variable | Default | |
|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///./dhvani.db` | `postgresql://...` is switched to asyncpg |
| `REDIS_URL` | unset → in-memory | live session state and the worker registry, shared across processes |
| `ICE_SERVERS` | unset | comma-separated STUN/TURN URLs for WebRTC clients |
| `MAX_SESSIONS` | `20` | concurrent voice sessions per process (503 beyond) |
| `WORKER_ID` | hostname:pid | this process's name in the worker registry (a pod name works well) |
| `WORKER_URL` | unset | where other processes reach this one, e.g. `http://10.0.1.5:8000`; needed to run several |
| `WORKER_HEARTBEAT_SECS` | `5` | registry heartbeat; a worker that misses 3 is treated as gone |
| `SESSION_RESERVATION_SECS` | `60` | how long a new session holds a slot before its client connects |
| `DRAIN_TIMEOUT_SECS` | `900` | on shutdown or drain, how long live calls may run before being stopped |
| `SESSION_TOKEN_SECRET` | random per process | signs session tokens; set the same value on every worker |
| `SESSION_TOKEN_TTL_SECS` | `600` | how long a front end has to connect with its token |
| `REQUIRE_SESSION_TOKEN` | `1` | `0` turns the token check off (local experiments only) |
| `SESSION_IDLE_TIMEOUT_SECS` | `300` | end a call after this long with no audio activity |
| `SESSION_STATE_TTL_SECS` | `3600` | Redis expiry for a session's live state |
| `DEFAULT_WORKSPACE` | `default` | workspace for agents created without one |
| `CORS_ORIGINS` | unset | comma-separated origins for browser apps on another domain |
| `SERVE_CLIENT` | `1` | mount Pipecat's prebuilt test client at `/client` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | unset | turns on tracing (`uv sync --extra tracing`) |

Tables are created on startup (`create_all`); schema migrations (Alembic) come later.

## API

### Agents

The agent body is `core.agent.AgentConfig`, so the API stores exactly what the runtime runs.

```bash
curl -X POST localhost:8000/agents -H 'content-type: application/json' -d '{
  "name": "Support",
  "prompt": "Help customers with orders. Keep replies short; they are spoken.",
  "greeting": "Hi, how can I help?",
  "stt": {"provider": "elevenlabs"},
  "llm": {"provider": "openai", "model": "gpt-4o-mini"},
  "tts": {"provider": "elevenlabs", "voice": "21m00Tcm4TlvDq8ikWAM"}
}'
```

| | |
|---|---|
| `POST /agents` | create (unknown provider names → 422) |
| `GET /agents?workspace_id=&limit=&offset=` | list |
| `GET /agents/{id}` | fetch |
| `PATCH /agents/{id}` | partial update; a provider choice (`stt`/`llm`/`tts`) or `tools` is replaced whole |
| `DELETE /agents/{id}` | delete; past sessions and transcripts are kept |

Client tools (run by the caller's app, see `core/README.md`) go in the agent body:

```json
"tools": [{"type": "client", "name": "show_product", "description": "Show a product card.",
           "parameters": {"type": "object", "properties": {"sku": {"type": "string"}}, "required": ["sku"]},
           "timeout_secs": 10}]
```

Add `{"type": "end_call"}` to `tools` to let the agent hang up. It says a goodbye,
then ends the call, and the session ends with `ended_by_agent`.

A custom agent behind HTTP plugs into the LLM slot with
`"llm": {"provider": "http", "options": {"url": "https://..."}}` (see `core/README.md`).

### Sessions

```
POST  /sessions {agent_id, metadata?}     -> {session_id, offer_url, ice_servers, session_token, session_token_expires_at}
POST  /sessions/{id}/api/offer {sdp,type} -> SDP answer; the agent starts on this connection     [token]
PATCH /sessions/{id}/api/offer            -> trickled ICE candidates {pc_id, candidates}       [token]
GET   /sessions/{id}                      -> status + live state (Redis)
GET   /sessions/{id}/messages             -> transcript, in order
POST  /sessions/{id}/end                  -> hang up from the server                           [token]
GET   /sessions?agent_id=&status=         -> list
```

Status: `created` → `active` (client connected, greeting spoken) → `ended` (`end_reason`:
`completed`, `ended_by_agent`, `ended_by_api`, `server_shutdown`) or `failed` (`error` holds the
cause; `end_reason` `worker_lost` when the process running the call died).

The signalling contract is Pipecat's, so any Pipecat client SDK (JS, React, iOS, Android)
connects with `startBotParams` pointed at our endpoints, or with the offer URL directly.

#### Session tokens

Requests marked `[token]` need the session's token as `Authorization: Bearer <token>`
(401 otherwise). Your backend creates the session and hands the front end only the
session id, offer URL and token; the front end never sees API keys:

```js
// backend: POST /sessions {agent_id} -> { offer_url, session_token, ice_servers, ... }
const client = new PipecatClient({ transport: new SmallWebRTCTransport({ iceServers }) });
await client.connect({
  webrtcRequestParams: {
    endpoint: offer_url,
    headers: new Headers({ Authorization: `Bearer ${session_token}` }),  // sent on the offer and every ICE request
  },
});
```

- A token opens one session only, and the front end must connect before it expires
  (`SESSION_TOKEN_TTL_SECS`, 10 min). After that, ICE, renegotiation and end still accept
  it, so long calls keep working.
- A session takes one connection, so a leaked token can't be used to join a call
  that's already running.
- Tokens are signed, not stored. Any worker can check them if all share
  `SESSION_TOKEN_SECRET`, and forwarded requests carry the token to the owner, which
  checks it again.
- `/start` (Pipecat's prebuilt UI) can't set headers, so it puts the token in an HttpOnly,
  SameSite=strict cookie limited to `/sessions/{id}`.
- The rest of the API (agents, `POST /sessions`, reading sessions) has no auth yet. Keep it
  behind your backend or gateway until API keys exist.

### Browser test client

Open `/agents/{agent_id}/client` and click Connect: it serves Pipecat's prebuilt UI,
whose `POST /start` creates a session for that agent (agent taken from the request body
`{"body": {"agent_id": ...}}` or a cookie set by that link).

### Client tools test page

Open `/agents/{agent_id}/tools-client`. It connects to the agent, runs each of its
client tools in the page, and shows every call with its arguments. Each tool can
reply automatically, reply by hand, or not reply, to test the timeout. Typing
works without a microphone. Pipecat's prebuilt UI can't run client tools. The
page loads Pipecat's JS client from esm.sh, so it needs internet access.

### Health and workers

```
GET  /health               database and live-state checks, live sessions on this process
GET  /health/ready         200, or 503 while this worker drains (point the load balancer here)
GET  /worker               this worker: capacity, active, reserved, free, draining
POST /worker/drain?wait=1  take no new sessions; with wait, return once its calls are done
GET  /cluster              every worker plus totals: capacity, in_use, free, utilization
```

## Running several workers

Each call runs inside one API process, its *worker* (one Pipecat pipeline per call). To run
more calls, run more workers against the same Postgres and Redis, each with its own
`WORKER_ID` and a `WORKER_URL` the other workers can reach:

- **Placement.** `POST /sessions` picks the worker with the most free slots and reserves a
  slot there until the client connects (`SESSION_RESERVATION_SECS`). When every worker is
  full or draining it returns 503.
- **Forwarding.** The offer, ICE and end requests can reach any worker: one that doesn't own
  the session forwards them to the owner. A plain round-robin load balancer works; no sticky
  sessions. Only signalling is forwarded. Audio goes directly between the client and the
  owner over WebRTC, so clients must reach each worker's UDP ports: give workers public IPs or
  run a TURN server (`ICE_SERVERS`).
- **Draining.** On SIGTERM a worker stops taking sessions, waits up to `DRAIN_TIMEOUT_SECS`
  for its calls to end, then stops any left (`server_shutdown`). `POST /worker/drain?wait=1`
  does the same without exiting, for a preStop hook.
- **Crashes.** A worker that stops heartbeating drops out of the registry. Its calls are
  marked `failed` / `worker_lost` by another worker within about 30 s, or at once by `POST /end`.

The registry counts slots, so two `POST /sessions` racing for a worker's last slot can both
win; the worker then refuses the extra offer with 503. Keep `MAX_SESSIONS` a little below
what a process can really carry.

### Autoscaling

Scale on `in_use` from `GET /cluster` (live plus reserved calls), not on CPU. For example,
with KEDA on Kubernetes:

```yaml
triggers:
  - type: metrics-api
    metadata:
      url: http://dhvani-api/cluster
      valueLocation: in_use
      targetValue: "14"            # ~70% of MAX_SESSIONS=20 per pod
```

and on each pod:

```yaml
env:
  - {name: WORKER_ID, valueFrom: {fieldRef: {fieldPath: metadata.name}}}
  - {name: POD_IP, valueFrom: {fieldRef: {fieldPath: status.podIP}}}
  - {name: WORKER_URL, value: "http://$(POD_IP):8000"}
readinessProbe: {httpGet: {path: /health/ready, port: 8000}}
lifecycle:
  preStop: {exec: {command: ["curl", "-sXPOST", "localhost:8000/worker/drain?wait=1"]}}
terminationGracePeriodSeconds: 960   # a bit more than DRAIN_TIMEOUT_SECS
```

Scale-in then waits for calls to finish instead of cutting them off. On AWS ECS, whose stop
timeout is at most 2 minutes, use task scale-in protection while a task has calls instead.

## Layout

```
main.py              app factory, startup/shutdown, /health, /client mount
settings.py          environment settings
db.py                async engine; SQLite enforces foreign keys too
models/tables.py     workspaces, agents, sessions, messages
schema/              request/response models
routers/             agents, sessions (incl. WebRTC signalling and forwarding), client (/start,
                     test pages), workers (/cluster, /worker, drain, readiness)
static/              client tools test page
services/sessions.py SessionManager: placement, signalling, forwarding, run, transcript, end, drain
services/state.py    live state, worker registry, reservations: Redis or in-memory
telemetry.py         optional OpenTelemetry
```

See "Running several workers" for how sessions are spread across processes.
