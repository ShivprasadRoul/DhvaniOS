"""Example usage of the adapter module.

This file demonstrates how to use the adapter module to create and configure
provider adapters for LLM, STT, TTS, Storage, and Vector Store operations.
"""

import asyncio
from pathlib import Path

from core.agent_orchestration.adapter import (
    AdapterFactory,
    AdapterRegistry,
    LLMService,
    STTService,
    TTSService,
    StorageService,
    VectorStoreService,
)
from core.agent_orchestration.adapter.schema.llm_types import (
    LLMRequest,
    LLMResponse,
    LLMEvent,
    LLMCapabilities,
    ToolDefinition,
    ToolCall,
    ToolResult,
    ToolChoice,
    Message,
    SystemMessage,
    UserMessage,
    AssistantMessage,
    ToolMessage,
    TokenUsage,
    FinishReason,
    Modalities,
    ReasoningConfig,
    TextDeltaEvent,
    TextCompletedEvent,
    ToolCallStartedEvent,
    ToolCallDeltaEvent,
    ToolCallCompletedEvent,
    UsageEvent,
    CompletedEvent,
    ErrorEvent,
)
from core.agent_orchestration.adapter.schema.stt_types import (
    STTConfig,
    STTEvent,
    STTCapabilities,
    AudioConfig,
    AudioEncoding,
    EndpointingConfig,
    SpeechStartedEvent,
    TranscriptPartialEvent,
    TranscriptFinalEvent,
    SpeechEndedEvent,
    LanguageDetectedEvent,
)
from core.agent_orchestration.adapter.schema.tts_adapter_schema import TTSAdapterSchema
from core.agent_orchestration.adapter.schema.storage_adapter_schema import StorageAdapterSchema
from core.agent_orchestration.adapter.schema.vector_store_adapter_schema import VectorStoreAdapterSchema


def register_providers():
    """Register concrete provider implementations with the adapter registry."""
    from core.agent_orchestration.adapter.LLM.providers.openai import OpenAILLMProvider
    from core.agent_orchestration.adapter.STT.providers.deepgram import DeepgramSTTProvider
    from core.agent_orchestration.adapter.STT.providers.openai import OpenAISTTProvider
    from core.agent_orchestration.adapter.STT.providers.elevenlabs import ElevenLabsSTTProvider
    from core.agent_orchestration.adapter.STT.providers.assemblyai import AssemblyAISTTProvider
    from core.agent_orchestration.adapter.STT.providers.speechmatics import SpeechmaticsSTTProvider
    from core.agent_orchestration.adapter.TTS.providers.elevenlabs import ElevenLabsTTSProvider
    from core.agent_orchestration.adapter.TTS.providers.cartesia import CartesiaTTSProvider
    from core.agent_orchestration.adapter.TTS.providers.openai import OpenAITTSProvider
    from core.agent_orchestration.adapter.TTS.providers.deepgram_aura import DeepgramAuraTTSProvider
    from core.agent_orchestration.adapter.TTS.providers.google import GoogleTTSProvider
    from core.agent_orchestration.adapter.TTS.providers.azure import AzureTTSProvider
    from core.agent_orchestration.adapter.TTS.providers.amazon_polly import AmazonPollyProvider
    from core.agent_orchestration.adapter.TTS.providers.hume_ai import HumeAITTSProvider
    from core.agent_orchestration.adapter.TTS.providers.rime import RimeTTSProvider
    from core.agent_orchestration.adapter.TTS.providers.murf_ai import MurfAITTSProvider
    from core.agent_orchestration.adapter.TTS.providers.smallest_ai import SmallestAITTSProvider
    from core.agent_orchestration.adapter.TTS.providers.sarvam_ai import SarvamAITTSProvider

    AdapterRegistry.register_llm("openai", OpenAILLMProvider)
    AdapterRegistry.register_llm("anthropic", OpenAILLMProvider)
    AdapterRegistry.register_stt("deepgram", DeepgramSTTProvider)
    AdapterRegistry.register_stt("openai", OpenAISTTProvider)
    AdapterRegistry.register_stt("elevenlabs", ElevenLabsSTTProvider)
    AdapterRegistry.register_stt("assemblyai", AssemblyAISTTProvider)
    AdapterRegistry.register_stt("speechmatics", SpeechmaticsSTTProvider)
    AdapterRegistry.register_tts("elevenlabs", ElevenLabsTTSProvider)
    AdapterRegistry.register_tts("cartesia", CartesiaTTSProvider)
    AdapterRegistry.register_tts("openai", OpenAITTSProvider)
    AdapterRegistry.register_tts("deepgram", DeepgramAuraTTSProvider)
    AdapterRegistry.register_tts("google", GoogleTTSProvider)
    AdapterRegistry.register_tts("azure", AzureTTSProvider)
    AdapterRegistry.register_tts("amazon", AmazonPollyProvider)
    AdapterRegistry.register_tts("hume", HumeAITTSProvider)
    AdapterRegistry.register_tts("rime", RimeTTSProvider)
    AdapterRegistry.register_tts("murf", MurfAITTSProvider)
    AdapterRegistry.register_tts("smallest", SmallestAITTSProvider)
    AdapterRegistry.register_tts("sarvam", SarvamAITTSProvider)


