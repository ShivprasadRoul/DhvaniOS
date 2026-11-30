"""Example usage of the Agent Pipeline.

Demonstrates how to set up and use the AgentPipeline for realtime
speech-to-speech conversations.
"""

import asyncio
from typing import Any

from core.agent_orchestration.adapter import (
    AdapterRegistry,
    LLMService,
    STTService,
    TTSService,
)
from core.agent_orchestration.adapter.schema.llm_types import (
    ToolDefinition,
)
from core.agent_orchestration.pipeline import (
    AgentPipeline,
    PipelineConfig,
    PipelineState,
)
from core.agent_orchestration.pipeline.types import (
    AudioFrame,
    AudioChunkEvent,
    TranscriptFinalEvent,
    LLMDeltaEvent,
    InterruptedEvent,
    PipelineErrorEvent,
    ToolCallStartedEvent,
    ToolCallCompletedEvent,
    StateChangedEvent,
)


def register_providers():
    """Register provider implementations."""
    from core.agent_orchestration.adapter.LLM.providers.openai import OpenAILLMProvider
    from core.agent_orchestration.adapter.STT.providers.deepgram import DeepgramSTTProvider
    from core.agent_orchestration.adapter.TTS.providers.elevenlabs import ElevenLabsTTSProvider

    AdapterRegistry.register_llm("openai", OpenAILLMProvider)
    AdapterRegistry.register_stt("deepgram", DeepgramSTTProvider)
    AdapterRegistry.register_tts("elevenlabs", ElevenLabsTTSProvider)


# ---------------------------------------------------------------------------
# Example 1: Basic Pipeline Setup
# ---------------------------------------------------------------------------

async def example_basic_pipeline():
    """Basic pipeline with STT → LLM → TTS."""
    from core.agent_orchestration.adapter.LLM.providers.openai import OpenAILLMProvider
    from core.agent_orchestration.adapter.STT.providers.deepgram import DeepgramSTTProvider
    from core.agent_orchestration.adapter.TTS.providers.elevenlabs import ElevenLabsTTSProvider

    # Create services
    stt_service = STTService(
        provider=DeepgramSTTProvider(api_key="your-deepgram-key")
    )
    llm_service = LLMService(
        provider=OpenAILLMProvider(model="gpt-4", api_key="your-openai-key")
    )
    tts_service = TTSService(
        provider=ElevenLabsTTSProvider(api_key="your-elevenlabs-key")
    )

    # Configure pipeline
    config = PipelineConfig(
        stt_model="nova-2",
        stt_language="en-US",
        llm_model="gpt-4",
        llm_system_prompt="You are a helpful voice assistant. Keep responses concise.",
        llm_temperature=0.7,
        tts_voice_id="pNInz6obpgDQGcFmaJgB",
        tts_speaking_rate=1.0,
    )

    # Create pipeline
    pipeline = AgentPipeline(
        stt_service=stt_service,
        llm_service=llm_service,
        tts_service=tts_service,
        config=config,
    )

    # Start pipeline
    await pipeline.start()
    print(f"Pipeline started: {pipeline.session_id}")

    # Simulate audio input (in real usage, this comes from WebRTC/microphone)
    async def simulate_audio():
        # Simulate 5 seconds of audio at 16kHz
        sample_rate = 16000
        duration_sec = 5
        num_samples = sample_rate * duration_sec

        # Generate silence (in real usage, this would be actual audio)
        audio_data = b'\x00' * (num_samples * 2)  # 16-bit = 2 bytes per sample

        # Send in chunks
        chunk_size = 4096
        for i in range(0, len(audio_data), chunk_size):
            chunk = audio_data[i:i + chunk_size]
            frame = AudioFrame(
                data=chunk,
                sample_rate=sample_rate,
                timestamp_ms=i // (sample_rate * 2) * 1000,
            )
            await pipeline.push_audio(frame)
            await asyncio.sleep(0.1)  # Simulate real-time

    # Process events
    async def process_events():
        async for event in pipeline.events():
            if isinstance(event, TranscriptFinalEvent):
                print(f"\nUser: {event.transcript}")
            elif isinstance(event, LLMDeltaEvent):
                print(event.delta, end="", flush=True)
            elif isinstance(event, AudioChunkEvent):
                # In real usage, send to audio output
                pass
            elif isinstance(event, InterruptedEvent):
                print("\n[Interrupted]")
            elif isinstance(event, PipelineErrorEvent):
                print(f"\n[Error] {event.stage}: {event.error}")

    # Run simulation and event processing concurrently
    await asyncio.gather(
        simulate_audio(),
        process_events(),
    )

    # Stop pipeline
    await pipeline.stop()


