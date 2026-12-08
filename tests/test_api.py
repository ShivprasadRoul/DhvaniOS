"""API: agent CRUD, session lifecycle and transcripts, /start, live state. SQLite + a fake voice runner."""

import asyncio
from typing import Any

import fakeredis
import httpx
import pytest

from core.runtime import SessionControl, SessionHooks
from src.main import create_app
from src.services.state import MemoryStateStore, RedisStateStore
from src.settings import Settings

KEYS = {"DEEPGRAM_API_KEY": "k", "OPENAI_API_KEY": "k", "CARTESIA_API_KEY": "k", "ELEVENLABS_API_KEY": "k"}


class FakeCall:
    """Stands in for a WebRTC transport: the test decides when the caller hangs up."""

    def __init__(self, turns=(("assistant", "Hi, how can I help?"), ("user", "What's the weather?"))):
        self.turns = turns
        self.hang_up = asyncio.Event()
        self.connected = asyncio.Event()


async def fake_runner(agent, transport: FakeCall, *, hooks: SessionHooks, control: SessionControl, **_: Any):
    if getattr(transport, "fail", False):
        raise RuntimeError("TTS exploded")
    assert hooks.on_connected and hooks.on_message
    await hooks.on_connected()
    for role, text in transport.turns:
        await hooks.on_message(role, text, {"interrupted": role == "assistant" and "interrupt" in text})
    transport.connected.set()
    if getattr(transport, "agent_hangs_up", False):
        control.ended_by_agent = True
        return
    while not (transport.hang_up.is_set() or control.stop_requested):
        await asyncio.sleep(0.01)


