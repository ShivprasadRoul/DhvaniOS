"""SessionManager: starts voice sessions for stored agents and records what happens.

Flow (same as Pipecat's own client expects):

    POST /sessions {agent_id}              -> session row (status "created"), keys checked
    POST /sessions/{id}/api/offer {sdp}    -> WebRTC answer; the bot starts on this connection
    PATCH /sessions/{id}/api/offer         -> trickled ICE candidates
    client connects                         -> status "active", greeting spoken
    each finished turn                      -> a row in `messages`
    client leaves / agent hangs up /
    POST .../end / error                    -> status "ended" or "failed"

One process runs each session (Pipecat runs one pipeline per call);
`max_sessions` caps how many a process takes. Live state is mirrored to the
state store (Redis) so any process can report on any session.
"""

from __future__ import annotations

import asyncio
import os
import socket
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping, Optional

from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from core.agent import AgentConfig, VoiceAgent
from core.runtime import ProviderError, SessionControl, SessionHooks, check_service, run_session
from src.db import SessionFactory
from src.models.tables import Agent, Message, Session, utcnow
from src.services.state import LiveStateStore
from src.settings import Settings

HOST = f"{socket.gethostname()}:{os.getpid()}"
TERMINAL = ("ended", "failed")


class SessionError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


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

    # -- info ------------------------------------------------------------------

    @property
    def active_count(self) -> int:
        return len(self._live)

    def is_live(self, session_id: str) -> bool:
        return session_id in self._live

    def ice_servers(self, *, default_stun: bool = False) -> list[dict[str, Any]]:
        urls = self.settings.ice_servers or (["stun:stun.l.google.com:19302"] if default_stun else [])
        return [{"urls": [u]} for u in urls]

    # -- create ----------------------------------------------------------------

    async def create(self, db: AsyncSession, agent: Agent, metadata: Optional[dict[str, Any]] = None) -> Session:
        if self.active_count >= self.settings.max_sessions:
            raise SessionError(503, f"This server is at its limit of {self.settings.max_sessions} live sessions")
        config = AgentConfig(**agent.config)
        try:
            for slot in ("stt", "llm", "tts"):
                check_service(slot, config, secrets=self.secrets)  # type: ignore[arg-type]
        except ProviderError as e:
            raise SessionError(400, f"Agent can't start: {e}") from e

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
        await self.state.put(row.id, {"status": "created", "agent_id": agent.id})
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
            await self.state.put(session_id, {"status": "active", "host": HOST})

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
            await self.state.put(session_id, {"status": "connecting", "host": HOST})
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
        if row.status == "created":  # never connected
            await self._update(session_id, status="ended", end_reason="ended_by_api", ended_at=utcnow())
            await self.state.delete(session_id)
        elif row.status == "active":
            raise SessionError(409, "Session is running on another API process")

    async def shutdown(self) -> None:
        for live in list(self._live.values()):
            await live.control.stop()
        tasks = [live.task for live in self._live.values() if live.task]
        if tasks:
            await asyncio.wait(tasks, timeout=10)
        if self._webrtc is not None:
            await self._webrtc.close()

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