# ---------------------------------------------------------------------------
# Example 2: Pipeline with Tools
# ---------------------------------------------------------------------------

async def example_pipeline_with_tools():
    """Pipeline with tool calling support."""
    from core.agent_orchestration.adapter.LLM.providers.openai import OpenAILLMProvider
    from core.agent_orchestration.adapter.STT.providers.deepgram import DeepgramSTTProvider
    from core.agent_orchestration.adapter.TTS.providers.elevenlabs import ElevenLabsTTSProvider

    # Define tools
    tools = [
        ToolDefinition(
            name="get_weather",
            description="Get the current weather for a location",
            input_schema={
                "type": "object",
                "properties": {
                    "location": {"type": "string", "description": "City name"},
                    "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]},
                },
                "required": ["location"],
            },
        ),
        ToolDefinition(
            name="set_timer",
            description="Set a timer for a specified duration",
            input_schema={
                "type": "object",
                "properties": {
                    "minutes": {"type": "integer", "description": "Duration in minutes"},
                    "label": {"type": "string", "description": "Timer label"},
                },
                "required": ["minutes"],
            },
        ),
    ]

    # Tool executor
    async def execute_tool(name: str, arguments: str) -> str:
        import json
        args = json.loads(arguments)

        if name == "get_weather":
            location = args.get("location", "unknown")
            return json.dumps({
                "location": location,
                "temperature": 22,
                "condition": "sunny",
                "unit": args.get("unit", "celsius"),
            })
        elif name == "set_timer":
            minutes = args.get("minutes", 1)
            label = args.get("label", "Timer")
            return json.dumps({
                "status": "set",
                "minutes": minutes,
                "label": label,
            })
        return json.dumps({"error": f"Unknown tool: {name}"})

    # Create services
    stt_service = STTService(
        provider=DeepgramSTTProvider(api_key="your-deepgram-key")
    )
    llm_service = LLMService(
        provider=OpenAILLMProvider(model="gpt-4", api_key="your-openai-key")
    )
    tts_service = TTSService(
        provider=ElevenLabsTTSProvider(api_key="your-elevenlabs-key")
    )

    # Configure pipeline
    config = PipelineConfig(
        stt_model="nova-2",
        llm_model="gpt-4",
        llm_system_prompt="You are a helpful assistant with access to weather and timer tools.",
        tts_voice_id="pNInz6obpgDQGcFmaJgB",
        max_tool_loops=3,
    )

    # Create pipeline with tools
    pipeline = AgentPipeline(
        stt_service=stt_service,
        llm_service=llm_service,
        tts_service=tts_service,
        config=config,
        tools=tools,
        tool_executor=execute_tool,
    )

    await pipeline.start()
    print(f"Pipeline with tools started: {pipeline.session_id}")

    # Process events
    async def process_events():
        async for event in pipeline.events():
            if isinstance(event, TranscriptFinalEvent):
                print(f"\nUser: {event.transcript}")
            elif isinstance(event, LLMDeltaEvent):
                print(event.delta, end="", flush=True)
            elif isinstance(event, ToolCallStartedEvent):
                print(f"\n[Tool Call] {event.tool_name}")
            elif isinstance(event, ToolCallCompletedEvent):
                print(f"[Tool Complete] {event.tool_name}")
            elif isinstance(event, PipelineErrorEvent):
                print(f"\n[Error] {event.error}")

    await process_events()
    await pipeline.stop()


