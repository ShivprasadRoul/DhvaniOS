"""Client tools: config validation, the bridge, the result catcher, and the RTVI round trip."""

import asyncio
from types import SimpleNamespace

import pytest
from pipecat.frames.frames import FunctionCallResultFrame, InputTransportMessageFrame
from pipecat.processors.frameworks.rtvi import RTVIFunctionCallReportLevel
from pipecat.tests.utils import SleepFrame, run_test
from pydantic import ValidationError

from core.agent import AgentConfig, ClientToolSpec, ProviderChoice, VoiceAgent
from core.runtime.builder import build_pipeline, build_worker
from core.runtime.client_tools import ClientToolBridge, ClientToolResultCatcher

SHOW = {
    "type": "client",
    "name": "show_product",
    "description": "Show a product card.",
    "parameters": {"type": "object", "properties": {"sku": {"type": "string"}}, "required": ["sku"]},
    "timeout_secs": 2,
}


class FakeParams:
    """Just enough of Pipecat's FunctionCallParams for a handler."""

    def __init__(self, tool_call_id="call_1", arguments=None, messages=()):
        self.function_name = "show_product"
        self.tool_call_id = tool_call_id
        self.arguments = arguments or {"sku": "B-1"}
        self.context = SimpleNamespace(get_messages=lambda: list(messages))
        self.results: list = []

    async def result_callback(self, result, **_):
        self.results.append(result)


def handler_for(bridge: ClientToolBridge, name="show_product"):
    handler = next(s.handler for s in bridge.function_schemas() if s.name == name)
    assert handler is not None
    return handler


def rtvi_result(tool_call_id="call_1", result=None) -> InputTransportMessageFrame:
    return InputTransportMessageFrame(
        message={
            "label": "rtvi-ai",
            "type": "llm-function-call-result",
            "id": "m1",
            "data": {
                "function_name": "show_product",
                "tool_call_id": tool_call_id,
                "arguments": {"sku": "B-1"},
                "result": result if result is not None else {"shown": True},
            },
        }
    )


# -- config ----------------------------------------------------------------------


def test_spec_defaults_and_validation():
    spec = ClientToolSpec(name="open_checkout", description="Open checkout")
    assert spec.parameters == {"type": "object", "properties": {}} and spec.timeout_secs == 10
    with pytest.raises(ValidationError):
        ClientToolSpec(name="has space", description="x")
    with pytest.raises(ValidationError):
        ClientToolSpec(name="x", description="x", parameters={"type": "string"})
    with pytest.raises(ValidationError):
        ClientToolSpec(name="x", description="x", timeout_secs=0)
    with pytest.raises(ValidationError, match="duplicate tool names: show_product"):
        AgentConfig(tools=[SHOW, SHOW])


# -- bridge ----------------------------------------------------------------------


async def test_answer_reaches_the_model():
    bridge = ClientToolBridge([ClientToolSpec(**SHOW)])
    params = FakeParams()
    task = asyncio.create_task(handler_for(bridge)(params))
    await asyncio.sleep(0.01)
    assert bridge.pending == {"call_1"}
    assert bridge.resolve("call_1", {"shown": True})
    await task
    assert params.results == [{"shown": True}] and bridge.pending == set()


async def test_no_answer_times_out_with_an_error():
    bridge = ClientToolBridge([ClientToolSpec(**{**SHOW, "timeout_secs": 1})])
    params = FakeParams()
    await handler_for(bridge)(params)
    assert bridge.resolve("call_1", "late") is False and bridge.pending == set()  # dropped, not kept
    assert "did not respond, so show_product did not happen" in params.results[0]["error"]


async def test_answer_before_the_handler_waits_is_kept():
    bridge = ClientToolBridge([ClientToolSpec(**SHOW)])
    assert not bridge.resolve("call_1", "early")
    params = FakeParams()
    await handler_for(bridge)(params)
    assert params.results == ["early"]


async def test_tool_loop_cap_applies():
    bridge = ClientToolBridge([ClientToolSpec(**SHOW)], max_tool_loops=1)
    earlier = [{"role": "user", "content": "hi"}, {"role": "assistant", "tool_calls": [{"id": "old"}]}]
    params = FakeParams(messages=earlier)
    await handler_for(bridge)(params)
    assert "Tool limit" in params.results[0]["error"]


