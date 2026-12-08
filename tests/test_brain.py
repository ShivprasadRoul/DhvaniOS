import asyncio
import json

import httpx
import pytest
from pipecat.frames.frames import (
    ErrorFrame,
    InterruptionFrame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
)
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.tests.utils import SleepFrame, run_test

from core.agent import Brain, BrainRequest, FunctionBrain, HTTPBrain, Message, VoiceAgent
from core.agent.brain import as_brain
from core.runtime.brain_service import BrainLLMService, context_to_messages


async def collect(brain: Brain, request: BrainRequest) -> str:
    return "".join([c async for c in brain.respond(request)])


REQ = BrainRequest(instructions="be nice", messages=[Message("user", "hi")])


@pytest.mark.parametrize(
    "fn",
    [
        lambda r: f"sync:{r.last_user_text}",
        lambda r: asyncio.sleep(0, result=f"async:{r.last_user_text}"),
    ],
)
async def test_function_brain_plain_and_async(fn):
    out = await collect(FunctionBrain(fn), REQ)
    assert out.endswith(":hi")


async def test_function_brain_async_generator():
    async def gen(request):
        yield "Hello, "
        yield "world."

    assert await collect(as_brain(gen), REQ) == "Hello, world."


def test_as_brain_rejects_non_callables():
    with pytest.raises(TypeError):
        as_brain(42)


async def test_http_brain_streams_text_and_sends_payload():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, text="Streamed reply.", headers={"content-type": "text/plain"})

    brain = HTTPBrain("http://agent.local/respond", transport=httpx.MockTransport(handler))
    req = BrainRequest(instructions="rules", messages=[Message("user", "hello")], session_id="s1")
    assert await collect(brain, req) == "Streamed reply."
    assert seen == {
        "instructions": "rules",
        "messages": [{"role": "user", "content": "hello"}],
        "session_id": "s1",
        "metadata": {},
    }
    await brain.close()


async def test_http_brain_json_reply():
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"text": "JSON reply."}))
    brain = HTTPBrain("http://agent.local/respond", transport=transport)
    assert await collect(brain, REQ) == "JSON reply."
    await brain.close()


def test_context_to_messages_keeps_only_dialogue():
    raw = [
        {"role": "system", "content": "sys"},
        {"role": "developer", "content": "intro yourself"},
        {"role": "user", "content": "weather?"},
        {"role": "assistant", "tool_calls": [{"id": "1"}]},
        {"role": "tool", "content": "{}", "tool_call_id": "1"},
        {"role": "assistant", "content": [{"type": "text", "text": "Sunny."}]},
        "not-a-dict",
    ]
    assert context_to_messages(raw) == [Message("user", "weather?"), Message("assistant", "Sunny.")]


def _context(*turns):
    return LLMContext(messages=[{"role": r, "content": c} for r, c in turns])


async def test_brain_service_streams_reply_frames():
    received = {}

    async def brain(request):
        received["request"] = request
        yield "Hi "
        yield "there."

    agent = VoiceAgent(name="Echo", brain=brain)
    service = BrainLLMService(agent.brain, instructions=agent.system_prompt, tools=agent.tools)
    down, _ = await run_test(
        service, frames_to_send=[LLMContextFrame(context=_context(("user", "hello")))]
    )
    kinds = [type(f) for f in down if isinstance(f, (LLMFullResponseStartFrame, LLMTextFrame, LLMFullResponseEndFrame))]
    assert kinds == [LLMFullResponseStartFrame, LLMTextFrame, LLMTextFrame, LLMFullResponseEndFrame]
    assert "".join(f.text for f in down if isinstance(f, LLMTextFrame)) == "Hi there."
    assert received["request"].messages == [Message("user", "hello")]
    assert received["request"].instructions.startswith("You are Echo.")


async def test_brain_service_ignores_speculative_context():
    calls = []

    async def brain(request):
        calls.append(request)
        yield "x"

    service = BrainLLMService(as_brain(brain), instructions="")
    frame = LLMContextFrame(context=_context(("user", "hel")), speculation=True)
    down, _ = await run_test(service, frames_to_send=[frame])
    assert calls == [] and not any(isinstance(f, LLMTextFrame) for f in down)


async def test_brain_error_is_reported_and_response_closed():
    async def brain(request):
        yield "partial "
        raise RuntimeError("boom")

    service = BrainLLMService(as_brain(brain), instructions="")
    down, up = await run_test(service, frames_to_send=[LLMContextFrame(context=_context(("user", "hi")))])
    assert any(isinstance(f, LLMFullResponseEndFrame) for f in down)
    assert any(isinstance(f, ErrorFrame) and "boom" in f.error for f in up)


async def test_interruption_cancels_brain():
    state = {"cancelled": False}

    async def slow_brain(request):
        try:
            yield "Starting a long answer."
            await asyncio.sleep(5)
            yield "never sent"
        except asyncio.CancelledError:
            state["cancelled"] = True
            raise

    service = BrainLLMService(as_brain(slow_brain), instructions="")
    down, _ = await run_test(
        service,
        frames_to_send=[
            LLMContextFrame(context=_context(("user", "talk"))),
            SleepFrame(sleep=0.2),
            InterruptionFrame(),
        ],
    )
    assert state["cancelled"]
    assert "never sent" not in "".join(f.text for f in down if isinstance(f, LLMTextFrame))
