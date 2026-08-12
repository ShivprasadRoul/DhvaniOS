# DhwaniOS — Cross-Platform Feature Research (2026)

Deep pass across the current (2026) documentation for the major voice-agent platforms/frameworks, focused on **technical primitives** rather than marketing features. This is research for DhwaniOS: *"If we were building our own open-source ElevenLabs/LiveKit/Vapi-style voice-agent platform, what are all the tiny capabilities we need to think about?"*

Platforms researched:

* ElevenLabs / ElevenAgents
* LiveKit / LiveKit Agents
* Vapi
* Retell AI
* Bland AI
* Pipecat
* Deepgram Voice Agent
* OpenAI Realtime-style architecture

The important finding is that these aren't all competing at exactly the same layer.

---

# 1. First: the architecture layers are different

This is probably the most important thing for DhwaniOS.

| Layer                             | Examples                          | What they primarily provide                |
| --------------------------------- | --------------------------------- | ------------------------------------------ |
| **Media/Realtime infrastructure** | LiveKit                           | WebRTC, SIP, rooms, media, transport       |
| **Agent framework**               | LiveKit Agents, Pipecat           | Agent loop/orchestration                   |
| **Voice-agent platform**          | ElevenAgents, Vapi, Retell, Bland | Agent + telephony + tools + KB + analytics |
| **Voice API**                     | Deepgram Voice Agent              | STT + LLM + TTS conversation loop          |
| **Realtime model**                | OpenAI Realtime, Gemini Live      | Audio-in/audio-out model                   |
| **Speech providers**              | ElevenLabs, Deepgram, Cartesia    | STT/TTS                                    |
| **Application**                   | Your DhwaniOS agent               | Business logic                             |

LiveKit explicitly positions Agents as a framework where Python/Node programs join realtime rooms and connect arbitrary AI providers, while LiveKit Cloud supplies deployment/observability/inference infrastructure. ([LiveKit Docs][1])

ElevenAgents instead packages **STT + LLM + TTS + turn-taking + interruption + knowledge + tools** into a higher-level agent platform. ([ElevenLabs][2])

So DhwaniOS shouldn't simply copy "ElevenLabs".

It should probably have a **layered architecture**.

---

# 2. The complete feature taxonomy

After breaking the products down, I would divide the feature space into roughly **18 technical subsystems**:

```text
DhwaniOS
│
├── 01. Realtime Transport
├── 02. Audio Input
├── 03. Audio Output
├── 04. STT / ASR
├── 05. VAD
├── 06. Turn Detection
├── 07. Interruption / Barge-in
├── 08. LLM / Reasoning
├── 09. Agent State
├── 10. Tool Execution
├── 11. Knowledge / RAG
├── 12. Agent Orchestration
├── 13. Telephony
├── 14. Conversation Control
├── 15. Safety / Guardrails
├── 16. Observability
├── 17. Evaluation / Testing
└── 18. Deployment / Operations
```

Now let's go **very granular**.

---

# 3. Realtime transport

This is where LiveKit is substantially different from Vapi/ElevenLabs.

### Transport primitives

* WebRTC
* WebSocket
* SIP
* RTP
* phone network
* browser microphone
* browser speaker
* mobile audio
* realtime data channels
* audio tracks
* video tracks
* screen sharing
* text messages
* connection lifecycle
* reconnect
* network degradation handling
* ICE/STUN/TURN
* participant identity
* room/session identity
* media permissions
* mute/unmute
* track publish
* track subscribe

LiveKit agents are actual realtime participants in rooms and communicate with clients through LiveKit WebRTC. LiveKit also provides telephony/SIP integration. ([LiveKit Docs][1])

### DhwaniOS implication

You should probably abstract:

```text
Transport
   ├── WebRTCTransport
   ├── WebSocketTransport
   ├── SIPTransport
   └── Future:
       ├── TwilioTransport
       └── MobileTransport
```

Don't let your agent logic know whether audio came from WebRTC or SIP.

---

# 4. Audio input

This is much more than "receive PCM".

Atomic capabilities:

* PCM input
* sample-rate conversion
* mono/stereo handling
* audio buffering
* chunking
* jitter handling
* silence detection
* microphone mute
* input gain
* automatic gain control
* echo cancellation
* noise suppression
* background-noise removal
* audio normalization
* audio format conversion
* input stream interruption
* audio timestamps

LiveKit specifically exposes audio preprocessing such as noise cancellation and AGC before turn detection/STT. ([LiveKit Docs][3])

Pipecat similarly has transport-level audio/video input processing, VAD, turn analysis, filtering and interruption handling. ([Pipecat API Reference][4])

---

# 5. VAD

VAD = **Voice Activity Detection**.

You need to think about:

```text
speech_started
speech_ended
silence_started
silence_duration
```

But technically you also need:

* VAD threshold
* minimum speech duration
* minimum silence duration
* pre-speech padding
* post-speech padding
* false-positive detection
* false-negative detection
* noise sensitivity
* dynamic threshold
* provider VAD
* local VAD
* server VAD

LiveKit supports VAD alongside different turn-detection strategies. ([LiveKit Docs][5])

---

# 6. Turn detection

This is one of the **most important systems in a voice agent**.

The agent needs to answer:

> "Has the human actually finished speaking?"

Possible strategies:

### A. Silence-based

```text
User stops speaking
↓
wait 700ms
↓
submit turn
```

### B. STT endpointing

STT provider tells you:

```text
is_final = true
```

### C. Semantic turn detection

Model understands:

> "Well... I think maybe..."

and determines whether the person has actually finished.

### D. Manual

```python
session.commit_user_turn()
```

### E. Realtime-model detection

OpenAI/Gemini realtime models can perform their own server-side turn detection.

