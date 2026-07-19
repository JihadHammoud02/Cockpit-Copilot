from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP

from cockpit_copilot.db.database import init_db
from cockpit_copilot.db.models import Phase, Status
from cockpit_copilot.services.session_service import SessionNotFoundError, SessionService

init_db()

mcp = FastMCP("cockpit-copilot")
_service = SessionService()


@mcp.tool()
def start_session(
    title: str,
    initial_phase: Phase = "STARTING",
    model: Optional[str] = None,
    workspace: Optional[str] = None,
    branch: Optional[str] = None,
) -> dict:
    """
    Call this at the very beginning of every Copilot Agent coding task to register
    a Cockpit Copilot tracking session. Returns a session_id you must use for all
    subsequent calls.
    """
    session = _service.create(
        title=title,
        initial_phase=initial_phase,
        model=model,
        workspace=workspace,
        branch=branch,
    )
    return {
        "session_id": session.id,
        "status": session.status,
        "started_at": session.started_at.isoformat(),
    }


@mcp.tool()
def update_session(
    session_id: str,
    status: Optional[Status] = None,
    phase: Optional[Phase] = None,
    message: Optional[str] = None,
    files_touched: Optional[list[str]] = None,
    model: Optional[str] = None,
) -> dict:
    """
    Call this whenever the agent's status or phase changes during a task.
    Use status='WAITING_INPUT' when you need the developer to take action.
    """
    try:
        _service.update(session_id, status, phase, message, files_touched, model)
        return {"ok": True}
    except SessionNotFoundError:
        return {"ok": False, "error": f"Session {session_id} not found."}


@mcp.tool()
def heartbeat(session_id: str, message: Optional[str] = None) -> dict:
    """
    Call this every few minutes during long-running tasks to signal the session
    is still alive. Prevents the dashboard from marking the session as stale.
    """
    try:
        last_activity_at = _service.heartbeat(session_id, message)
        return {"ok": True, "last_activity_at": last_activity_at}
    except SessionNotFoundError:
        return {"ok": False, "error": f"Session {session_id} not found."}


@mcp.tool()
def complete_session(
    session_id: str,
    summary: Optional[str] = None,
    files_touched: Optional[list[str]] = None,
) -> dict:
    """
    Call this when the task finishes successfully. Sets the session status to
    FINISHED and records the completion summary.
    """
    try:
        _service.complete(session_id, summary, files_touched)
        return {"ok": True, "status": "FINISHED"}
    except SessionNotFoundError:
        return {"ok": False, "error": f"Session {session_id} not found."}


@mcp.tool()
def fail_session(
    session_id: str,
    error: str,
    recoverable: bool = False,
) -> dict:
    """
    Call this when the task cannot continue. Provide a clear error message
    describing what went wrong or what manual action is needed.
    """
    try:
        _service.fail(session_id, error, recoverable)
        return {"ok": True, "status": "FAILED"}
    except SessionNotFoundError:
        return {"ok": False, "error": f"Session {session_id} not found."}


@mcp.tool()
def archive_session(session_id: str, reason: Optional[str] = None) -> dict:
    """
    Archives a session, removing it from the active dashboard view.
    Call this for sessions that are FINISHED, FAILED, or no longer relevant.
    """
    try:
        _service.archive(session_id, reason)
        return {"ok": True, "status": "ARCHIVED"}
    except SessionNotFoundError:
        return {"ok": False, "error": f"Session {session_id} not found."}


if __name__ == "__main__":
    mcp.run()