# ---------------------------------------------------------------------------
# Example 3: Interruption Handling
# ---------------------------------------------------------------------------

async def example_interruption():
    """Demonstrate barge-in interruption."""
    from core.agent_orchestration.adapter.LLM.providers.openai import OpenAILLMProvider
    from core.agent_orchestration.adapter.STT.providers.deepgram import DeepgramSTTProvider
    from core.agent_orchestration.adapter.TTS.providers.elevenlabs import ElevenLabsTTSProvider

    stt_service = STTService(
        provider=DeepgramSTTProvider(api_key="your-deepgram-key")
    )
    llm_service = LLMService(
        provider=OpenAILLMProvider(model="gpt-4", api_key="your-openai-key")
    )
    tts_service = TTSService(
        provider=ElevenLabsTTSProvider(api_key="your-elevenlabs-key")
    )

    config = PipelineConfig(
        stt_model="nova-2",
        llm_model="gpt-4",
        llm_system_prompt="You are a helpful assistant.",
        tts_voice_id="pNInz6obpgDQGcFmaJgB",
    )

    pipeline = AgentPipeline(
        stt_service=stt_service,
        llm_service=llm_service,
        tts_service=tts_service,
        config=config,
    )

    await pipeline.start()

    # Track state changes
    async def track_state():
        async for event in pipeline.events():
            if isinstance(event, StateChangedEvent):
                print(f"State: {event.old_state} → {event.new_state}")
            elif isinstance(event, InterruptedEvent):
                print(f"Interrupted: {event.reason}")

    # Simulate user interrupting while assistant is speaking
    async def simulate_interrupt():
        await asyncio.sleep(3)  # Wait for assistant to start speaking
        print("\n[User starts speaking - triggering interrupt]")
        await pipeline.interrupt()

    await asyncio.gather(track_state(), simulate_interrupt())
    await pipeline.stop()


# ---------------------------------------------------------------------------
# Example 4: Custom Tool Executor
# ---------------------------------------------------------------------------

async def example_custom_tools():
    """Example with custom tool definitions and executor."""

    # Define a knowledge base lookup tool
    knowledge_tool = ToolDefinition(
        name="search_knowledge",
        description="Search the knowledge base for information",
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "top_k": {"type": "integer", "description": "Number of results"},
            },
            "required": ["query"],
        },
    )

    # Custom executor that searches a mock knowledge base
    knowledge_base = {
        "pricing": "Our plans start at $49/month for the Starter plan.",
        "features": "Key features include voice AI, real-time transcription, and tool calling.",
        "support": "We offer 24/7 support via chat and email.",
    }

    async def search_knowledge(query: str, top_k: int = 3) -> str:
        results = []
        query_lower = query.lower()
        for key, value in knowledge_base.items():
            if key in query_lower or query_lower in key:
                results.append({"content": value, "score": 0.95})
        return str(results[:top_k])

    async def execute_tool(name: str, arguments: str) -> str:
        import json
        args = json.loads(arguments)

        if name == "search_knowledge":
            return await search_knowledge(
                query=args["query"],
                top_k=args.get("top_k", 3),
            )
        return '{"error": "Unknown tool"}'

    print("Custom tools example ready!")
    print(f"Tools defined: {len([knowledge_tool])}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main():
    """Run examples."""
    print("=" * 60)
    print("DhvaniOS Agent Pipeline Examples")
    print("=" * 60)

    register_providers()

    print("\nRegistered providers:")
    print(f"  LLM: {AdapterRegistry.list_llm_providers()}")
    print(f"  STT: {AdapterRegistry.list_stt_providers()}")
    print(f"  TTS: {AdapterRegistry.list_tts_providers()}")

    print("\n" + "=" * 60)
    print("Examples ready! Uncomment to run (requires API keys).")
    print("=" * 60)

    # Uncomment examples to run them
    # await example_basic_pipeline()
    # await example_pipeline_with_tools()
    # await example_interruption()
    # await example_custom_tools()


if __name__ == "__main__":
    asyncio.run(main())
