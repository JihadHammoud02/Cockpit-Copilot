# Architecture — Cockpit Copilot MCP Server (Phase 1)

## Overview

The Phase 1 deliverable is a standalone Python MCP server that:

1. Exposes MCP tools that Copilot Agent calls during its normal workflow.
2. Persists session state to a local SQLite database.
3. Serves a real-time terminal dashboard (Textual TUI) for the developer to monitor all sessions.

The VS Code extension shell (Phase 2) is not part of this phase. The server is tested locally by configuring `.vscode/mcp.json` to point at it.

---

## Component Diagram

```text
┌──────────────────────────────────────────────────────────────┐
│  VS Code + GitHub Copilot Agent                              │
│                                                              │
│   Agent receives task prompt                                 │
│        │                                                     │
│        │ reads .github/copilot-instructions.md               │
│        │                                                     │
│        ▼                                                     │
│   Agent calls MCP tools via stdio JSON-RPC                   │
└──────────────────────┬───────────────────────────────────────┘
                       │  stdio (JSON-RPC 2.0)
                       │  defined in .vscode/mcp.json
                       ▼
┌──────────────────────────────────────────────────────────────┐
│  cockpit_copilot/server.py   (FastMCP entry point)           │
│                                                              │
│  MCP Tools:                                                  │
│    start_session       → SessionService.create()             │
│    update_session      → SessionService.update()             │
│    heartbeat           → SessionService.heartbeat()          │
│    complete_session    → SessionService.complete()           │
│    fail_session        → SessionService.fail()               │
│    archive_session     → SessionService.archive()            │
│                                                              │
└──────────────────┬───────────────────────────────────────────┘
                   │
                   ▼
┌──────────────────────────────────────────────────────────────┐
│  cockpit_copilot/services/session_service.py                 │
│                                                              │
│  Pure business logic — no MCP dependency                     │
│  Validates inputs, applies state transitions                 │
│  Calls the database layer                                    │
└──────────────────┬───────────────────────────────────────────┘
                   │
                   ▼
┌──────────────────────────────────────────────────────────────┐
│  cockpit_copilot/db/                                         │
│    database.py     — SQLite connection + schema init         │
│    models.py       — Pydantic models for sessions + events   │
└──────────────────┬───────────────────────────────────────────┘
                   │
                   ▼
┌──────────────────────────────────────────────────────────────┐
│  cockpit.sqlite   (local file, path from env var)            │
│    sessions table                                            │
│    session_events table                                      │
└──────────────────────────────────────────────────────────────┘

                         ▲
                         │  reads sessions every 1s
┌────────────────────────┴─────────────────────────────────────┐
│  cockpit_copilot/dashboard/app.py   (Textual TUI)            │
│                                                              │
│  Standalone process — launched separately from the MCP server│
│  Reads directly from the same SQLite file                    │
│  Shows live session table with keyboard navigation           │
└──────────────────────────────────────────────────────────────┘
```

---

## Repository Structure

```text
cockpit-copilot/
│
├── cockpit_copilot/               ← Python package
│   │
│   ├── __init__.py
│   │
│   ├── server.py                  ← MCP server entry point (FastMCP)
│   │                                 Defines all MCP tools
│   │                                 Run with: python -m cockpit_copilot.server
│   │
│   ├── setup.py                   ← Workspace bootstrapper
│   │                                 Writes .vscode/mcp.json + copilot-instructions.md
│   │                                 Run with: cockpit-setup (CLI) or called by server on startup
│   │
│   ├── config.py                  ← Reads env vars (DB path, staleness threshold)
│   │
│   ├── db/
│   │   ├── __init__.py
│   │   ├── database.py            ← SQLite connection, schema creation
│   │   └── models.py              ← Pydantic models: AgentSession, SessionEvent
│   │
│   ├── services/
│   │   ├── __init__.py
│   │   └── session_service.py     ← Business logic: create/update/complete/fail/archive
│   │
│   └── dashboard/
│       ├── __init__.py
│       └── app.py                 ← Textual TUI app
│                                     Run with: python -m cockpit_copilot.dashboard.app
│
├── tests/
│   ├── test_session_service.py
│   └── test_tools.py
│
├── .vscode/
│   └── mcp.json                   ← Points VS Code at this MCP server
│
├── .github/
│   └── copilot-instructions.md    ← Instructs Copilot to call our tools
│
├── pyproject.toml
└── README.md
```

