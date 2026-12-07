"""VoiceAgent: config + tools + optional custom brain (Pipecat-free).

    agent = VoiceAgent(
        name="Dhvani",
        prompt="You are a helpful support agent.",
        stt=ProviderChoice(provider="elevenlabs"),
        tts=ProviderChoice(provider="elevenlabs", model="eleven_flash_v2_5"),
    )

    @agent.tool(description="Look up an order")
    async def get_order(order_id: str) -> dict: ...

Run it with `core.runtime.run_session(agent, transport)`.
"""

from __future__ import annotations

from typing import Any, Callable, Optional, Union, overload

from core.agent.brain import Brain, BrainFn, as_brain
from core.agent.config import AgentConfig, ProviderChoice
from core.agent.tool import Tool, ToolDefinition


class VoiceAgent:
    """Identity, behaviour, providers and tools for one voice agent."""

    def __init__(
        self,
        config: Optional[AgentConfig] = None,
        *,
        tools: Optional[list[Union[Tool, Callable]]] = None,
        brain: Optional[Union[Brain, BrainFn]] = None,
        **fields: Any,
    ):
        """Create an agent from an AgentConfig and/or its fields as keywords.

        Keyword fields (name, prompt, stt=ProviderChoice(...), ...) override the
        matching values of `config`. `brain` replaces the LLM slot with your own
        agent (see `core.agent.brain`).
        """
        base = config.model_dump() if config is not None else {}
        for key, value in fields.items():
            base[key] = value.model_dump() if isinstance(value, ProviderChoice) else value
        self.config = AgentConfig(**base)

        self.brain: Optional[Brain] = as_brain(brain) if brain is not None else None

        self._tools: dict[str, Tool] = {}
        for t in tools or []:
            self.add_tool(t)

    # -- tools ---------------------------------------------------------------

    def add_tool(self, t: Union[Tool, Callable]) -> Tool:
        tool_obj = t if isinstance(t, Tool) else Tool(t)
        self._tools[tool_obj.name] = tool_obj
        return tool_obj

    @overload
    def tool(self, fn: Callable, **kwargs: Any) -> Tool: ...

    @overload
    def tool(self, fn: None = None, **kwargs: Any) -> Callable[[Callable], Tool]: ...

    def tool(self, fn: Optional[Callable] = None, **kwargs: Any) -> Union[Tool, Callable[[Callable], Tool]]:
        """Decorator registering a function as a tool on this agent."""
        if fn is not None and callable(fn):
            return self.add_tool(Tool(fn, **kwargs))

        def wrapper(f: Callable) -> Tool:
            return self.add_tool(Tool(f, **kwargs))

        return wrapper

    def remove_tool(self, name: str) -> bool:
        return self._tools.pop(name, None) is not None

    @property
    def tools(self) -> list[Tool]:
        return list(self._tools.values())

    @property
    def tool_definitions(self) -> list[ToolDefinition]:
        return [t.definition for t in self._tools.values()]

    # -- prompt --------------------------------------------------------------

    @property
    def system_prompt(self) -> str:
        """Composed system prompt (identity + persona + prompt + language rule)."""
        parts = [f"You are {self.config.name}."]
        if self.config.persona:
            parts.append(self.config.persona)
        parts.append(self.config.prompt)
        parts.append(f"Always respond in the locale '{self.config.language}'.")
        return "\n\n".join(parts)
