"""Several workers: session placement, forwarding between workers, draining, lost workers.

Two app instances share one database and one (fake) Redis, and reach each other
over an in-memory network at http://w1 and http://w2, as two processes behind a
load balancer would.
"""

import asyncio
import contextlib
from types import SimpleNamespace

import fakeredis
import httpx
import pytest

from src.main import create_app
from src.services.state import MemoryStateStore, RedisStateStore
from src.settings import Settings
from tests.test_api import AGENT, KEYS, FakeCall, fake_runner


class Network(httpx.AsyncBaseTransport):
    """Routes requests to the app named by the URL's host, and records them."""

    def __init__(self) -> None:
        self.apps: dict = {}
        self.log: list[tuple[str, str, str, bool]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        self.log.append((host, request.method, request.url.path, "x-dhvani-forwarded" in request.headers))
        return await httpx.ASGITransport(app=self.apps[host]).handle_async_request(request)

    def forwarded(self) -> list[tuple[str, str, str]]:
        return [(h, m, p) for h, m, p, fwd in self.log if fwd]


@pytest.fixture
async def cluster(tmp_path):
    server = fakeredis.FakeServer()
    net = Network()
    async with contextlib.AsyncExitStack() as stack:
        http = await stack.enter_async_context(httpx.AsyncClient(transport=net))
        for name in ("w1", "w2"):
            settings = Settings(
                database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db",
                serve_client=False,
                max_sessions=2,
                worker_id=name,
                worker_url=f"http://{name}",
                heartbeat_secs=60,
                drain_timeout_secs=1,
                session_token_secret="shared-secret",
            )
            store = RedisStateStore(fakeredis.FakeAsyncRedis(server=server, decode_responses=True), ttl_secs=60)
            app = create_app(settings, state=store, runner=fake_runner, secrets=KEYS, http=http)
            await stack.enter_async_context(app.router.lifespan_context(app))
            net.apps[name] = app
        clients = {
            n: await stack.enter_async_context(httpx.AsyncClient(transport=net, base_url=f"http://{n}"))
            for n in net.apps
        }
        agent = (await clients["w1"].post("/agents", json=AGENT)).json()
        yield SimpleNamespace(net=net, apps=net.apps, w1=clients["w1"], w2=clients["w2"], agent=agent)


def manager(c, name):
    return c.apps[name].state.manager


def auth(c, session_id) -> dict:
    return {"Authorization": f"Bearer {manager(c, 'w1').tokens.issue(session_id)[0]}"}


async def create(client, agent_id) -> httpx.Response:
    return await client.post("/sessions", json={"agent_id": agent_id})


async def owner(c, session_id) -> str:
    return (await manager(c, "w1").state.get(session_id))["worker"]


async def connect(c, session_id, call: FakeCall) -> None:
    """What the owner does when the client's offer arrives (without real WebRTC)."""
    m = manager(c, await owner(c, session_id))
    row = await m._load(session_id)
    m.start(session_id, row.agent_config, call)
    await asyncio.wait_for(call.connected.wait(), 2)


async def test_workers_register_and_report_capacity(cluster):
    body = (await cluster.w1.get("/cluster")).json()
    assert [w["id"] for w in body["workers"]] == ["w1", "w2"]
    assert body["capacity"] == 4 and body["in_use"] == 0 and body["utilization"] == 0
    me = (await cluster.w2.get("/worker")).json()
    assert me["id"] == "w2" and me["url"] == "http://w2" and me["free"] == 2
    assert (await cluster.w1.get("/health/ready")).json() == {"ready": True, "worker": "w1"}


async def test_sessions_spread_across_workers_until_full(cluster):
    ids = []
    for _ in range(4):
        r = await create(cluster.w1, cluster.agent["id"])
        assert r.status_code == 201, r.text
        ids.append(r.json()["session_id"])
    assert sorted([await owner(cluster, i) for i in ids]) == ["w1", "w1", "w2", "w2"]

    body = (await cluster.w2.get("/cluster")).json()
    assert body["in_use"] == 4 and body["free"] == 0 and body["utilization"] == 1.0
    assert all(w["reserved"] == 2 for w in body["workers"])

    r = await create(cluster.w2, cluster.agent["id"])
    assert r.status_code == 503 and "full" in r.json()["detail"]

    # Ending a session that never connected frees its slot.
    await cluster.w2.post(f"/sessions/{ids[0]}/end", headers=auth(cluster, ids[0]))
    assert (await create(cluster.w2, cluster.agent["id"])).status_code == 201


async def test_connecting_turns_a_reservation_into_a_live_call(cluster):
    session_id = (await create(cluster.w1, cluster.agent["id"])).json()["session_id"]
    name = await owner(cluster, session_id)
    call = FakeCall()
    await connect(cluster, session_id, call)
    me = (await cluster.w1.get("/cluster")).json()["workers"]
    mine = next(w for w in me if w["id"] == name)
    assert mine["active"] == 1 and mine["reserved"] == 0
    call.hang_up.set()


async def test_signalling_and_end_are_forwarded_to_the_owner(cluster):
    # w1 drains, so the session lands on w2; requests still go to w1 (as a load balancer might).
    await cluster.w1.post("/worker/drain")
    session_id = (await create(cluster.w1, cluster.agent["id"])).json()["session_id"]
    assert await owner(cluster, session_id) == "w2"

    r = await cluster.w1.patch(f"/sessions/{session_id}/api/offer", json={"pc_id": "nope", "candidates": []}, headers=auth(cluster, session_id))
    assert r.status_code == 404 and r.json()["detail"] == "Unknown peer connection for this session"
    assert ("w2", "PATCH", f"/sessions/{session_id}/api/offer") in cluster.net.forwarded()

    call = FakeCall()
    await connect(cluster, session_id, call)
    r = await cluster.w1.post(f"/sessions/{session_id}/end", headers=auth(cluster, session_id))
    assert r.status_code == 200 and r.json()["status"] == "ended" and r.json()["end_reason"] == "ended_by_api"
    assert ("w2", "POST", f"/sessions/{session_id}/end") in cluster.net.forwarded()
    assert not manager(cluster, "w2").is_live(session_id)


async def test_requests_for_own_sessions_are_not_forwarded(cluster):
    session_id = (await create(cluster.w1, cluster.agent["id"])).json()["session_id"]
    mine = cluster.w1 if await owner(cluster, session_id) == "w1" else cluster.w2
    await mine.post(f"/sessions/{session_id}/end", headers=auth(cluster, session_id))
    assert cluster.net.forwarded() == []


async def test_draining_worker_takes_no_new_sessions(cluster):
    r = await cluster.w2.post("/worker/drain")
    assert r.json()["draining"] is True and r.json()["free"] == 0
    assert (await cluster.w2.get("/health/ready")).status_code == 503

    body = (await cluster.w1.get("/cluster")).json()
    assert body["capacity"] == 2  # w2's slots no longer count

    # New sessions all go to w1, even when created on w2.
    ids = [(await create(cluster.w2, cluster.agent["id"])).json()["session_id"] for _ in range(2)]
    assert [await owner(cluster, i) for i in ids] == ["w1", "w1"]
    assert (await create(cluster.w2, cluster.agent["id"])).status_code == 503


async def test_drain_and_wait_returns_when_calls_finish(cluster):
    m2 = manager(cluster, "w2")
    await cluster.w1.post("/worker/drain")  # so the session lands on w2
    session_id = (await create(cluster.w2, cluster.agent["id"])).json()["session_id"]
    call = FakeCall()
    await connect(cluster, session_id, call)

    waiter = asyncio.create_task(m2.drain(wait=True, timeout=5))
    await asyncio.sleep(0.3)
    assert not waiter.done()  # the call is still going
    call.hang_up.set()
    assert await asyncio.wait_for(waiter, 3) is True
    assert (await cluster.w1.get(f"/sessions/{session_id}")).json()["end_reason"] == "completed"


async def test_shutdown_lets_live_calls_finish(cluster):
    m2 = manager(cluster, "w2")
    await cluster.w1.post("/worker/drain")
    session_id = (await create(cluster.w2, cluster.agent["id"])).json()["session_id"]
    call = FakeCall()
    await connect(cluster, session_id, call)

    stopping = asyncio.create_task(m2.shutdown())
    await asyncio.sleep(0.2)
    call.hang_up.set()  # the caller finishes within drain_timeout_secs
    await asyncio.wait_for(stopping, 3)
    body = (await cluster.w1.get(f"/sessions/{session_id}")).json()
    assert body["status"] == "ended" and body["end_reason"] == "completed"
    assert [w["id"] for w in (await cluster.w1.get("/cluster")).json()["workers"]] == ["w1"]


async def test_calls_of_a_lost_worker_are_marked_failed(cluster):
    m1 = manager(cluster, "w1")
    session_id = (await create(cluster.w1, cluster.agent["id"])).json()["session_id"]
    # As if a worker that no longer heartbeats had been running it.
    await m1._update(session_id, status="active")
    await m1.state.put(session_id, {"status": "active", "worker": "ghost"})

    assert await m1.reap_lost_sessions() == 1
    body = (await cluster.w1.get(f"/sessions/{session_id}")).json()
    assert body["status"] == "failed" and body["end_reason"] == "worker_lost" and body["live"] is None


async def test_ending_a_call_whose_worker_is_gone_records_the_loss(cluster):
    m1 = manager(cluster, "w1")
    session_id = (await create(cluster.w1, cluster.agent["id"])).json()["session_id"]
    await m1._update(session_id, status="active")
    await m1.state.put(session_id, {"status": "active", "worker": "ghost"})
    r = await cluster.w2.post(f"/sessions/{session_id}/end", headers=auth(cluster, session_id))
    assert r.status_code == 200 and r.json()["end_reason"] == "worker_lost"


# -- registry storage -------------------------------------------------------------


@pytest.mark.parametrize("make", [MemoryStateStore, lambda: RedisStateStore(fakeredis.FakeAsyncRedis(decode_responses=True))])
async def test_registry_entries_and_reservations_expire(make):
    store = make()
    await store.put_worker("a", {"url": "http://a", "capacity": 3}, ttl_secs=0.1)
    await store.put_worker("b", {"url": "", "capacity": 1}, ttl_secs=60)
    assert [w["id"] for w in await store.workers()] == ["a", "b"]
    assert (await store.workers())[0]["capacity"] == "3"

    await store.reserve("b", "s1", ttl_secs=0.1)
    await store.reserve("b", "s2", ttl_secs=60)
    assert await store.reserved("b") == 2
    await asyncio.sleep(0.2)
    assert [w["id"] for w in await store.workers()] == ["b"]  # a stopped heartbeating
    assert await store.reserved("b") == 1  # s1's client never connected
    await store.release("b", "s2")
    assert await store.reserved("b") == 0

    await store.remove_worker("b")
    assert await store.workers() == []
    await store.close()