---

## Boilerplate Code

### `cockpit_copilot/config.py`

```python
import os
from pathlib import Path

# Path to the SQLite database file.
# Override with the COCKPIT_DB environment variable.
DB_PATH: Path = Path(
    os.environ.get("COCKPIT_DB", str(Path.home() / ".cockpit" / "cockpit.sqlite"))
)

# Sessions with no activity for longer than this are marked STALE in the UI.
STALENESS_THRESHOLD_SECONDS: int = int(
    os.environ.get("COCKPIT_STALE_AFTER", 600)  # 10 minutes
)
```

---

### `cockpit_copilot/db/models.py`

```python
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field
import uuid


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

    started_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    last_activity_at: datetime = Field(default_factory=datetime.utcnow)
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
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    event_type: EventType
    status: Optional[str] = None
    phase: Optional[str] = None
    message: Optional[str] = None
    payload: dict = Field(default_factory=dict)
```

---

### `cockpit_copilot/db/database.py`

```python
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from cockpit_copilot.config import DB_PATH


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    phase TEXT NOT NULL,
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_activity_at TEXT NOT NULL,
    finished_at TEXT,
    failed_at TEXT,
    archived_at TEXT,
    model TEXT,
    workspace TEXT,
    branch TEXT,
    files_touched_count INTEGER DEFAULT 0,
    files_touched_json TEXT,
    last_message TEXT,
    summary TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS session_events (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    status TEXT,
    phase TEXT,
    message TEXT,
    payload_json TEXT,
    FOREIGN KEY (session_id) REFERENCES sessions(id)
);
"""


def init_db(path: Path | None = None) -> None:
    """Create the database file and tables if they do not exist."""
    if path is None:
        path = DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(SCHEMA)


@contextmanager
def get_connection(path: Path | None = None) -> Generator[sqlite3.Connection, None, None]:
    """Yield a SQLite connection with row_factory set."""
    if path is None:
        path = DB_PATH
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
```

---

### `cockpit_copilot/services/session_service.py`

```python
from __future__ import annotations

from datetime import datetime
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
        now = datetime.utcnow().isoformat()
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
                import json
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
        now = datetime.utcnow().isoformat()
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
        now = datetime.utcnow().isoformat()
        with get_connection() as conn:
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
        now = datetime.utcnow().isoformat()
        with get_connection() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET status = 'FAILED',
                    failed_at = ?, updated_at = ?, last_activity_at = ?,
                    error = ?
                WHERE id = ?
                """,
                (now, now, now, error, session_id),
            )  # phase is intentionally left unchanged — FAILED status is sufficient
            self._append_event(conn, session_id, "SESSION_FAILED", message=error)

    def archive(self, session_id: str, reason: Optional[str] = None) -> None:
        now = datetime.utcnow().isoformat()
        with get_connection() as conn:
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
        import uuid, json
        conn.execute(
            """
            INSERT INTO session_events (id, session_id, timestamp, event_type, status, phase, message, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                session_id,
                datetime.utcnow().isoformat(),
                event_type,
                status,
                phase,
                message,
                json.dumps({}),
            ),
        )
```

---

### `cockpit_copilot/setup.py`

Bootstraps a workspace. Called automatically by `server.py` on startup (idempotent), and
also exposed as the `cockpit-setup` CLI command for first-time setup before VS Code ever
launches the server.

