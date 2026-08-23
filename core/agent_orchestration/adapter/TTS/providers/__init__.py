"""Concrete TTS provider implementations."""

from core.agent_orchestration.adapter.TTS.providers.elevenlabs import ElevenLabsTTSProvider
from core.agent_orchestration.adapter.TTS.providers.cartesia import CartesiaTTSProvider
from core.agent_orchestration.adapter.TTS.providers.openai import OpenAITTSProvider
from core.agent_orchestration.adapter.TTS.providers.deepgram_aura import DeepgramAuraTTSProvider
from core.agent_orchestration.adapter.TTS.providers.google import GoogleTTSProvider
from core.agent_orchestration.adapter.TTS.providers.azure import AzureTTSProvider
from core.agent_orchestration.adapter.TTS.providers.amazon_polly import AmazonPollyProvider
from core.agent_orchestration.adapter.TTS.providers.hume_ai import HumeAITTSProvider
from core.agent_orchestration.adapter.TTS.providers.rime import RimeTTSProvider
from core.agent_orchestration.adapter.TTS.providers.murf_ai import MurfAITTSProvider
from core.agent_orchestration.adapter.TTS.providers.smallest_ai import SmallestAITTSProvider
from core.agent_orchestration.adapter.TTS.providers.sarvam_ai import SarvamAITTSProvider

__all__ = [
    "ElevenLabsTTSProvider",
    "CartesiaTTSProvider",
    "OpenAITTSProvider",
    "DeepgramAuraTTSProvider",
    "GoogleTTSProvider",
    "AzureTTSProvider",
    "AmazonPollyProvider",
    "HumeAITTSProvider",
    "RimeTTSProvider",
    "MurfAITTSProvider",
    "SmallestAITTSProvider",
    "SarvamAITTSProvider",
]