LiveKit currently supports all of these approaches. ([LiveKit Docs][5])

### Tiny configuration features

* min endpointing delay
* max endpointing delay
* dynamic endpointing
* turn eagerness
* VAD-only
* STT endpointing
* semantic turn detector
* manual turn
* push-to-talk
* turn timeout
* user idle timeout
* silence timeout

---

# 7. Interruption / Barge-in

This is another major subsystem.

Imagine:

```text
AI: "So basically what you need to do is—"

User: "Wait!"

AI: STOP
```

You need:

* interruption detection
* interruption threshold
* interruption enable/disable
* adaptive interruption
* VAD interruption
* backchannel detection
* false interruption detection
* resume after false interruption
* truncate generated audio
* truncate conversation history
* cancel pending TTS
* cancel pending LLM
* cancel tool execution where possible
* preserve already-spoken content
* resume speech after interruption

LiveKit's interruption implementation actually truncates conversation history to what the user heard and supports adaptive interruption handling to distinguish genuine interruptions from "uh-huh", "okay", etc. ([LiveKit Docs][5])

Pipecat exposes explicit interruption frames and even cancellation of function calls when interruption occurs. ([Pipecat][6])

This should absolutely be a **first-class DhwaniOS subsystem**, not buried inside the LLM adapter.

---

# 8. Preemptive generation

This is a more advanced optimization.

Instead of:

```text
user stops
 ↓
detect turn
 ↓
LLM
 ↓
TTS
```

you can do:

```text
user probably finished
       ↓
start LLM early
       ↓
turn confirmed
       ↓
continue
```

And potentially:

```text
LLM starts
 ↓
TTS starts
 ↓
user still speaking
 ↓
cancel everything
```

LiveKit explicitly supports preemptive LLM/TTS generation. ([LiveKit Docs][3])

This is a **later DhwaniOS optimization**, but the architecture should leave room for it.

---

# 9. STT subsystem

STT adapters need more than:

```python
transcribe(audio)
```

You want:

### Provider abstraction

```text
Deepgram
AssemblyAI
Google
Azure
Whisper
ElevenLabs
self-hosted Whisper
```

### Features

* streaming STT
* batch STT
* partial transcript
* final transcript
* word timestamps
* confidence
* language detection
* multilingual
* code switching
* custom vocabulary
* keyterms
* pronunciation
* punctuation
* diarization
* endpointing
* noise handling
* fallback STT
* provider failover

Deepgram's Voice Agent supports Flux for conversational low-latency STT and Nova for broader transcription capabilities including formatting, language detection, multilingual code switching and custom keyterms. ([Deepgram Docs][7])

Vapi exposes configuration for confidence thresholds, partial transcripts, end-of-turn confidence, silence thresholds, keyterms, language and fallback transcribers. ([Vapi][8])

---

# 10. LLM subsystem

Your LLM adapter should support:

```text
OpenAI
Anthropic
Gemini
Groq
OpenRouter
self-hosted
custom endpoint
Realtime model
```

Atomic capabilities:

* system prompt
* user messages
* assistant messages
* conversation history
* streaming tokens
* structured output
* JSON schema
* tool calling
* parallel tool calls
* tool result injection
* temperature
* top_p
* max tokens
* reasoning configuration
* model fallback
* context truncation
* context summarization
* prompt caching
* model routing

LiveKit intentionally abstracts LLM providers so agents can work with many providers. ([LiveKit Docs][1])

---

# 11. Agent state

This is often overlooked.

You need several different kinds of state.

### Session state

```text
session_id
user_id
agent_id
room_id
call_id
```

### Conversation state

```text
messages
current_turn
current_agent
pending_tool
```

### Runtime state

```text
is_speaking
is_user_speaking
current_generation
interrupted
```

### Business state

```text
customer_name
order_id
appointment_time
```

### Long-term memory

```text
previous_calls
user_preferences
previous_tasks
```

### State transitions

```text
IDLE
 ↓
LISTENING
 ↓
THINKING
 ↓
SPEAKING
 ↓
INTERRUPTED
 ↓
LISTENING
```

I would explicitly implement an `AgentStateMachine` in DhwaniOS.

---

# 12. Tool system

This is one of the largest feature areas.

Basic tool:

```text
LLM
 ↓
tool_call
 ↓
backend
 ↓
tool_result
 ↓
LLM
```

But production systems need much more.

### Tool categories

**Function tools**

```text
get_order()
book_appointment()
search_customer()
```

**HTTP tools**

```text
POST https://api.example.com
```

**Webhook tools**

**Client tools**

```text
agent → frontend
```

**MCP tools**

```text
agent → MCP server
```

**Code execution**

```text
agent → sandbox
```

**System tools**

```text
end_call
transfer
DTMF
```

ElevenAgents currently has webhook/API tools, client tools, MCP integration and system tools. ([ElevenLabs][9])

Retell supports prebuilt functions, custom functions and a sandboxed code tool. ([Retell AI][10])

LiveKit lets developers define function tools, invoke HTTP APIs, use runtime context, add tools dynamically and track tool execution. ([LiveKit Docs][11])

---

# 13. Tool execution needs its own engine

This should not just be:

```python
await function(**args)
```

You need:

### Validation

```text
JSON schema
required fields
types
enum
```

### Lifecycle

```text
TOOL_REQUESTED
TOOL_STARTED
TOOL_RUNNING
TOOL_COMPLETED
TOOL_FAILED
TOOL_CANCELLED
```

### Timeouts

```text
timeout = 5 sec
```

### Retry

```text
retry_count = 2
```

### Cancellation

Especially if user interrupts.

### Error handling

```text
tool failure
 ↓
LLM gets structured error
 ↓
agent decides what to do
```

### Tool permissions

```text
agent A:
  read_customer ✓
  delete_customer ✗
```

