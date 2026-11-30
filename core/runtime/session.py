"""Run one voice session for a VoiceAgent over any Pipecat transport."""

from __future__ import annotations

import uuid
from typing import Optional

from loguru import logger
from pipecat.frames.frames import TTSSpeakFrame
from pipecat.transports.base_transport import BaseTransport
from pipecat.workers.runner import WorkerRunner

from core.agent.agent import VoiceAgent
from core.runtime.builder import build_pipeline, build_worker
from core.runtime.registry import Secrets


async def run_session(
    agent: VoiceAgent,
    transport: BaseTransport,
    *,
    secrets: Optional[Secrets] = None,
    session_id: Optional[str] = None,
    handle_sigint: bool = False,
    idle_timeout_secs: Optional[float] = None,
) -> None:
    """Build the pipeline, greet on connect, and run until the client leaves."""
    session_id = session_id or str(uuid.uuid4())
    built = build_pipeline(agent, transport, secrets=secrets, session_id=session_id)
    worker_kwargs = {"idle_timeout_secs": idle_timeout_secs} if idle_timeout_secs else {}
    worker = build_worker(built, **worker_kwargs)
    runner = WorkerRunner(handle_sigint=handle_sigint)
    await runner.add_workers(worker)

    @transport.event_handler("on_client_connected")
    async def _on_connected(_transport, _client):
        logger.info(f"[{session_id}] client connected to agent {agent.config.name!r}")
        if agent.config.greeting:
            await worker.queue_frames([TTSSpeakFrame(agent.config.greeting)])

    @transport.event_handler("on_client_disconnected")
    async def _on_disconnected(_transport, _client):
        logger.info(f"[{session_id}] client disconnected")
        await runner.cancel()

    await runner.run()
