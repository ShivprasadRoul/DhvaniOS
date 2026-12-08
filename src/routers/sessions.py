"""Sessions: create, WebRTC signalling, status, transcript, end.

Connecting (offer, ICE) and ending need the session's token: `Authorization:
Bearer <session_token>` from POST /sessions, or the cookie /start sets for
Pipecat's prebuilt client. See src/services/tokens.py.

Signalling and end requests for a session owned by another worker are
forwarded to it, so any worker behind the load balancer can take them.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.deps import get_db, get_manager
from src.models.tables import Message, Session
from src.routers.agents import load_agent
from src.schema.sessions import MessageRead, SessionCreate, SessionCreated, SessionList, SessionRead
from src.services.sessions import FORWARDED, SessionError, SessionManager
from src.services.tokens import TokenError

router = APIRouter(prefix="/sessions", tags=["sessions"])
Db = Annotated[AsyncSession, Depends(get_db)]
Manager = Annotated[SessionManager, Depends(get_manager)]
TOKEN_COOKIE = "dhvani_session_token"
PASSED_ON = ("authorization", "cookie")
"""Request headers a forwarding worker passes to the owner, so it can check the token too."""


def _http(e: SessionError) -> HTTPException:
    return HTTPException(e.status_code, e.detail)


def request_token(request: Request) -> Optional[str]:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    return request.cookies.get(TOKEN_COOKIE)


def check_token(request: Request, manager: SessionManager, session_id: str, *, allow_expired: bool = False) -> None:
    """401 unless the request carries this session's token (expiry only matters for connecting)."""
    if not manager.settings.require_session_token:
        return
    try:
        manager.tokens.verify(request_token(request), session_id, allow_expired=allow_expired)
    except TokenError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e), headers={"WWW-Authenticate": "Bearer"}) from e


async def forwarded(request: Request, session_id: str, manager: SessionManager) -> Optional[Response]:
    """The owner's response if another worker owns this session; None to handle it here."""
    if request.headers.get(FORWARDED):
        return None
    owner = await manager.remote_owner(session_id)
    if owner is None:
        return None
    try:
        passed = {k: v for k, v in request.headers.items() if k in PASSED_ON}
        code, content = await manager.forward(owner, request.method, request.url.path, await request.body(), passed)
    except SessionError as e:
        raise _http(e) from e
    return Response(content=content, status_code=code, media_type="application/json")


async def to_read(row: Session, manager: SessionManager) -> SessionRead:
    return SessionRead(
        id=row.id,
        workspace_id=row.workspace_id,
        agent_id=row.agent_id,
        transport=row.transport,
        status=row.status,
        end_reason=row.end_reason,
        error=row.error,
        metadata=row.session_metadata or {},
        created_at=row.created_at,
        started_at=row.started_at,
        ended_at=row.ended_at,
        live=await manager.state.get(row.id),
    )


async def load_session(db: AsyncSession, session_id: str) -> Session:
    row = await db.get(Session, session_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Session {session_id} not found")
    return row


@router.post("", status_code=status.HTTP_201_CREATED, response_model=SessionCreated)
async def create_session(body: SessionCreate, db: Db, manager: Manager):
    agent = await load_agent(db, body.agent_id)
    try:
        row = await manager.create(db, agent, body.metadata)
    except SessionError as e:
        raise _http(e) from e
    token, expires = manager.tokens.issue(row.id)
    return SessionCreated(
        session_id=row.id,
        status=row.status,
        offer_url=f"/sessions/{row.id}/api/offer",
        ice_servers=manager.ice_servers(),  # type: ignore[arg-type]
        session_token=token,
        session_token_expires_at=datetime.fromtimestamp(expires, tz=timezone.utc),
    )


@router.get("", response_model=SessionList)
async def list_sessions(
    db: Db,
    manager: Manager,
    agent_id: Optional[str] = None,
    status_: Annotated[Optional[str], Query(alias="status")] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    query = select(Session)
    count = select(func.count()).select_from(Session)
    for column, value in ((Session.agent_id, agent_id), (Session.status, status_)):
        if value:
            query = query.where(column == value)
            count = count.where(column == value)
    rows = (await db.scalars(query.order_by(Session.created_at.desc()).limit(limit).offset(offset))).all()
    return SessionList(items=[await to_read(r, manager) for r in rows], total=await db.scalar(count) or 0)


@router.get("/{session_id}", response_model=SessionRead)
async def get_session(session_id: str, db: Db, manager: Manager):
    return await to_read(await load_session(db, session_id), manager)


@router.get("/{session_id}/messages", response_model=list[MessageRead])
async def get_messages(session_id: str, db: Db):
    await load_session(db, session_id)
    rows = (await db.scalars(select(Message).where(Message.session_id == session_id).order_by(Message.seq))).all()
    return [MessageRead(seq=m.seq, role=m.role, content=m.content, interrupted=m.interrupted, created_at=m.created_at) for m in rows]


@router.post("/{session_id}/end", response_model=SessionRead)
async def end_session(session_id: str, request: Request, db: Db, manager: Manager):
    """Hang up. Needs the session's token (an expired one is fine: the call may be long)."""
    await load_session(db, session_id)
    check_token(request, manager, session_id, allow_expired=True)
    if (reply := await forwarded(request, session_id, manager)) is not None:
        return reply
    try:
        await manager.end(session_id)
    except SessionError as e:
        raise _http(e) from e
    db.expire_all()
    return await to_read(await load_session(db, session_id), manager)


@router.post("/{session_id}/api/offer")
async def webrtc_offer(session_id: str, request: Request, manager: Manager, body: Annotated[dict[str, Any], Body()]):
    """SDP offer -> answer. Same contract as Pipecat's runner, so Pipecat clients work unchanged.

    The first offer needs an unexpired token; renegotiating a connection (`pc_id` set) doesn't.
    """
    check_token(request, manager, session_id, allow_expired=bool(body.get("pc_id")))
    if (reply := await forwarded(request, session_id, manager)) is not None:
        return reply
    try:
        return await manager.offer(session_id, body)
    except SessionError as e:
        raise _http(e) from e


@router.patch("/{session_id}/api/offer")
async def webrtc_ice(session_id: str, request: Request, manager: Manager, body: Annotated[dict[str, Any], Body()]):
    check_token(request, manager, session_id, allow_expired=True)
    if (reply := await forwarded(request, session_id, manager)) is not None:
        return reply
    try:
        await manager.add_ice_candidates(session_id, body)
    except SessionError as e:
        raise _http(e) from e
    return {"status": "success"}
