from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class SessionCreate(BaseModel):
    agent_id: str
    transport: Literal["webrtc"] = "webrtc"
    metadata: dict[str, Any] = Field(default_factory=dict)


class IceServer(BaseModel):
    urls: list[str]
    username: Optional[str] = None
    credential: Optional[str] = None


class SessionCreated(BaseModel):
    session_id: str
    status: str
    offer_url: str
    """POST the WebRTC SDP offer here; PATCH it with trickled ICE candidates."""
    ice_servers: list[IceServer]
    session_token: str
    """Give this to the front end. It sends `Authorization: Bearer <token>` on the offer, ICE
    and end requests. Good for this session only; connect before `session_token_expires_at`."""
    session_token_expires_at: datetime


class SessionRead(BaseModel):
    id: str
    workspace_id: str
    agent_id: Optional[str]
    transport: str
    status: str
    end_reason: Optional[str]
    error: Optional[str]
    metadata: dict[str, Any]
    created_at: datetime
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    live: Optional[dict[str, Any]] = None
    """Runtime state from Redis while the session is running."""


class SessionList(BaseModel):
    items: list[SessionRead]
    total: int


class MessageRead(BaseModel):
    seq: int
    role: str
    content: str
    interrupted: bool
    created_at: datetime
