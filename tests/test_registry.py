import pytest

from core.agent import AgentConfig, ProviderChoice
from core.runtime.bridge import BridgedTTSService
from core.runtime.brain_service import BrainLLMService
from core.runtime.registry import ProviderError, available, build_service

FAKE_SECRETS = {
    k: "test-key"
    for k in ("DEEPGRAM_API_KEY", "ELEVENLABS_API_KEY", "OPENAI_API_KEY", "CARTESIA_API_KEY", "MURF_API_KEY", "HUME_API_KEY")
}


@pytest.mark.parametrize("spec", available(), ids=lambda s: f"{s.slot}:{s.name}")
def test_every_registered_provider_builds(spec):
    options = {"url": "http://agent.local"} if spec.name == "http" else {}
    config = AgentConfig(**{spec.slot: ProviderChoice(provider=spec.name, options=options)})
    service = build_service(spec.slot, config, secrets=FAKE_SECRETS, system_prompt="sys")
    assert service is not None


def test_unknown_provider_lists_available():
    with pytest.raises(ProviderError, match="Available: .*elevenlabs"):
        build_service("tts", AgentConfig(tts=ProviderChoice(provider="nope")), secrets=FAKE_SECRETS)


def test_missing_key_is_named():
    with pytest.raises(ProviderError, match="MURF_API_KEY"):
        build_service("tts", AgentConfig(tts=ProviderChoice(provider="murf")), secrets={})


def test_api_key_in_options_wins():
    choice = ProviderChoice(provider="murf", options={"api_key": "inline"})
    service = build_service("tts", AgentConfig(tts=choice), secrets={})
    assert service.provider.api_key == "inline"


@pytest.mark.parametrize(
    "model, expected",
    [("eleven_v4_turbo", "ElevenLabsDialogueTTSService"), ("eleven_flash_v2_5", "ElevenLabsTTSService")],
)
def test_elevenlabs_picks_endpoint_by_model(model, expected):
    config = AgentConfig(tts=ProviderChoice(provider="elevenlabs", model=model))
    assert type(build_service("tts", config, secrets=FAKE_SECRETS)).__name__ == expected


def test_elevenlabs_stt_uses_realtime_model():
    config = AgentConfig(stt=ProviderChoice(provider="elevenlabs", model="scribe_v2"))
    service = build_service("stt", config, secrets=FAKE_SECRETS)
    assert service._settings.model == "scribe_v2_realtime"


def test_murf_is_bridged_and_keeps_connection_options_out_of_payload():
    choice = ProviderChoice(provider="murf", voice="Natalie", options={"base_url": "https://in.api.murf.ai", "style": "Calm"})
    service = build_service("tts", AgentConfig(tts=choice), secrets=FAKE_SECRETS)
    assert isinstance(service, BridgedTTSService)
    assert service.provider.base_url == "https://in.api.murf.ai"
    payload = service.provider.build_payload("hi", service._voice)
    assert payload["voiceId"] == "Natalie" and payload["style"] == "Calm"
    assert "base_url" not in payload


def test_http_llm_is_a_brain_and_needs_url():
    config = AgentConfig(llm=ProviderChoice(provider="http", options={"url": "http://agent.local"}))
    assert isinstance(build_service("llm", config, system_prompt="sys"), BrainLLMService)
    with pytest.raises(ProviderError, match="options.url"):
        build_service("llm", AgentConfig(llm=ProviderChoice(provider="http")))


def test_hume_is_bridged_with_configurable_sample_rate():
    choice = ProviderChoice(provider="hume", voice="Kora", options={"sample_rate": 24000, "description": "upbeat"})
    service = build_service("tts", AgentConfig(tts=choice), secrets={"HUME_API_KEY": "k"})
    assert isinstance(service, BridgedTTSService)
    assert service.provider.sample_rate == 24000
    payload = service.provider.build_payload("hi", service._voice)
    assert payload["utterances"][0]["description"] == "upbeat" and "sample_rate" not in payload


def test_hume_needs_its_key():
    with pytest.raises(ProviderError, match="HUME_API_KEY"):
        build_service("tts", AgentConfig(tts=ProviderChoice(provider="hume")), secrets={})