```python
from __future__ import annotations

import sys
from pathlib import Path

INSTRUCTIONS_BLOCK = """
## Cockpit Copilot — Agent Tracking

When working in Agent Mode on any coding task, use the Cockpit Copilot MCP server
to report your progress.

Rules:
- Before editing files or running commands, call `start_session` with a short title.
- Store the returned `session_id` for all subsequent calls.
- Call `update_session` when your phase or status changes.
- Call `heartbeat` every few minutes during long tasks.
- If you need user input or approval, call `update_session` with status `WAITING_INPUT`.
- When done, call `complete_session`. If blocked, call `fail_session`.
"""

MCP_CONFIG = """\
{
  "servers": {
    "cockpit-copilot": {
      "command": "python",
      "args": ["-m", "cockpit_copilot.server"],
      "env": {
        "COCKPIT_DB": "${workspaceFolder}/.cockpit/cockpit.sqlite"
      }
    }
  }
}
"""


def setup_workspace(workspace: Path) -> None:
    """Idempotent — safe to call on every server startup."""

    # .vscode/mcp.json — only written by cockpit-setup CLI, not by server startup,
    # because it must exist before VS Code can launch the server.
    mcp_path = workspace / ".vscode" / "mcp.json"
    if not mcp_path.exists():
        mcp_path.parent.mkdir(parents=True, exist_ok=True)
        mcp_path.write_text(MCP_CONFIG)

    # .github/copilot-instructions.md — appended if block is not already present.
    instructions_path = workspace / ".github" / "copilot-instructions.md"
    instructions_path.parent.mkdir(parents=True, exist_ok=True)
    existing = instructions_path.read_text() if instructions_path.exists() else ""
    if "Cockpit Copilot" not in existing:
        with instructions_path.open("a") as f:
            f.write(INSTRUCTIONS_BLOCK)


def main() -> None:
    """Entry point for the `cockpit-setup` CLI command."""
    workspace = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    setup_workspace(workspace)
    print(f"Cockpit Copilot configured in {workspace}")


if __name__ == "__main__":
    main()
```

The split responsibility:

| Who calls `setup_workspace` | Writes `mcp.json`? | Writes `copilot-instructions.md`? |
|---|---|---|
| `cockpit-setup` CLI (first-time) | Yes (if missing) | Yes (if missing) |
| `server.py` startup (every run) | Yes (if missing) | Yes (if missing) |

Both are idempotent. The CLI is needed for the very first run because `mcp.json` must exist before VS Code can start the server. After that, the server keeps `copilot-instructions.md` in sync automatically.

---

### `cockpit_copilot/server.py`

This is the MCP entry point. VS Code launches this process over stdio.

```python
from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP

from cockpit_copilot.db.database import init_db
from cockpit_copilot.db.models import Phase, Status
from cockpit_copilot.services.session_service import SessionNotFoundError, SessionService
from cockpit_copilot.setup import setup_workspace
from cockpit_copilot.config import DB_PATH

# Initialise DB and auto-configure copilot-instructions.md on every startup
init_db()
setup_workspace(DB_PATH.parent.parent)  # .cockpit/cockpit.sqlite → project root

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
    Call this when the task finishes successfully. This sets the session status
    to FINISHED and records the completion summary.
    """
    _service.complete(session_id, summary, files_touched)
    return {"ok": True, "status": "FINISHED"}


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
    _service.fail(session_id, error, recoverable)
    return {"ok": True, "status": "FAILED"}


@mcp.tool()
def archive_session(session_id: str, reason: Optional[str] = None) -> dict:
    """
    Archives a session, removing it from the active dashboard view.
    Call this for sessions that are FINISHED, FAILED, or no longer relevant.
    """
    _service.archive(session_id, reason)
    return {"ok": True, "status": "ARCHIVED"}


if __name__ == "__main__":
    mcp.run()
```

---

### `.vscode/mcp.json` (test config)

```json
{
  "servers": {
    "cockpit-copilot": {
      "command": "python",
      "args": ["-m", "cockpit_copilot.server"],
      "env": {
        "COCKPIT_DB": "${workspaceFolder}/.cockpit/cockpit.sqlite"
      }
    }
  }
}
```

---

