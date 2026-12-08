"""Local dev runner: talk to a DhvaniOS agent in the browser.

    uv run dev/run_agent.py                 # model-driven agent (OpenAI + tools)
    uv run dev/run_agent.py --brain rules   # custom brain example (no LLM)

Open http://localhost:7860/client and click Connect.

Keys and models come from dev/dev.env (git-ignored; copy dev/dev.env.example)
or a repo-root .env. Providers default to ElevenLabs STT/TTS + OpenAI.
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / "dev" / "dev.env", override=True)
load_dotenv(ROOT / ".env", override=True)

# Pull our flag out before Pipecat's runner parses argv.
BRAIN = None
if "--brain" in sys.argv:
    i = sys.argv.index("--brain")
    BRAIN = sys.argv[i + 1] if i + 1 < len(sys.argv) else "rules"
    del sys.argv[i : i + 2]

from pipecat.runner.types import RunnerArguments  # noqa: E402
from pipecat.runner.utils import create_transport  # noqa: E402
from pipecat.transports.base_transport import TransportParams  # noqa: E402

from core.agent import BrainRequest, ProviderChoice, VoiceAgent  # noqa: E402
from core.runtime import run_session  # noqa: E402


def make_agent() -> VoiceAgent:
    agent = VoiceAgent(
        name="Dhvani",
        prompt=(
            "You are a helpful assistant in a voice conversation. Your replies are "
            "spoken aloud, so keep them short and avoid lists, emojis or markdown."
        ),
        greeting="Hi, I'm Dhvani. How can I help?",
        stt=ProviderChoice(provider=os.getenv("STT_PROVIDER", "elevenlabs"), model=os.getenv("STT_MODEL")),
        llm=ProviderChoice(provider="openai", model=os.getenv("LLM_MODEL", "gpt-4o-mini")),
        tts=ProviderChoice(
            provider=os.getenv("TTS_PROVIDER", "elevenlabs"),
            model=os.getenv("TTS_MODEL"),
            voice=os.getenv("TTS_VOICE") or os.getenv("ELEVENLABS_VOICE_ID"),
        ),
        brain=rules_brain if BRAIN == "rules" else None,
    )

    @agent.tool(description="Get the current weather for a city")
    async def get_weather(city: str) -> dict:
        return {"city": city, "conditions": "sunny", "temperature_c": 28}

    return agent


async def rules_brain(request: BrainRequest):
    """Example custom brain: plain Python, no LLM. Uses the agent's tool itself."""
    text = request.last_user_text.lower()
    if "weather" in text:
        city = text.rsplit(" in ", 1)[-1].strip(" ?.!") if " in " in text else "Pune"
        weather = next(t for t in request.tools if t.name == "get_weather")
        import json

        data = json.loads(await weather.execute({"city": city.title()}))
        yield f"It's {data['conditions']} in {data['city']}, "
        yield f"about {data['temperature_c']} degrees."
    else:
        yield f"I'm a rules-based brain. You said: {request.last_user_text}"


async def bot(runner_args: RunnerArguments):
    transport = await create_transport(
        runner_args, {"webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True)}
    )
    await run_session(make_agent(), transport, handle_sigint=runner_args.handle_sigint)


def check_config() -> None:
    """Fail at startup (not on first Connect) if a provider or key is missing."""
    from core.runtime import ProviderError, build_service

    agent = make_agent()
    slots = ("stt", "tts") if agent.brain else ("stt", "llm", "tts")
    try:
        for slot in slots:
            build_service(slot, agent.config, system_prompt=agent.system_prompt)
    except ProviderError as e:
        sys.exit(f"Config error: {e}. Set it in dev/dev.env (see dev/dev.env.example).")


if __name__ == "__main__":
    check_config()
    from pipecat.runner.run import main

    main()
