"""Run one voice session for a VoiceAgent over any Pipecat transport."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional

from loguru import logger
from pipecat.frames.frames import TTSSpeakFrame
from pipecat.transports.base_transport import BaseTransport
from pipecat.workers.runner import WorkerRunner

from core.agent.agent import VoiceAgent
from core.runtime.brain_service import context_to_messages
from core.runtime.builder import build_pipeline, build_worker
from core.runtime.registry import Secrets

OnMessage = Callable[[str, str, dict[str, Any]], Awaitable[None]]
"""(role, content, meta): role is "user" or "assistant"; meta may hold {"interrupted": bool}."""


@dataclass
class SessionHooks:
    """Callbacks for whoever hosts the session (e.g. the API persisting transcripts).

    Hook errors are logged and never break the call.
    """

    on_connected: Optional[Callable[[], Awaitable[None]]] = None
    on_message: Optional[OnMessage] = None


class SessionControl:
    """Lets the host stop a running session (e.g. `POST /sessions/{id}/end`)."""

    def __init__(self) -> None:
        self._runner: Optional[WorkerRunner] = None
        self.stop_requested = False
        self.ended_by_agent = False
        """Set when the session ends because the agent used its end-call tool."""

    def _attach(self, runner: WorkerRunner) -> None:
        self._runner = runner

    async def stop(self) -> None:
        self.stop_requested = True
        if self._runner is not None:
            await self._runner.cancel()


async def _safe(name: str, session_id: str, coro: Awaitable[Any]) -> None:
    try:
        await coro
    except Exception:
        logger.exception(f"[{session_id}] session hook {name} failed")


async def run_session(
    agent: VoiceAgent,
    transport: BaseTransport,
    *,
    secrets: Optional[Secrets] = None,
    session_id: Optional[str] = None,
    handle_sigint: bool = False,
    idle_timeout_secs: Optional[float] = None,
    hooks: Optional[SessionHooks] = None,
    control: Optional[SessionControl] = None,
    enable_tracing: bool = False,
) -> None:
    """Build the pipeline, greet on connect, and run until the client leaves or `control.stop()`."""
    session_id = session_id or str(uuid.uuid4())
    hooks = hooks or SessionHooks()
    built = build_pipeline(agent, transport, secrets=secrets, session_id=session_id)
    worker_kwargs: dict[str, Any] = {"conversation_id": session_id}
    if idle_timeout_secs:
        worker_kwargs["idle_timeout_secs"] = idle_timeout_secs
    if enable_tracing:
        worker_kwargs["enable_tracing"] = True
    worker = build_worker(built, **worker_kwargs)
    runner = WorkerRunner(handle_sigint=handle_sigint)
    if control is not None:
        control._attach(runner)
        if control.stop_requested:
            return
    await runner.add_workers(worker)

    @transport.event_handler("on_client_connected")
    async def _on_connected(_transport, _client):
        logger.info(f"[{session_id}] client connected to agent {agent.config.name!r}")
        if hooks.on_connected:
            await _safe("on_connected", session_id, hooks.on_connected())
        if agent.config.greeting:
            await worker.queue_frames([TTSSpeakFrame(agent.config.greeting)])

    @transport.event_handler("on_client_disconnected")
    async def _on_disconnected(_transport, _client):
        logger.info(f"[{session_id}] client disconnected")
        built.client_tools.cancel_all()
        await runner.cancel()

    # Transcript = the conversation context, read forward from a cursor. This catches every
    # way a user turn can arrive (speech, typed RTVI text, injected messages) in order, once.
    on_message = hooks.on_message
    cursor = 0

    async def _emit_new(interrupted: bool = False) -> None:
        nonlocal cursor
        if on_message is None:
            return
        raw = built.context.get_messages()
        cursor = min(cursor, len(raw))
        new, cursor = context_to_messages(raw[cursor:]), len(raw)
        for i, m in enumerate(new):
            last_assistant = m.role == "assistant" and i == len(new) - 1
            meta = {"interrupted": interrupted} if last_assistant else {}
            await _safe("on_message", session_id, on_message(m.role, m.content, meta))

    if on_message is not None:

        @built.assistant_aggregator.event_handler("on_assistant_turn_stopped")
        async def _on_assistant_turn(_aggregator, message):
            await _emit_new(bool(message.interrupted))

    try:
        await runner.run()
        if control is not None and built.end_call is not None and built.end_call.requested:
            control.ended_by_agent = True
    finally:
        built.client_tools.cancel_all()
        await _emit_new()  # a last user turn the agent never answered
