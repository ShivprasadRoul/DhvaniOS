"""SessionManager: starts voice sessions for stored agents and records what happens.

Flow (same as Pipecat's own client expects):

    POST /sessions {agent_id}              -> session row (status "created"), keys checked
    POST /sessions/{id}/api/offer {sdp}    -> WebRTC answer; the bot starts on this connection
    PATCH /sessions/{id}/api/offer         -> trickled ICE candidates
    client connects                         -> status "active", greeting spoken
    each finished turn                      -> a row in `messages`
    client leaves / agent hangs up /
    POST .../end / error                    -> status "ended" or "failed"

One process (a *worker*) runs each session (Pipecat runs one pipeline per
call); `max_sessions` caps how many a worker takes.

Several workers share one state store (Redis):

- each heartbeats its capacity and load into the worker registry;
- POST /sessions gives the session to the worker with the most free slots and
  reserves a slot there until the client connects;
- the offer, ICE and end requests may land on any worker (behind a load
  balancer); a worker that doesn't own the session forwards them to the owner
  at its WORKER_URL. Only signalling is forwarded: audio flows straight
  between the client and the owner over WebRTC;
- a draining worker takes no new sessions and lets its calls finish;
- sessions of a worker that stopped heartbeating are marked failed (worker_lost).
"""

from __future__ import annotations

import asyncio
import os
import socket
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping, Optional

import httpx
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from core.agent import AgentConfig, VoiceAgent
from core.runtime import ProviderError, SessionControl, SessionHooks, check_service, run_session
from src.db import SessionFactory
from src.models.tables import Agent, Message, Session, utcnow
from src.services.state import LiveStateStore
from src.services.tokens import SessionTokens
from src.settings import Settings

HOST = f"{socket.gethostname()}:{os.getpid()}"
TERMINAL = ("ended", "failed")
LIVE = ("connecting", "active")
FORWARDED = "x-dhvani-forwarded"
"""Header on requests one worker forwards to another (they are never forwarded again)."""


class SessionError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass
class WorkerInfo:
    id: str
    url: str
    capacity: int
    active: int
    reserved: int
    draining: bool

    @property
    def in_use(self) -> int:
        return self.active + self.reserved

    @property
    def free(self) -> int:
        return 0 if self.draining else max(0, self.capacity - self.in_use)


@dataclass
class LiveSession:
    session_id: str
    control: SessionControl = field(default_factory=SessionControl)
    task: Optional["asyncio.Task[None]"] = None
    pc_ids: set[str] = field(default_factory=set)


Runner = Callable[..., Awaitable[None]]
"""Anything with `run_session`'s signature (swapped for a fake in tests)."""


def _webrtc_transport(connection: Any):
    from pipecat.transports.base_transport import TransportParams
    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

    return SmallWebRTCTransport(
        webrtc_connection=connection, params=TransportParams(audio_in_enabled=True, audio_out_enabled=True)
    )


