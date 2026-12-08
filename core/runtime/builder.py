"""Assemble a Pipecat pipeline from a VoiceAgent."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADAnalyzer
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.processors.frameworks.rtvi import RTVIObserverParams
from pipecat.transports.base_transport import BaseTransport

from loguru import logger

from core.agent.agent import VoiceAgent
from core.runtime.brain_service import BrainLLMService
from core.runtime.client_tools import ClientToolBridge
from core.runtime.end_call import EndCall
from core.runtime.registry import Secrets, build_service
from core.runtime.tools import to_pipecat_function


@dataclass
class AgentPipeline:
    pipeline: Pipeline
    context: LLMContext
    stt: FrameProcessor
    llm: FrameProcessor
    tts: FrameProcessor
    user_aggregator: FrameProcessor
    assistant_aggregator: FrameProcessor
    client_tools: ClientToolBridge = field(default_factory=lambda: ClientToolBridge([]))
    end_call: Optional[EndCall] = None


def build_llm(agent: VoiceAgent, *, secrets: Optional[Secrets] = None, session_id: Optional[str] = None):
    """The LLM slot: the agent's custom brain if it has one, else the configured model."""
    if agent.brain is not None:
        return BrainLLMService(
            agent.brain, instructions=agent.system_prompt, tools=agent.tools, session_id=session_id
        )
    return build_service("llm", agent.config, secrets=secrets, system_prompt=agent.system_prompt)


def build_pipeline(
    agent: VoiceAgent,
    transport: BaseTransport,
    *,
    secrets: Optional[Secrets] = None,
    session_id: Optional[str] = None,
    vad_analyzer: Optional[VADAnalyzer] = None,
) -> AgentPipeline:
    """transport in -> STT -> user turn -> LLM/brain -> TTS -> transport out -> assistant turn.

    Turn-taking uses Pipecat's defaults: VAD/transcription start, smart-turn v3 stop.
    """
    stt = build_service("stt", agent.config, secrets=secrets)
    llm = build_llm(agent, secrets=secrets, session_id=session_id)
    tts = build_service("tts", agent.config, secrets=secrets)

    # Native models call our tools; a custom brain gets Python tools in BrainRequest instead.
    loops = agent.config.max_tool_loops
    client_tools = ClientToolBridge(agent.config.client_tools, max_tool_loops=loops)
    end_spec = agent.config.end_call_tool
    end_call = EndCall(end_spec) if end_spec else None
    clash = {t.name for t in agent.config.tools} & {t.name for t in agent.tools}
    if clash:
        raise ValueError(f"tool names used by both a Python tool and a stored tool: {', '.join(sorted(clash))}")
    if agent.brain is not None:
        if agent.config.tools:
            logger.warning("stored tools (client, end_call) are not supported with a custom brain yet; ignoring them")
        client_tools, end_call = ClientToolBridge([]), None
        functions = []
    else:
        functions = [to_pipecat_function(t, max_tool_loops=loops) for t in agent.tools]
        functions += client_tools.function_schemas()
        if end_call:
            functions.append(end_call.function_schema())
    context = LLMContext(tools=ToolsSchema(standard_tools=functions)) if functions else LLMContext()

    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=vad_analyzer or SileroVADAnalyzer()),
    )
    pipeline = Pipeline(
        [
            transport.input(),
            *([client_tools.catcher()] if client_tools else []),
            stt,
            user_aggregator,
            llm,
            tts,
            transport.output(),
            assistant_aggregator,
        ]
    )
    return AgentPipeline(
        pipeline=pipeline,
        context=context,
        stt=stt,
        llm=llm,
        tts=tts,
        user_aggregator=user_aggregator,
        assistant_aggregator=assistant_aggregator,
        client_tools=client_tools,
        end_call=end_call,
    )


def build_worker(built: AgentPipeline, **worker_kwargs: Any) -> PipelineWorker:
    params = worker_kwargs.pop("params", None) or PipelineParams(enable_metrics=True, enable_usage_metrics=True)
    if built.client_tools and "rtvi_observer_params" not in worker_kwargs:
        # The app needs a client tool's name and arguments; Python tools stay id-only.
        worker_kwargs["rtvi_observer_params"] = RTVIObserverParams(
            function_call_report_level=built.client_tools.report_levels()
        )
    return PipelineWorker(built.pipeline, params=params, **worker_kwargs)
