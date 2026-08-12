# DhwaniOS Agent Framework + Voice-Agent Platform — Feature Modules

Module-level view of the capabilities DhwaniOS needs to implement, modeled against LiveKit, Pipecat, ElevenAgents, Vapi, Retell and Bland. Each capability is a module with a defined responsibility and ownership boundary, not a generic "Tools" section.

> **Research:** [Platform Research](platform_research.md) — the cross-platform technical-primitive deep dive (architecture layers, 18-subsystem taxonomy, granular capability breakdowns, comparison matrix, P0–P3 priorities) from which this module list is derived.

An engineer picking up this document should be able to understand: what each module is, why it exists, what it owns, its inputs/outputs, the interfaces it needs, what it depends on, and whether it is P0/P1/P2.

---

## 1. Agent Runtime / Orchestration

This is the central runtime responsible for executing an agent.

### Responsibilities

* Agent lifecycle
* Session lifecycle
* Conversation lifecycle
* Agent state
* Turn lifecycle
* LLM invocation
* Tool invocation
* TTS invocation
* STT invocation
* Interruption handling
* Context management
* Agent handoff
* Error handling
* Timeout handling
* Runtime events

LiveKit's `AgentSession` is essentially this layer: it collects input, manages the voice pipeline, invokes the LLM, produces output and emits events for control/observability. ([LiveKit Docs][1])

### DhwaniOS module

```text
core/
└── agent_runtime/
    ├── runtime.py
    ├── session.py
    ├── lifecycle.py
    ├── state.py
    ├── context.py
    └── events.py
```

---

# 2. Conversation / Turn Manager

This should be separate from the agent runtime.

```text
User speaks
    ↓
Speech detected
    ↓
STT
    ↓
Turn detector
    ↓
User turn committed
    ↓
LLM
    ↓
Agent response
```

### Features

* speech start
* speech stop
* partial transcript
* final transcript
* endpoint detection
* silence timeout
* turn timeout
* user idle detection
* agent turn
* user turn
* skip turn
* turn cancellation
* turn commit
* turn queue
* turn interruption

LiveKit exposes turn detection, user-away timeout and interruption controls directly through the session. ([LiveKit Docs][1])

### Module

```text
conversation/
├── turn_manager.py
├── turn_detector.py
├── interruption.py
├── context_manager.py
└── conversation_state.py
```

---

# 3. Tool System

**This should be a major module in DhwaniOS.**

The platforms don't have just one type of tool.

The important distinction is:

> **Where does the tool execute?**

---

# 4. Tool Types

## 4.1 Local / Function Tools

The tool executes inside the agent process.

Example:

```python
async def get_customer(customer_id):
    ...
```

Flow:

```text
LLM
 ↓
Tool Call
 ↓
DhwaniOS Agent Process
 ↓
Python Function
 ↓
Result
 ↓
LLM
```

LiveKit calls these **Function Tools**. They can access runtime context, session state, speech, HTTP APIs and other application logic. ([LiveKit Docs][2])

### DhwaniOS

```text
tools/
└── function/
    ├── base.py
    ├── registry.py
    ├── executor.py
    └── schema.py
```

---

# 5. Server / Webhook Tools

The tool executes on an external server.

Example:

```text
LLM
 ↓
DhwaniOS
 ↓
POST /book-appointment
 ↓
External API
 ↓
result
 ↓
LLM
```

ElevenLabs calls these **Webhook Tools**. They support things like:

* HTTP methods
* URL/path parameters
* query parameters
* body parameters
* headers
* authentication
* OAuth
* dynamic variables
* external API actions. ([ElevenLabs][3])

Vapi similarly has custom function/API-request tools with configurable server URLs, parameters, timeout, retry and execution behavior. ([Vapi][4])

### DhwaniOS

```text
tools/
└── http/
    ├── http_tool.py
    ├── auth.py
    ├── request.py
    ├── retry.py
    └── response.py
```

---

# 6. Client Tools

This is a very important distinction.

The **agent asks the client application to execute something**.

Example:

```text
AI
 ↓
client_tool("open_settings")
 ↓
Browser / Mobile App
 ↓
execute JavaScript
 ↓
return result
```

