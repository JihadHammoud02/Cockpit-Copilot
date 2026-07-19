from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field


Status = Literal["RUNNING", "WAITING_INPUT", "FINISHED", "FAILED", "ARCHIVED"]

Phase = Literal[
    "STARTING",
    "PLANNING",
    "READING_CONTEXT",
    "EDITING_FILES",
    "RUNNING_COMMANDS",
    "RUNNING_TESTS",
    "WAITING_INPUT",
    "COMPLETED",
]

EventType = Literal[
    "SESSION_STARTED",
    "STATUS_UPDATED",
    "PHASE_CHANGED",
    "HEARTBEAT",
    "SESSION_COMPLETED",
    "SESSION_FAILED",
    "SESSION_ARCHIVED",
]


class AgentSession(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    title: str
    status: Status = "RUNNING"
    phase: Phase = "STARTING"

    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_activity_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: Optional[datetime] = None
    failed_at: Optional[datetime] = None
    archived_at: Optional[datetime] = None

    model: Optional[str] = None
    workspace: Optional[str] = None
    branch: Optional[str] = None

    files_touched_count: int = 0
    files_touched: list[str] = Field(default_factory=list)

    last_message: Optional[str] = None
    summary: Optional[str] = None
    error: Optional[str] = None


class SessionEvent(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    event_type: EventType
    status: Optional[str] = None
    phase: Optional[str] = None
    message: Optional[str] = None
    payload: dict = Field(default_factory=dict)