async def test_cancel_all_stops_waiting():
    bridge = ClientToolBridge([ClientToolSpec(**SHOW)])
    task = asyncio.create_task(handler_for(bridge)(FakeParams()))
    await asyncio.sleep(0.01)
    bridge.cancel_all()
    with pytest.raises(asyncio.CancelledError):
        await task


def test_report_levels_expose_only_client_tools():
    bridge = ClientToolBridge([ClientToolSpec(**SHOW)])
    assert bridge.report_levels() == {
        "*": RTVIFunctionCallReportLevel.NONE,
        "show_product": RTVIFunctionCallReportLevel.ARGUMENTS,
    }


# -- pipeline ----------------------------------------------------------------------


async def test_catcher_takes_client_answers_and_passes_the_rest():
    bridge = ClientToolBridge([ClientToolSpec(**SHOW)])
    ours = FunctionCallResultFrame(function_name="show_product", tool_call_id="c1", arguments={}, result="ok")
    other = FunctionCallResultFrame(function_name="get_order", tool_call_id="c2", arguments={}, result="x")
    down, _ = await run_test(
        ClientToolResultCatcher(bridge),
        frames_to_send=[ours, other],
        expected_down_frames=[FunctionCallResultFrame],
    )
    assert down[0].tool_call_id == "c2"
    assert bridge.resolve("c1", "again") is False  # c1 was stored as an early answer


async def test_rtvi_message_from_the_app_resolves_the_call():
    """Pipecat's own RTVI processor parses the client message; we deliver it to the handler."""
    bridge = ClientToolBridge([ClientToolSpec(**SHOW)])
    params = FakeParams()
    task = asyncio.create_task(handler_for(bridge)(params))
    await asyncio.sleep(0.01)
    down, _ = await run_test(
        ClientToolResultCatcher(bridge),
        enable_rtvi=True,
        frames_to_send=[rtvi_result(result={"shown": True}), SleepFrame(sleep=0.2)],
    )
    await asyncio.wait_for(task, 1)
    assert params.results == [{"shown": True}]
    assert not any(isinstance(f, FunctionCallResultFrame) for f in down)


# -- builder -------------------------------------------------------------------------

SECRETS = {"ELEVENLABS_API_KEY": "k", "OPENAI_API_KEY": "k"}


class FakeTransport:
    def __init__(self):
        from pipecat.processors.frame_processor import FrameProcessor

        self.i, self.o = FrameProcessor(), FrameProcessor()

    def input(self):
        return self.i

    def output(self):
        return self.o


def _agent(**kw):
    return VoiceAgent(
        stt=ProviderChoice(provider="elevenlabs"), tts=ProviderChoice(provider="elevenlabs"), tools=None, **kw
    )


def test_builder_adds_client_tools_catcher_and_report_levels(monkeypatch):
    agent = _agent(config=AgentConfig(tools=[SHOW]))

    @agent.tool
    def get_order(order_id: str) -> str:
        return "shipped"

    built = build_pipeline(agent, FakeTransport(), secrets=SECRETS)
    assert [t.name for t in built.context.tools.standard_tools] == ["get_order", "show_product"]
    assert isinstance(built.pipeline.processors[2], ClientToolResultCatcher)
    seen = {}
    monkeypatch.setattr("core.runtime.builder.PipelineWorker", lambda pipeline, **kw: seen.update(kw))
    build_worker(built)
    levels = seen["rtvi_observer_params"].function_call_report_level
    assert levels["show_product"] == RTVIFunctionCallReportLevel.ARGUMENTS and "get_order" not in levels
    assert levels == built.client_tools.report_levels()


def test_builder_without_client_tools_is_unchanged():
    built = build_pipeline(_agent(), FakeTransport(), secrets=SECRETS)
    assert not any(isinstance(p, ClientToolResultCatcher) for p in built.pipeline.processors)
    assert not built.client_tools


def test_name_clash_with_python_tool_is_an_error():
    agent = _agent(config=AgentConfig(tools=[SHOW]))
    agent.add_tool(lambda: "x")
    agent.tools[0].name = "show_product"  # type: ignore[misc]
    agent._tools = {"show_product": agent.tools[0]}
    with pytest.raises(ValueError, match="show_product"):
        build_pipeline(agent, FakeTransport(), secrets=SECRETS)