ElevenLabs explicitly supports client-side tools for browser/mobile operations such as UI events, DOM manipulation and notifications. The client registers the actual implementation and can optionally return a result to the agent. ([ElevenLabs][5])

LiveKit has a similar concept through forwarding tool calls to the frontend using RPC. ([LiveKit Docs][6])

### Examples

```text
open_modal()
navigate_to()
show_notification()
start_screen_share()
get_browser_location()
update_ui()
open_checkout()
```

### DhwaniOS

```text
tools/
└── client/
    ├── client_tool.py
    ├── rpc.py
    └── result_handler.py
```

---

# 7. System Tools

These aren't normal business functions.

They're **controls over the agent/session itself**.

ElevenLabs currently exposes system tools including:

* end call
* language detection
* agent transfer
* transfer to number
* skip turn
* play DTMF
* voicemail detection. ([ElevenLabs][7])

Vapi similarly provides built-in tools such as:

* transfer call
* end call
* DTMF
* SMS
* API request. ([Vapi][8])

### DhwaniOS system tools

I would define:

```text
system_tools/
├── end_call
├── transfer_call
├── transfer_agent
├── skip_turn
├── change_language
├── send_dtmf
├── detect_voicemail
├── pause_agent
├── resume_agent
└── inject_message
```

This is a **very important module**.

---

# 8. MCP Tools

MCP should be its own tool provider.

Flow:

```text
DhwaniOS Agent
      ↓
MCP Client
      ↓
MCP Server
      ↓
┌─────┼────────┐
│     │        │
Jira Slack   GitHub
```

ElevenLabs supports remote MCP servers over SSE and Streamable HTTP, with tool-level/server-level approval controls. ([ElevenLabs][9])

LiveKit has first-class MCP toolsets and allows MCP tools to coexist with normal function tools. ([LiveKit Docs][10])

### DhwaniOS

```text
tools/
└── mcp/
    ├── client.py
    ├── server.py
    ├── transport.py
    ├── registry.py
    ├── discovery.py
    └── permissions.py
```

---

# 9. Provider Tools

This is an interesting LiveKit concept.

The **LLM provider itself executes the tool**.

For example:

```text
DhwaniOS
    ↓
OpenAI
    ↓
Web Search
```

instead of:

```text
DhwaniOS
    ↓
your tool executor
    ↓
web search
```

LiveKit explicitly supports provider-side tools such as web search, code execution and file search from supported providers. ([LiveKit Docs][6])

### DhwaniOS abstraction

```text
tools/
└── provider/
    ├── openai.py
    ├── gemini.py
    └── anthropic.py
```

---

# 10. Code Execution Tools

Vapi currently exposes several particularly interesting execution tools:

* Code
* Bash
* Computer
* Text Editor

Its API reference describes Code as TypeScript execution, Bash as shell execution, Computer as computer/display interaction, and Text Editor as file reading/editing. ([Vapi][11])

This is **much broader than normal function calling**.

### DhwaniOS future module

```text
tools/
└── execution/
    ├── code/
    ├── shell/
    ├── computer/
    └── file/
```

But this should be **sandboxed**.

Do not execute arbitrary LLM-generated shell commands directly on the agent server.

---

# 11. Tool Registry

You need a central registry.

```text
Tool Registry

weather
get_customer
book_appointment
transfer_call
search_docs
jira_search
open_browser
```

Each tool should have:

```json
{
  "id": "...",
  "name": "...",
  "description": "...",
  "type": "function",
  "input_schema": {},
  "execution_target": "server",
  "permissions": [],
  "timeout": 10,
  "async": false
}
```

LiveKit has explicit tool IDs, toolsets and dynamic tool updates. ([LiveKit Docs][2])

---

# 12. Dynamic Tool Discovery

This is an advanced but very interesting feature.

Problem:

```text
Agent has 500 tools
       ↓
500 tool definitions
       ↓
huge prompt
       ↓
LLM accuracy decreases
```

Instead:

```text
LLM
 ↓
tool_search("calendar")
 ↓
load calendar tools
 ↓
LLM
 ↓
create_event()
```

