"""VoiceAgent interface for DhvaniOS.

A high-level agent abstraction: declare the agent's name, language, prompt,
tools, and voice in one place, then connect it to an AgentPipeline which
handles STT → LLM → TTS execution.

Example:
    from core.agent_orchestration.agent import VoiceAgent

    agent = VoiceAgent(
        name="Nova",
        language="en-IN",
        prompt="You are Nova, a friendly support agent.",
        greeting="Hello! How can I help you today?",
    )

    @agent.tool(description="Get current weather for a city")
    async def get_weather(location: str) -> dict:
        return {"location": location, "temperature": 22}

    pipeline = agent.build_pipeline(
        stt_service=stt,
        llm_service=llm,
        tts_service=tts,
    )
    await pipeline.start()
    await agent.greet(pipeline)
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional, Union

from core.agent_orchestration.adapter.LLM.llmService import LLMService
from core.agent_orchestration.adapter.STT.sttService import STTService
from core.agent_orchestration.adapter.TTS.ttsService import TTSService
from core.agent_orchestration.adapter.schema.llm_types import ToolDefinition
from core.agent_orchestration.pipeline.pipeline import AgentPipeline
from core.agent_orchestration.pipeline.types import PipelineConfig

from core.agent_orchestration.agent.tool import Tool
from core.agent_orchestration.agent.types import AgentConfig, VoiceSettings

logger = logging.getLogger(__name__)


class VoiceAgent:
    """High-level voice agent interface that connects into an AgentPipeline.

    The agent owns identity (name, language), behavior (prompt, persona,
    temperature), tools, and voice. `build_pipeline()` maps all of this onto
    a PipelineConfig and returns a ready-to-start AgentPipeline.
    """

    def __init__(
        self,
        *,
        name: str = "assistant",
        language: str = "en-US",
        prompt: str = "You are a helpful voice assistant. Keep responses concise.",
        persona: Optional[str] = None,
        greeting: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 1000,
        max_tool_loops: int = 5,
        voice_id: str = "",
        speaking_rate: float = 1.0,
        voice_model: str = "",
        sample_rate: int = 24000,
        endpointing_ms: int = 300,
        interim_results: bool = True,
        silence_timeout_ms: int = 5000,
        max_context_turns: int = 20,
        tools: Optional[list[Union[Tool, Callable]]] = None,
        config: Optional[AgentConfig] = None,
    ):
        """Create a VoiceAgent.

        Args:
            name: Agent display name (used in logs/events).
            language: BCP-47 locale, e.g. "en-US", "hi-IN". Drives both STT
                recognition and TTS output language.
            prompt: Base system prompt for the LLM.
            persona: Optional extra persona description prepended to prompt.
            greeting: Optional text spoken when the session starts.
            temperature: LLM sampling temperature.
            max_tokens: Max tokens per LLM response.
            max_tool_loops: Max sequential tool-call rounds per turn.
            voice_id: Provider-specific TTS voice identifier.
            speaking_rate: TTS playback rate multiplier.
            voice_model: Provider-specific TTS model name.
            sample_rate: Output audio sample rate (Hz).
            endpointing_ms: Silence duration to detect end of user turn.
            interim_results: Stream partial transcripts.
            silence_timeout_ms: Silence before considering user idle.
            max_context_turns: Conversation turns kept in LLM context.
            tools: Initial tools (Tool instances or plain callables).
            config: Full AgentConfig override; individual kwargs are ignored
                if provided.
        """
        if config is not None:
            self.config = config
        else:
            self.config = AgentConfig(
                name=name,
                language=language,
                prompt=prompt,
                persona=persona,
                greeting=greeting,
                temperature=temperature,
                max_tokens=max_tokens,
                max_tool_loops=max_tool_loops,
                voice=VoiceSettings(
                    voice_id=voice_id,
                    model=voice_model,
                    speaking_rate=speaking_rate,
                    sample_rate=sample_rate,
                    language=language,
                ),
                endpointing_ms=endpointing_ms,
                interim_results=interim_results,
                silence_timeout_ms=silence_timeout_ms,
                max_context_turns=max_context_turns,
            )

        self._tools: dict[str, Tool] = {}
        for t in tools or []:
            self.add_tool(t)

    # -------------------------------------------------------------------
    # Tool registration
    # -------------------------------------------------------------------

    def add_tool(self, t: Union[Tool, Callable]) -> Tool:
        """Register a tool (Tool instance or plain callable)."""
        tool_obj = t if isinstance(t, Tool) else Tool(t)
        if tool_obj.name in self._tools:
            logger.warning(f"Overriding existing tool '{tool_obj.name}'")
        self._tools[tool_obj.name] = tool_obj
        return tool_obj

    def tool(self, fn: Optional[Callable] = None, **kwargs):
        """Decorator to register a tool on this agent.

        @agent.tool(description="Get weather")
        async def get_weather(location: str) -> dict: ...
        """
        if fn is not None and callable(fn):
            return self.add_tool(fn)

        def wrapper(f: Callable) -> Tool:
            return self.add_tool(Tool(f, **kwargs))

        return wrapper

    def remove_tool(self, name: str) -> bool:
        """Remove a registered tool by name."""
        return self._tools.pop(name, None) is not None

    @property
    def tools(self) -> list[Tool]:
        """Registered tools."""
        return list(self._tools.values())

    @property
    def tool_definitions(self) -> list[ToolDefinition]:
        """Normalized tool definitions passed to the LLM."""
        return [t.definition for t in self._tools.values()]

    # -------------------------------------------------------------------
    # Prompt / identity
    # -------------------------------------------------------------------

    @property
    def system_prompt(self) -> str:
        """Composed system prompt (persona + base prompt + language rule)."""
        parts: list[str] = []
        parts.append(f"You are {self.config.name}.")
        if self.config.persona:
            parts.append(self.config.persona)
        parts.append(self.config.prompt)
        parts.append(f"Always respond in the locale '{self.config.language}'.")
        return "\n\n".join(parts)

    # -------------------------------------------------------------------
    # Tool execution (pipeline executor signature)
    # -------------------------------------------------------------------

    async def _execute_tool(self, name: str, arguments: str) -> str:
        """Dispatch a tool call by name with raw JSON arguments."""
        t = self._tools.get(name)
        if t is None:
            import json

            return json.dumps({"error": f"Unknown tool: {name}"})
        return await t.execute(arguments)

    # -------------------------------------------------------------------
    # Pipeline wiring
    # -------------------------------------------------------------------

    def build_config(self, **overrides: Any) -> PipelineConfig:
        """Map agent configuration onto a PipelineConfig.

        Extra kwargs override any PipelineConfig field (e.g. stt_model).
        """
        cfg = self.config
        pipeline_kwargs: dict[str, Any] = {
            "stt_language": cfg.language,
            "stt_interim_results": cfg.interim_results,
            "stt_endpointing_ms": cfg.endpointing_ms,
            "llm_system_prompt": self.system_prompt,
            "llm_temperature": cfg.temperature,
            "llm_max_tokens": cfg.max_tokens,
            "tts_voice_id": cfg.voice.voice_id,
            "tts_model": cfg.voice.model,
            "tts_language": cfg.language,
            "tts_speaking_rate": cfg.voice.speaking_rate,
            "tts_sample_rate": cfg.voice.sample_rate,
            "output_sample_rate": cfg.voice.sample_rate,
            "max_tool_loops": cfg.max_tool_loops,
            "silence_timeout_ms": cfg.silence_timeout_ms,
            "max_context_turns": cfg.max_context_turns,
        }
        pipeline_kwargs.update(overrides)
        return PipelineConfig(**pipeline_kwargs)

    def build_pipeline(
        self,
        stt_service: STTService,
        llm_service: LLMService,
        tts_service: TTSService,
        config_overrides: Optional[dict[str, Any]] = None,
    ) -> AgentPipeline:
        """Create an AgentPipeline wired with this agent's prompt, language,
        tools, and voice.

        Args:
            stt_service: Configured STT service.
            llm_service: Configured LLM service.
            tts_service: Configured TTS service.
            config_overrides: Optional PipelineConfig field overrides.

        Returns:
            An AgentPipeline ready to start().
        """
        config = self.build_config(**(config_overrides or {}))
        pipeline = AgentPipeline(
            stt_service=stt_service,
            llm_service=llm_service,
            tts_service=tts_service,
            config=config,
            tools=self.tool_definitions or None,
            tool_executor=self._execute_tool if self._tools else None,
        )
        logger.info(
            f"Pipeline built for agent '{self.config.name}' "
            f"(language={self.config.language}, tools={len(self._tools)})"
        )
        return pipeline

    async def greet(self, pipeline: AgentPipeline) -> None:
        """Speak the agent's greeting through the pipeline, if configured."""
        if self.config.greeting and pipeline.state.value == "listening":
            await pipeline.say(self.config.greeting)