### Tool concurrency

```text
get_customer()
get_orders()
get_balance()

run concurrently
```

### Tool result transformation

```text
raw API response
 ↓
schema
 ↓
LLM-friendly result
```

This is a **core DhwaniOS differentiator opportunity**.

---

# 14. Knowledge / RAG

All major platforms now have some form of knowledge grounding.

### Basic KB

```text
upload PDF
 ↓
chunk
 ↓
embed
 ↓
vector DB
 ↓
retrieve
 ↓
LLM
```

But atomic capabilities include:

* file upload
* URL ingestion
* website crawling
* text ingestion
* PDF
* DOCX
* TXT
* CSV
* metadata
* chunking
* embedding
* vector storage
* similarity search
* hybrid search
* retrieval threshold
* top-k
* reranking
* citations
* source metadata
* knowledge base versioning
* knowledge base sharing
* custom retrieval
* custom vector DB

Vapi supports both built-in knowledge bases and custom knowledge-base servers, where your own retrieval infrastructure can return documents to the agent. ([Vapi][12])

ElevenAgents exposes RAG configuration including maximum vector distance and maximum retrieved chunks. ([ElevenLabs][13])

Retell supports webpages, PDFs, TXT, DOCX and custom text, with knowledge bases reusable across agents. ([Retell AI][14])

---

# 15. RAG should actually be an adapter

For DhwaniOS I'd make:

```text
KnowledgeProvider
       │
       ├── LocalVectorStore
       ├── PgVector
       ├── Qdrant
       ├── Pinecone
       ├── Elasticsearch
       └── CustomRetriever
```

Then:

```python
class KnowledgeProvider:
    async def search(
        self,
        query: str,
        top_k: int,
        filters: dict | None
    ) -> list[Document]:
        ...
```

This means DhwaniOS isn't tied to one vector DB.

---

# 16. Multi-agent orchestration

This is becoming a major feature.

Example:

```text
                    ┌── Sales Agent
User
  ↓
Router Agent ───────┼── Support Agent
                    │
                    └── Billing Agent
```

Features:

* agent handoff
* agent transfer
* routing
* specialist agents
* shared context
* context summarization
* agent-to-agent tool calls
* transfer conditions
* transfer target selection
* transfer destination
* preserve transcript
* preserve variables
* agent-specific tools
* agent-specific knowledge
* agent-specific voice
* agent-specific prompt

LiveKit explicitly supports multi-agent handoff. ([LiveKit Docs][1])

Vapi has **Squads**, where assistants can collaborate and preserve context across transfers. ([Vapi][15])

Retell has agent transfer/agent swap, allowing one agent to transfer to a specialist without a traditional phone transfer. ([Retell AI][16])

ElevenAgents has agent-transfer system tools and workflow-aware transfers. ([ElevenLabs][17])

---

# 17. Conversation workflow engine

This is another big category.

You can have:

```text
Start
 ↓
Greeting
 ↓
Collect name
 ↓
Collect issue
 ↓
Check account
 ↓
 ┌───────────────┐
 │               │
Success         Failure
 │               │
 ↓               ↓
Resolve         Human
```

Atomic workflow primitives:

* node
* edge
* conditional edge
* LLM condition
* deterministic condition
* variable extraction
* state assignment
* tool node
* prompt node
* transfer node
* end node
* webhook node
* knowledge node
* loop
* retry
* timeout
* fallback node
* entry node
* exit node
* node-level prompt
* node-level tools
* node-level knowledge
* node-level voice
* node-level model

ElevenAgents has workflow nodes/edges and can override agent configuration at nodes. ([ElevenLabs][13])

Retell has conversation-flow agents based on nodes and edges. ([Project44][18])

Vapi had a visual Workflow system, but its documentation currently says **Workflows are being retired on August 18, 2026**, with migration toward Assistants/Squads. ([Vapi][19])

That's actually useful research for DhwaniOS:

> Don't make the visual workflow builder the fundamental architecture.

Make the **agent runtime fundamental**, with workflows as one orchestration mode.

---

# 18. Dynamic variables

Production agents need runtime context.

Example:

```json
{
  "user_name": "Shiv",
  "company": "Entropik",
  "plan": "enterprise",
  "ticket_id": "1234"
}
```

Then:

```text
Hello {{user_name}}
```

Features:

* runtime variables
* environment variables
* conversation variables
* tool-result variables
* extracted variables
* default values
* variable sanitization
* type preservation
* variable overrides
* per-call overrides

ElevenLabs supports dynamic variables and environment-specific values for tools, auth, WebSocket/WebRTC and telephony. ([ElevenLabs][20])

Bland similarly supports `request_data` and metadata that can be exposed to prompts/tools. ([Bland][21])

---

# 19. Structured data extraction

This deserves its own subsystem.

During a conversation:

```text
User:
"I need an appointment next Tuesday at 3 PM."

Agent
 ↓

{
  "appointment_date": "...",
  "appointment_time": "15:00"
}
```

Capabilities:

* schema-defined extraction
* string
* number
* boolean
* enum
* arrays
* nested objects
* confidence
* required fields
* extraction timing
* post-call extraction
* citation/source
* validation

ElevenLabs has platform-level data collection and evaluation configuration. ([ElevenLabs][13])

Bland exposes variable extraction and citation information in call logs. ([Bland][22])

---

# 20. Telephony

This is an enormous feature surface.

### Phone numbers

* buy number
* import number
* release number
* assign number
* number → agent
* number → workflow
* inbound number
* outbound caller ID

### Calls

* inbound
* outbound
* scheduled outbound
* call status
* ringing
* answered
* busy
* failed
* voicemail
* hangup
* max duration

### SIP

