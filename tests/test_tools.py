import json
from types import SimpleNamespace

from core.agent import tool
from core.runtime.tools import to_pipecat_function, to_tools_schema, tool_rounds_this_turn


@tool(description="Weather for a city")
async def weather(city: str) -> dict:
    return {"city": city, "temp": 28}


def _call(fn, args, messages, call_id="c9"):
    out = {}

    async def cb(result, **_):
        out["result"] = result

    params = SimpleNamespace(
        arguments=args,
        tool_call_id=call_id,
        context=SimpleNamespace(get_messages=lambda: messages),
        result_callback=cb,
    )
    return fn.handler(params), out


def test_schema_matches_tool():
    fn = to_pipecat_function(weather)
    assert fn.to_default_dict() == {
        "name": "weather",
        "description": "Weather for a city",
        "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
    }
    assert to_tools_schema([]) is None


def test_rounds_reset_on_each_user_turn_and_skip_current_call():
    msgs = [
        {"role": "user", "content": "a"},
        {"role": "assistant", "tool_calls": [{"id": "1"}]},
        {"role": "assistant", "tool_calls": [{"id": "2"}]},
        {"role": "user", "content": "b"},
        {"role": "assistant", "tool_calls": [{"id": "3"}]},
        {"role": "assistant", "tool_calls": [{"id": "current"}]},
    ]
    assert tool_rounds_this_turn(msgs, "current") == 1
    assert tool_rounds_this_turn(msgs, None) == 2


async def test_handler_runs_tool():
    coro, out = _call(to_pipecat_function(weather), {"city": "Pune"}, [{"role": "user", "content": "q"}])
    await coro
    assert json.loads(out["result"]) == {"city": "Pune", "temp": 28}


async def test_handler_enforces_loop_limit():
    history = [{"role": "user", "content": "q"}] + [
        {"role": "assistant", "tool_calls": [{"id": str(i)}]} for i in range(2)
    ]
    coro, out = _call(to_pipecat_function(weather, max_tool_loops=2), {"city": "Pune"}, history)
    await coro
    assert "Tool limit reached" in out["result"]


async def test_handler_reports_tool_errors():
    @tool
    def broken(x: str) -> str:
        raise ValueError("nope")

    coro, out = _call(to_pipecat_function(broken), {"x": "1"}, [])
    await coro
    assert "broken failed: nope" in out["result"]
