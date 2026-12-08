from pipecat.processors.frame_processor import FrameProcessor

from core.agent import ProviderChoice, VoiceAgent
from core.runtime.builder import build_pipeline
from core.runtime.brain_service import BrainLLMService

SECRETS = {"ELEVENLABS_API_KEY": "k", "OPENAI_API_KEY": "k", "MURF_API_KEY": "k"}


class FakeTransport:
    def __init__(self):
        self.i, self.o = FrameProcessor(), FrameProcessor()

    def input(self):
        return self.i

    def output(self):
        return self.o


def _agent(**kw):
    return VoiceAgent(
        name="Dhvani",
        stt=ProviderChoice(provider="elevenlabs"),
        tts=ProviderChoice(provider="murf"),
        **kw,
    )


def test_pipeline_order_and_tools_in_context():
    agent = _agent()

    @agent.tool
    def ping() -> str:
        return "pong"

    transport = FakeTransport()
    built = build_pipeline(agent, transport, secrets=SECRETS)
    names = [type(p).__name__ for p in built.pipeline.processors]
    assert names[1:-1] == [
        "FrameProcessor",
        "ElevenLabsRealtimeSTTService",
        "LLMUserAggregator",
        "OpenAILLMService",
        "BridgedTTSService",
        "FrameProcessor",
        "LLMAssistantAggregator",
    ]
    assert [t.name for t in built.context.tools.standard_tools] == ["ping"]


def test_brain_replaces_llm_and_owns_tools():
    async def brain(request):
        yield "hi"

    agent = _agent(brain=brain)
    agent.add_tool(lambda: "x")
    built = build_pipeline(agent, FakeTransport(), secrets=SECRETS, session_id="s-1")
    assert isinstance(built.llm, BrainLLMService)
    assert built.llm._session_id == "s-1" and len(built.llm._tools) == 1
    assert not built.context.tools  # native tool calling is off for brains