* SIP trunk
* inbound trunk
* outbound trunk
* SIP URI
* SIP headers
* SIP authentication
* codec
* transfer
* REFER
* DTMF

### IVR

* DTMF input
* DTMF output
* keypad navigation
* extension dialing
* pre-call DTMF
* IVR detection

LiveKit provides APIs for SIP trunks, dispatch rules, SIP participants and transferring SIP participants. ([LiveKit Docs][23])

ElevenAgents currently supports Twilio, SIP trunking and Exotel telephony, with workflow-aware phone transfers. ([ElevenLabs][24])

---

# 21. Human handoff

There are actually multiple types.

### AI → human phone

```text
AI
 ↓
human phone
```

### AI → SIP endpoint

```text
AI
 ↓
SIP
```

### AI → another AI

```text
Agent A
 ↓
Agent B
```

### AI → human with context

```text
AI
 ↓
human

"Customer wants to cancel order #123 because..."
```

### Warm transfer

Human is connected while AI remains involved.

### Cold transfer

AI simply transfers.

Retell explicitly supports warm transfers and passing conversation context. ([Retell AI][14])

---

# 22. Voicemail

Don't underestimate this.

Capabilities:

* voicemail detection
* answering machine detection
* leave voicemail
* custom voicemail message
* detect IVR
* retry
* SMS after voicemail
* classify human vs voicemail

LiveKit supports answering-machine detection. ([LiveKit Docs][25])

ElevenAgents has voicemail detection as a system tool. ([ElevenLabs][17])

---

# 23. DTMF

Two directions:

### User → agent

```text
1
2
#
*
```

### Agent → phone system

```text
Agent → "1234#"
```

Features:

* detect keypad input
* send keypad tones
* DTMF sequence
* pause/wait
* IVR navigation
* extension
* PIN entry

LiveKit provides DTMF sending and SIP APIs. ([LiveKit Docs][26])

---

# 24. Conversation audio

You need:

* recording
* full call recording
* user audio
* agent audio
* mixed audio
* stereo/multichannel
* timestamps
* audio storage
* recording URL
* playback
* download
* retention
* deletion
* redaction

ElevenLabs post-call webhooks can deliver transcript/analysis metadata and audio. ([ElevenLabs][27])

Bland call logs provide recordings, transcripts, variables and detailed decision data. ([Bland][22])

---

# 25. Realtime events

A serious platform needs an event protocol.

Something like:

```text
session.created

user.speech.started
user.speech.partial
user.speech.final
user.speech.stopped

agent.thinking.started
agent.thinking.delta
agent.thinking.completed

agent.speech.started
agent.speech.delta
agent.speech.completed

tool.called
tool.started
tool.completed
tool.failed

agent.interrupted

agent.handoff.started
agent.handoff.completed

call.started
call.ringing
call.connected
call.ended

error
```

Vapi exposes a very extensive event model including transcripts, speech updates, model outputs, tool calls, user interruptions, transfers, status changes and end-of-call reports. ([Vapi][28])

Deepgram similarly exposes events such as conversation text, user speech, agent thinking, acknowledgements, agent audio and function calls. ([Deepgram Docs][29])

---

# 26. Client SDK

You need SDKs eventually.

### JavaScript

```javascript
agent.connect()
agent.disconnect()
agent.sendMessage()
agent.interrupt()
agent.on(...)
```

### React

```jsx
<VoiceAgent />
```

### Python

For backend/server agents.

### Mobile

Eventually:

```text
iOS
Android
React Native
```

LiveKit has client SDKs around its realtime infrastructure, while Pipecat's ecosystem includes JS/React/React Native/iOS/Android/C++ clients. ([LiveKit Docs][1])

---

# 27. Chat/text mode

A modern agent shouldn't necessarily be voice-only.

You can support:

```text
Voice
Text
Video
Screen share
```

LiveKit explicitly supports voice, video and text agents. ([LiveKit Docs][1])

Vapi also exposes web voice/chat and session infrastructure. ([Vapi][15])

Retell now positions its platform across voice, SMS and chat. ([Retell AI][14])

For DhwaniOS:

```text
Agent Runtime
     │
     ├── Voice
     ├── Text
     ├── Video
     └── Multimodal
```

---

# 28. Vision / multimodality

This is where LiveKit has an architectural advantage.

An agent can receive:

```text
audio
video
image
screen share
text
```

and reason across them.

Examples:

```text
User:
"What's wrong with this?"

[shares screen]

Agent:
"The error on line 42..."
```

LiveKit explicitly supports multimodal agents processing audio, video, text and vision. ([LiveKit Docs][1])

Pipecat also positions itself as a multimodal audio/video AI pipeline framework. ([GitHub][30])

---

# 29. Background noise / audio intelligence

Tiny features:

* noise cancellation
* AGC
* echo cancellation
* background sound
* office ambience
* cafe ambience
* restaurant ambience
* silence suppression
* audio ducking
* speaker separation

Bland exposes background tracks, noise cancellation and interruption controls. ([Bland][21])

---

# 30. Voice / TTS subsystem

A proper TTS abstraction should support:

```text
ElevenLabs
Cartesia
Deepgram
OpenAI
Azure
Google
custom
```

Features:

* streaming TTS
* voice selection
* voice ID
* voice cloning
* voice design
* multilingual voice
* pronunciation
* SSML
* speaking rate
* pitch
* emotion
* style
* audio format
* sample rate
* latency mode
* word alignment
* audio cancellation
* fallback voice
* multi-voice agent

ElevenAgents supports voice selection, 5k+ professional voices, multi-voice conversations, voice design and 31+ languages according to its current build docs. ([ElevenLabs][9])

---

# 31. Pronunciation control

Very small but extremely useful.

Example:

```text
"Entropik"

should be pronounced:

"En-tro-pik"
```

