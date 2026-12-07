"""Agent CRUD: /agents."""

from __future__ import annotations

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.agent.config import AgentConfig
from core.runtime import available
from src.deps import get_db, get_settings
from src.models.tables import Agent, Workspace
from src.schema.agents import AgentCreate, AgentList, AgentRead, AgentUpdate, config_fields
from src.settings import Settings

router = APIRouter(prefix="/agents", tags=["agents"])
Db = Annotated[AsyncSession, Depends(get_db)]


def _validate_providers(config: AgentConfig) -> None:
    """Reject unknown provider names now, not on the first call. (Keys are checked at session start.)"""
    for slot in ("stt", "llm", "tts"):
        name = getattr(config, slot).provider
        names = sorted(s.name for s in available(slot))  # type: ignore[arg-type]
        if name not in names:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"Unknown {slot} provider {name!r}. Available: {', '.join(names)}",
            )


def to_read(agent: Agent) -> AgentRead:
    return AgentRead(
        id=agent.id,
        workspace_id=agent.workspace_id,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
        **agent.config,
    )


async def ensure_workspace(db: AsyncSession, workspace_id: str) -> None:
    if await db.get(Workspace, workspace_id) is None:
        db.add(Workspace(id=workspace_id, name=workspace_id))
        await db.flush()


async def load_agent(db: AsyncSession, agent_id: str) -> Agent:
    agent = await db.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Agent {agent_id} not found")
    return agent


@router.post("", status_code=status.HTTP_201_CREATED, response_model=AgentRead)
async def create_agent(body: AgentCreate, db: Db, settings: Annotated[Settings, Depends(get_settings)]):
    config = AgentConfig(**config_fields(body))
    _validate_providers(config)
    workspace_id = body.workspace_id or settings.default_workspace
    await ensure_workspace(db, workspace_id)
    agent = Agent(workspace_id=workspace_id, name=config.name, config=config.model_dump(mode="json"))
    db.add(agent)
    await db.commit()
    await db.refresh(agent)
    return to_read(agent)


@router.get("", response_model=AgentList)
async def list_agents(
    db: Db,
    workspace_id: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    query = select(Agent)
    count = select(func.count()).select_from(Agent)
    if workspace_id:
        query = query.where(Agent.workspace_id == workspace_id)
        count = count.where(Agent.workspace_id == workspace_id)
    rows = (await db.scalars(query.order_by(Agent.created_at.desc()).limit(limit).offset(offset))).all()
    return AgentList(items=[to_read(a) for a in rows], total=await db.scalar(count) or 0)


@router.get("/{agent_id}", response_model=AgentRead)
async def get_agent(agent_id: str, db: Db):
    return to_read(await load_agent(db, agent_id))


@router.patch("/{agent_id}", response_model=AgentRead)
async def update_agent(agent_id: str, body: AgentUpdate, db: Db):
    agent = await load_agent(db, agent_id)
    changes = body.model_dump(mode="json", exclude_unset=True)
    try:
        config = AgentConfig(**{**agent.config, **changes})
    except ValidationError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=e.errors(include_url=False, include_context=False)) from e
    _validate_providers(config)
    agent.config = config.model_dump(mode="json")
    agent.name = config.name
    await db.commit()
    await db.refresh(agent)
    return to_read(agent)


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(agent_id: str, db: Db):
    """Past sessions and their transcripts are kept (their agent_id becomes null)."""
    await db.delete(await load_agent(db, agent_id))
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