class SessionManager:
    def __init__(
        self,
        db: SessionFactory,
        state: LiveStateStore,
        settings: Settings,
        *,
        secrets: Optional[Mapping[str, str]] = None,
        runner: Runner = run_session,
        enable_tracing: bool = False,
        http: Optional[httpx.AsyncClient] = None,
    ):
        self.db = db
        self.state = state
        self.settings = settings
        self.secrets = secrets
        self._runner = runner
        self._tracing = enable_tracing
        self._live: dict[str, LiveSession] = {}
        self._pc_sessions: dict[str, str] = {}
        self._webrtc: Any = None
        self.worker_id = settings.worker_id or HOST
        self.tokens = SessionTokens(settings.session_token_secret or None, ttl_secs=settings.session_token_ttl_secs)
        self.draining = False
        self._http = http
        self._own_http = http is None
        self._registry_task: Optional["asyncio.Task[None]"] = None

    # -- info ------------------------------------------------------------------

    @property
    def active_count(self) -> int:
        return len(self._live)

    def is_live(self, session_id: str) -> bool:
        return session_id in self._live

    def ice_servers(self, *, default_stun: bool = False) -> list[dict[str, Any]]:
        urls = self.settings.ice_servers or (["stun:stun.l.google.com:19302"] if default_stun else [])
        return [{"urls": [u]} for u in urls]

    # -- worker registry -----------------------------------------------------------

    async def heartbeat(self) -> None:
        fields = {
            "url": self.settings.worker_url,
            "capacity": self.settings.max_sessions,
            "active": len(self._live),
            "draining": int(self.draining),
        }
        await self.state.put_worker(self.worker_id, fields, ttl_secs=self.settings.heartbeat_secs * 3)

    async def workers(self) -> list[WorkerInfo]:
        """Every worker with a current heartbeat (this one's load is exact; others' up to a beat old)."""
        out = []
        for w in await self.state.workers():
            mine = w["id"] == self.worker_id
            out.append(
                WorkerInfo(
                    id=w["id"],
                    url=w.get("url", ""),
                    capacity=int(w.get("capacity", 0)),
                    active=len(self._live) if mine else int(w.get("active", 0)),
                    reserved=await self.state.reserved(w["id"]),
                    draining=self.draining if mine else w.get("draining") == "1",
                )
            )
        return out

    async def this_worker(self) -> WorkerInfo:
        await self.heartbeat()
        return next(w for w in await self.workers() if w.id == self.worker_id)

    async def _choose_worker(self) -> WorkerInfo:
        await self.heartbeat()
        # A worker without a URL can only take sessions created on it.
        open_ = [w for w in await self.workers() if w.free > 0 and (w.url or w.id == self.worker_id)]
        if not open_:
            raise SessionError(503, "No free capacity: every voice worker is full or draining")
        return max(open_, key=lambda w: (w.free, w.id == self.worker_id))

    async def start_registry(self) -> None:
        await self.heartbeat()
        self._registry_task = asyncio.create_task(self._registry_loop(), name="worker-registry")

    async def _registry_loop(self) -> None:
        beat = 0
        while True:
            await asyncio.sleep(self.settings.heartbeat_secs)
            beat += 1
            try:
                await self.heartbeat()
                if beat % 6 == 0:
                    await self.reap_lost_sessions()
            except Exception:
                logger.exception("worker registry update failed")

    async def reap_lost_sessions(self) -> int:
        """Mark calls whose worker stopped heartbeating as failed. Returns how many."""
        alive = {w.id for w in await self.workers()}
        lost = 0
        for session_id in await self.state.active_ids():
            if session_id in self._live:
                continue
            live = await self.state.get(session_id) or {}
            owner = live.get("worker")
            if live.get("status") in LIVE and owner and (owner == self.worker_id or owner not in alive):
                await self._mark_lost(session_id, owner)
                lost += 1
        return lost

    async def _mark_lost(self, session_id: str, owner: Optional[str]) -> None:
        logger.warning(f"[{session_id}] worker {owner} is gone; marking the session failed")
        await self._update(
            session_id,
            status="failed",
            end_reason="worker_lost",
            error=f"The worker running this call ({owner}) stopped",
            ended_at=utcnow(),
        )
        await self.state.delete(session_id)

    # -- routing between workers ---------------------------------------------------------

    async def remote_owner(self, session_id: str) -> Optional[WorkerInfo]:
        """The other, reachable worker that owns this session; None means handle it here.

        A session whose owner is gone is handled here too: a call that never
        connected is taken over, a running one is recorded as lost.
        """
        if session_id in self._live:
            return None
        owner = ((await self.state.get(session_id)) or {}).get("worker")
        if not owner or owner == self.worker_id:
            return None
        return next((w for w in await self.workers() if w.id == owner and w.url), None)

    async def forward(
        self, worker: WorkerInfo, method: str, path: str, body: bytes, headers: Optional[Mapping[str, str]] = None
    ) -> tuple[int, bytes]:
        """Send a signalling request on to the worker that owns the session (with its credentials)."""
        if self._http is None:
            self._http = httpx.AsyncClient()
        try:
            r = await self._http.request(
                method,
                worker.url + path,
                content=body,
                headers={**(headers or {}), "content-type": "application/json", FORWARDED: self.worker_id},
                timeout=30,
            )
        except httpx.HTTPError as e:
            raise SessionError(502, f"Worker {worker.id} can't be reached: {type(e).__name__}") from e
        return r.status_code, r.content

    # -- draining ---------------------------------------------------------------------

    async def drain(self, *, wait: bool = False, timeout: Optional[float] = None) -> bool:
        """Take no new sessions. With `wait`, return once live and reserved calls are done
        (or `timeout` passes); returns whether none are left."""
        if not self.draining:
            self.draining = True
            logger.info(f"worker {self.worker_id} draining ({len(self._live)} live calls)")
        await self.heartbeat()
        if not wait:
            return not self._live
        return await self._wait_for_calls(self.settings.drain_timeout_secs if timeout is None else timeout)

    async def _wait_for_calls(self, timeout: float, *, include_reserved: bool = True) -> bool:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while loop.time() < deadline:
            if not self._live and not (include_reserved and await self.state.reserved(self.worker_id)):
                return True
            await asyncio.sleep(0.25)
        return not self._live

    # -- create ----------------------------------------------------------------

    async def create(self, db: AsyncSession, agent: Agent, metadata: Optional[dict[str, Any]] = None) -> Session:
        config = AgentConfig(**agent.config)
        try:
            for slot in ("stt", "llm", "tts"):
                check_service(slot, config, secrets=self.secrets)  # type: ignore[arg-type]
        except ProviderError as e:
            raise SessionError(400, f"Agent can't start: {e}") from e
        worker = await self._choose_worker()

        row = Session(
            workspace_id=agent.workspace_id,
            agent_id=agent.id,
            agent_config=config.model_dump(mode="json"),
            transport="webrtc",
            status="created",
            session_metadata=metadata or {},
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        await self.state.reserve(worker.id, row.id, self.settings.reservation_ttl_secs)
        await self.state.put(row.id, {"status": "created", "agent_id": agent.id, "worker": worker.id})
        return row

    # -- WebRTC signalling -------------------------------------------------------

    def _handler(self):
        if self._webrtc is None:
            from pipecat.transports.smallwebrtc.connection import IceServer
            from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequestHandler

            ice = [IceServer(urls=u) for u in self.settings.ice_servers] or None
            self._webrtc = SmallWebRTCRequestHandler(ice_servers=ice)
        return self._webrtc

    async def offer(self, session_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequest

        request = SmallWebRTCRequest.from_dict(dict(body))
        row = await self._load(session_id)
        if row.status in TERMINAL:
            raise SessionError(409, f"Session {session_id} is {row.status}")
        if request.pc_id:  # renegotiation of an existing connection
            if self._pc_sessions.get(request.pc_id) != session_id:
                raise SessionError(404, "Unknown peer connection for this session")
        elif session_id in self._live:
            raise SessionError(409, "Session already has a connection")
        elif self.active_count >= self.settings.max_sessions:
            raise SessionError(503, f"This worker is at its limit of {self.settings.max_sessions} live sessions")

        agent_config = row.agent_config

        async def on_connection(connection: Any) -> None:
            self.start(session_id, agent_config, _webrtc_transport(connection))

        answer = await self._handler().handle_web_request(request=request, webrtc_connection_callback=on_connection)
        if answer and answer.get("pc_id"):
            self._pc_sessions[answer["pc_id"]] = session_id
            if session_id in self._live:
                self._live[session_id].pc_ids.add(answer["pc_id"])
        return answer or {}

    async def add_ice_candidates(self, session_id: str, body: dict[str, Any]) -> None:
        from pipecat.transports.smallwebrtc.request_handler import IceCandidate, SmallWebRTCPatchRequest

        pc_id = body.get("pc_id") or body.get("pcId")
        if not pc_id or self._pc_sessions.get(pc_id) != session_id:
            raise SessionError(404, "Unknown peer connection for this session")
        candidates = [
            IceCandidate(
                candidate=c.get("candidate", ""),
                sdp_mid=c.get("sdp_mid", c.get("sdpMid", "")),
                sdp_mline_index=c.get("sdp_mline_index", c.get("sdpMLineIndex", 0)),
            )
            for c in body.get("candidates", [])
        ]
        await self._handler().handle_patch_request(SmallWebRTCPatchRequest(pc_id=pc_id, candidates=candidates))

    # -- running -----------------------------------------------------------------

    def start(self, session_id: str, agent_config: dict[str, Any], transport: Any) -> LiveSession:
        """Run the agent on `transport` in the background (transport-agnostic)."""
        live = LiveSession(session_id)
        self._live[session_id] = live
        live.task = asyncio.create_task(self._run(live, agent_config, transport), name=f"session-{session_id}")
        return live

    async def _run(self, live: LiveSession, agent_config: dict[str, Any], transport: Any) -> None:
        session_id = live.session_id
        seq = 0

        async def on_connected() -> None:
            await self._update(session_id, status="active", started_at=utcnow())
            await self.state.put(session_id, {"status": "active", "worker": self.worker_id})

        async def on_message(role: str, content: str, meta: dict[str, Any]) -> None:
            nonlocal seq
            seq += 1
            async with self.db() as db:
                db.add(
                    Message(
                        session_id=session_id,
                        seq=seq,
                        role=role,
                        content=content,
                        interrupted=bool(meta.get("interrupted")),
                    )
                )
                await db.commit()
            await self.state.put(session_id, {"turns": seq, "last_role": role})

        status, reason, error = "ended", "completed", None
        try:
            owner = ((await self.state.get(session_id)) or {}).get("worker") or self.worker_id
            await self.state.release(owner, session_id)
            await self.state.put(session_id, {"status": "connecting", "worker": self.worker_id})
            await self._beat()
            await self._runner(
                VoiceAgent(AgentConfig(**agent_config)),
                transport,
                secrets=self.secrets,
                session_id=session_id,
                idle_timeout_secs=self.settings.idle_timeout_secs,
                hooks=SessionHooks(on_connected=on_connected, on_message=on_message),
                control=live.control,
                enable_tracing=self._tracing,
            )
            if live.control.stop_requested:
                reason = "ended_by_api"
            elif live.control.ended_by_agent:
                reason = "ended_by_agent"
        except asyncio.CancelledError:
            reason = "server_shutdown"
            raise
        except Exception as e:
            logger.exception(f"[{session_id}] session failed")
            status, reason, error = "failed", "error", f"{type(e).__name__}: {e}"[:2000]
        finally:
            await self._finalize(live, status, reason, error)

    async def _finalize(self, live: LiveSession, status: str, reason: str, error: Optional[str]) -> None:
        session_id = live.session_id
        try:
            await self._update(session_id, status=status, end_reason=reason, error=error, ended_at=utcnow())
            await self.state.delete(session_id)
        except Exception:
            logger.exception(f"[{session_id}] could not record session end")
        finally:
            self._live.pop(session_id, None)
            for pc_id in live.pc_ids:
                self._pc_sessions.pop(pc_id, None)
            logger.info(f"[{session_id}] session {status} ({reason})")
            await self._beat()

    async def _beat(self) -> None:
        """Publish the new load right away (best effort; the loop retries)."""
        try:
            await self.heartbeat()
        except Exception:
            logger.exception("worker heartbeat failed")

    async def end(self, session_id: str) -> None:
        live = self._live.get(session_id)
        if live is not None:
            await live.control.stop()
            if live.task is not None:
                try:
                    await asyncio.wait_for(asyncio.shield(live.task), timeout=10)
                except asyncio.TimeoutError:
                    live.task.cancel()
            return
        row = await self._load(session_id)
        owner = ((await self.state.get(session_id)) or {}).get("worker")
        if row.status == "created":  # never connected
            await self._update(session_id, status="ended", end_reason="ended_by_api", ended_at=utcnow())
            await self.state.release(owner or self.worker_id, session_id)
            await self.state.delete(session_id)
        elif row.status == "active":
            if owner and owner != self.worker_id and owner in {w.id for w in await self.workers()}:
                raise SessionError(409, f"Session is running on worker {owner}, which has no WORKER_URL")
            await self._mark_lost(session_id, owner)

    async def shutdown(self) -> None:
        """Stop taking sessions, let live calls finish (up to drain_timeout_secs), then stop the rest."""
        self.draining = True
        await self._beat()
        if self._live:
            logger.info(f"shutting down: waiting up to {self.settings.drain_timeout_secs:.0f}s for {len(self._live)} calls")
            await self._wait_for_calls(self.settings.drain_timeout_secs, include_reserved=False)
        if self._registry_task is not None:
            self._registry_task.cancel()
        for live in list(self._live.values()):
            await live.control.stop()
        tasks = [live.task for live in self._live.values() if live.task]
        if tasks:
            await asyncio.wait(tasks, timeout=10)
        if self._webrtc is not None:
            await self._webrtc.close()
        try:
            await self.state.remove_worker(self.worker_id)
        except Exception:
            logger.exception("could not leave the worker registry")
        if self._http is not None and self._own_http:
            await self._http.aclose()

    # -- db helpers -----------------------------------------------------------------

    async def _load(self, session_id: str) -> Session:
        async with self.db() as db:
            row = await db.get(Session, session_id)
            if row is None:
                raise SessionError(404, f"Session {session_id} not found")
            db.expunge(row)
            return row

    async def _update(self, session_id: str, **fields: Any) -> None:
        async with self.db() as db:
            row = await db.get(Session, session_id)
            if row is None:
                return
            for key, value in fields.items():
                setattr(row, key, value)
            await db.commit()