@pytest.fixture
async def api(tmp_path):
    settings = Settings(database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db", serve_client=False, max_sessions=2, drain_timeout_secs=1, session_token_secret="test-secret")
    app = create_app(settings, state=MemoryStateStore(), runner=fake_runner, secrets=KEYS)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            client.app = app  # type: ignore[attr-defined]
            yield client


AGENT = {
    "name": "Support",
    "prompt": "Help with orders.",
    "greeting": "Hi!",
    "stt": {"provider": "deepgram"},
    "tts": {"provider": "elevenlabs", "voice": "abc"},
}


def auth(api, session_id: str) -> dict:
    """The session's token, as the front end would send it."""
    return {"Authorization": f"Bearer {api.app.state.manager.tokens.issue(session_id)[0]}"}


async def new_agent(api, **overrides) -> dict:
    r = await api.post("/agents", json={**AGENT, **overrides})
    assert r.status_code == 201, r.text
    return r.json()


async def start_call(api, agent_id: str, call: FakeCall) -> str:
    r = await api.post("/sessions", json={"agent_id": agent_id, "metadata": {"ticket": 7}})
    assert r.status_code == 201, r.text
    session_id = r.json()["session_id"]
    assert r.json()["offer_url"] == f"/sessions/{session_id}/api/offer"
    row = await api.app.state.manager._load(session_id)
    api.app.state.manager.start(session_id, row.agent_config, call)
    return session_id


async def wait_status(api, session_id: str, status: str) -> dict:
    for _ in range(200):
        body = (await api.get(f"/sessions/{session_id}")).json()
        if body["status"] == status:
            return body
        await asyncio.sleep(0.01)
    raise AssertionError(f"session never reached {status}: {body}")


# -- agents ----------------------------------------------------------------------


async def test_agent_crud(api):
    agent = await new_agent(api)
    assert agent["name"] == "Support" and agent["workspace_id"] == "default"
    assert agent["llm"] == {"provider": "openai", "model": "gpt-4o-mini", "voice": None, "language": None, "options": {}}

    got = await api.get(f"/agents/{agent['id']}")
    assert got.json() == agent

    r = await api.patch(f"/agents/{agent['id']}", json={"greeting": "Hello there", "tts": {"provider": "openai"}})
    assert r.status_code == 200
    updated = r.json()
    assert updated["greeting"] == "Hello there" and updated["prompt"] == "Help with orders."
    assert updated["tts"]["provider"] == "openai" and updated["tts"]["voice"] is None  # replaced whole

    await new_agent(api, name="Other", workspace_id="acme")
    assert (await api.get("/agents")).json()["total"] == 2
    listed = (await api.get("/agents", params={"workspace_id": "acme"})).json()
    assert listed["total"] == 1 and listed["items"][0]["name"] == "Other"

    assert (await api.delete(f"/agents/{agent['id']}")).status_code == 204
    assert (await api.get(f"/agents/{agent['id']}")).status_code == 404


async def test_unknown_provider_is_rejected(api):
    r = await api.post("/agents", json={**AGENT, "tts": {"provider": "nope"}})
    assert r.status_code == 422 and "Unknown tts provider 'nope'" in r.text
    agent = await new_agent(api)
    r = await api.patch(f"/agents/{agent['id']}", json={"stt": {"provider": "nope"}})
    assert r.status_code == 422


async def test_invalid_config_is_rejected(api):
    r = await api.post("/agents", json={**AGENT, "max_tool_loops": 0})
    assert r.status_code == 422


# -- sessions --------------------------------------------------------------------


async def test_session_lifecycle_and_transcript(api):
    agent = await new_agent(api)
    call = FakeCall()
    session_id = await start_call(api, agent["id"], call)
    await asyncio.wait_for(call.connected.wait(), 2)

    live = await wait_status(api, session_id, "active")
    assert live["started_at"] and live["metadata"] == {"ticket": 7}
    assert live["live"]["status"] == "active" and live["live"]["turns"] == "2"

    messages = (await api.get(f"/sessions/{session_id}/messages")).json()
    assert [(m["seq"], m["role"], m["content"]) for m in messages] == [
        (1, "assistant", "Hi, how can I help?"),
        (2, "user", "What's the weather?"),
    ]

    ended = (await api.post(f"/sessions/{session_id}/end", headers=auth(api, session_id))).json()
    assert ended["status"] == "ended" and ended["end_reason"] == "ended_by_api"
    assert ended["ended_at"] and ended["live"] is None
    assert not api.app.state.manager.is_live(session_id)


async def test_caller_hang_up_completes_session(api):
    agent = await new_agent(api)
    call = FakeCall(turns=(("assistant", "Let me interrupt"),))
    session_id = await start_call(api, agent["id"], call)
    await asyncio.wait_for(call.connected.wait(), 2)
    call.hang_up.set()
    body = await wait_status(api, session_id, "ended")
    assert body["end_reason"] == "completed"
    assert (await api.get(f"/sessions/{session_id}/messages")).json()[0]["interrupted"] is True


async def test_runtime_error_marks_session_failed(api):
    agent = await new_agent(api)
    call = FakeCall()
    call.fail = True  # type: ignore[attr-defined]
    session_id = await start_call(api, agent["id"], call)
    body = await wait_status(api, session_id, "failed")
    assert body["end_reason"] == "error" and "TTS exploded" in body["error"]


async def test_missing_provider_key_fails_fast(api):
    agent = await new_agent(api, tts={"provider": "murf"})
    r = await api.post("/sessions", json={"agent_id": agent["id"]})
    assert r.status_code == 400 and "MURF_API_KEY" in r.text


async def test_unknown_agent_and_session_404(api):
    assert (await api.post("/sessions", json={"agent_id": "nope"})).status_code == 404
    assert (await api.get("/sessions/nope")).status_code == 404
    assert (await api.get("/sessions/nope/messages")).status_code == 404


async def test_end_before_connect_and_offer_after_end(api):
    agent = await new_agent(api)
    session_id = (await api.post("/sessions", json={"agent_id": agent["id"]})).json()["session_id"]
    ended = (await api.post(f"/sessions/{session_id}/end", headers=auth(api, session_id))).json()
    assert ended["status"] == "ended" and ended["end_reason"] == "ended_by_api"
    r = await api.post(f"/sessions/{session_id}/api/offer", json={"sdp": "v=0", "type": "offer"}, headers=auth(api, session_id))
    assert r.status_code == 409


async def test_ice_patch_for_unknown_peer_is_404(api):
    agent = await new_agent(api)
    session_id = (await api.post("/sessions", json={"agent_id": agent["id"]})).json()["session_id"]
    r = await api.patch(f"/sessions/{session_id}/api/offer", json={"pc_id": "x", "candidates": []}, headers=auth(api, session_id))
    assert r.status_code == 404


async def test_capacity_limit(api):
    agent = await new_agent(api)
    calls = [FakeCall(), FakeCall()]
    ids = [await start_call(api, agent["id"], c) for c in calls]
    r = await api.post("/sessions", json={"agent_id": agent["id"]})
    assert r.status_code == 503
    for i in ids:
        await api.post(f"/sessions/{i}/end", headers=auth(api, i))


async def test_list_sessions_filters(api):
    a, b = await new_agent(api), await new_agent(api, name="B")
    await api.post("/sessions", json={"agent_id": a["id"]})
    s2 = (await api.post("/sessions", json={"agent_id": b["id"]})).json()["session_id"]
    await api.post(f"/sessions/{s2}/end", headers=auth(api, s2))
    assert (await api.get("/sessions", params={"agent_id": a["id"]})).json()["total"] == 1
    ended = (await api.get("/sessions", params={"status": "ended"})).json()
    assert ended["total"] == 1 and ended["items"][0]["id"] == s2


async def test_deleting_agent_keeps_its_sessions(api):
    agent = await new_agent(api)
    session_id = (await api.post("/sessions", json={"agent_id": agent["id"]})).json()["session_id"]
    await api.delete(f"/agents/{agent['id']}")
    body = (await api.get(f"/sessions/{session_id}")).json()
    assert body["agent_id"] is None


# -- prebuilt client /start --------------------------------------------------------


async def test_start_uses_body_or_cookie(api):
    agent = await new_agent(api)
    assert (await api.post("/start", json={"transport": "webrtc"})).status_code == 400

    r = await api.post("/start", json={"body": {"agent_id": agent["id"]}, "enableDefaultIceServers": True})
    assert r.status_code == 200
    assert r.json()["iceConfig"] == {"iceServers": [{"urls": ["stun:stun.l.google.com:19302"]}]}

    r = await api.get(f"/agents/{agent['id']}/client", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/client/"
    r = await api.post("/start", json={"transport": "webrtc"}, cookies={"dhvani_agent_id": agent["id"]})
    session = (await api.get(f"/sessions/{r.json()['sessionId']}")).json()
    assert session["agent_id"] == agent["id"] and session["metadata"] == {"source": "start"}


async def test_health(api):
    body = (await api.get("/health")).json()
    assert body == {"status": "ok", "live_sessions": 0, "database": "ok", "state": "ok"}


# -- state store + settings ---------------------------------------------------------


async def test_redis_state_store():
    store = RedisStateStore(fakeredis.FakeAsyncRedis(decode_responses=True), ttl_secs=60)
    await store.put("s1", {"status": "active", "turns": 2})
    await store.put("s2", {"status": "created"})
    assert (await store.get("s1"))["status"] == "active"
    assert await store.active_ids() == ["s1", "s2"]
    await store.redis.delete("dhvani:session:s2")  # expired, e.g. its process crashed
    assert await store.active_ids() == ["s1"]
    await store.delete("s1")
    assert await store.get("s1") is None and await store.active_ids() == []
    await store.close()


def test_postgres_url_uses_async_driver(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/x")
    assert Settings().database_url == "postgresql+asyncpg://u:p@db:5432/x"


# -- client tools -------------------------------------------------------------------

TOOL = {
    "type": "client",
    "name": "show_product",
    "description": "Show a product card.",
    "parameters": {"type": "object", "properties": {"sku": {"type": "string"}}, "required": ["sku"]},
}


async def test_agent_client_tools_round_trip(api):
    agent = await new_agent(api, tools=[TOOL])
    assert agent["tools"] == [{**TOOL, "timeout_secs": 10.0}]

    r = await api.patch(f"/agents/{agent['id']}", json={"tools": [{**TOOL, "name": "open_checkout"}]})
    assert r.status_code == 200 and [t["name"] for t in r.json()["tools"]] == ["open_checkout"]
    assert (await api.patch(f"/agents/{agent['id']}", json={"greeting": "Yo"})).json()["tools"][0]["name"] == "open_checkout"

    assert (await api.patch(f"/agents/{agent['id']}", json={"tools": [TOOL, TOOL]})).status_code == 422
    assert (await api.post("/agents", json={**AGENT, "tools": [{**TOOL, "name": "bad name"}]})).status_code == 422
    assert (await new_agent(api))["tools"] == []


async def test_tools_client_page(api):
    agent = await new_agent(api, tools=[TOOL])
    r = await api.get(f"/agents/{agent['id']}/tools-client")
    assert r.status_code == 200 and "registerFunctionCallHandler" in r.text
    assert (await api.get("/agents/nope/tools-client")).status_code == 404


async def test_agent_can_hang_up(api):
    agent = await new_agent(api, tools=[{"type": "end_call"}, TOOL])
    assert [t["type"] for t in agent["tools"]] == ["end_call", "client"]
    assert agent["tools"][0]["name"] == "end_call" and "goodbye" in agent["tools"][0]["description"]

    call = FakeCall()
    call.agent_hangs_up = True  # type: ignore[attr-defined]
    session_id = await start_call(api, agent["id"], call)
    body = await wait_status(api, session_id, "ended")
    assert body["end_reason"] == "ended_by_agent"

    r = await api.patch(f"/agents/{agent['id']}", json={"tools": [{"type": "end_call"}, {"type": "end_call"}]})
    assert r.status_code == 422
