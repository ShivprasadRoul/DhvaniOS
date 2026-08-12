# DhwaniOS Agent Runtime — Engineering Modules

Engineering module specification. This document is written to be handed to another engineer, so each module defines:
what it is, why it exists, what responsibility it owns, its inputs/outputs, the interfaces/classes to define, its dependencies, and what is P0/P1/P2 and explicitly out of scope.

> **Companion doc:** [Feature Modules](feature_modules.md) — the full platform-wide capability map (Conversation/Turn Manager, all tool types including Provider/Code-Execution, Handoff + Human Transfer, Workflow, Guardrails, Evaluation, Telephony, Events, Provider Abstraction) with P0/P1/P2 priorities.
>
> **Research:** [Platform Research](platform_research.md) — cross-platform technical-primitive research across ElevenAgents, LiveKit, Vapi, Retell, Bland, Pipecat, Deepgram, and OpenAI Realtime-style architectures, including the ~18-subsystem taxonomy, comparison matrix, and P0–P3 priorities.

An engineer should be able to look at the spec and understand:

1. What module needs to exist
2. Why it exists
3. What responsibility it owns
4. What inputs/outputs it has
5. What interfaces/classes need to be defined
6. What other modules it depends on
7. What is P0/P1/P2
8. What is explicitly out of scope

---

## 1. Agent Runtime

**Purpose:**
Owns the lifecycle of an AI agent during a realtime conversation.

### Responsibilities

* Create and destroy agent sessions
* Maintain current agent state
* Connect conversation engine with model providers
* Coordinate STT → LLM → Tool → TTS
* Handle agent interruption
* Emit runtime events
* Handle runtime errors
* Coordinate agent handoffs

### Input

```text
Audio / Text / Events
```

### Output

```text
Audio / Text / Events
```

### Depends on

```text
Conversation Engine
Provider Layer
Tool Engine
Transport Layer
Observability
```

### Core interfaces

```python
class AgentRuntime:
    async def start_session(...)
    async def process_input(...)
    async def stop_session(...)
    async def handoff(...)
```

### Engineer should implement

```text
agent_runtime/
├── runtime.py
├── session.py
├── lifecycle.py
├── state.py
└── context.py
```

---

# 2. Tool System

**Purpose:**
Allows the LLM/agent to perform actions outside of language generation.

The Tool System should **not** be implemented as one giant executor. It consists of independent tool types sharing a common interface.

```text
                    Tool Registry
                         │
              ┌──────────┼───────────┐
              │          │           │
          Function     HTTP        MCP
              │          │           │
              ├──────────┼───────────┤
              │          │           │
           Client      System     Provider
              │          │           │
              └──────────┼───────────┘
                         ↓
                  Tool Executor
                         ↓
                 Result Processor
```

---

## 2.1 Common Tool Interface

Every tool should expose common metadata:

```python
class ToolDefinition:
    id: str
    name: str
    description: str
    input_schema: dict

    execution_type: ToolExecutionType

    timeout: float
    interruptible: bool
    requires_approval: bool
```

The important point is that **Function Tool, MCP Tool, Client Tool, etc. should all conform to this common abstraction**.

---

# 3. Function Tool

**Execution location:** Agent process.

```text
LLM
 ↓
Tool Call
 ↓
Function Executor
 ↓
Python Function
 ↓
Tool Result
 ↓
LLM
```

### Example

```python
@tool
async def get_customer(customer_id: str):
    ...
```

### Responsibilities

* Register function
* Generate JSON schema
* Validate arguments
* Execute function
* Handle exceptions
* Return structured result
* Emit tool events

### Module

```text
tools/
└── function/
    ├── decorator.py
    ├── registry.py
    ├── executor.py
    └── schema.py
```

---

# 4. HTTP / Webhook Tool

**Execution location:** External service.

```text
LLM
 ↓
DhwaniOS
 ↓
HTTP Tool Executor
 ↓
External API
 ↓
Response
 ↓
LLM
```

### Configuration