You want:

```json
{
  "term": "DhwaniOS",
  "pronunciation": "dhwaa-nee-oh-es"
}
```

Bland exposes pronunciation guides for names, acronyms and domain terminology. ([Bland][21])

---

# 32. Language handling

Capabilities:

* fixed language
* language auto-detection
* language switching
* multilingual STT
* multilingual TTS
* code switching
* per-agent language
* per-conversation language
* language-specific voice
* fallback language

ElevenAgents has a dedicated language-detection system tool that can switch the agent's language during a conversation. ([ElevenLabs][17])

Vapi also exposes language-change events. ([Vapi][28])

---

# 33. Security

This is becoming a serious differentiator.

You need:

### Authentication

* API key
* JWT
* signed URL
* temporary token
* OAuth
* custom auth
* client authentication

### Authorization

* agent-level permissions
* tool permissions
* workspace permissions
* environment permissions
* tenant isolation

### Secret management

* API keys
* tool credentials
* environment variables
* encrypted headers
* OAuth credentials

### Privacy

* zero retention
* audio retention
* transcript retention
* deletion
* PII redaction
* conversation redaction

ElevenLabs supports environment-specific credentials and authentication, plus zero-retention/privacy controls. ([ElevenLabs][20])

---

# 34. Guardrails

This deserves its own engine.

### Input guardrails

```text
User input
 ↓
prompt injection?
 ↓
malicious?
```

### Output guardrails

```text
LLM response
 ↓
policy violation?
 ↓
block / retry / transfer
```

### Business rules

```text
Never issue refund without tool confirmation.
```

### Actions

```text
ALLOW
BLOCK
RETRY
TRANSFER
END CALL
```

ElevenAgents' current Guardrails 2.0 has:

* Focus guardrail
* Manipulation guardrail
* Content guardrails
* custom guardrails
* streaming execution
* blocking execution
* retry
* end-call action
* response validation
* input validation. ([ElevenLabs][31])

Bland also exposes custom guardrails that can end calls, transfer, or move to workflow nodes. ([Bland][21])

---

# 35. Observability

This is **mandatory** for production.

You need:

### Logs

```text
session logs
agent logs
tool logs
error logs
transport logs
```

### Metrics

```text
TTFT
TTFA
TTLA
turn latency
STT latency
LLM latency
TTS latency
tool latency
```

### Audio metrics

```text
silence
background noise
interruptions
speech overlap
```

### Business metrics

```text
resolution rate
transfer rate
completion rate
```

### Traces

```text
Call
 ├── STT
 ├── turn detection
 ├── LLM
 │    └── tool
 └── TTS
```

LiveKit Cloud includes observability with transcripts and traces. ([LiveKit Docs][1])

Vapi exposes monitoring controls and observability configuration. ([Vapi][8])

Bland's call logs go extremely deep, exposing per-turn decisions, routing, variables, webhook calls, tool calls, latency, sentiment, interruptions, noise and more. ([Bland][22])

---

# 36. Conversation analytics

After the call:

```text
Transcript
 ↓
Analyzer
 ↓
Summary
 ↓
Structured output
 ↓
Metrics
```

Possible outputs:

* summary
* sentiment
* intent
* outcome
* resolution
* customer satisfaction
* escalation
* objections
* extracted fields
* action items
* compliance violations
* tool usage
* agent quality
* transcription quality
* latency
* interruption rate

ElevenLabs' post-call transcription webhook includes transcript, analysis, metadata and evaluation information. ([ElevenLabs][27])

Bland provides per-call quality metrics covering agent quality, transcription quality, response time, silence, background noise, sentiment, engagement, repetition, interruptions and word count. ([Bland][22])

---

# 37. Evaluation

This is a **huge opportunity** for DhwaniOS.

You want:

```text
Agent
 ↓
Test suite
 ↓
100 simulated conversations
 ↓
Evaluation
 ↓
Score
```

Test cases:

```text
Happy path
Edge case
Tool failure
User interruption
Prompt injection
Wrong information
Escalation
Long conversation
```

Metrics:

```text
Task completion
Tool accuracy
Response quality
Hallucination
Latency
Safety
```

ElevenAgents has evaluation criteria and attached tests at agent/version/workflow level. ([ElevenLabs][13])

Retell provides simulation testing for validating agents with simulated conversations at scale. ([Retell AI][32])

---

# 38. Versioning

This is another enterprise-grade feature.

You need:

```text
Agent v1
Agent v2
Agent v3
```

with:

* draft
* staging
* production
* branch
* commit
* rollback
* version comparison
* version-specific prompt
* version-specific tools
* version-specific KB
* version-specific voice
* version-specific model
* version-specific workflow

ElevenLabs has explicit agent branches/versioning where conversation config, tools, KB, evaluation, data collection, workflows and other settings can differ by version/branch. ([ElevenLabs][33])

---

# 39. Environments

You eventually want:

```text
development
staging
production
```

And:

```text
agent_id same
different:

API credentials
tool URLs
KB
phone numbers
environment variables
```

ElevenLabs explicitly supports environment-specific configuration for WebSocket, WebRTC, React and telephony. ([ElevenLabs][20])

For DhwaniOS this should be designed from day one.

---

# 40. Webhooks

Atomic webhook events:

```text
call.created
call.started
call.connected
call.ended

transcript.partial
transcript.final

tool.started
tool.completed
tool.failed

agent.started
agent.handoff

transfer.started
transfer.completed

error
```

Vapi has an especially broad server-event model, including assistant requests, tool calls, knowledge-base requests, status updates, transcript events, speech events, transfers and end-of-call reports. ([Vapi][28])

ElevenLabs supports post-call transcription, audio and call-initiation-failure webhooks. ([ElevenLabs][27])

---

