# Client tools — plan

A client tool is a tool the model calls but the **caller's app** runs: "show this product",
"open checkout", "read the cart". The agent sends the call to the app over the open
connection; the app does it and sends a result; the model continues with that result.

Status: built (2026-12-07) — steps 1–5 and 7. Step 6 (tool calls in the transcript) not done.

## What Pipecat 1.17 already gives us

- RTVI is on by default in `PipelineWorker`; on WebRTC it rides the data channel.
- When the model calls a function, `RTVIObserver` sends the client
  `llm-function-call-in-progress` (`tool_call_id`, and — if the report level allows —
  `function_name`, `arguments`). Default report level is `NONE` (id only), set per
  function via `RTVIObserverParams.function_call_report_level`.
- The client answers with `llm-function-call-result`. Pipecat's JS/React/iOS/Android
  clients do this for us: `client.registerFunctionCallHandler(name, async (args) => result)`.
- `RTVIProcessor` turns that answer into a `FunctionCallResultFrame` and pushes it
  **straight into the pipeline**, bypassing the LLM service's `result_callback`.

That last point is the catch: the LLM service still thinks the call is running, so its
timeout, cancellation and our tool-loop cap don't see the result. We keep Pipecat's wire
protocol (so stock clients work) but route the answer through the normal callback.

## Design

### 1. Agent config (stored, API-editable)

`AgentConfig.tools: list[ToolSpec]` — data, not Python, so it lives in the database.

```json
"tools": [
  {
    "type": "client",
    "name": "show_product",
    "description": "Show a product card on the user's screen.",
    "parameters": {"type": "object", "properties": {"sku": {"type": "string"}}, "required": ["sku"]},
    "timeout_secs": 10
  }
]
```

- `type` is a discriminator so `webhook` tools (server POSTs to a URL) slot into the same
  list later.
- Validation: unique names (also vs. Python tools), name matches `^[a-zA-Z0-9_-]{1,64}$`,
  `parameters` is a JSON-schema object, `1 <= timeout_secs <= 120`.
- `AgentUpdate` replaces the list whole, like provider choices.

### 2. Runtime (`core/runtime/client_tools.py`, new)

- `ClientToolBridge` per session: `pending: dict[tool_call_id, Future]`.
- Each client `ToolSpec` → `FunctionSchema` whose handler:
  1. applies the same tool-loop cap as Python tools;
  2. registers a future for `params.tool_call_id`;
  3. waits up to `timeout_secs`;
  4. calls `params.result_callback(result)`, or on timeout
     `{"error": "The app didn't respond to show_product"}` so the model can recover aloud.
- `ClientToolResultCatcher(FrameProcessor)` placed right after `transport.input()`:
  catches `FunctionCallResultFrame`s whose `tool_call_id` is pending in the bridge,
  resolves the future, and **drops** the frame (so it reaches the context once, via the
  callback). Anything else passes through. Public Pipecat API only — no subclassing of
  `RTVIProcessor`, no monkeypatch.
- Report level `ARGUMENTS` for client tool names (the app needs name + args); Python tools
  stay `NONE`, so server-side arguments never leak to the client.
- Interruption: Pipecat's default (`cancel_on_interruption=True`) — if the user talks over
  the agent, the pending call is cancelled and its future dropped.
- Client disconnect / session end: cancel every pending future.
- Python tools and client tools merge into one `ToolsSchema`.

### 3. API

No new endpoints. `POST/PATCH /agents` accept `tools`. Session start is unchanged.
The client registers handlers before connecting; a tool with no handler simply times out.

### 4. Transcript

`messages` keeps user/assistant text only (unchanged). Optional (step 6): record tool calls
as `role="tool"` rows (`name`, `arguments`, `result`, `duration_ms`, `timed_out`) so a call
review shows what the app was asked to do.

## Out of scope (v1)

- Custom brains (`Brain`): they call `tool.execute()` themselves with no `tool_call_id`;
  supporting them needs a server-initiated message. Later.
- Phone calls: no app on the other end; client tools time out. Webhook tools are the
  answer there.
- Webhook tools: same `tools` list, separate task.

## Steps

1. `ToolSpec` model + validation in `core/agent/config.py`; API schema accepts `tools`.
2. `ClientToolBridge` + handler + result catcher in `core/runtime/client_tools.py`.
3. Wire into `build_pipeline` / `build_worker` (merged tools schema, catcher placement,
   observer report levels, cancel on disconnect).
4. Tests: config validation; bridge (result, timeout, unknown id passes through,
   loop cap, cancel on end); API round-trip of `tools`.
5. Browser test page `/agents/{id}/tools-client`: small page on `@pipecat-ai/client-js`
   with a handler per client tool that shows the call and lets you answer it (auto or
   by hand). The prebuilt UI can't register handlers, so it can't test this.
6. Optional: tool calls in the transcript.
7. Docs: `core/README.md`, `src/README.md`, tracker.

## How we test it

- **Automated:** drive the pipeline with a fake LLM that emits a function call, feed an
  RTVI `llm-function-call-result` message in, assert the model gets the result once; and
  the timeout and interruption paths.
- **Live:** create an agent with a `show_product` client tool, open the test page, ask
  "show me the blue one" — the page shows the call with its arguments, answers it, and
  the agent speaks using the result. Then disable the handler and check the agent
  recovers after the timeout.
