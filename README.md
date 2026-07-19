# Cockpit Copilot

A lightweight MCP server + terminal dashboard for monitoring AI agent coding sessions in real time.

Cockpit Copilot does **not** replace or patch GitHub Copilot. Instead it exposes MCP tools that any agent (Copilot, Claude Code, Cursor, etc.) voluntarily calls to report progress. Events are stored locally in SQLite and rendered live in a Textual TUI.

```
Agent receives task
       │
       │  reads .github/copilot-instructions.md
       ▼
Agent calls MCP tools ──► cockpit_copilot/server.py ──► cockpit.sqlite
                                                               ▲
                                              cockpit-dashboard reads every 1 s
```

---

## Contents

1. [Installation](#installation)
2. [Quick Start](#quick-start)
3. [Architecture](#architecture)
4. [MCP Tools Reference](#mcp-tools-reference)
5. [Dashboard](#dashboard)
6. [Session Lifecycle](#session-lifecycle)
7. [Configuration](#configuration)
8. [Database Schema](#database-schema)
9. [Development](#development)

---

## Installation

Requires **Python 3.11+**.

```bash
# with pip
pip install -e .

# or with uv (recommended)
uv pip install -e .
```

This registers three CLI commands:

| Command | Description |
|---|---|
| `cockpit-setup` | Configure a workspace (writes `mcp.json` + `copilot-instructions.md`) |
| `cockpit-dashboard` | Open the live terminal dashboard |
| `cockpit-server` | Start the MCP server manually (VS Code does this automatically) |

---

## Quick Start

### 1. Configure the workspace (once per project)

```bash
cd your-project
cockpit-setup
```

This writes two files — both are idempotent and safe to re-run:

| File | Purpose |
|---|---|
| `.vscode/mcp.json` | Tells VS Code to auto-launch the MCP server when Agent Mode starts |
| `.github/copilot-instructions.md` | Tells the agent to call Cockpit Copilot tools during tasks |

### 2. Open the dashboard

In a separate terminal:

```bash
cockpit-dashboard
```

### 3. Run an agent task

Prompt Copilot (or any agent) as normal. Because `copilot-instructions.md` is present, the agent will automatically call `start_session`, `update_session`, `heartbeat`, `complete_session`, and `fail_session` during execution.

The dashboard updates in real time as each tool call arrives.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│  VS Code + Agent (Copilot / Claude Code / etc.)              │
│                                                              │
│  Agent reads .github/copilot-instructions.md                 │
│  Agent calls MCP tools via stdio JSON-RPC                    │
└──────────────────────┬───────────────────────────────────────┘
                       │  stdio (JSON-RPC 2.0)
                       │  configured in .vscode/mcp.json
                       ▼
┌──────────────────────────────────────────────────────────────┐
│  cockpit_copilot/server.py  (FastMCP)                        │
│                                                              │
│  start_session    →  SessionService.create()                 │
│  update_session   →  SessionService.update()                 │
│  heartbeat        →  SessionService.heartbeat()              │
│  complete_session →  SessionService.complete()               │
│  fail_session     →  SessionService.fail()                   │
│  archive_session  →  SessionService.archive()                │
└──────────────────────┬───────────────────────────────────────┘
                       │
                       ▼
┌──────────────────────────────────────────────────────────────┐
│  cockpit_copilot/services/session_service.py                 │
│  Pure business logic — no MCP dependency                     │
└──────────────────────┬───────────────────────────────────────┘
                       │
                       ▼
┌──────────────────────────────────────────────────────────────┐
│  cockpit_copilot/db/                                         │
│    database.py  — SQLite connection + schema                 │
│    models.py    — Pydantic: AgentSession, SessionEvent       │
└──────────────────────┬───────────────────────────────────────┘
                       │
                       ▼
             ┌───────────────────────┐
             │  cockpit.sqlite       │
             │  sessions             │
             │  session_events       │
             └───────────┬───────────┘
                         │ polled every 1 s
                         ▼
┌──────────────────────────────────────────────────────────────┐
│  cockpit_copilot/dashboard/app.py  (Textual TUI)             │
│  Separate process — reads SQLite directly                    │
└──────────────────────────────────────────────────────────────┘
```

### Project structure

```
cockpit_copilot/
├── server.py          MCP server entry point — all tool definitions
├── setup.py           Workspace bootstrapper (writes mcp.json + instructions)
├── config.py          Environment variable config (DB path, staleness threshold)
├── db/
│   ├── database.py    SQLite connection manager + schema init
│   └── models.py      Pydantic models: AgentSession, SessionEvent
├── services/
│   └── session_service.py  All session state transitions — no MCP dependency
└── dashboard/
    └── app.py         Textual TUI — MISSION CONTROL dashboard

tests/
├── test_session_service.py
└── test_tools.py

.vscode/mcp.json                  VS Code MCP server config
.github/copilot-instructions.md   Agent behaviour instructions
```

---

## MCP Tools Reference

All tools are exposed over stdio JSON-RPC. VS Code connects via `.vscode/mcp.json`.

---

### `start_session`

Call at the very beginning of every coding task. Returns a `session_id` required by all subsequent calls.

**Parameters**

| Name | Type | Required | Description |
|---|---|---|---|
| `title` | `string` | ✓ | Short description of what the agent is doing |
| `initial_phase` | `Phase` | — | Starting phase (default: `STARTING`) |
| `model` | `string` | — | LLM model name (e.g. `claude-sonnet-4-6`) |
| `workspace` | `string` | — | Workspace path or name |
| `branch` | `string` | — | Git branch name |

**Returns**

```json
{
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "RUNNING",
  "started_at": "2026-05-30T15:00:00+00:00"
}
```

---

### `update_session`

Call whenever the agent's phase or status changes. All parameters are optional — only non-null fields are updated.

**Parameters**

| Name | Type | Description |
|---|---|---|
| `session_id` | `string` | Session to update |
| `status` | `Status` | New status (e.g. `WAITING_INPUT`) |
| `phase` | `Phase` | New phase (e.g. `EDITING_FILES`) |
| `message` | `string` | Free-text progress note |
| `files_touched` | `string[]` | List of modified file paths |
| `model` | `string` | Update the model name |

**Returns** `{"ok": true}` or `{"ok": false, "error": "..."}`.

**Usage note:** Set `status="WAITING_INPUT"` when the agent is blocked and needs a decision from the developer. The dashboard will highlight the session in amber.

---

### `heartbeat`

Call every few minutes during long-running tasks to prevent the dashboard from marking the session as stale.

**Parameters**

| Name | Type | Description |
|---|---|---|
| `session_id` | `string` | Session to ping |
| `message` | `string` | Optional progress note |

**Returns** `{"ok": true, "last_activity_at": "..."}`.

A session is marked **stale** if `status == RUNNING` and no activity has been recorded for longer than `COCKPIT_STALE_AFTER` seconds (default: 10 minutes).

---

### `complete_session`

Call when the task finishes successfully. Sets status to `FINISHED` and phase to `COMPLETED`.

**Parameters**

| Name | Type | Description |
|---|---|---|
| `session_id` | `string` | Session to complete |
| `summary` | `string` | Optional completion summary |
| `files_touched` | `string[]` | Final list of modified files |

**Returns** `{"ok": true, "status": "FINISHED"}`.

---

### `fail_session`

Call when the task cannot continue. Preserves the current phase so the developer can see where the failure occurred.

**Parameters**

| Name | Type | Description |
|---|---|---|
| `session_id` | `string` | Session to fail |
| `error` | `string` | Error description or required manual action |
| `recoverable` | `bool` | Whether the user can unblock and retry (default: `false`) |

**Returns** `{"ok": true, "status": "FAILED"}`.

---

### `archive_session`

Removes a session from the active dashboard view. The session remains in the database.

**Parameters**

| Name | Type | Description |
|---|---|---|
| `session_id` | `string` | Session to archive |
| `reason` | `string` | Optional reason |

**Returns** `{"ok": true, "status": "ARCHIVED"}`.

---

## Dashboard

Launch with:

```bash
cockpit-dashboard
```

The dashboard polls SQLite every second and re-renders automatically. No connection to the MCP server is needed — it reads the database file directly.

### Columns

| Column | Description |
|---|---|
| ID | First 4 characters of the session UUID |
| TITLE | Task title provided to `start_session` |
| STATUS | Colored status indicator (see below) |
| TIME RUNNING | Elapsed time since `started_at` |
| MODEL | LLM model name, if reported |

### Status indicators

| Symbol | Color | Status | Meaning |
|---|---|---|---|
| `●` | Blue | `RUNNING` | Agent is actively working |
| `⚠` | Amber | `WAITING_INPUT` | Agent needs developer input |
| `✓` | Green | `FINISHED` | Task completed successfully |
| `✗` | Red | `FAILED` | Task hit a blocking error |
| `▪` | Gray | `ARCHIVED` | Hidden from active view |

A `RUNNING` session with no activity for 10+ minutes is annotated `(stale)`.

### Keyboard shortcuts

| Key | Action |
|---|---|
| `↑` / `↓` | Navigate sessions |
| `r` | Force refresh from database |
| `f` | Cycle status filter (ALL → RUNNING → WAITING → FINISHED → FAILED → ARCHIVED) |
| `s` | Toggle sort: default order ↔ time running descending |
| `/` | Search sessions by title |
| `a` | Archive the selected session |
| `Esc` | Dismiss search |
| `q` | Quit |

### Default sort order

Sessions sort by status priority first, then by runtime descending within each group:

```
RUNNING  (longest running first)
WAITING_INPUT
FINISHED
FAILED
ARCHIVED
```

---

## Session Lifecycle

### Statuses

```
  ┌─────────┐
  │ RUNNING │ ──── agent actively working
  └────┬────┘
       │
       ├──► WAITING_INPUT  (needs developer decision)
       │         │
       │         └──► RUNNING  (developer responds, agent continues)
       │
       ├──► FINISHED   (complete_session called)
       │
       └──► FAILED     (fail_session called)

Any status ──► ARCHIVED  (archive_session called)
```

### Phases

Phases track the agent's current activity within a session, independent of status.

| Phase | Meaning |
|---|---|
| `STARTING` | Session just opened |
| `PLANNING` | Agent is reasoning about the task |
| `READING_CONTEXT` | Agent is reading files / searching the codebase |
| `EDITING_FILES` | Agent is writing or modifying files |
| `RUNNING_COMMANDS` | Agent is running shell commands |
| `RUNNING_TESTS` | Agent is running tests |
| `WAITING_INPUT` | Waiting for developer response |
| `COMPLETED` | Task is done (set automatically by `complete_session`) |

When `fail_session` is called, the phase is intentionally left unchanged — it shows the developer exactly where the agent got stuck.

---

## Configuration

Two environment variables are read at startup by `cockpit_copilot/config.py`:

| Variable | Default | Description |
|---|---|---|
| `COCKPIT_DB` | `~/.cockpit/cockpit.sqlite` | Path to the SQLite database file |
| `COCKPIT_STALE_AFTER` | `600` | Seconds of inactivity before a `RUNNING` session is marked stale |

The `.vscode/mcp.json` written by `cockpit-setup` sets `COCKPIT_DB` to `${workspaceFolder}/.cockpit/cockpit.sqlite` so the database is scoped to the project.

Example — use a custom path:

```bash
COCKPIT_DB=/tmp/myproject.sqlite cockpit-dashboard
```

**Important:** The MCP server and the dashboard must point to the same database file.

---

## Database Schema

```sql
CREATE TABLE sessions (
    id                TEXT PRIMARY KEY,
    title             TEXT NOT NULL,
    status            TEXT NOT NULL,   -- RUNNING | WAITING_INPUT | FINISHED | FAILED | ARCHIVED
    phase             TEXT NOT NULL,   -- see Phase enum
    started_at        TEXT NOT NULL,   -- ISO 8601
    updated_at        TEXT NOT NULL,
    last_activity_at  TEXT NOT NULL,
    finished_at       TEXT,
    failed_at         TEXT,
    archived_at       TEXT,
    model             TEXT,
    workspace         TEXT,
    branch            TEXT,
    files_touched_count  INTEGER DEFAULT 0,
    files_touched_json   TEXT,         -- JSON array of file paths
    last_message         TEXT,
    summary              TEXT,
    error                TEXT
);

CREATE TABLE session_events (
    id           TEXT PRIMARY KEY,
    session_id   TEXT NOT NULL REFERENCES sessions(id),
    timestamp    TEXT NOT NULL,
    event_type   TEXT NOT NULL,  -- SESSION_STARTED | STATUS_UPDATED | HEARTBEAT | ...
    status       TEXT,
    phase        TEXT,
    message      TEXT,
    payload_json TEXT
);
```

All timestamps are stored as ISO 8601 UTC strings. The database is created automatically by `init_db()` on first run.

---

## Development

### Setup

```bash
git clone <repo>
cd CockpitCopilot
uv pip install -e ".[dev]"   # or: pip install -e ".[dev]"
```

### Run tests

```bash
pytest
```

Tests use a temporary in-memory SQLite database — no setup required. Each test fixture creates a fresh database via `monkeypatch`.

### Run the MCP server manually

```bash
python -m cockpit_copilot.server
```

The MCP CLI inspector lets you call tools interactively without VS Code:

```bash
mcp dev cockpit_copilot/server.py
```

### Reset the database

```bash
python3 -c "
from cockpit_copilot.db.database import get_connection
with get_connection() as conn:
    conn.execute('DELETE FROM session_events')
    conn.execute('DELETE FROM sessions')
"
```

### Dependencies

| Package | Version | Role |
|---|---|---|
| `mcp[cli]` | ≥ 1.0 | MCP server framework (FastMCP) |
| `pydantic` | ≥ 2.0 | Data validation for models |
| `textual` | ≥ 0.80 | Terminal dashboard UI |
| `sqlite3` | built-in | Session state persistence |

---

## Troubleshooting

**Dashboard crashes with `UnicodeDecodeError`**

Run with explicit UTF-8 locale (common in VS Code integrated terminal on some systems):

```bash
LANG=en_US.UTF-8 cockpit-dashboard
```

**Agent is not calling the MCP tools**

1. Verify `.vscode/mcp.json` exists and VS Code has reloaded it (Developer: Reload Window).
2. Verify `.github/copilot-instructions.md` contains the `Cockpit Copilot` block.
3. Re-run `cockpit-setup`.
4. Confirm the agent is running in **Agent Mode**, not chat mode.

**Sessions appear in MCP server logs but not in the dashboard**

The server and dashboard must use the same `COCKPIT_DB` path. Check:

```bash
echo $COCKPIT_DB
cat .vscode/mcp.json
```
