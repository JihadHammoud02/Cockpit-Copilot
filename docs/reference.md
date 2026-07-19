# Cockpit Copilot — Reference Documentation

**Version:** 0.1  
**Python:** ≥ 3.11

---

## Table of Contents

1. [Overview](#1-overview)
2. [Architecture](#2-architecture)
3. [Installation & Setup](#3-installation--setup)
4. [MCP Tool API](#4-mcp-tool-api)
5. [Data Models](#5-data-models)
6. [Database Schema](#6-database-schema)
7. [Dashboard](#7-dashboard)
8. [Configuration](#8-configuration)
9. [CLI Commands](#9-cli-commands)
10. [Session Lifecycle](#10-session-lifecycle)
11. [Testing](#11-testing)
12. [Project Structure](#12-project-structure)

---

## 1. Overview

Cockpit Copilot is a **terminal dashboard + MCP server** for monitoring GitHub Copilot Agent sessions in real time.

It does **not** replace or patch Copilot. Instead it exposes an [MCP](https://modelcontextprotocol.io/) server that Copilot Agent voluntarily calls during its normal workflow to report lifecycle events. These events are persisted locally in SQLite and rendered in a lightweight Textual TUI.

```
User prompts GitHub Copilot (Agent Mode)
        ↓
Copilot sees persistent instructions + Cockpit Copilot MCP tools
        ↓
Copilot calls MCP tools (start_session, update_session, …)
        ↓
Events stored in ~/.cockpit/cockpit.sqlite
        ↓
cockpit-dashboard renders all sessions live
```

### Key Properties

| Property | Value |
|---|---|
| Transport | MCP over stdio |
| Storage | SQLite (local, no cloud) |
| Dashboard UI | Textual TUI |
| Integration point | `.github/copilot-instructions.md` + `.vscode/mcp.json` |
| Vendor agnostic | Works with any MCP-compatible agent |

---

## 2. Architecture

### Component Map

```
cockpit_copilot/
├── server.py          ← FastMCP server; exposes 6 tools to Copilot
├── config.py          ← Env var resolution (DB path, staleness threshold)
├── setup.py           ← Workspace configurator (mcp.json + instructions)
├── db/
│   ├── models.py      ← Pydantic models: AgentSession, SessionEvent
│   └── database.py    ← SQLite init, schema, connection context manager
├── services/
│   └── session_service.py  ← Business logic; all state transitions
└── dashboard/
    └── app.py         ← Textual TUI; polls DB every second
```

### Data Flow

```
Copilot Agent
    │  MCP tool calls (stdio)
    ▼
server.py  (FastMCP)
    │  delegates to
    ▼
SessionService
    │  reads/writes
    ▼
SQLite  ←──── cockpit-dashboard polls every 1s
```

### Design Principles

- **No Copilot internals**: all data comes from voluntary agent calls.
- **No network**: storage and dashboard are fully local.
- **Separation of concerns**: `server.py` only handles MCP binding; `SessionService` owns all state logic; `app.py` only reads.

---

## 3. Installation & Setup

### Install

```bash
pip install -e .
# or
uv pip install -e .
```

### Configure a workspace (once per project)

```bash
cockpit-setup
```

This creates two files:

| File | Purpose |
|---|---|
| `.vscode/mcp.json` | Tells VS Code to launch the MCP server when Agent Mode starts |
| `.github/copilot-instructions.md` | Instructs Copilot Agent to call Cockpit tools |

The setup command is **idempotent** — safe to run multiple times.

### Start the dashboard

```bash
cockpit-dashboard
```

---

## 4. MCP Tool API

All tools are exposed via the `cockpit-copilot` FastMCP server. Copilot Agent calls these automatically when `.github/copilot-instructions.md` is present.

---

### `start_session`

Registers a new tracking session. Must be called at the beginning of every agent task.

**Parameters**

| Name | Type | Required | Default | Description |
|---|---|---|---|---|
| `title` | `str` | ✅ | — | Short description of the task |
| `initial_phase` | `Phase` | ❌ | `"STARTING"` | Initial workflow phase |
| `model` | `str` | ❌ | `null` | Model name (e.g. `"claude-sonnet-4.6"`) |
| `workspace` | `str` | ❌ | `null` | Workspace folder path |
| `branch` | `str` | ❌ | `null` | Git branch name |

**Returns**

```json
{
  "session_id": "uuid-string",
  "status": "RUNNING",
  "started_at": "2026-05-30T15:00:00+00:00"
}
```

> Store `session_id` — it is required for all subsequent calls.

---

### `update_session`

Reports a status or phase change mid-task. Call whenever the agent's state changes.

**Parameters**

| Name | Type | Required | Description |
|---|---|---|---|
| `session_id` | `str` | ✅ | ID returned by `start_session` |
| `status` | `Status` | ❌ | New status (see [Status values](#status-values)) |
| `phase` | `Phase` | ❌ | New phase (see [Phase values](#phase-values)) |
| `message` | `str` | ❌ | Human-readable note (shown in dashboard) |
| `files_touched` | `list[str]` | ❌ | List of file paths modified so far |
| `model` | `str` | ❌ | Update the model name |

**Returns** `{"ok": true}` or `{"ok": false, "error": "..."}`.

> Use `status="WAITING_INPUT"` when the agent needs a decision from the developer.

---

### `heartbeat`

Signals the session is still alive. Prevents the dashboard from marking it stale.

**Parameters**

| Name | Type | Required | Description |
|---|---|---|---|
| `session_id` | `str` | ✅ | Session ID |
| `message` | `str` | ❌ | Optional progress note |

**Returns** `{"ok": true, "last_activity_at": "iso-timestamp"}`.

> Call every few minutes during long-running tasks.

---

### `complete_session`

Marks the session as `FINISHED`. Call when the task succeeds.

**Parameters**

| Name | Type | Required | Description |
|---|---|---|---|
| `session_id` | `str` | ✅ | Session ID |
| `summary` | `str` | ❌ | Completion summary |
| `files_touched` | `list[str]` | ❌ | Final list of modified files |

**Returns** `{"ok": true, "status": "FINISHED"}`.

---

### `fail_session`

Marks the session as `FAILED`. Call when the task cannot continue.

**Parameters**

| Name | Type | Required | Description |
|---|---|---|---|
| `session_id` | `str` | ✅ | Session ID |
| `error` | `str` | ✅ | Error description or required manual action |
| `recoverable` | `bool` | ❌ | Whether the failure is recoverable (default `false`) |

**Returns** `{"ok": true, "status": "FAILED"}`.

---

### `archive_session`

Hides a session from the active dashboard view. The record is retained in the DB.

**Parameters**

| Name | Type | Required | Description |
|---|---|---|---|
| `session_id` | `str` | ✅ | Session ID |
| `reason` | `str` | ❌ | Reason for archiving |

**Returns** `{"ok": true, "status": "ARCHIVED"}`.

---

## 5. Data Models

### `AgentSession`

| Field | Type | Description |
|---|---|---|
| `id` | `str` (UUID) | Unique session identifier |
| `title` | `str` | Task description |
| `status` | `Status` | Current status |
| `phase` | `Phase` | Current workflow phase |
| `started_at` | `datetime` | Session creation time (UTC) |
| `updated_at` | `datetime` | Last any field changed (UTC) |
| `last_activity_at` | `datetime` | Last heartbeat or update (UTC) |
| `finished_at` | `datetime?` | When status became FINISHED |
| `failed_at` | `datetime?` | When status became FAILED |
| `archived_at` | `datetime?` | When status became ARCHIVED |
| `model` | `str?` | AI model name |
| `workspace` | `str?` | Workspace path |
| `branch` | `str?` | Git branch |
| `files_touched_count` | `int` | Count of modified files |
| `files_touched` | `list[str]` | File paths modified |
| `last_message` | `str?` | Most recent update message |
| `summary` | `str?` | Completion summary |
| `error` | `str?` | Failure error message |

### `SessionEvent`

| Field | Type | Description |
|---|---|---|
| `id` | `str` (UUID) | Event identifier |
| `session_id` | `str` | Parent session ID |
| `timestamp` | `datetime` | Event time (UTC) |
| `event_type` | `EventType` | Event classification |
| `status` | `str?` | Status at event time |
| `phase` | `str?` | Phase at event time |
| `message` | `str?` | Associated message |
| `payload` | `dict` | Additional payload data |

### Status Values

| Value | Meaning |
|---|---|
| `RUNNING` | Agent is actively working |
| `WAITING_INPUT` | Agent needs developer input |
| `FINISHED` | Task completed successfully |
| `FAILED` | Task hit a blocking error |
| `ARCHIVED` | Hidden from active view |

### Phase Values

| Value | Meaning |
|---|---|
| `STARTING` | Session just created |
| `PLANNING` | Agent is planning the approach |
| `READING_CONTEXT` | Agent is reading files/code |
| `EDITING_FILES` | Agent is making code changes |
| `RUNNING_COMMANDS` | Agent is executing shell commands |
| `RUNNING_TESTS` | Agent is running tests |
| `WAITING_INPUT` | Agent waiting for user decision |
| `COMPLETED` | Task finished |

### Event Types

| Value | Triggered by |
|---|---|
| `SESSION_STARTED` | `start_session` |
| `STATUS_UPDATED` | `update_session` |
| `PHASE_CHANGED` | `update_session` with phase |
| `HEARTBEAT` | `heartbeat` |
| `SESSION_COMPLETED` | `complete_session` |
| `SESSION_FAILED` | `fail_session` |
| `SESSION_ARCHIVED` | `archive_session` |

---

## 6. Database Schema

SQLite file location: `~/.cockpit/cockpit.sqlite` (default) or `$COCKPIT_DB`.

### `sessions` table

```sql
CREATE TABLE sessions (
    id                  TEXT PRIMARY KEY,
    title               TEXT NOT NULL,
    status              TEXT NOT NULL,
    phase               TEXT NOT NULL,
    started_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    last_activity_at    TEXT NOT NULL,
    finished_at         TEXT,
    failed_at           TEXT,
    archived_at         TEXT,
    model               TEXT,
    workspace           TEXT,
    branch              TEXT,
    files_touched_count INTEGER DEFAULT 0,
    files_touched_json  TEXT,
    last_message        TEXT,
    summary             TEXT,
    error               TEXT
);
```

### `session_events` table

```sql
CREATE TABLE session_events (
    id           TEXT PRIMARY KEY,
    session_id   TEXT NOT NULL,
    timestamp    TEXT NOT NULL,
    event_type   TEXT NOT NULL,
    status       TEXT,
    phase        TEXT,
    message      TEXT,
    payload_json TEXT,
    FOREIGN KEY (session_id) REFERENCES sessions(id)
);
```

All datetime fields are stored as ISO 8601 strings (UTC).

---

## 7. Dashboard

The dashboard is a [Textual](https://textual.textualize.io/) TUI launched with `cockpit-dashboard`. It polls the SQLite database every second.

### Layout

```
┌─────────────────────────────────────────┐
│ 🚀 MISSION CONTROL   AI Agent Sessions  │  ← Header + live clock
├──────────┬──────────┬──────────┬────────┤
│ ● RUNNING│ ⚠ WAITING│ ✓ FINISH │ TOTAL  │  ← Status summary bar
├──────────┴──────────┴──────────┴────────┤
│ ID  │ TITLE        │ STATUS   │ TIME  … │  ← Session table
│ …   │ …            │ …        │ …       │
├─────────────────────────────────────────┤
│ ↑/↓ Navigate  r Refresh  f Filter  …   │  ← Footer / key hints
└─────────────────────────────────────────┘
```

### Keyboard Shortcuts

| Key | Action |
|---|---|
| `↑` / `↓` | Navigate sessions |
| `r` | Force refresh |
| `f` | Cycle status filter (All → Running → Waiting → Finished → Failed → Archived) |
| `s` | Toggle sort (default vs. time running ↓) |
| `/` | Open search bar (filter by title) |
| `a` | Archive the selected session |
| `Escape` | Dismiss search bar |
| `q` | Quit |

### Stale Sessions

A `RUNNING` session with no activity for longer than `COCKPIT_STALE_AFTER` seconds (default 600) is shown as **stale** in the dashboard. The agent should call `heartbeat` periodically to prevent this.

---

## 8. Configuration

Both settings are resolved at import time from environment variables with sensible defaults.

| Variable | Default | Description |
|---|---|---|
| `COCKPIT_DB` | `~/.cockpit/cockpit.sqlite` | Path to the SQLite database file |
| `COCKPIT_STALE_AFTER` | `600` | Seconds of inactivity before a RUNNING session is shown as stale |

The `.vscode/mcp.json` generated by `cockpit-setup` sets `COCKPIT_DB` to `${workspaceFolder}/.cockpit/cockpit.sqlite` so the DB is co-located with the project.

### Example override

```bash
COCKPIT_DB=/tmp/demo.sqlite COCKPIT_STALE_AFTER=300 cockpit-dashboard
```

---

## 9. CLI Commands

Three commands are registered by `pyproject.toml`:

| Command | Entry point | Description |
|---|---|---|
| `cockpit-server` | `cockpit_copilot.server:mcp.run` | Start the MCP server manually (stdio) |
| `cockpit-dashboard` | `cockpit_copilot.dashboard.app:main` | Open the live terminal dashboard |
| `cockpit-setup` | `cockpit_copilot.setup:main` | Configure VS Code + Copilot for a workspace |

### `cockpit-setup [workspace_path]`

Optional argument: path to the workspace root. Defaults to the current directory.

```bash
cockpit-setup /path/to/myproject
```

---

## 10. Session Lifecycle

```
start_session()
      │
      ▼
   RUNNING / STARTING
      │
      ├── update_session(phase=…)   ──→ phase advances
      ├── update_session(status="WAITING_INPUT")
      ├── heartbeat()               ──→ last_activity_at refreshed
      │
      ├── complete_session()        ──→ FINISHED / COMPLETED
      ├── fail_session()            ──→ FAILED (phase unchanged)
      │
      └── archive_session()         ──→ ARCHIVED (hidden from active view)
```

**Rules enforced by `SessionService`:**

- `fail_session` does **not** change the phase — the last active phase is preserved for debugging.
- `archive_session` can be called on any status.
- All transitions record a `SessionEvent` row for the audit trail.

---

## 11. Testing

Tests use `pytest` with a temporary SQLite database per test (via `tmp_path` fixture and `monkeypatch`).

```bash
pytest
```

### Test Coverage

| Test | What it verifies |
|---|---|
| `test_create_session` | Session created with correct defaults |
| `test_list_active_returns_created_session` | Created session appears in active list |
| `test_update_session_changes_phase` | Phase update is persisted |
| `test_complete_session` | Status → FINISHED, phase → COMPLETED, summary stored |
| `test_fail_session_does_not_change_phase` | FAILED status does not overwrite phase |
| `test_archive_session_hidden_from_list_active` | Archived sessions excluded from `list_active` |
| `test_update_unknown_session_raises` | `SessionNotFoundError` on bad ID |
| `test_heartbeat_unknown_session_raises` | `SessionNotFoundError` on bad ID |
| `test_heartbeat_updates_last_activity` | `last_activity_at` advances after heartbeat |

---

## 12. Project Structure

```
CockpitCopilot/
├── cockpit_copilot/
│   ├── __init__.py
│   ├── config.py               # Env var config (DB path, staleness)
│   ├── server.py               # FastMCP server — 6 MCP tools
│   ├── setup.py                # Workspace configurator CLI
│   ├── db/
│   │   ├── __init__.py
│   │   ├── models.py           # Pydantic models: AgentSession, SessionEvent
│   │   └── database.py         # SQLite init, schema, get_connection()
│   ├── services/
│   │   ├── __init__.py
│   │   └── session_service.py  # All state transitions (no MCP dependency)
│   └── dashboard/
│       ├── __init__.py
│       └── app.py              # Textual TUI — polls DB, renders sessions
├── tests/
│   ├── test_session_service.py # SessionService unit tests
│   └── test_tools.py           # MCP tool integration tests
├── docs/
│   ├── architecture.md
│   ├── tech-stack.md
│   └── reference.md            # ← this file
├── GETTING_STARTED.txt         # Quick-start guide
├── pyproject.toml
└── readme.md
```

---

## Dependencies

| Package | Version | Role |
|---|---|---|
| `mcp[cli]` | ≥ 1.0 | MCP server framework (FastMCP) |
| `pydantic` | ≥ 2.0 | Data models and validation |
| `textual` | ≥ 0.80 | Terminal UI framework |
| `pytest` | ≥ 8.0 | Test runner (dev only) |
| `hatchling` | — | Build backend |
