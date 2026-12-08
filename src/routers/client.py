"""Browser test clients for stored agents.

/agents/{agent_id}/tools-client is our own page for client tools: it runs the
agent's client tools in the browser (Pipecat's prebuilt UI can't register them).

The rest is Pipecat's prebuilt UI against a stored agent.

Open /agents/{agent_id}/client and click Connect. The prebuilt UI always calls
POST /start and then /sessions/{id}/api/offer; /start picks the agent from the
request body ("body": {"agent_id": ...}) or from the cookie that
/agents/{id}/client sets. It can't send a session token header, so /start puts
the token in an HttpOnly cookie scoped to that session's URLs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.deps import get_db, get_manager
from src.routers.agents import load_agent
from src.routers.sessions import TOKEN_COOKIE
from src.services.sessions import SessionError, SessionManager

router = APIRouter(tags=["client"])
COOKIE = "dhvani_agent_id"
TOOLS_PAGE = Path(__file__).resolve().parents[1] / "static" / "tools_client.html"


@router.get("/agents/{agent_id}/tools-client", include_in_schema=False)
async def open_tools_client(agent_id: str, db: Annotated[AsyncSession, Depends(get_db)]):
    await load_agent(db, agent_id)
    return FileResponse(TOOLS_PAGE, media_type="text/html")


@router.get("/agents/{agent_id}/client", include_in_schema=False)
async def open_client(agent_id: str, db: Annotated[AsyncSession, Depends(get_db)]):
    await load_agent(db, agent_id)
    response = RedirectResponse(url="/client/")
    response.set_cookie(COOKIE, agent_id, httponly=True, samesite="lax")
    return response


@router.post("/start")
async def start(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    manager: Annotated[SessionManager, Depends(get_manager)],
    response: Response,
    body: Annotated[dict[str, Any], Body()] = {},  # noqa: B006 (FastAPI copies defaults)
):
    """Pipecat client "start bot" contract: returns {sessionId, iceConfig}."""
    if body.get("transport", "webrtc") != "webrtc":
        raise HTTPException(400, "Only the webrtc transport is supported")
    agent_id = (body.get("body") or {}).get("agent_id") or request.cookies.get(COOKIE)
    if not agent_id:
        raise HTTPException(400, "No agent: open /agents/{agent_id}/client, or send body.agent_id")
    agent = await load_agent(db, agent_id)
    try:
        row = await manager.create(db, agent, {"source": "start"})
    except SessionError as e:
        raise HTTPException(e.status_code, e.detail) from e
    token, _ = manager.tokens.issue(row.id)
    response.set_cookie(
        TOKEN_COOKIE, token, path=f"/sessions/{row.id}", httponly=True, samesite="strict"
    )
    result: dict[str, Any] = {"sessionId": row.id}
    ice = manager.ice_servers(default_stun=bool(body.get("enableDefaultIceServers")))
    if ice:
        result["iceConfig"] = {"iceServers": ice}
    return result
