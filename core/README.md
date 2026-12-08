# core — voice agent runtime

DhvaniOS runs voice agents on [Pipecat](https://github.com/pipecat-ai/pipecat)
(`pipecat-ai==1.17.*`, used as a dependency, never forked or patched). Pipecat
provides the realtime parts: transport, VAD, smart-turn end-of-turn detection,
barge-in, streaming STT → LLM → TTS. This package adds the platform layer:
serializable agent config, tools, bring-your-own "brains", and a provider
registry so vendors are chosen by name.

```
core/
  agent/       Pipecat-free: what an agent is
    config.py    AgentConfig + ProviderChoice + stored tool specs (serializable; what the API stores)
    tool.py      @tool decorator + JSON schema from type hints
    brain.py     Brain / FunctionBrain / HTTPBrain: your own agent in the LLM slot
    agent.py     VoiceAgent = config + tools + optional brain
  providers/   Pipecat-free: interfaces for vendors Pipecat lacks, and those vendors
    base.py      TTSProvider, STTProvider, VoiceSettings, STTSettings, Transcript
    murf.py      Murf Falcon streaming TTS
    hume.py      Hume Octave streaming TTS
  runtime/     the only package that imports pipecat
    registry.py  provider name -> Pipecat service (native or bridged)
    bridge.py    wraps our TTSProvider/STTProvider as Pipecat services
    brain_service.py  runs a Brain in the LLM slot
    tools.py     Tool -> Pipecat function schema, per-turn tool-loop cap
    client_tools.py  client tools: the model calls them, the caller's app runs them
    end_call.py  end-call tool: the agent says goodbye and hangs up
    builder.py   build_pipeline(agent, transport)
    session.py   run_session(agent, transport): greet, run, clean up
  agent_orchestration/adapter/
    Storage/, VectorStore/   object storage and vector store adapters (not speech)
```

A test enforces the boundary: `core/agent` and `core/providers` never import Pipecat.

## Running an agent

```python
from core.agent import ProviderChoice, VoiceAgent
from core.runtime import run_session

agent = VoiceAgent(
    name="Dhvani",
    prompt="You are a helpful support agent. Keep replies short; they are spoken.",
    greeting="Hi, how can I help?",
    stt=ProviderChoice(provider="elevenlabs"),
    llm=ProviderChoice(provider="openai", model="gpt-4o-mini"),
    tts=ProviderChoice(provider="elevenlabs", model="eleven_flash_v2_5"),
)

@agent.tool(description="Look up an order")
async def get_order(order_id: str) -> dict: ...

await run_session(agent, transport)   # any Pipecat transport (SmallWebRTC, WebSocket, ...)
```

Locally: `uv run dev/run_agent.py`, open http://localhost:7860/client, click
Connect. Keys go in `dev/dev.env` (copy `dev/dev.env.example`).

API keys come from the environment (`<VENDOR>_API_KEY`) or a `secrets` mapping
passed to `run_session`; `ProviderChoice.options["api_key"]` overrides both.

## Providers

| Slot | Name | Kind | Key |
|---|---|---|---|
| stt | `deepgram` | native | `DEEPGRAM_API_KEY` |
| stt | `elevenlabs` | native (Scribe realtime) | `ELEVENLABS_API_KEY` |
| stt | `openai` | native | `OPENAI_API_KEY` |
| llm | `openai` | native | `OPENAI_API_KEY` |
| llm | `http` | brain behind HTTP (`options.url`) | — |
| tts | `cartesia` | native | `CARTESIA_API_KEY` |
| tts | `elevenlabs` | native (v3/v4 models use Text-to-Dialogue) | `ELEVENLABS_API_KEY` |
| tts | `openai` | native | `OPENAI_API_KEY` |
| tts | `murf` | bridged | `MURF_API_KEY` |
| tts | `hume` | bridged | `HUME_API_KEY` |

`ProviderChoice(provider, model, voice, language, options)`: `options` holds
vendor extras. `api_key`, `base_url` and `sample_rate` configure the
connection; every other key is passed into the vendor request.

## Adding a provider

### 1. Pipecat already supports the vendor → native entry

Pipecat has services for most vendors (Anthropic, Gemini, Groq, AssemblyAI,
Speechmatics, Rime, Sarvam, Azure, Polly, ...). Register a builder in
`core/runtime/registry.py`; keep the import inside the function so a missing
extra only fails when that vendor is chosen:

```python
@register("tts", "rime", env_key="RIME_API_KEY", extra="rime")
def _rime(ctx: BuildContext):
    from pipecat.services.rime.tts import RimeTTSService

    return RimeTTSService(
        api_key=ctx.api_key,
        settings=RimeTTSService.Settings(**ctx.settings("voice", "model")),
    )
```

Then `uv add "pipecat-ai[rime]==1.17.*"` if it needs an extra, and add the key
to `FAKE_SECRETS` in `tests/test_registry.py` (every registered provider is
built in a test).

### 2. Pipecat lacks the vendor → bridged provider

Implement the small interface in `core/providers/base.py`. No Pipecat, no
frames: yield raw PCM16 mono audio (TTS) or `Transcript`s (STT). The bridge
handles resampling, interruptions and turn-taking.

```python
# core/providers/acme.py
class AcmeTTSProvider(TTSProvider):
    sample_rate = 24000                       # rate of the PCM you yield

    def __init__(self, api_key: str): ...

    async def stream(self, text: str, voice: VoiceSettings) -> AsyncIterator[bytes]:
        async with client.stream("POST", "/tts", json={...}) as r:
            async for chunk in r.aiter_bytes():
                yield chunk

    async def cancel(self) -> None: ...       # user interrupted: stop in-flight audio
    async def close(self) -> None: ...        # session ended
```

```python
# core/runtime/registry.py
register_bridged_tts("acme", lambda key, choice: AcmeTTSProvider(key), env_key="ACME_API_KEY")
```

STT is the same shape: `STTProvider.connect / send_audio / transcripts / flush / close`
and `register_bridged_stt`. Test the provider against `httpx.MockTransport`
(see the Murf and Hume tests in `tests/test_bridge.py`).

Bridged providers get streaming, interruption and transcripts, but not
native-only extras such as word timestamps. Prefer a native entry whenever
Pipecat has the vendor.

## Client tools

A client tool is one the model calls but the caller's app runs ("show this
product", "open checkout"). It is data in `AgentConfig.tools`, so the API stores it:

```python
AgentConfig(tools=[ClientToolSpec(
    name="show_product",
    description="Show a product card on the user's screen.",
    parameters={"type": "object", "properties": {"sku": {"type": "string"}}, "required": ["sku"]},
    timeout_secs=10,
)])
```

The wire protocol is Pipecat's RTVI, over the WebRTC data channel, so any
Pipecat client handles it with one call:

```js
client.registerFunctionCallHandler("show_product", async ({ arguments: args }) => {
  showCard(args.sku);
  return { shown: true };          // returning nothing sends no reply
});
```

- The app gets `llm-function-call-in-progress` with the tool's name and
  arguments. Python tools stay id-only, so their arguments never reach the client.
- The app's `llm-function-call-result` goes through `ClientToolResultCatcher` to
  the waiting handler, then back to the model through the normal result path.
  That path keeps the per-turn tool-loop cap.
- No answer within `timeout_secs` gives the model an error telling it not to
  retry. A late answer is dropped. Interruptions and hang-ups cancel waiting calls.
- Names must be unique, including against the agent's Python tools.
- Not supported with a custom brain yet (ignored, with a warning).

## Ending the call

Add `{"type": "end_call"}` to `AgentConfig.tools` and the agent can hang up.
The model calls `end_call(goodbye="...")`. The goodbye is spoken, then the
pipeline ends once that audio has played (Pipecat's `EndWorkerFrame`), and the
model isn't run again. The session ends with `end_reason: "ended_by_agent"`.

- Set `description` to say when to hang up, e.g. "after the last question is
  answered". The default covers goodbyes and requests to hang up.
- `name` defaults to `end_call`. Only one end-call tool is allowed per agent.
- Without it, the agent can't end a call. The caller, `POST /sessions/{id}/end`
  or the idle timeout still can.
- Not supported with a custom brain yet (ignored, with a warning).

## Custom agents in the LLM slot ("brains")

Replace the model with any code; speech, turn-taking and interruptions still
come from the runtime. Text is streamed, so speech starts on the first
sentence, and an interruption cancels the generator.

| Way | How |
|---|---|
| Function | `VoiceAgent(brain=fn)`: async generator, async function or sync function returning text |
| `Brain` subclass | implement `respond(request) -> AsyncIterator[str]`, optional `setup` / `close` |
| HTTP | `llm=ProviderChoice(provider="http", options={"url": ...})`; `POST {instructions, messages, session_id, metadata}` returns `text/plain` (streamed) or `{"text": ...}` |

`BrainRequest` carries the composed system prompt, the user/assistant history,
the agent's tools (`await tool.execute(args)`), `session_id` and `metadata`.
With a brain, native tool calling is off: the brain owns tool use.

Examples: `uv run dev/run_agent.py --brain rules`, and the structured interview
agent in `dev/decode-spike/`.

## Tests

`uv run pytest` (no network). Type check: `uvx pyright --pythonpath .venv/bin/python core`.