# 41. Live call control

Production systems need to control an existing call.

Examples:

```text
pause agent
resume agent
say something
interrupt
change prompt
change voice
transfer
hang up
inject context
```

Deepgram, for example, supports injecting an agent message during an active conversation with configurable behavior such as queueing or interruption. ([Deepgram Docs][34])

Vapi has live call control/server events as part of its architecture. ([Vapi][28])

This is extremely useful for operator dashboards.

---

# 42. Human monitoring

Imagine a supervisor dashboard:

```text
ACTIVE CALLS

Call #123
────────────────
Customer: John
Agent: Support
Duration: 04:32

🎧 Listen
💬 Transcript
⏸ Pause
📝 Inject message
↗ Transfer
☎ Hang up
```

Vapi has live listening/control configuration, while Bland provides active-call monitoring and live transcript views. ([Vapi][8])

---

# 43. Retry/fallback architecture

Every component can fail.

```text
STT
 ↓
Deepgram fails
 ↓
AssemblyAI
```

Likewise:

```text
LLM
 ↓
OpenAI failure
 ↓
Gemini
```

And:

```text
TTS
 ↓
ElevenLabs failure
 ↓
Cartesia
```

Need:

* provider priority
* timeout
* retry
* exponential backoff
* circuit breaker
* fallback provider
* fallback model
* fallback voice
* degraded mode

---

# 44. Cost control

Production platform needs:

```text
max call duration
max tokens
max tool execution
max concurrent calls
daily limit
workspace quota
agent quota
```

ElevenLabs exposes call limits and concurrency/daily limits. ([ElevenLabs][33])

Vapi exposes maximum call duration and concurrency tracking. ([Vapi][8])

---

# 45. Billing/usage metering

You eventually need:

```text
minutes
STT seconds
TTS characters
LLM tokens
tool invocations
storage
recordings
phone numbers
SIP
```

and:

```text
tenant
   ↓
agent
   ↓
call
   ↓
usage
```

This becomes critical for a multi-tenant open-source platform.

---

# 46. Multi-tenancy

For DhwaniOS:

```text
Organization
    │
    ├── Workspace
    │
    ├── Users
    │
    ├── Agents
    │
    ├── Tools
    │
    ├── Knowledge Bases
    │
    ├── Phone Numbers
    │
    └── Calls
```

Need:

* tenant isolation
* RBAC
* API keys
* quotas
* usage
* billing
* resource ownership
* audit logs

---

# 47. The atomic comparison

Here's the useful high-level matrix.

Legend:

* **●** strong/native
* **◐** supported through integrations/configuration
* **—** not a core focus

| Capability              | ElevenAgents | LiveKit Agents | Vapi | Retell | Bland | Pipecat |
| ----------------------- | :----------: | :------------: | :--: | :----: | :---: | :-----: |
| Voice pipeline          |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| STT abstraction         |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| TTS abstraction         |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| LLM abstraction         |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| WebRTC                  |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| WebSocket               |       ●      |        ●       |   ◐  |    ◐   |   ◐   |    ●    |
| SIP                     |       ●      |        ●       |   ●  |    ●   |   ●   |    ◐    |
| Telephony               |       ●      |        ●       |   ●  |    ●   |   ●   |    ◐    |
| VAD                     |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| Semantic turn detection |       ●      |        ●       |   ◐  |    ●   |   ●   |    ◐    |
| Adaptive interruption   |       ●      |        ●       |   ◐  |    ●   |   ◐   |    ●    |
| Preemptive generation   |       ◐      |        ●       |   ◐  |    ◐   |   ◐   |    ●    |
| Tool calling            |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| MCP                     |       ●      |        ◐       |   ◐  |    ◐   |   ◐   |    ◐    |
| Custom tools            |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| Code execution          |       ◐      |        ◐       |   ◐  |    ●   |   ◐   |    ●    |
| Knowledge base          |       ●      |        ◐       |   ●  |    ●   |   ●   |    ◐    |
| Custom RAG              |       ◐      |        ●       |   ●  |    ◐   |   ◐   |    ●    |
| Agent handoff           |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| Workflow engine         |       ●      |        ◐       |  ●*  |    ●   |   ●   |    ●    |
| Dynamic variables       |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| Structured extraction   |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| Human transfer          |       ●      |        ●       |   ●  |    ●   |   ●   |    ◐    |
| DTMF                    |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| Voicemail detection     |       ●      |        ●       |   ●  |    ●   |   ●   |    ◐    |
| Call recording          |       ●      |        ●       |   ●  |    ●   |   ●   |    ◐    |
| Live call control       |       ●      |        ●       |   ●  |    ●   |   ●   |    ●    |
| Live monitoring         |       ●      |        ●       |   ●  |    ●   |   ●   |    ◐    |
| Guardrails              |       ●      |        ◐       |   ◐  |    ●   |   ●   |    ●    |
| Post-call analysis      |       ●      |        ●       |   ●  |    ●   |   ●   |    ◐    |
| Evaluation              |       ●      |        ●       |   ●  |    ●   |   ●   |    ◐    |
| Versioning              |       ●      |        ●       |   ●  |    ●   |   ●   |    ◐    |
| Multi-tenancy           |       ●      |        ●       |   ●  |    ●   |   ●   |    —    |
| Managed deployment      |       ●      |        ●       |   ●  |    ●   |   ●   |    ◐    |
| Open source             |       —      |      **●**     |   —  |    —   |   —   |  **●**  |

* Vapi's current Workflows are being retired August 18, 2026, with Assistants/Squads becoming the direction. ([Vapi][19])

---

# 48. What each platform is REALLY good at

This is more important than the raw feature count.

### ElevenLabs

Best mental model:

> **Complete voice-agent product with extremely strong voice/telephony/agent tooling.**

