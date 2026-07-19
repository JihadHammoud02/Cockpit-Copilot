from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from cockpit_copilot.db.database import get_connection
from cockpit_copilot.db.models import AgentSession, Phase, Status


class SessionNotFoundError(Exception):
    pass


class SessionService:
    """All session state transitions. No MCP dependency."""

    def create(
        self,
        title: str,
        initial_phase: Phase = "STARTING",
        model: Optional[str] = None,
        workspace: Optional[str] = None,
        branch: Optional[str] = None,
    ) -> AgentSession:
        session = AgentSession(
            title=title,
            phase=initial_phase,
            model=model,
            workspace=workspace,
            branch=branch,
        )
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO sessions (
                    id, title, status, phase,
                    started_at, updated_at, last_activity_at,
                    model, workspace, branch
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session.id,
                    session.title,
                    session.status,
                    session.phase,
                    session.started_at.isoformat(),
                    session.updated_at.isoformat(),
                    session.last_activity_at.isoformat(),
                    session.model,
                    session.workspace,
                    session.branch,
                ),
            )
            self._append_event(conn, session.id, "SESSION_STARTED")
        return session

    def update(
        self,
        session_id: str,
        status: Optional[Status] = None,
        phase: Optional[Phase] = None,
        message: Optional[str] = None,
        files_touched: Optional[list[str]] = None,
        model: Optional[str] = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            row = conn.execute(
                "SELECT id FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if not row:
                raise SessionNotFoundError(session_id)

            updates: list[tuple] = [("updated_at", now), ("last_activity_at", now)]
            if status:
                updates.append(("status", status))
            if phase:
                updates.append(("phase", phase))
            if message:
                updates.append(("last_message", message))
            if model:
                updates.append(("model", model))
            if files_touched is not None:
                updates.append(("files_touched_count", len(files_touched)))
                updates.append(("files_touched_json", json.dumps(files_touched)))

            set_clause = ", ".join(f"{col} = ?" for col, _ in updates)
            values = [v for _, v in updates] + [session_id]
            conn.execute(f"UPDATE sessions SET {set_clause} WHERE id = ?", values)
            self._append_event(
                conn, session_id, "STATUS_UPDATED",
                status=status, phase=phase, message=message,
            )

    def heartbeat(self, session_id: str, message: Optional[str] = None) -> str:
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            row = conn.execute(
                "SELECT id FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if not row:
                raise SessionNotFoundError(session_id)
            conn.execute(
                "UPDATE sessions SET last_activity_at = ?, updated_at = ? WHERE id = ?",
                (now, now, session_id),
            )
            self._append_event(conn, session_id, "HEARTBEAT", message=message)
        return now

    def complete(
        self,
        session_id: str,
        summary: Optional[str] = None,
        files_touched: Optional[list[str]] = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            if not conn.execute("SELECT id FROM sessions WHERE id = ?", (session_id,)).fetchone():
                raise SessionNotFoundError(session_id)
            conn.execute(
                """
                UPDATE sessions
                SET status = 'FINISHED', phase = 'COMPLETED',
                    finished_at = ?, updated_at = ?, last_activity_at = ?,
                    summary = ?
                WHERE id = ?
                """,
                (now, now, now, summary, session_id),
            )
            self._append_event(conn, session_id, "SESSION_COMPLETED", message=summary)

    def fail(self, session_id: str, error: str, recoverable: bool = False) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            if not conn.execute("SELECT id FROM sessions WHERE id = ?", (session_id,)).fetchone():
                raise SessionNotFoundError(session_id)
            conn.execute(
                """
                UPDATE sessions
                SET status = 'FAILED',
                    failed_at = ?, updated_at = ?, last_activity_at = ?,
                    error = ?
                WHERE id = ?
                """,
                (now, now, now, error, session_id),
            )  # phase intentionally left unchanged — FAILED status is sufficient
            self._append_event(conn, session_id, "SESSION_FAILED", message=error)

    def archive(self, session_id: str, reason: Optional[str] = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            if not conn.execute("SELECT id FROM sessions WHERE id = ?", (session_id,)).fetchone():
                raise SessionNotFoundError(session_id)
            conn.execute(
                """
                UPDATE sessions
                SET status = 'ARCHIVED', archived_at = ?,
                    updated_at = ?, last_activity_at = ?
                WHERE id = ?
                """,
                (now, now, now, session_id),
            )
            self._append_event(conn, session_id, "SESSION_ARCHIVED", message=reason)

    def list_active(self) -> list[dict]:
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM sessions WHERE status != 'ARCHIVED' ORDER BY last_activity_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def list_all(self) -> list[dict]:
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM sessions ORDER BY last_activity_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ #

    def _append_event(
        self,
        conn,
        session_id: str,
        event_type: str,
        status: Optional[str] = None,
        phase: Optional[str] = None,
        message: Optional[str] = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO session_events
                (id, session_id, timestamp, event_type, status, phase, message, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                session_id,
                datetime.now(timezone.utc).isoformat(),
                event_type,
                status,
                phase,
                message,
                json.dumps({}),
            ),
        )
