"""Assemble a Pipecat pipeline from a VoiceAgent."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADAnalyzer
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.transports.base_transport import BaseTransport

from core.agent.agent import VoiceAgent
from core.runtime.brain_service import BrainLLMService
from core.runtime.registry import Secrets, build_service
from core.runtime.tools import to_tools_schema


@dataclass
class AgentPipeline:
    pipeline: Pipeline
    context: LLMContext
    stt: FrameProcessor
    llm: FrameProcessor
    tts: FrameProcessor
    user_aggregator: FrameProcessor
    assistant_aggregator: FrameProcessor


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

    # Native models call our tools; a custom brain gets them in BrainRequest instead.
    tools = None if agent.brain is not None else to_tools_schema(agent.tools, max_tool_loops=agent.config.max_tool_loops)
    context = LLMContext(tools=tools) if tools else LLMContext()

    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=vad_analyzer or SileroVADAnalyzer()),
    )
    pipeline = Pipeline(
        [
            transport.input(),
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
    )


def build_worker(built: AgentPipeline, **worker_kwargs: Any) -> PipelineWorker:
    params = worker_kwargs.pop("params", None) or PipelineParams(enable_metrics=True, enable_usage_metrics=True)
    return PipelineWorker(built.pipeline, params=params, **worker_kwargs)