LiveKit currently has `ToolSearchToolset` and `ToolProxyToolset` for dynamic discovery, particularly when agents have many tools. ([LiveKit Docs][12])

### DhwaniOS module

```text
tools/
└── discovery/
    ├── search.py
    ├── index.py
    ├── loader.py
    └── proxy.py
```

I'd mark this **P2/P3**, not MVP.

---

# 13. Tool Execution Engine

This is separate from the tool registry.

```text
Tool Registry
      ↓
Tool Executor
      ↓
┌─────────────────────────────┐
│ validate                    │
│ authorize                   │
│ execute                     │
│ timeout                     │
│ retry                       │
│ cancellation                │
│ result normalization        │
│ error handling              │
└─────────────────────────────┘
```

### Features

* schema validation
* authorization
* timeout
* retry
* cancellation
* async execution
* synchronous execution
* background execution
* result validation
* error handling
* tool state
* tool tracing
* tool metrics

LiveKit specifically supports synchronous/background tools, cancellation, interruption-aware execution, errors and dynamic tool updates. ([LiveKit Docs][2])

Vapi exposes async mode, timeout, retries and error/fallback configuration. ([Vapi][4])

---

# 14. Interruptible vs Non-Interruptible Tools

This is a subtle but **important** feature.

Consider:

```text
User:
"Cancel my order."

AI:
"Sure, I'll cancel—"

Tool:
cancel_order()
```

User interrupts:

> "Actually don't!"

You **cannot necessarily cancel the external API call**.

So tools should have:

```text
interruptible: true
```

or

```text
interruptible: false
```

LiveKit explicitly distinguishes cancellable/read operations from external mutations that should not be interrupted. ([LiveKit Docs][2])

### DhwaniOS

```python
ToolConfig(
    interruptible=False,
    timeout=10,
    retry_policy=...
)
```

---

# 15. Async / Background Tools

Example:

```text
User:
"Generate my report."

AI:
"Sure, I'll generate that."

       ↓
background tool

AI can continue talking
       ↓
tool completes
       ↓
result event
```

LiveKit explicitly supports background/async tools so the agent can continue speaking while long-running work executes. ([LiveKit Docs][6])

Vapi also exposes asynchronous custom tools. ([Vapi][4])

### DhwaniOS

```text
tools/
└── execution/
    ├── executor.py
    ├── background.py
    ├── cancellation.py
    └── scheduler.py
```

---

# 16. Tool Result Manager

The raw API response shouldn't necessarily go directly to the LLM.

```text
External API
     ↓
raw response
     ↓
validator
     ↓
transformer
     ↓
LLM result
```

Example:

```json
{
  "customer": {
    "id": 123,
    "internal_flags": [...],
    "password_hash": "..."
  }
}
```

You don't want the entire object in the model context.

So:

```text
Tool Result Transformer
```

should support:

* field selection
* truncation
* sanitization
* PII removal
* schema normalization
* summarization
* error normalization

---

# 17. Tool Approval / Permission System

This is another module I strongly recommend.

Example:

```text
read_customer
   → automatic

send_email
   → automatic

refund_customer
   → approval required

delete_account
   → human approval
```

ElevenLabs currently supports approval controls for MCP tools at server/tool level. ([ElevenLabs][9])

### DhwaniOS

```text
tools/
└── permissions/
    ├── policy.py
    ├── evaluator.py
    ├── approval.py
    └── audit.py
```

---

# 18. Agent Handoff

This is different from human transfer.

```text
                    ┌── Billing Agent
                    │
User → Triage Agent ┼── Support Agent
                    │
                    └── Sales Agent
```

Features:

* agent registry
* target selection
* handoff condition
* context transfer
* transcript preservation
* state transfer
* permissions
* tool-set change
* prompt change
* model change
* voice change

LiveKit treats handoffs as a core workflow primitive and supports passing state/context between agents. ([LiveKit Docs][13])

ElevenLabs supports nested agent transfers while preserving the full transcript; the receiving agent can have its own prompt, LLM, workflow, voice, tools and KB. ([ElevenLabs][14])

---

# 19. Human Transfer

Separate module:

```text
AI Agent
   ↓
Transfer Manager
   ↓
Human
```

Capabilities:

* phone transfer
* SIP transfer
* warm transfer
* cold transfer
* transfer message
* human context
* transfer reason
* transfer destination
* fallback if human unavailable

ElevenLabs' transfer system can provide a message to the caller and a separate contextual message to the human receiving the call. ([ElevenLabs][7])

---

# 20. Knowledge / RAG

This should be separate from tools.

```text
knowledge/
├── ingestion/
├── parser/
├── chunker/
├── embeddings/
├── vector_store/
├── retrieval/
├── reranking/
└── result_formatter/
```

Features:

* PDF
* DOCX
* TXT
* URL
* website
* structured data
* metadata
* chunking
* embeddings
* vector search
* hybrid search
* reranking
* top-k
* similarity threshold
* citations
* full-context mode
* RAG mode

ElevenAgents supports both full-context and RAG modes for documents. ([ElevenLabs][15])

---

# 21. Knowledge as a Tool

This is another useful abstraction.

Instead of hardcoding RAG into the LLM:

```text
LLM
 ↓
search_knowledge()
 ↓
Knowledge Engine
 ↓
documents
 ↓
LLM
```

Vapi explicitly exposes knowledge search as a `query` tool. ([Vapi][11])

That means your architecture could treat:

```text
Knowledge
```

as a **specialized tool provider**.

---

# 22. Agent Memory

Separate from KB.

### Short-term

```text
current conversation
```

### Session

```text
current call
```

### Long-term

```text
previous calls
preferences
facts
```

Architecture:

```text
memory/
├── working_memory/
├── session_memory/
├── long_term/
├── retrieval/
└── storage/
```

---

# 23. Context Manager

This sits between memory, conversation and LLM.

```text
                ┌── Conversation
                │
Memory ────────▶│
                ├── Tools
                │
Knowledge ─────▶│
                │
Variables ─────▶│
                │
                ▼
          Context Manager
                │
                ▼
               LLM
```

Features:

* context assembly
* token budgeting
* history truncation
* summarization
* tool-result injection
* memory injection
* RAG injection
* dynamic variables
* system instructions
* agent-specific context

---

# 24. Dynamic Variables

Example:

```json
{
  "user_name": "Shiv",
  "company": "Entropik",
  "ticket_id": "T123"
}
```

Then:

```text
"Hello {{user_name}}"
```

Features:

* runtime variables
* static variables
* session variables
* environment variables
* tool-generated variables
* extracted variables
* variable overrides

ElevenAgents supports dynamic variables and per-conversation overrides. ([ElevenLabs][16])

---

# 25. Workflow Engine

This should sit **above** the agent runtime.

```text
Workflow
   │
   ├── Agent
   ├── Tool
   ├── Condition
   ├── Knowledge
   ├── Handoff
   ├── Transfer
   └── End
```

Example:

```text
START
  ↓
Greeting
  ↓
Identify intent
  ↓
┌──────────────┬──────────────┐
│ Billing      │ Technical    │
↓              ↓
Billing Agent  Support Agent
```

I'd make:

```text
orchestration/
├── workflow/
├── router/
├── handoff/
└── conditions/
```

---

# 26. Guardrail Engine

```text
User input
    ↓
Input Guardrail
    ↓
Agent
    ↓
Output Guardrail
    ↓
Tool Guardrail
    ↓
Response
```

Tool-specific guardrails are especially important:

```text
LLM wants:
delete_account()

        ↓

Permission / Guardrail

        ↓

BLOCK
```

---

# 27. Evaluation Engine

This should be a separate platform module.

```text
Agent
 ↓
Simulation
 ↓
Conversation
 ↓
Evaluator
 ↓
Score
```

Evaluate:

* task completion
* tool selection
* tool arguments
* hallucination
* policy compliance
* latency
* interruption behavior
* handoff accuracy
* RAG accuracy
* response quality

---

# 28. Observability

The entire system should emit traces.

```text
Call
 │
 ├── STT
 │
 ├── Turn Detection
 │
 ├── LLM
 │    ├── Tool Call
 │    │    └── HTTP
 │    └── Tool Result
 │
 └── TTS
```

