"""Example usage of the VoiceAgent interface.

Shows how to define an agent (language, prompt, tools, voice) and connect
it to an AgentPipeline.
"""

import asyncio

from core.agent_orchestration.agent import Tool, VoiceAgent
from core.agent_orchestration.pipeline.types import (
    AudioChunkEvent,
    InterruptedEvent,
    LLMDeltaEvent,
    PipelineErrorEvent,
    StateChangedEvent,
    TranscriptFinalEvent,
    ToolCallCompletedEvent,
    ToolCallStartedEvent,
)


# ---------------------------------------------------------------------------
# Example 1: Agent with decorator-registered tools
# ---------------------------------------------------------------------------

def build_support_agent() -> VoiceAgent:
    """Build a support agent with tools."""
    agent = VoiceAgent(
        name="Nova",
        language="en-IN",
        prompt=(
            "You are Nova, a phone support agent for an internet provider. "
            "Keep answers short and conversational — they will be spoken aloud."
        ),
        persona="Patient, friendly, and concise.",
        greeting="Hello! This is Nova from support. How can I help you today?",
        temperature=0.6,
        voice_id="pNInz6obpgDQGcFmaJgB",
        speaking_rate=1.05,
        max_tool_loops=3,
    )

    @agent.tool(description="Get the current network status for a city")
    async def get_network_status(city: str) -> dict:
        """Check outage status for a city."""
        return {"city": city, "status": "operational", "outages": 0}

    @agent.tool(description="Create a support ticket and return its ID")
    async def create_ticket(issue: str, priority: str = "normal") -> dict:
        """Open a support ticket."""
        return {"ticket_id": "TCK-1234", "issue": issue, "priority": priority}

    return agent


async def example_agent_pipeline():
    """Wire the agent into a pipeline and simulate a session."""
    from core.agent_orchestration.adapter.LLM.providers.openai import OpenAILLMProvider
    from core.agent_orchestration.adapter.STT.providers.deepgram import DeepgramSTTProvider
    from core.agent_orchestration.adapter.TTS.providers.elevenlabs import ElevenLabsTTSProvider
    from core.agent_orchestration.adapter import LLMService, STTService, TTSService

    agent = build_support_agent()

    pipeline = agent.build_pipeline(
        stt_service=STTService(provider=DeepgramSTTProvider(api_key="your-deepgram-key")),
        llm_service=LLMService(provider=OpenAILLMProvider(model="gpt-4", api_key="your-openai-key")),
        tts_service=TTSService(provider=ElevenLabsTTSProvider(api_key="your-elevenlabs-key")),
    )

    await pipeline.start()
    print(f"Session: {pipeline.session_id}")
    print(f"System prompt:\n{agent.system_prompt}\n")

    # Speak the greeting through TTS (no LLM round-trip)
    await agent.greet(pipeline)

    # In real usage: stream mic audio into push_audio and drain events()
    async def process_events():
        async for event in pipeline.events():
            if isinstance(event, TranscriptFinalEvent):
                print(f"\nUser: {event.transcript}")
            elif isinstance(event, LLMDeltaEvent):
                print(event.delta, end="", flush=True)
            elif isinstance(event, ToolCallStartedEvent):
                print(f"\n[Tool] {event.tool_name}...")
            elif isinstance(event, ToolCallCompletedEvent):
                print(f"[Tool done] {event.tool_name}")
            elif isinstance(event, AudioChunkEvent):
                pass  # send chunk to speaker/WebRTC
            elif isinstance(event, StateChangedEvent):
                print(f"[state] {event.old_state} → {event.new_state}")
            elif isinstance(event, InterruptedEvent):
                print("\n[Interrupted]")
            elif isinstance(event, PipelineErrorEvent):
                print(f"\n[Error:{event.stage}] {event.error}")

    try:
        await process_events()
    finally:
        await pipeline.stop()


# ---------------------------------------------------------------------------
# Example 2: Tools passed as plain callables / explicit schemas
# ---------------------------------------------------------------------------

def example_explicit_tools():
    """Tools can also be declared upfront or with explicit JSON schemas."""

    async def set_timer(minutes: int, label: str = "Timer") -> dict:
        return {"status": "set", "minutes": minutes, "label": label}

    timer_tool = Tool(
        set_timer,
        name="set_timer",
        description="Set a countdown timer",
        parameters={  # optional explicit schema override
            "properties": {
                "minutes": {"type": "integer", "description": "Duration in minutes"},
                "label": {"type": "string", "description": "Timer label"},
            },
            "required": ["minutes"],
        },
    )

    agent = VoiceAgent(name="Assistant", tools=[timer_tool])

    print("Registered tools:")
    for t in agent.tools:
        print(f"  - {t.name}: {t.definition.input_schema}")


if __name__ == "__main__":
    example_explicit_tools()
    # Requires API keys:
    # asyncio.run(example_agent_pipeline())
