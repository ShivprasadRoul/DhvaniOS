"""Provider name -> Pipecat service. The only place vendors are named.

Two ways to add a vendor:

1. Pipecat already supports it -> register a native builder:

       @register("tts", "rime", env_key="RIME_API_KEY", extra="rime")
       def _rime(ctx):
           from pipecat.services.rime.tts import RimeTTSService
           return RimeTTSService(api_key=ctx.api_key, settings=RimeTTSService.Settings(**ctx.settings("voice", "model")))

2. Pipecat lacks it -> implement `core.providers.base.TTSProvider`/`STTProvider`
   and register it bridged:

       register_bridged_tts("murf", lambda key, choice: MurfTTSProvider(key), env_key="MURF_API_KEY")

Vendor imports stay inside builders so a missing optional dependency only
fails when that vendor is actually chosen.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Callable, Literal, Mapping, Optional

from pipecat.processors.frame_processor import FrameProcessor

from core.agent.config import AgentConfig, ProviderChoice
from core.providers.base import STTProvider, STTSettings, TTSProvider, VoiceSettings

Slot = Literal["stt", "llm", "tts"]
Secrets = Mapping[str, str]


class ProviderError(RuntimeError):
    """Unknown provider, missing key or missing optional dependency."""


@dataclass
class BuildContext:
    choice: ProviderChoice
    agent: AgentConfig
    api_key: str
    system_prompt: str = ""

    def settings(self, *fields: str) -> dict[str, Any]:
        """The given ProviderChoice fields that are set, ready for a Pipecat Settings(...)."""
        values = {f: getattr(self.choice, f) for f in fields}
        return {k: v for k, v in values.items() if v is not None}


Builder = Callable[[BuildContext], FrameProcessor]


@dataclass
class ProviderSpec:
    slot: Slot
    name: str
    build: Builder
    env_key: Optional[str] = None
    extra: Optional[str] = None
    bridged: bool = False


_REGISTRY: dict[tuple[str, str], ProviderSpec] = {}

# ProviderChoice.options keys that configure the connection, not the request payload.
_CONNECTION_OPTIONS = {"api_key", "base_url", "sample_rate"}


def _payload_options(choice: ProviderChoice) -> dict[str, Any]:
    return {k: v for k, v in choice.options.items() if k not in _CONNECTION_OPTIONS}


def register(slot: Slot, name: str, *, env_key: Optional[str] = None, extra: Optional[str] = None):
    """Decorator registering a native Pipecat service builder."""

    def wrap(fn: Builder) -> Builder:
        _REGISTRY[(slot, name)] = ProviderSpec(slot, name, fn, env_key, extra)
        return fn

    return wrap


def register_bridged_tts(
    name: str, factory: Callable[[str, ProviderChoice], TTSProvider], *, env_key: Optional[str] = None
) -> None:
    from core.runtime.bridge import BridgedTTSService

    def build(ctx: BuildContext) -> FrameProcessor:
        voice = VoiceSettings(
            voice=ctx.choice.voice,
            model=ctx.choice.model,
            language=ctx.choice.language,
            options=_payload_options(ctx.choice),
        )
        return BridgedTTSService(factory(ctx.api_key, ctx.choice), voice)

    _REGISTRY[("tts", name)] = ProviderSpec("tts", name, build, env_key, bridged=True)


def register_bridged_stt(
    name: str, factory: Callable[[str, ProviderChoice], STTProvider], *, env_key: Optional[str] = None
) -> None:
    from core.runtime.bridge import BridgedSTTService

    def build(ctx: BuildContext) -> FrameProcessor:
        settings = STTSettings(
            model=ctx.choice.model, language=ctx.choice.language, options=_payload_options(ctx.choice)
        )
        return BridgedSTTService(factory(ctx.api_key, ctx.choice), settings)

    _REGISTRY[("stt", name)] = ProviderSpec("stt", name, build, env_key, bridged=True)


def available(slot: Optional[Slot] = None) -> list[ProviderSpec]:
    return [s for s in _REGISTRY.values() if slot is None or s.slot == slot]


def check_service(slot: Slot, agent: AgentConfig, *, secrets: Optional[Secrets] = None) -> ProviderSpec:
    """Resolve a slot's provider and its key without building anything (cheap pre-flight check)."""
    choice: ProviderChoice = getattr(agent, slot)
    spec = _REGISTRY.get((slot, choice.provider))
    if spec is None:
        names = ", ".join(sorted(s.name for s in available(slot)))
        raise ProviderError(f"Unknown {slot} provider {choice.provider!r}. Available: {names}")
    secrets = os.environ if secrets is None else secrets
    if spec.env_key and not (choice.options.get("api_key") or secrets.get(spec.env_key)):
        raise ProviderError(f"{slot} provider {choice.provider!r} needs {spec.env_key}")
    return spec


def build_service(
    slot: Slot,
    agent: AgentConfig,
    *,
    secrets: Optional[Secrets] = None,
    system_prompt: str = "",
) -> FrameProcessor:
    choice: ProviderChoice = getattr(agent, slot)
    spec = check_service(slot, agent, secrets=secrets)
    secrets = os.environ if secrets is None else secrets
    api_key = choice.options.get("api_key") or (secrets.get(spec.env_key) if spec.env_key else None)

    ctx = BuildContext(choice=choice, agent=agent, api_key=api_key or "", system_prompt=system_prompt)
    try:
        return spec.build(ctx)
    except ModuleNotFoundError as e:
        hint = f' Install it with: uv add "pipecat-ai[{spec.extra}]"' if spec.extra else ""
        raise ProviderError(f"{slot} provider {choice.provider!r} is missing a dependency: {e}.{hint}") from e