Strong areas:

* voice quality
* TTS
* agent orchestration
* workflows
* knowledge
* system tools
* MCP
* guardrails
* evaluation
* versioning
* telephony

([ElevenLabs][9])

---

### LiveKit

Best mental model:

> **Realtime infrastructure + programmable agent runtime.**

Strong areas:

* WebRTC
* realtime media
* SIP
* rooms
* multimodality
* agent lifecycle
* provider abstraction
* turn-taking
* interruptions
* multi-agent
* scaling
* Kubernetes
* open source

([LiveKit Docs][1])

---

### Vapi

Best mental model:

> **Developer-friendly voice-agent API/platform.**

Strong areas:

* quick agent creation
* provider abstraction
* tools
* webhooks
* telephony
* knowledge bases
* squads
* monitoring
* call control
* APIs

Its server event model is particularly rich. ([Vapi][28])

---

### Retell

Best mental model:

> **Production phone-agent platform optimized around business calls.**

Strong areas:

* phone calls
* natural turn-taking
* function calling
* knowledge
* agent transfer
* warm transfers
* testing
* monitoring
* call analytics

([Retell AI][10])

---

### Bland

Best mental model:

> **Programmable outbound/inbound phone automation platform.**

Strong areas:

* phone operations
* pathways
* transfers
* IVR
* DTMF
* voicemail
* dynamic data
* call logs
* decision debugging
* guardrails
* dispositions

Its call logs expose an unusually detailed picture of what happened inside each call. ([Bland][22])

---

### Pipecat

Best mental model:

> **Composable open-source realtime AI pipeline.**

Strong areas:

* Python
* pipelines
* frames
* transport abstraction
* multimodality
* provider flexibility
* interruption
* tool orchestration
* low-level control

([GitHub][30])

---

# 49. What this means for DhwaniOS

This research actually gives us a pretty clear architecture.

I **would not** build DhwaniOS as:

```text
FastAPI
  ↓
ElevenLabs
  ↓
LLM
```

That's just an application.

Instead:

```text
                       DhwaniOS
                           │
             ┌─────────────┴─────────────┐
             │                           │
       Agent Runtime                Control Plane
             │                           │
     ┌───────┼────────┐          ┌───────┼─────────┐
     │       │        │          │       │         │
   Audio   Agent    Tools      Agents  KBs      Config
   Loop    State    Engine
     │       │        │
     └───────┼────────┘
             │
       Conversation
         Runtime
             │
    ┌────────┼─────────┐
    │        │         │
   STT      LLM       TTS
    │        │         │
    └────────┼─────────┘
             │
       Transport Layer
       ┌─────┼──────┐
       │     │      │
     WebRTC WS     SIP
```

And around it:

```text
                    ┌───────────────┐
                    │ Observability │
                    └───────┬───────┘
                            │
 ┌────────────┐       ┌─────┴──────┐       ┌─────────────┐
 │ Evaluation │──────▶│ Agent Core │◀──────│ Guardrails  │
 └────────────┘       └─────┬──────┘       └─────────────┘
                            │
                     ┌──────┴──────┐
                     │   Memory    │
                     └─────────────┘
```

---

# 50. The most important architectural insight

Don't make **Agent** equal to **Voice**.

Instead:

```text
Agent
 │
 ├── Brain
 │    └── LLM
 │
 ├── Perception
 │    ├── STT
 │    ├── VAD
 │    └── Turn Detector
 │
 ├── Action
 │    ├── Tools
 │    ├── MCP
 │    └── Function Calls
 │
 ├── Speech
 │    └── TTS
 │
 ├── Knowledge
 │    └── RAG
 │
 ├── State
 │    ├── Session
 │    ├── Conversation
 │    └── Memory
 │
 ├── Orchestration
 │    ├── Workflow
 │    └── Handoff
 │
 └── Policy
      ├── Guardrails
      └── Permissions
```

Then:

```text
Transport
   ↓
Agent Runtime
   ↓
Agent
```

This is the architectural distinction I think is **most valuable for your DhwaniOS project**.

---

# 51. Feature priority for your open-source project

If we're building this from scratch, I would **not** implement all 200+ things immediately.

I'd split them into:

### P0 — Core runtime

```text
Agent
Session
Audio stream
STT
LLM
TTS
VAD
Turn detection
Interruption
Streaming
Tool calling
Conversation state
```

### P1 — Actual platform

```text
WebRTC
WebSocket
Knowledge base
MCP
Dynamic variables
Structured output
Agent handoff
Webhooks
Observability
Recording
Authentication
```

### P2 — Production voice platform

```text
SIP
Telephony
DTMF
Voicemail
Human transfer
Call control
Guardrails
Evaluation
Versioning
Multi-tenancy
Usage metering
```

### P3 — Advanced

```text
Preemptive generation
Adaptive interruption
Multimodal
Agent simulation
Agent optimizer
Memory
Prompt/version experiments
A/B testing
Model routing
Provider failover
```

---

# 52. And this gives us the DhwaniOS backend structure

Your earlier question about backend structure becomes much clearer now.

I would eventually want something conceptually like:

```text
core/
│
├── agent/
│   ├── runtime/
│   ├── session/
│   ├── state/
│   ├── lifecycle/
│   └── orchestration/
│
├── audio/
│   ├── input/
│   ├── output/
│   ├── processing/
│   └── codecs/
│
├── conversation/
│   ├── turn/
│   ├── interruption/
│   ├── context/
│   └── events/
│
├── providers/
│   ├── stt/
│   ├── tts/
│   ├── llm/
│   ├── vad/
│   └── realtime/
│
├── tools/
│   ├── runtime/
│   ├── registry/
│   ├── execution/
│   ├── function/
│   ├── webhook/
│   ├── mcp/
│   └── system/
│
├── knowledge/
│   ├── ingestion/
│   ├── retrieval/
│   ├── embeddings/
│   └── stores/
│
├── transport/
│   ├── websocket/
│   ├── webrtc/
│   └── sip/
│
├── telephony/
│   ├── calls/
│   ├── numbers/
│   ├── dtmf/
│   ├── voicemail/
│   └── transfer/
│
├── memory/
│
├── guardrails/
│
├── evaluation/
│
├── observability/
│
└── security/
```