async def example_stt_streaming():
    """Example: Realtime STT with Deepgram."""
    from core.agent_orchestration.adapter.STT.providers.deepgram import DeepgramSTTProvider

    provider = DeepgramSTTProvider(api_key="your-deepgram-api-key")
    stt_service = STTService(provider=provider)

    config = STTConfig(
        model="nova-2",
        language="en-US",
        interim_results=True,
        punctuation=True,
        diarization=True,
        word_timestamps=True,
        endpointing=EndpointingConfig(
            silence_duration_ms=300,
        ),
        audio_config=AudioConfig(
            encoding=AudioEncoding.PCM16,
            sample_rate=16000,
            channels=1,
        ),
    )

    await stt_service.connect(config)

    print("STT session started. Sending audio chunks...")

    async def send_audio():
        audio_file = Path("audio_stream.raw")
        if audio_file.exists():
            chunk_size = 4096
            with open(audio_file, "rb") as f:
                while chunk := f.read(chunk_size):
                    await stt_service.send_audio(chunk)
            await stt_service.end_input()

    async def receive_events():
        async for event in stt_service.events():
            if isinstance(event, SpeechStartedEvent):
                print(f"[Speech Started] timestamp={event.timestamp_ms}ms")
            elif isinstance(event, TranscriptPartialEvent):
                print(f"[Partial] {event.transcript}", end="\r")
            elif isinstance(event, TranscriptFinalEvent):
                print(f"\n[Final] {event.transcript}")
                if event.segments:
                    for seg in event.segments:
                        print(f"  Segment: {seg.text} ({seg.start_ms}-{seg.end_ms}ms)")
            elif isinstance(event, SpeechEndedEvent):
                print(f"[Speech Ended] duration={event.duration_ms}ms")
            elif isinstance(event, LanguageDetectedEvent):
                print(f"[Language] {event.language} (confidence={event.confidence:.2f})")

    await asyncio.gather(send_audio(), receive_events())
    await stt_service.close()


async def example_stt_batch():
    """Example: Batch STT with OpenAI Whisper."""
    from core.agent_orchestration.adapter.STT.providers.openai import OpenAISTTProvider

    provider = OpenAISTTProvider(api_key="your-openai-api-key")

    audio_file = Path("recording.wav")
    if audio_file.exists():
        audio_data = audio_file.read_bytes()

        transcript = await provider.transcribe_batch(
            audio_data,
            config=STTConfig(model="whisper-1", language="en"),
        )
        print(f"Transcript: {transcript}")

        text, segments = await provider.transcribe_batch_with_segments(audio_data)
        print(f"\nWith segments: {len(segments)} segments")
        for seg in segments[:5]:
            print(f"  {seg}")

    await provider.close()


