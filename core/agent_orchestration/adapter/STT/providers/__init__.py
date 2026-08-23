"""Concrete STT provider implementations."""

from core.agent_orchestration.adapter.STT.providers.deepgram import DeepgramSTTProvider
from core.agent_orchestration.adapter.STT.providers.openai import OpenAISTTProvider
from core.agent_orchestration.adapter.STT.providers.elevenlabs import ElevenLabsSTTProvider
from core.agent_orchestration.adapter.STT.providers.assemblyai import AssemblyAISTTProvider
from core.agent_orchestration.adapter.STT.providers.speechmatics import SpeechmaticsSTTProvider

__all__ = [
    "DeepgramSTTProvider",
    "OpenAISTTProvider",
    "ElevenLabsSTTProvider",
    "AssemblyAISTTProvider",
    "SpeechmaticsSTTProvider",
]