That structure is much closer to the **actual feature topology** of the platforms we researched than simply doing:

```text
controllers/
services/
models/
utils/
```

---

## The big takeaway

After looking across these platforms, I don't think the interesting engineering problem is:

> **"How do we make a voice agent?"**

That's relatively straightforward.

The real engineering problem is:

> **"How do we build a reliable realtime agent runtime that can orchestrate audio, turn-taking, LLMs, tools, memory, knowledge, multiple agents, telephony and failure recovery while remaining provider-agnostic?"**

That is where **LiveKit + Pipecat + ElevenAgents + Vapi + Retell + Bland** collectively reveal the architecture.

And there is a particularly interesting gap for DhwaniOS: **an open-source, provider-agnostic Agent Runtime + Control Plane**, rather than another wrapper around ElevenLabs/OpenAI.

The sources used are primarily the vendors' current official documentation: [ElevenAgents documentation](https://elevenlabs.io/docs/eleven-agents/build/overview), [LiveKit Agents documentation](https://docs.livekit.io/agents/), [Vapi documentation](https://docs.vapi.ai/), [Retell documentation](https://docs.retellai.com/), and [Bland documentation](https://docs.bland.ai/).

[1]: https://docs.livekit.io/agents/ "Introduction | LiveKit Documentation"
[2]: https://elevenlabs.io/docs/help-center/product/conversational-agents/eleven-labs-agents-formerly-conversational-ai/what-is-eleven-agents "What is ElevenAgents? | ElevenLabs Documentation"
[3]: https://docs.livekit.io/agents/logic/turns/tuning/ "Turn-taking tuning | LiveKit Documentation"
[4]: https://reference-server.pipecat.ai/en/stable/api/pipecat.transports.base_input.html "base_input — pipecat-ai documentation"
[5]: https://docs.livekit.io/agents/logic/turns/ "Turns overview | LiveKit Documentation"
[6]: https://docs.pipecat.ai/api-reference/server/frames/system-frames "System Frames - Pipecat"
[7]: https://developers.deepgram.com/docs/voice-agent-stt-models "STT Models | Deepgram's Docs"
[8]: https://docs.vapi.ai/api-reference/assistants/get "Get Assistant | Vapi"
[9]: https://elevenlabs.io/docs/eleven-agents/build/overview "Build | ElevenLabs Documentation"
[10]: https://docs.retellai.com/build/single-multi-prompt/function-calling "Function Calling Overview - Retell AI"
[11]: https://docs.livekit.io/agents/logic/tools/definition/ "Function tools | LiveKit Documentation"
[12]: https://docs.vapi.ai/knowledge-base/custom-knowledge-base "Custom Knowledge Base | Vapi"
[13]: https://elevenlabs.io/docs/eleven-agents/api-reference/agents/get "Get agent | ElevenLabs Documentation"
[14]: https://www.retellai.com/features/knowledge-base "Empower AI with Dynamic Knowledge Bases | Retell AI"
[15]: https://docs.vapi.ai/whats-new/2025/9/14 "September 14, 2025 | Vapi"
[16]: https://docs.retellai.com/build/single-multi-prompt/transfer-agent "Agent Transfer - Retell AI"
[17]: https://elevenlabs.io/docs/eleven-agents/customization/tools/system-tools "System tools | ElevenLabs Documentation"
[18]: https://project-44.gitbook.io/retell-ai/build/overview "Overview | Retell AI"
[19]: https://docs.vapi.ai/workflows/overview "Workflows overview | Vapi"
[20]: https://elevenlabs.io/docs/eleven-agents/integrate/environment-variables "Environment variables | ElevenLabs Documentation"
[21]: https://docs.bland.ai/api-v1/post/calls "Send Call - Bland"
[22]: https://docs.bland.ai/tutorials/call-logs "Call Logs - Bland"
[23]: https://docs.livekit.io/reference/telephony/sip-api/ "SIP APIs | LiveKit Documentation"
[24]: https://elevenlabs.io/docs/changelog "Changelog | ElevenLabs Documentation"
[25]: https://docs.livekit.io/telephony/features/ "Telephony features overview | LiveKit Documentation"
[26]: https://docs.livekit.io/agents/prebuilt/tools/ "Prebuilt tools | LiveKit Documentation"
[27]: https://elevenlabs.io/docs/eleven-agents/workflows/post-call-webhooks "Post-call webhooks | ElevenLabs Documentation"
[28]: https://docs.vapi.ai/server-url/events "Server events | Vapi"
[29]: https://developers.deepgram.com/docs/voice-agent-feature-overview "Feature Overview | Deepgram's Docs"
[30]: https://github.com/pipecat-ai/pipecat "GitHub - pipecat-ai/pipecat: Open Source framework for voice and multimodal conversational AI"
[31]: https://elevenlabs.io/docs/eleven-agents/best-practices/guardrails "Guardrails | ElevenLabs Documentation"
[32]: https://docs.retellai.com/general/introduction "Introduction - Retell AI"
[33]: https://elevenlabs.io/docs/eleven-agents/operate/versioning "Agent versioning | ElevenLabs Documentation"
[34]: https://developers.deepgram.com/docs/voice-agent-inject-agent-message "Inject Agent | Deepgram's Docs"