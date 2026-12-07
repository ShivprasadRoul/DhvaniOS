"""End-call tool: config, handler, a real pipeline ending itself, builder wiring."""

import asyncio
from types import SimpleNamespace

import pytest
from pipecat.frames.frames import EndWorkerFrame, Frame, TTSSpeakFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.tests.utils import run_test
from pydantic import ValidationError

from core.agent import AgentConfig, EndCallToolSpec, ProviderChoice, VoiceAgent
from core.runtime.builder import build_pipeline
from core.runtime.end_call import EndCall

# -- config ----------------------------------------------------------------------


def test_spec_defaults_and_rules():
    config = AgentConfig(tools=[{"type": "end_call"}, {"type": "client", "name": "show", "description": "x"}])
    assert isinstance(config.end_call_tool, EndCallToolSpec) and config.end_call_tool.name == "end_call"
    assert [t.name for t in config.client_tools] == ["show"]
    assert AgentConfig().end_call_tool is None
    with pytest.raises(ValidationError, match="only one end_call tool"):
        AgentConfig(tools=[{"type": "end_call"}, {"type": "end_call", "name": "hang_up"}])
    with pytest.raises(ValidationError):
        AgentConfig(tools=[{"type": "nope", "name": "x"}])


# -- handler -----------------------------------------------------------------------


class FakeLLM:
    def __init__(self):
        self.pushed: list[Frame] = []

    async def push_frame(self, frame, direction=FrameDirection.DOWNSTREAM):
        self.pushed.append(frame)


def fake_params(llm, goodbye="Thanks, bye!"):
    results = []

    async def result_callback(result, properties=None):
        results.append((result, properties))

    params = SimpleNamespace(arguments={"goodbye": goodbye}, llm=llm, result_callback=result_callback)
    return params, results


async def test_handler_says_goodbye_then_ends():
    end = EndCall(EndCallToolSpec())
    llm = FakeLLM()
    params, results = fake_params(llm)
    await end.function_schema().handler(params)  # type: ignore[misc]
    assert end.requested
    assert results[0][1].run_llm is False  # the model doesn't speak again
    assert [type(f) for f in llm.pushed] == [TTSSpeakFrame, EndWorkerFrame]
    assert llm.pushed[0].text == "Thanks, bye!"

    again, _ = fake_params(llm)
    await end.function_schema().handler(again)  # type: ignore[misc]
    assert len(llm.pushed) == 2  # a second call doesn't end twice


async def test_empty_goodbye_just_ends():
    end = EndCall(EndCallToolSpec())
    llm = FakeLLM()
    params, _ = fake_params(llm, goodbye="  ")
    await end.function_schema().handler(params)  # type: ignore[misc]
    assert [type(f) for f in llm.pushed] == [EndWorkerFrame]


class Trigger(Frame):
    pass


class FakeModel(FrameProcessor):
    """Calls the end-call handler when it sees a Trigger, as the LLM service would."""

    def __init__(self, end: EndCall):
        super().__init__()
        self.end = end

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, Trigger):
            async def result_callback(result, properties=None):
                pass

            params = SimpleNamespace(arguments={"goodbye": "Bye!"}, llm=self, result_callback=result_callback)
            await self.end.function_schema().handler(params)  # type: ignore[misc]
            return
        await self.push_frame(frame, direction)


async def test_pipeline_ends_itself_after_the_goodbye():
    """No EndFrame from the test: the tool's EndWorkerFrame has to stop the worker."""
    end = EndCall(EndCallToolSpec())
    down, _ = await asyncio.wait_for(
        run_test(FakeModel(end), frames_to_send=[Trigger()], send_end_frame=False), timeout=5
    )
    spoken = [f.text for f in down if isinstance(f, TTSSpeakFrame)]
    assert spoken == ["Bye!"]


# -- builder ---------------------------------------------------------------------------

SECRETS = {"ELEVENLABS_API_KEY": "k", "OPENAI_API_KEY": "k"}


class FakeTransport:
    def __init__(self):
        self.i, self.o = FrameProcessor(), FrameProcessor()

    def input(self):
        return self.i

    def output(self):
        return self.o


def _agent(**kw):
    return VoiceAgent(stt=ProviderChoice(provider="elevenlabs"), tts=ProviderChoice(provider="elevenlabs"), **kw)


def test_builder_offers_end_call_to_the_model():
    built = build_pipeline(_agent(config=AgentConfig(tools=[{"type": "end_call"}])), FakeTransport(), secrets=SECRETS)
    assert built.end_call is not None
    tools = built.context.tools.standard_tools  # type: ignore[union-attr]
    assert [t.name for t in tools] == ["end_call"] and tools[0].required == ["goodbye"]


def test_brain_agents_ignore_stored_tools():
    async def brain(request):
        yield "hi"

    agent = _agent(config=AgentConfig(tools=[{"type": "end_call"}]), brain=brain)
    built = build_pipeline(agent, FakeTransport(), secrets=SECRETS)
    assert built.end_call is None