async def example_stt_capabilities():
    """Example: Checking STT provider capabilities."""
    from core.agent_orchestration.adapter.STT.providers.deepgram import DeepgramSTTProvider

    provider = DeepgramSTTProvider(api_key="your-deepgram-api-key")
    stt_service = STTService(provider=provider)

    caps = stt_service.get_capabilities()
    print("Deepgram STT Capabilities:")
    print(f"  Streaming: {caps.streaming}")
    print(f"  Batch: {caps.batch}")
    print(f"  Partial transcripts: {caps.partial_transcripts}")
    print(f"  Word timestamps: {caps.word_timestamps}")
    print(f"  Language detection: {caps.language_detection}")
    print(f"  Multilingual: {caps.multilingual}")
    print(f"  Code switching: {caps.code_switching}")
    print(f"  Diarization: {caps.diarization}")
    print(f"  Endpointing: {caps.endpointing}")
    print(f"  Custom vocabulary: {caps.custom_vocabulary}")
    print(f"  Supported languages: {len(caps.supported_languages)}")
    print(f"  Supported models: {caps.supported_models}")

    await stt_service.close()


async def example_llm_basic():
    """Example: Basic LLM generation."""
    from core.agent_orchestration.adapter.LLM.providers.openai import OpenAILLMProvider

    provider = OpenAILLMProvider(model="gpt-4", api_key="sk-your-api-key")
    llm_service = LLMService(provider=provider)

    request = LLMRequest(
        model="gpt-4",
        messages=[
            SystemMessage(content="You are a helpful assistant."),
            UserMessage(content="What is the capital of France?"),
        ],
        temperature=0.7,
        max_tokens=500,
        stream=False,
    )

    response = await llm_service.generate(request)
    print(f"Response: {response.content}")
    print(f"Finish reason: {response.finish_reason}")
    print(f"Usage: {response.usage.total_tokens} tokens")

    await llm_service.close()


async def example_llm_streaming():
    """Example: Streaming LLM generation."""
    from core.agent_orchestration.adapter.LLM.providers.openai import OpenAILLMProvider

    provider = OpenAILLMProvider(model="gpt-4", api_key="sk-your-api-key")
    llm_service = LLMService(provider=provider)

    request = LLMRequest(
        model="gpt-4",
        messages=[
            SystemMessage(content="You are a helpful assistant."),
            UserMessage(content="Tell me a short story about a robot."),
        ],
        temperature=0.8,
        stream=True,
    )

    print("Streaming response:")
    async for event in llm_service.stream(request):
        if isinstance(event, TextDeltaEvent):
            print(event.delta, end="", flush=True)
        elif isinstance(event, CompletedEvent):
            print(f"\n\nCompleted with: {event.response.finish_reason}")
        elif isinstance(event, ErrorEvent):
            print(f"\nError: {event.error}")

    await llm_service.close()


async def example_llm_tool_calling():
    """Example: LLM with tool calling."""
    from core.agent_orchestration.adapter.LLM.providers.openai import OpenAILLMProvider

    provider = OpenAILLMProvider(model="gpt-4", api_key="sk-your-api-key")
    llm_service = LLMService(provider=provider)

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
    ]

    request = LLMRequest(
        model="gpt-4",
        messages=[
            SystemMessage(content="You are a helpful assistant with access to weather tools."),
            UserMessage(content="What's the weather in Tokyo?"),
        ],
        tools=tools,
        tool_choice=ToolChoice(type="auto"),
        stream=True,
    )

    print("Streaming with tool calls:")
    async for event in llm_service.stream(request):
        if isinstance(event, TextDeltaEvent):
            print(event.delta, end="", flush=True)
        elif isinstance(event, ToolCallStartedEvent):
            print(f"\n[Tool Call Started] {event.tool_call.name}")
        elif isinstance(event, ToolCallCompletedEvent):
            print(f"\n[Tool Call Complete] {event.tool_call.name}: {event.tool_call.arguments}")
        elif isinstance(event, CompletedEvent):
            print(f"\nCompleted with: {event.response.finish_reason}")

    await llm_service.close()


async def main():
    """Run all examples."""
    print("=" * 60)
    print("DhvaniOS Adapter Examples")
    print("=" * 60)

    register_providers()

    print("\nRegistered providers:")
    print(f"  LLM: {AdapterRegistry.list_llm_providers()}")
    print(f"  STT: {AdapterRegistry.list_stt_providers()}")
    print(f"  TTS: {AdapterRegistry.list_tts_providers()}")

    # Uncomment examples to run them (requires valid API keys)
    # await example_stt_streaming()
    # await example_stt_batch()
    # await example_stt_capabilities()
    # await example_llm_basic()
    # await example_llm_streaming()
    # await example_llm_tool_calling()

    print("\n" + "=" * 60)
    print("Examples complete!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
