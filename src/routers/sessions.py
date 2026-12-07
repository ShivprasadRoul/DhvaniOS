"""Sessions: create, WebRTC signalling, status, transcript, end."""

from __future__ import annotations

from typing import Annotated, Any, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.deps import get_db, get_manager
from src.models.tables import Message, Session
from src.routers.agents import load_agent
from src.schema.sessions import MessageRead, SessionCreate, SessionCreated, SessionList, SessionRead
from src.services.sessions import SessionError, SessionManager

router = APIRouter(prefix="/sessions", tags=["sessions"])
Db = Annotated[AsyncSession, Depends(get_db)]
Manager = Annotated[SessionManager, Depends(get_manager)]


def _http(e: SessionError) -> HTTPException:
    return HTTPException(e.status_code, e.detail)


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
    return SessionCreated(
        session_id=row.id,
        status=row.status,
        offer_url=f"/sessions/{row.id}/api/offer",
        ice_servers=manager.ice_servers(),  # type: ignore[arg-type]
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
async def end_session(session_id: str, db: Db, manager: Manager):
    await load_session(db, session_id)
    try:
        await manager.end(session_id)
    except SessionError as e:
        raise _http(e) from e
    db.expire_all()
    return await to_read(await load_session(db, session_id), manager)


@router.post("/{session_id}/api/offer")
async def webrtc_offer(session_id: str, manager: Manager, body: Annotated[dict[str, Any], Body()]):
    """SDP offer -> answer. Same contract as Pipecat's runner, so Pipecat clients work unchanged."""
    try:
        return await manager.offer(session_id, body)
    except SessionError as e:
        raise _http(e) from e


@router.patch("/{session_id}/api/offer")
async def webrtc_ice(session_id: str, manager: Manager, body: Annotated[dict[str, Any], Body()]):
    try:
        await manager.add_ice_candidates(session_id, body)
    except SessionError as e:
        raise _http(e) from e
    return {"status": "success"}