```yaml
name: create_ticket
method: POST
url: https://api.example.com/tickets

headers:
  Authorization: ...

body:
  title: "{{title}}"
  description: "{{description}}"

timeout: 10
retry: 2
```

### Must support

* GET
* POST
* PUT
* PATCH
* DELETE
* headers
* query parameters
* path parameters
* request body
* authentication
* timeout
* retry
* response validation

### Module

```text
tools/
└── http/
    ├── definition.py
    ├── executor.py
    ├── auth.py
    ├── retry.py
    └── response.py
```

---

# 5. Client Tool

**Execution location:** User's browser/mobile application.

```text
Agent
 ↓
Client Tool Call
 ↓
WebSocket / WebRTC / RPC
 ↓
Browser
 ↓
Execute
 ↓
Result
 ↓
Agent
```

### Example

```text
open_checkout()
show_notification()
navigate_to("/settings")
```

### Important

The backend **does not execute the function**.

It only sends:

```json
{
  "tool": "open_checkout",
  "arguments": {}
}
```

to the client.

### Module

```text
tools/
└── client/
    ├── definition.py
    ├── dispatcher.py
    └── result_handler.py
```

---

# 6. System Tools

**Execution location:** DhwaniOS runtime.

These tools control the conversation rather than perform business operations.

Examples:

```text
end_call
transfer_call
transfer_agent
skip_turn
change_language
send_dtmf
detect_voicemail
```

### Example

```text
LLM
 ↓
transfer_agent("billing_agent")
 ↓
Agent Runtime
 ↓
Handoff Manager
```

### Module

```text
tools/
└── system/
    ├── end_call.py
    ├── transfer.py
    ├── handoff.py
    ├── dtmf.py
    └── voicemail.py
```

---

# 7. MCP Tool

**Execution location:** External MCP server.

```text
DhwaniOS
   │
   ▼
MCP Client
   │
   ▼
MCP Server
   │
   ├── Jira
   ├── GitHub
   ├── Slack
   └── Database
```

### Responsibilities

* Connect to MCP server
* Discover tools
* Register tools
* Convert MCP schemas
* Execute MCP tools
* Handle authentication
* Handle connection failures
* Map MCP results to agent results

### Module

```text
tools/
└── mcp/
    ├── client.py
    ├── connection.py
    ├── discovery.py
    ├── adapter.py
    └── executor.py
```

---

# 8. Tool Executor

This is the **actual execution engine**.

It should not care whether the tool is Function, HTTP, MCP or Client.

```text
Tool Call
    ↓
Tool Registry
    ↓
Permission Check
    ↓
Argument Validation
    ↓
Tool Executor
    ↓
┌─────────────────────┐
│ Function            │
│ HTTP                │
│ MCP                 │
│ Client              │
│ System              │
└─────────────────────┘
    ↓
Result Validation
    ↓
Result Transformation
    ↓
LLM
```

### Responsibilities

* Resolve tool
* Validate arguments
* Check permissions
* Check approval
* Execute
* Timeout
* Retry
* Cancellation
* Error handling
* Result normalization
* Emit events
* Record metrics

### Module

```text
tools/
└── execution/
    ├── executor.py
    ├── validator.py
    ├── permissions.py
    ├── timeout.py
    ├── retry.py
    ├── cancellation.py
    └── result_processor.py
```

---

# 9. Tool Lifecycle

Every engineer should know exactly what happens.

```text
TOOL_DISCOVERED
       ↓
TOOL_REGISTERED
       ↓
TOOL_SELECTED
       ↓
TOOL_CALL_RECEIVED
       ↓
ARGUMENT_VALIDATED
       ↓
PERMISSION_CHECKED
       ↓
APPROVAL_REQUIRED?
       │
       ├── YES → WAITING_FOR_APPROVAL
       │
       └── NO
       ↓
TOOL_STARTED
       ↓
TOOL_EXECUTING
       ↓
       ┌───────────────┐
       │               │
   SUCCESS           ERROR
       │               │
       ↓               ↓
TOOL_COMPLETED     RETRY / FAILED
       │
       ↓
RESULT_PROCESSED
       ↓
LLM
```

