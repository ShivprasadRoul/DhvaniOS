from __future__ import annotations

import subprocess
import sys

import pytest

from core.agent import AgentConfig, ProviderChoice, VoiceAgent, tool


def test_agent_layer_never_imports_pipecat():
    code = (
        "import sys, core.agent, core.providers, core.providers.murf; "
        "bad = [m for m in sys.modules if m.split('.')[0] == 'pipecat']; "
        "assert not bad, bad"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_keyword_fields_override_config():
    base = AgentConfig(name="base", prompt="p", stt=ProviderChoice(provider="deepgram"))
    agent = VoiceAgent(base, name="Dhvani", tts=ProviderChoice(provider="murf", voice="Gordon"))
    assert agent.config.name == "Dhvani"
    assert agent.config.prompt == "p"
    assert agent.config.stt.provider == "deepgram"
    assert agent.config.tts.provider == "murf" and agent.config.tts.voice == "Gordon"


def test_defaults_and_validation():
    agent = VoiceAgent()
    assert agent.config.llm.provider == "openai"
    with pytest.raises(ValueError):
        VoiceAgent(max_tool_loops=0)


def test_system_prompt_composition():
    agent = VoiceAgent(name="Dhvani", persona="Warm and brief.", prompt="Help with orders.", language="hi-IN")
    prompt = agent.system_prompt
    assert prompt.startswith("You are Dhvani.")
    assert "Warm and brief." in prompt and "Help with orders." in prompt
    assert "hi-IN" in prompt


def test_tool_schema_resolves_postponed_annotations():
    # This module uses `from __future__ import annotations`, so hints are strings.
    @tool(description="Book a table")
    async def book(name: str, people: int, vip: bool = False, tags: list[str] | None = None) -> dict:
        return {"name": name, "people": people}

    schema = book.definition.input_schema
    assert schema["properties"]["people"] == {"type": "integer"}
    assert schema["properties"]["vip"] == {"type": "boolean"}
    assert schema["properties"]["tags"] == {"type": "array", "items": {"type": "string"}}
    assert schema["required"] == ["name", "people"]


async def test_agent_tool_decorator_and_execute():
    agent = VoiceAgent()

    @agent.tool
    def add(a: int, b: int) -> int:
        """Add numbers."""
        return a + b

    assert [t.name for t in agent.tools] == ["add"]
    assert agent.tools[0].description == "Add numbers."
    assert await agent.tools[0].execute('{"a": 2, "b": 3}') == "5"
    assert agent.remove_tool("add") and agent.tools == []
