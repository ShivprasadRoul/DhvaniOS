"""Session tokens: signing, and what the API lets a front end do with (or without) one."""

import time

import httpx
import pytest

from src.main import create_app
from src.services.tokens import SessionTokens, TokenError
from src.settings import Settings
from tests.test_api import AGENT, KEYS, MemoryStateStore, fake_runner


# -- signing ---------------------------------------------------------------------


def test_token_is_for_one_session_and_expires():
    tokens = SessionTokens("secret", ttl_secs=60)
    token, expires = tokens.issue("s1")
    assert token.startswith("v1.") and expires > time.time()
    tokens.verify(token, "s1")

    with pytest.raises(TokenError, match="another session"):
        tokens.verify(token, "s2")

    old, _ = tokens.issue("s1", now=time.time() - 120)
    with pytest.raises(TokenError, match="expired"):
        tokens.verify(old, "s1")
    tokens.verify(old, "s1", allow_expired=True)


@pytest.mark.parametrize("bad", [None, "", "abc", "v1.x.y", "v2.a.b"])
def test_missing_or_malformed_tokens_are_rejected(bad):
    with pytest.raises(TokenError):
        SessionTokens("secret").verify(bad, "s1")


def test_forged_or_foreign_tokens_are_rejected():
    mine = SessionTokens("secret")
    token, _ = mine.issue("s1")
    version, body, sig = token.split(".")
    forged_body = body[:-2] + ("AA" if body[-2:] != "AA" else "BB")
    with pytest.raises(TokenError, match="Invalid"):
        mine.verify(f"{version}.{forged_body}.{sig}", "s1")
    with pytest.raises(TokenError, match="Invalid"):
        SessionTokens("other-secret").verify(token, "s1")
    # Without a configured secret each process makes its own.
    assert SessionTokens(None).generated and not mine.generated


# -- API -------------------------------------------------------------------------


async def make_api(tmp_path, **settings):
    s = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db",
        serve_client=False,
        session_token_secret="test-secret",
        drain_timeout_secs=1,
        **settings,
    )
    return create_app(s, state=MemoryStateStore(), runner=fake_runner, secrets=KEYS)


@pytest.fixture
async def api(tmp_path):
    app = await make_api(tmp_path)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            client.app = app  # type: ignore[attr-defined]
            agent = (await client.post("/agents", json=AGENT)).json()
            client.agent_id = agent["id"]  # type: ignore[attr-defined]
            yield client


async def new_session(api) -> dict:
    r = await api.post("/sessions", json={"agent_id": api.agent_id})
    assert r.status_code == 201, r.text
    return r.json()


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_create_returns_a_token_for_the_session(api):
    s = await new_session(api)
    api.app.state.manager.tokens.verify(s["session_token"], s["session_id"])
    assert s["session_token_expires_at"].startswith(time.strftime("%Y"))


async def test_connecting_needs_the_sessions_token(api):
    s = await new_session(api)
    other = await new_session(api)
    offer = f"/sessions/{s['session_id']}/api/offer"
    sdp = {"sdp": "v=0", "type": "offer"}

    r = await api.post(offer, json=sdp)
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    assert r.json()["detail"] == "A session token is required"

    r = await api.post(offer, json=sdp, headers=bearer(other["session_token"]))
    assert r.status_code == 401 and "another session" in r.json()["detail"]

    r = await api.patch(offer, json={"pc_id": "x", "candidates": []})
    assert r.status_code == 401

    # With the right token, the request gets past the check (and fails later: unknown peer).
    r = await api.patch(offer, json={"pc_id": "x", "candidates": []}, headers=bearer(s["session_token"]))
    assert r.status_code == 404


async def test_expired_token_can_not_start_a_connection_but_can_finish_one(api):
    s = await new_session(api)
    sid = s["session_id"]
    old, _ = api.app.state.manager.tokens.issue(sid, now=time.time() - 3600)
    offer = f"/sessions/{sid}/api/offer"

    r = await api.post(offer, json={"sdp": "v=0", "type": "offer"}, headers=bearer(old))
    assert r.status_code == 401 and r.json()["detail"] == "Session token expired"

    # Renegotiating an existing connection and trickling ICE may happen late in a long call.
    r = await api.post(offer, json={"sdp": "v=0", "type": "offer", "pc_id": "x"}, headers=bearer(old))
    assert r.status_code == 404  # past the token check: no such peer
    r = await api.patch(offer, json={"pc_id": "x", "candidates": []}, headers=bearer(old))
    assert r.status_code == 404

    r = await api.post(f"/sessions/{sid}/end", headers=bearer(old))
    assert r.status_code == 200 and r.json()["end_reason"] == "ended_by_api"


async def test_ending_needs_the_token(api):
    s = await new_session(api)
    r = await api.post(f"/sessions/{s['session_id']}/end")
    assert r.status_code == 401
    assert (await api.get(f"/sessions/{s['session_id']}")).json()["status"] == "created"


async def test_forwarded_header_does_not_skip_the_check(api):
    s = await new_session(api)
    r = await api.post(f"/sessions/{s['session_id']}/end", headers={"x-dhvani-forwarded": "w9"})
    assert r.status_code == 401


async def test_start_sets_a_cookie_for_the_prebuilt_client(api):
    r = await api.post("/start", json={"body": {"agent_id": api.agent_id}})
    sid = r.json()["sessionId"]
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("dhvani_session_token=v1.")
    assert f"Path=/sessions/{sid}" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie

    # The client sends the cookie back on that session's URLs (and only there).
    r = await api.post(f"/sessions/{sid}/end")
    assert r.status_code == 200 and r.json()["status"] == "ended"


async def test_tokens_can_be_turned_off(tmp_path):
    app = await make_api(tmp_path, require_session_token=False)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            agent = (await client.post("/agents", json=AGENT)).json()
            sid = (await client.post("/sessions", json={"agent_id": agent["id"]})).json()["session_id"]
            assert (await client.post(f"/sessions/{sid}/end")).status_code == 200
