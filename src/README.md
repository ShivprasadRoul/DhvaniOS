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
| `REDIS_URL` | unset → in-memory | live session state shared across API processes |
| `ICE_SERVERS` | unset | comma-separated STUN/TURN URLs for WebRTC clients |
| `MAX_SESSIONS` | `20` | concurrent voice sessions per process (503 beyond) |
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
POST  /sessions {agent_id, metadata?}     -> {session_id, offer_url, ice_servers}   (keys checked: 400 if missing)
POST  /sessions/{id}/api/offer {sdp,type} -> SDP answer; the agent starts on this connection
PATCH /sessions/{id}/api/offer            -> trickled ICE candidates {pc_id, candidates}
GET   /sessions/{id}                      -> status + live state (Redis)
GET   /sessions/{id}/messages             -> transcript, in order
POST  /sessions/{id}/end                  -> hang up from the server
GET   /sessions?agent_id=&status=         -> list
```

Status: `created` → `active` (client connected, greeting spoken) → `ended` (`end_reason`:
`completed`, `ended_by_agent`, `ended_by_api`, `server_shutdown`) or `failed` (`error` holds the cause).

The signalling contract is Pipecat's, so any Pipecat client SDK (JS, React, iOS, Android)
connects with `startBotParams` pointed at our endpoints, or with the offer URL directly.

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

### Health

`GET /health` → database and live-state checks plus the number of live sessions here.

## Layout

```
main.py              app factory, startup/shutdown, /health, /client mount
settings.py          environment settings
db.py                async engine; SQLite enforces foreign keys too
models/tables.py     workspaces, agents, sessions, messages
schema/              request/response models
routers/             agents, sessions (incl. WebRTC signalling), client (/start, test pages)
static/              client tools test page
services/sessions.py SessionManager: create, signalling, run, transcript, end
services/state.py    live state: Redis or in-memory
telemetry.py         optional OpenTelemetry
```

Each session runs in the API process that received its offer (one Pipecat pipeline per
call). Scale out with more processes behind a load balancer that keeps a session's
`/sessions/{id}/api/offer` requests on one process; Redis lets any process report on any session.