### `pyproject.toml`

```toml
[project]
name = "cockpit-copilot"
version = "0.1.0"
description = "MCP server for monitoring GitHub Copilot Agent sessions"
requires-python = ">=3.11"
dependencies = [
    "mcp[cli]>=1.0",
    "pydantic>=2.0",
    "textual>=0.80",
]

[project.scripts]
cockpit-server = "cockpit_copilot.server:mcp.run"
cockpit-dashboard = "cockpit_copilot.dashboard.app:main"
cockpit-setup = "cockpit_copilot.setup:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

---

## Data Flow — Single Tool Call

```text
Copilot calls: start_session(title="Refactor auth middleware")
        │
        ▼  (stdio JSON-RPC)
server.py: start_session() tool handler
        │
        ▼
SessionService.create()
        │
        ▼
database.py: INSERT INTO sessions (...)
             INSERT INTO session_events (type=SESSION_STARTED)
        │
        ▼
Returns: { session_id: "abc-123", status: "RUNNING", started_at: "..." }
        │
        ▼  (JSON-RPC response)
Copilot stores session_id, continues working
```

---

## Dashboard Architecture (Textual)

The dashboard is a **separate process** that reads directly from the same SQLite file. This keeps the MCP server simple and stateless with respect to the UI.

```python
# cockpit_copilot/dashboard/app.py  (skeleton)

from textual.app import App, ComposeResult
from textual.widgets import DataTable, Footer, Header
from textual.reactive import reactive

from cockpit_copilot.db.database import get_connection
from cockpit_copilot.config import STALENESS_THRESHOLD_SECONDS


class CockpitApp(App):
    """Cockpit Copilot — AI Agent Session Dashboard."""

    BINDINGS = [
        ("q", "quit", "Quit"),
        ("r", "refresh", "Refresh"),
        ("a", "archive", "Archive"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        yield DataTable()
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("STATUS", "TASK", "PHASE", "RUNTIME", "LAST ACTIVITY", "MODEL", "FILES")
        self.set_interval(1, self.refresh_sessions)

    def refresh_sessions(self) -> None:
        # Read from SQLite, update the DataTable
        ...


def main() -> None:
    CockpitApp().run()


if __name__ == "__main__":
    main()
```

---

## Setup & User Journey

### First-time setup (one command)

```bash
pip install cockpit-copilot
cd my-project
cockpit-setup          # writes .vscode/mcp.json + .github/copilot-instructions.md
```

After this, open the project in VS Code. VS Code reads `mcp.json`, spawns the Python
server, and every subsequent Copilot Agent session is automatically tracked.

### Every subsequent VS Code open

```
VS Code opens workspace
    → reads .vscode/mcp.json
    → spawns: python -m cockpit_copilot.server
    → server runs init_db() + setup_workspace()   (both no-ops if already done)
    → Copilot Agent sees the tools
    → .github/copilot-instructions.md is always present
```

No manual steps after first-time setup.

---

## Testing the Server Locally (without VS Code)

The MCP CLI lets you test tools interactively before touching Copilot:

```bash
# Install
uv add "mcp[cli]"

# Inspect all tools
mcp dev cockpit_copilot/server.py

# Or run in stdio mode and send raw JSON-RPC
python -m cockpit_copilot.server
```

`mcp dev` opens an interactive browser-based inspector where you can call each tool manually and see the responses — useful for verifying the full flow before connecting to VS Code.

---

## Phase 2 Preview — VS Code Extension Shell

When you are ready, the TypeScript extension will:

1. Read the DB path from VS Code settings.
2. Spawn `python -m cockpit_copilot.server` as a child process.
3. Open a WebviewPanel that polls a small local HTTP endpoint (added to the Python server) and renders the dashboard table.
4. Register commands: `cockpit-copilot.openDashboard`, `cockpit-copilot.setupWorkspace`.

The Python package is published to PyPI. The extension installs it automatically if missing using `pip install cockpit-copilot`.

No Python rewrite is needed between phases.