Metrics:

```text
TTFT
TTFA
STT latency
LLM latency
TTS latency
tool latency
turn latency
interruption rate
tool failure rate
handoff rate
```

LiveKit's agent framework exposes events and built-in observability/traces through its infrastructure. ([LiveKit Docs][1])

---

# 29. Events / Event Bus

I would definitely make this a module.

```text
events/
├── agent_events.py
├── session_events.py
├── conversation_events.py
├── tool_events.py
├── transport_events.py
└── call_events.py
```

Example:

```text
SESSION_STARTED
USER_SPEECH_STARTED
USER_SPEECH_STOPPED
USER_TURN_COMMITTED

LLM_STARTED
LLM_TOKEN
LLM_COMPLETED

TOOL_CALLED
TOOL_STARTED
TOOL_COMPLETED
TOOL_FAILED

AGENT_SPEECH_STARTED
AGENT_SPEECH_STOPPED

INTERRUPTED

HANDOFF_STARTED
HANDOFF_COMPLETED

TRANSFER_STARTED
TRANSFER_COMPLETED

CALL_ENDED
```

---

# 30. Telephony / Call Control

For the voice-agent **platform layer**, these become separate modules:

```text
telephony/
├── provider/
├── numbers/
├── inbound/
├── outbound/
├── sip/
├── dtmf/
├── voicemail/
├── transfer/
├── recording/
└── call_control/
```

---

# 31. Provider Abstraction

This is extremely important for an **open-source** platform.

You don't want:

```text
Agent → ElevenLabs
```

You want:

```text
              ┌── ElevenLabs
              ├── Cartesia
Agent Runtime ├── Deepgram
              ├── OpenAI
              ├── Gemini
              └── custom
```

Same for:

```text
STT
TTS
LLM
VAD
Turn Detection
Transport
Telephony
Vector DB
```

LiveKit's entire framework is designed around this provider abstraction. ([LiveKit Docs][17])

---

# 32. So your actual DhwaniOS modules become

This is the version **I would put into your architecture document**:

```text
DhwaniOS
│
├── Agent Runtime
│   ├── Agent
│   ├── Session
│   ├── State
│   ├── Lifecycle
│   └── Context
│
├── Conversation Engine
│   ├── Turn Manager
│   ├── Turn Detection
│   ├── Interruption
│   ├── Conversation History
│   └── Context Management
│
├── Tool Engine
│   ├── Tool Registry
│   ├── Function Tools
│   ├── HTTP/Webhook Tools
│   ├── Client Tools
│   ├── System Tools
│   ├── MCP Tools
│   ├── Provider Tools
│   ├── Code Execution
│   ├── Tool Discovery
│   ├── Tool Executor
│   ├── Tool Permissions
│   ├── Tool Approval
│   ├── Tool Retry
│   ├── Tool Timeout
│   ├── Tool Cancellation
│   ├── Async Tools
│   └── Tool Result Processing
│
├── Knowledge Engine
│   ├── Ingestion
│   ├── Chunking
│   ├── Embedding
│   ├── Retrieval
│   ├── Reranking
│   └── Vector Store
│
├── Memory Engine
│   ├── Working Memory
│   ├── Session Memory
│   └── Long-term Memory
│
├── Agent Orchestration
│   ├── Workflow
│   ├── Router
│   ├── Agent Handoff
│   └── Human Transfer
│
├── Model Layer
│   ├── LLM
│   ├── STT
│   ├── TTS
│   ├── VAD
│   └── Turn Detection
│
├── Transport Layer
│   ├── WebRTC
│   ├── WebSocket
│   ├── SIP
│   └── Data/RPC
│
├── Telephony
│   ├── Phone Numbers
│   ├── Inbound Calls
│   ├── Outbound Calls
│   ├── DTMF
│   ├── IVR
│   ├── Voicemail
│   ├── Recording
│   └── Call Transfer
│
├── Safety
│   ├── Guardrails
│   ├── Permissions
│   ├── Tool Approval
│   └── Authentication
│
├── Evaluation
│   ├── Simulation
│   ├── Test Cases
│   ├── Evaluators
│   └── Scoring
│
└── Observability
    ├── Events
    ├── Logs
    ├── Metrics
    ├── Traces
    ├── Transcripts
    └── Analytics
```