# ---------------------------------------------------------------------------
# Native Pipecat services
# ---------------------------------------------------------------------------


@register("stt", "deepgram", env_key="DEEPGRAM_API_KEY", extra="deepgram")
def _deepgram_stt(ctx: BuildContext):
    from pipecat.services.deepgram.stt import DeepgramSTTService

    return DeepgramSTTService(
        api_key=ctx.api_key, settings=DeepgramSTTService.Settings(**ctx.settings("model", "language"))
    )


@register("stt", "elevenlabs", env_key="ELEVENLABS_API_KEY")
def _elevenlabs_stt(ctx: BuildContext):
    from pipecat.services.elevenlabs.stt import ElevenLabsRealtimeSTTService

    model = ctx.choice.model or "scribe_v2_realtime"
    if not model.endswith("_realtime"):  # streaming needs the realtime Scribe variant
        model = f"{model}_realtime"
    return ElevenLabsRealtimeSTTService(
        api_key=ctx.api_key,
        settings=ElevenLabsRealtimeSTTService.Settings(model=model, **ctx.settings("language")),
    )


@register("stt", "openai", env_key="OPENAI_API_KEY", extra="openai")
def _openai_stt(ctx: BuildContext):
    from pipecat.services.openai.stt import OpenAISTTService

    return OpenAISTTService(api_key=ctx.api_key, settings=OpenAISTTService.Settings(**ctx.settings("model")))


@register("llm", "openai", env_key="OPENAI_API_KEY", extra="openai")
def _openai_llm(ctx: BuildContext):
    from pipecat.services.openai.llm import OpenAILLMService

    return OpenAILLMService(
        api_key=ctx.api_key,
        settings=OpenAILLMService.Settings(
            model=ctx.choice.model or "gpt-4o-mini",
            system_instruction=ctx.system_prompt,
            temperature=ctx.agent.temperature,
            max_tokens=ctx.agent.max_tokens,
        ),
    )


@register("llm", "http")
def _http_brain(ctx: BuildContext):
    """A custom agent behind HTTP: options = {"url": ..., "headers": {...}}."""
    from core.agent.brain import HTTPBrain
    from core.runtime.brain_service import BrainLLMService

    url = ctx.choice.options.get("url")
    if not url:
        raise ProviderError('llm provider "http" needs options.url')
    brain = HTTPBrain(url, headers=ctx.choice.options.get("headers"))
    return BrainLLMService(brain, instructions=ctx.system_prompt)


@register("tts", "cartesia", env_key="CARTESIA_API_KEY")
def _cartesia_tts(ctx: BuildContext):
    from pipecat.services.cartesia.tts import CartesiaTTSService

    return CartesiaTTSService(
        api_key=ctx.api_key, settings=CartesiaTTSService.Settings(**ctx.settings("voice", "model"))
    )


@register("tts", "elevenlabs", env_key="ELEVENLABS_API_KEY")
def _elevenlabs_tts(ctx: BuildContext):
    from pipecat.services.elevenlabs.dialogue.tts import ElevenLabsDialogueTTSService
    from pipecat.services.elevenlabs.tts import ElevenLabsTTSService

    model = ctx.choice.model or "eleven_flash_v2_5"
    # Eleven v3/v4 are only served by the Text-to-Dialogue WebSocket (classic one returns HTTP 400).
    voice = ctx.choice.voice or "21m00Tcm4TlvDq8ikWAM"
    if model.startswith(("eleven_v3", "eleven_v4")):
        return ElevenLabsDialogueTTSService(
            api_key=ctx.api_key, settings=ElevenLabsDialogueTTSService.Settings(voice=voice, model=model)
        )
    return ElevenLabsTTSService(api_key=ctx.api_key, settings=ElevenLabsTTSService.Settings(voice=voice, model=model))


@register("tts", "openai", env_key="OPENAI_API_KEY", extra="openai")
def _openai_tts(ctx: BuildContext):
    from pipecat.services.openai.tts import OpenAITTSService

    return OpenAITTSService(
        api_key=ctx.api_key,
        settings=OpenAITTSService.Settings(voice=ctx.choice.voice or "alloy", **ctx.settings("model")),
    )


# ---------------------------------------------------------------------------
# Bridged (our own providers)
# ---------------------------------------------------------------------------


def _murf(api_key: str, choice: ProviderChoice) -> TTSProvider:
    from core.providers.murf import GLOBAL_URL, MurfTTSProvider

    return MurfTTSProvider(api_key, base_url=choice.options.get("base_url", GLOBAL_URL))


register_bridged_tts("murf", _murf, env_key="MURF_API_KEY")


def _hume(api_key: str, choice: ProviderChoice) -> TTSProvider:
    from core.providers.hume import BASE_URL, SAMPLE_RATE, HumeTTSProvider

    return HumeTTSProvider(
        api_key,
        base_url=choice.options.get("base_url", BASE_URL),
        sample_rate=int(choice.options.get("sample_rate", SAMPLE_RATE)),
    )


register_bridged_tts("hume", _hume, env_key="HUME_API_KEY")