**This level of detail is what makes the document actually useful to another engineer.**

---

# 10. Tool Execution Policies

Each tool should be configurable.

```python
ToolPolicy(
    timeout=10,
    max_retries=2,
    interruptible=True,
    requires_approval=False,
    allow_parallel=True,
)
```

For example:

### Read operation

```text
get_customer()

interruptible = true
approval = false
retry = true
```

### Financial mutation

```text
refund_customer()

interruptible = false
approval = true
retry = false
```

This distinction is particularly important because an interrupted voice conversation **doesn't necessarily mean an already-started external mutation should be cancelled**.

---

# 11. Agent Handoff

**Purpose:** Transfer the conversation from one AI agent to another.

```text
                    ┌── Sales Agent
                    │
Triage Agent ───────┼── Support Agent
                    │
                    └── Billing Agent
```

### Handoff must transfer

```text
conversation history
session ID
user variables
memory
current task
metadata
```

### But can change

```text
system prompt
LLM
voice
tools
knowledge base
guardrails
```

### Module

```text
orchestration/
└── handoff/
    ├── manager.py
    ├── router.py
    ├── context_transfer.py
    └── policies.py
```

---

# 12. Knowledge Engine

Don't just write "RAG".

Define its responsibilities.

```text
Document
 ↓
Parser
 ↓
Chunker
 ↓
Embedding
 ↓
Vector Store
 ↓
Retriever
 ↓
Reranker
 ↓
Context
 ↓
LLM
```

### Modules

```text
knowledge/
├── ingestion/
├── parsing/
├── chunking/
├── embedding/
├── retrieval/
├── reranking/
└── stores/
```

---

# 13. Conversation Engine

```text
conversation/
├── turn/
│   ├── detector.py
│   └── manager.py
│
├── interruption/
│   ├── detector.py
│   └── handler.py
│
├── context/
│   ├── manager.py
│   ├── truncation.py
│   └── summarization.py
│
└── history/
    └── manager.py
```

### Responsibility

It decides:

> **Who is currently speaking, whether the turn is complete, what context belongs to the next model call, and what happens when someone interrupts.**

---

# 14. Module Dependencies

For example:

```text
Agent Runtime
      │
      ├───────────────┐
      ▼               ▼
Conversation       Tool Engine
      │               │
      ▼               ▼
Turn Manager      Tool Executor
      │               │
      └───────┬───────┘
              ▼
             LLM
              │
              ▼
             TTS
```

And:

```text
Tool Engine
    │
    ├── Function Tool
    ├── HTTP Tool
    ├── Client Tool
    ├── System Tool
    ├── MCP Tool
    └── Provider Tool
```

---

# 15. Agent Orchestration Decomposition

Instead of having:

```text
Agent Orchestration
Adapter
STT Adapter
TTS Adapter
```

as broad boxes, make **Agent Orchestration itself decomposable**:

```text
Agent Orchestration
│
├── Agent Runtime
├── Session Manager
├── Conversation Manager
├── Turn Manager
├── Context Manager
├── Tool Engine
│   ├── Registry
│   ├── Function Tools
│   ├── HTTP Tools
│   ├── Client Tools
│   ├── System Tools
│   ├── MCP Tools
│   └── Provider Tools
│
├── Tool Execution
│   ├── Validation
│   ├── Permission
│   ├── Approval
│   ├── Retry
│   ├── Timeout
│   ├── Cancellation
│   └── Result Processing
│
├── Knowledge Engine
├── Memory Engine
├── Handoff Manager
├── Workflow Engine
├── Guardrail Engine
└── Event Manager
```

That is the level at which **another backend engineer can pick up the document, understand ownership boundaries, create tickets, and start implementing modules without having to reverse-engineer what was meant by "tool support."**

For DhwaniOS specifically, keep **Agent Runtime, Tool Engine, Provider Adapters, Transport, and Control Plane as separate architectural boundaries**. That prevents the project from becoming tightly coupled to ElevenLabs/LiveKit/Vapi concepts as their capabilities get implemented.