## The key distinction for your design

I'd explicitly put this diagram in your document:

```text
                     ┌──────────────────────────┐
                     │      AGENT RUNTIME       │
                     │                          │
                     │  Session + State + LLM   │
                     │  Conversation + Context  │
                     └────────────┬─────────────┘
                                  │
                    ┌─────────────┴─────────────┐
                    │                           │
             ┌──────▼──────┐             ┌──────▼──────┐
             │ TOOL ENGINE │             │ KNOWLEDGE   │
             │             │             │   ENGINE    │
             └──────┬──────┘             └─────────────┘
                    │
       ┌────────────┼─────────────────────┐
       │            │          │          │
       ▼            ▼          ▼          ▼
   Function      Webhook     Client      MCP
    Tool          Tool        Tool       Tool
       │            │          │          │
       ▼            ▼          ▼          ▼
   Process       External    Browser    MCP Server
```

And **this is the part I would prioritize for your current implementation**:

### P0

```text
Agent Runtime
Conversation Engine
Tool Registry
Function Tools
HTTP/Webhook Tools
System Tools
Tool Executor
STT
LLM
TTS
VAD
Turn Detection
Interruption
```

### P1

```text
Client Tools
MCP Tools
Knowledge Engine
Memory
Agent Handoff
Workflow
Events
Observability
```

### P2

```text
Provider Tools
Dynamic Tool Discovery
Code Execution
Tool Approval
Guardrails
Evaluation
Telephony
SIP
Human Transfer
```

This gives you a **much better decomposition than simply creating `tools/` and putting everything inside it**. In particular, **Tool Registry → Tool Type → Tool Executor → Permission/Approval → Result Processing → Event/Tracing** should be treated as a real subsystem. LiveKit's current tool architecture and Vapi's current tool catalog make that especially clear. ([LiveKit Docs][2])

[1]: https://docs.livekit.io/agents/logic/sessions/ "Agent session | LiveKit Documentation"
[2]: https://docs.livekit.io/agents/logic/tools/definition/ "Function tools | LiveKit Documentation"
[3]: https://elevenlabs.io/docs/eleven-agents/customization/tools/webhook-tools "Webhook tools | ElevenLabs Documentation"
[4]: https://docs.vapi.ai/tools/custom-tools "Custom Tools | Vapi"
[5]: https://elevenlabs.io/docs/eleven-agents/customization/tools/client-tools "Client tools | ElevenLabs Documentation"
[6]: https://docs.livekit.io/agents/logic/tools/ "Tool definition and use | LiveKit Documentation"
[7]: https://elevenlabs.io/docs/eleven-agents/customization/tools/system-tools "System tools | ElevenLabs Documentation"
[8]: https://docs.vapi.ai/tools/default-tools "Default Tools | Vapi"
[9]: https://elevenlabs.io/docs/eleven-agents/customization/tools/mcp "Model Context Protocol | ElevenLabs Documentation"
[10]: https://docs.livekit.io/agents/logic/tools/mcp/ "Model Context Protocol (MCP) | LiveKit Documentation"
[11]: https://docs.vapi.ai/api-reference/tools/update "Update Tool | Vapi"
[12]: https://docs.livekit.io/agents/logic/tools/toolsets/ "Toolsets | LiveKit Documentation"
[13]: https://docs.livekit.io/agents/logic/agents-handoffs/ "Agents and handoffs | LiveKit Documentation"
[14]: https://elevenlabs.io/docs/eleven-agents/customization/tools/system-tools/agent-transfer "Agent transfer | ElevenLabs Documentation"
[15]: https://elevenlabs.io/docs/eleven-agents/customization/knowledge-base "Knowledge base | ElevenLabs Documentation"
[16]: https://elevenlabs.io/docs/eleven-agents/overview "ElevenAgents | ElevenLabs Documentation"
[17]: https://docs.livekit.io/agents/ "Introduction | LiveKit Documentation"