# Cockpit Copilot — Technical Documentation (MVP)

**Implementation Reference — Claude Code, Four Metrics, Simple UI**  
Version: 0.2 | Python 3.11+

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [System Architecture](#2-system-architecture)
3. [Repository Structure](#3-repository-structure)
4. [The Proxy](#4-the-proxy)
5. [Session State — The Four Metrics](#5-session-state--the-four-metrics)
6. [Storage](#6-storage)
7. [The Dashboard](#7-the-dashboard)
8. [Developer Setup](#8-developer-setup)
9. [What Cannot Be Observed](#9-what-cannot-be-observed)

---

## 1. System Overview

### 1.1 What the MVP Does

Cockpit Copilot intercepts HTTP traffic between Claude Code and the Anthropic API. It runs a local HTTP proxy at `localhost:8080`. When the developer sets `ANTHROPIC_BASE_URL=http://localhost:8080`, Claude Code routes all its LLM requests through the proxy. The proxy forwards them transparently and collects the session telemetry.

The four metrics exposed in the MVP are:

1. **Status** — is the session currently running, or is it waiting for input from the user?
2. **Agent phase** — what is Claude Code doing right now (reading files, writing code, running commands, thinking)?
3. **Title** — a short description of the task, derived from the same source Claude Code uses.
4. **Duration** — how long the session has been active, displayed as a live counter.

### 1.2 Why the MCP Approach Has Reliability Gaps

The existing `cockpit_copilot/` Python package is MCP-based: it exposes tools that the agent voluntarily calls (`start_session`, `update_session`, `heartbeat`, etc.). This works when the agent cooperates, but has four gaps:

1. **Instruction-dependent** — the agent must read `.github/copilot-instructions.md` and decide to call the tools every time. Any context window pressure or fresh session where instructions weren't loaded causes silent omission.
2. **The agent can forget** — under heavy context load, tool calls are deprioritized. `heartbeat` is commonly dropped; `complete_session` is sometimes never called.
3. **No data on crash** — if Claude Code crashes or is killed mid-task, `fail_session` is never called. The session is permanently stuck as `RUNNING`.
4. **Self-reported timing** — the agent reports timestamps from inside its own reasoning loop. Wall-clock time, network latency, and retry delays are invisible.

The proxy observes traffic at the HTTP layer, so it is immune to all four: it does not rely on the agent calling anything, silence is itself a signal, and timing is wall-clock accurate.

### 1.3 Why the Proxy Works for Claude Code

Claude Code respects the `ANTHROPIC_BASE_URL` environment variable. When set, every request that would go to `api.anthropic.com` is sent to the configured URL instead — in this case, `http://localhost:8080`. The proxy accepts the request, forwards it to the real `api.anthropic.com`, streams the response back to Claude Code, and collects telemetry from both sides of the exchange.

Claude Code cannot tell the difference between the proxy and the real API. The response is byte-for-byte identical. There is zero latency impact because chunks are forwarded immediately as they arrive.

---

## 2. System Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  Developer Machine                                          │
│                                                             │
│  Claude Code                                                │
│  ANTHROPIC_BASE_URL=http://localhost:8080                   │
│       │                                                     │
│       │  POST /v1/messages   (streaming SSE)                │
│       ▼                                                     │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Proxy   (localhost:8080)                           │   │
│  │                                                     │   │
│  │  1. Buffer request body                             │   │
│  │  2. Extract title + fields from messages array      │   │
│  │  3. Get or create session in memory                 │   │
│  │  4. Forward request → api.anthropic.com             │   │
│  │  5. Stream each chunk back to Claude Code           │   │
│  │  6. On stream end: infer phase, status, update      │   │
│  │     session; write to SQLite                        │   │
│  └───────────────────────┬─────────────────────────────┘   │
│                          │  HTTPS                          │
│                          ▼                                  │
│               api.anthropic.com                            │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Dashboard  (Textual TUI)                           │   │
│  │  reads SQLite every 1 s                             │   │
│  │                                                     │   │
│  │  TITLE              STATUS     PHASE      DURATION  │   │
│  │  Fix login bug      Running    Writing    2m 14s    │   │
│  │  Add unit tests     Waiting    —          5m 02s    │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  ~/.cockpit/cockpit.sqlite   (shared by proxy + dashboard)  │
└─────────────────────────────────────────────────────────────┘
```

Two processes run simultaneously:
- The proxy — intercepts and records traffic.
- The dashboard — polls the database and renders the table.

The database is the only coupling between them. No HTTP between them; no message queue; no shared process.

---

## 3. Repository Structure

Files marked **[exists]** are currently implemented. Files marked **[to create]** need to be built for the proxy-based MVP.

```
CockpitCopilot/
│
├── cockpit_copilot/                    [exists]  Python package (MCP system — kept as-is)
│   ├── __init__.py                     [exists]
│   ├── config.py                       [exists]  Reads COCKPIT_DB and COCKPIT_STALE_AFTER
│   ├── server.py                       [exists]  FastMCP server — 6 MCP tools
│   ├── setup.py                        [exists]  Workspace bootstrapper
│   ├── db/
│   │   ├── database.py                 [exists]  SQLite init, schema, get_connection()
│   │   └── models.py                   [exists]  Pydantic models: AgentSession, SessionEvent
│   ├── services/
│   │   └── session_service.py          [exists]  All MCP session state transitions
│   └── dashboard/
│       └── app.py                      [exists]  Textual TUI — polls SQLite every second
│
├── cockpit_copilot/proxy/              [to create]  New sub-package for the proxy
│   ├── __init__.py                     [to create]
│   ├── proxy.py                        [to create]  HTTP proxy entry point — intercepts Claude Code
│   ├── session.py                      [to create]  Session inference: title, status, phase, duration
│   └── dashboard.py                    [to create]  Simplified Textual dashboard — 4 columns only
│
├── tests/
│   ├── test_session_service.py         [exists]
│   └── test_tools.py                   [exists]
│
├── docs/
│   ├── architecture.md                 [exists]
│   ├── reference.md                    [exists]
│   └── tech-stack.md                   [exists]
│
├── .vscode/mcp.json                    [exists]
├── .github/copilot-instructions.md     [exists]
├── .cockpit/cockpit.sqlite             [exists]  Shared SQLite DB (proxy writes; dashboard reads)
├── pyproject.toml                      [to update]  Add proxy and proxy-dashboard entry points
└── TECHNICAL_DOCUMENTATION.md         [this file]
```

The proxy writes sessions into the **same SQLite database** (`~/.cockpit/cockpit.sqlite` by default) that the existing dashboard already reads. This means the existing Textual dashboard can be adapted with minimal changes, or a new simplified dashboard can be created alongside it.

---

## 4. The Proxy

### 4.1 Entry Point

The proxy is an async HTTP server built with Python's `http.server` module or `aiohttp`. It listens on `localhost:8080` (configurable via `PROXY_PORT` env var).

On startup it:
1. Ensures the SQLite database exists (calls the existing `init_db()`).
2. Reads developer identity: runs `git config user.email`; falls back to `socket.gethostname()` if git is unavailable or not configured.
3. Begins listening.

The only path the proxy handles is `POST /v1/messages` — the Anthropic messages endpoint. Any other path returns HTTP 502 immediately. This keeps the MVP focused on Claude Code and avoids accidental interception of unrelated traffic.

### 4.2 Request Handling

1. **Buffer the body** — read the full request body into memory before doing anything else. Anthropic requests are typically 10–200 KB; full buffering is safe and simplifies all downstream processing.

2. **Parse as JSON** — decode as UTF-8 and `json.loads`. If parsing fails, forward the raw body to the upstream without any telemetry extraction.

3. **Extract fields** — pull the fields listed in §4.4 from the parsed body and headers.

4. **Get or create session** — call the session inference engine (§5) synchronously. This either returns an existing `session_id` or creates a new session row in SQLite.

5. **Forward to upstream** — send an HTTPS request to `https://api.anthropic.com/v1/messages` with:
   - All original headers preserved verbatim.
   - `Host` header replaced with `api.anthropic.com`.
   - Original body buffer forwarded byte-for-byte.
   - The `Authorization` header (API key) passed through untouched and **never logged**.

### 4.3 Streaming Response Handling

The Anthropic API returns Server-Sent Events (SSE). The proxy handles streaming as follows:

1. As soon as the upstream response headers arrive, they are written to the Claude Code socket immediately (`res.write_head(status, headers)`).

2. For every SSE chunk received from upstream:
   - Write the chunk to the Claude Code socket immediately (zero buffering — this is the critical path; adding delay here would break the user experience).
   - Append the raw chunk string to an in-memory list (`raw_lines`).

3. Watch each chunk for the stream-end signal. In Anthropic's format this is the event `{"type": "message_stop"}` or the line `data: [DONE]`. Either signals stream completion.

4. On stream end, perform all post-processing **after** the last chunk has been forwarded:
   - Parse `raw_lines` to reconstruct the full response.
   - Extract token counts from the `message_delta` usage field.
   - Infer phase and status (§5).
   - Update the session row in SQLite.

### 4.4 Fields Extracted

Only the fields needed for the four MVP metrics are extracted. Nothing else is stored.

**From request headers**

| Field | Header | Notes |
|---|---|---|
| `has_auth_header` | `Authorization` | Boolean. The key value is **never stored or logged**. |

**From request body**

| Field | JSON path | Used for |
|---|---|---|
| `model` | `.model` | Stored on session for display; helps the user know which Claude model is running |
| `messages` | `.messages` | Source for title, phase, and status inference |
| `first_user_message` | First `.messages[]` where `role == "user"` | Session title (§5.2) |
| `last_message_role` | `.messages[-1].role` | Phase inference (§5.4) |
| `tool_results_in_history` | Messages where `role == "user"` and content contains `tool_use_id` | Phase inference — tells us what tool the agent just ran |
| `available_tools` | `.tools[].name` | Phase inference — tells us what tools the agent has access to |

**From the reconstructed response**

| Field | Source | Used for |
|---|---|---|
| `finish_reason` | `message_delta.delta.stop_reason` | Status and phase inference (§5.3, §5.4) |
| `response_text` | Concatenated `text_delta` events | Status inference (§5.3 — content-based waiting signal) |
| `response_tool_calls` | `tool_use` content blocks in response | Phase inference (§5.4) |

### 4.5 Anthropic SSE Parsing

Claude Code always uses streaming. Anthropic's SSE format sends typed event objects. The proxy processes these line by line:

```
data: {"type": "message_start", "message": {"usage": {"input_tokens": 2048}}}
data: {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}
data: {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hello"}}
data: {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": " world"}}
data: {"type": "content_block_stop", "index": 0}
data: {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 42}}
data: {"type": "message_stop"}
```

**Text extraction**: accumulate `data.delta.text` from every `content_block_delta` event where `delta.type == "text_delta"`. Concatenate in order.

**Tool call extraction**: look for `content_block_start` events where `content_block.type == "tool_use"`. Each such event has a `name` field with the tool name. Accumulate these into `response_tool_calls`.

**Finish reason extraction**: read `data.delta.stop_reason` from the `message_delta` event. Values are `"end_turn"` (model finished responding), `"tool_use"` (model wants to call a tool), or `"max_tokens"` (context limit hit).

**Stream end detection**: the `message_stop` event marks the end of the stream.

---

## 5. Session State — The Four Metrics

### 5.1 Session Identity

Each Claude Code task maps to one session. Sessions are identified by a hash derived from:

```
session_id = sha256(first_user_message + developer_identity + time_window)[0:8]
```

Where `time_window = floor(unix_timestamp_ms / 300_000)` — a 5-minute bucket. Requests from the same developer with the same opening message within the same 5-minute window are grouped into one session.

A new session is created in SQLite when the derived `session_id` does not exist. Subsequent requests update the existing row.

### 5.2 Metric 1 — Title

**Goal**: show the same task description the developer sees in the Claude Code UI.

**How Claude Code titles sessions**: Claude Code displays the initial user prompt as the session label in its own interface. This text comes from the first user-role message the developer typed before any tool interactions began.

**How the proxy extracts the title**: from the first API request in a session, read the first element of the `messages` array where `role == "user"` and the content is a plain string (not a tool result). This is exactly the text the developer typed.

**Cleaning rules** (applied in order):
1. Remove triple-backtick blocks — replace ` ```...``` ` with `[code]` so code snippets don't dominate the title.
2. Remove file content injection lines — drop lines beginning with `"Here is the content of"` (Claude Code sometimes prepends file contents to the first message).
3. Collapse internal whitespace to single spaces and trim.
4. Truncate to 60 characters, appending `…` if truncated.

The resulting string closely matches what Claude Code shows as the session label. The difference is only truncation style — Claude Code may truncate at a different length.

### 5.3 Metric 2 — Status

The MVP exposes two status values: **RUNNING** and **WAITING**.

**RUNNING** is definitive. A session is `RUNNING` whenever a request is currently in-flight — i.e., the proxy has received the request from Claude Code but has not yet forwarded the final `message_stop` chunk. No inference needed; the proxy knows this state exactly.

**WAITING** requires inference. Once a response stream ends, the proxy cannot directly observe whether Claude Code is:
- About to send another request immediately (tool result coming in ~100ms)
- Waiting for the user to type a response in the terminal (could be minutes)
- Done with the task

The practical solution uses a two-signal approach:

**Signal 1 — finish_reason (structural)**

| `finish_reason` | Inference |
|---|---|
| `"tool_use"` | Claude Code will almost certainly make another request within seconds (it got a tool to call). Show `RUNNING` briefly, then transition to `WAITING` if no new request arrives within 10 seconds (the user may have been prompted for confirmation). |
| `"end_turn"` | The model finished its turn. No tool call is pending. Claude Code is now waiting for the user to type the next message. Show `WAITING`. |
| `"max_tokens"` | Context limit hit. Show `WAITING`. |

**Signal 2 — response text content (probabilistic, optional)**

When `finish_reason == "end_turn"`, scan the last 200 characters of `response_text` for patterns that indicate the model explicitly asked for user input:

```python
import re
WAITING_PATTERNS = re.compile(
    r"(do you want|should i|shall i|would you like|please confirm"
    r"|let me know|what would you like|how would you like|\?$)",
    re.IGNORECASE
)
```

If a pattern matches, the `WAITING` status is annotated with `waiting_for_input: true`, which the dashboard can highlight differently from a session that simply finished its turn and is idle.

**Practical thresholds for the MVP**:

| Elapsed since last response | Displayed status |
|---|---|
| Request in flight | `RUNNING` |
| 0 – 10 s after `end_turn` | `WAITING` |
| 10 s – 5 min after `end_turn` | `WAITING` |
| > 5 min after any response | `IDLE` (session considered complete; shown in muted color) |

**Honest limitation**: the distinction between "Claude Code is between two tool calls" and "Claude Code is waiting for the developer to type" is inherently time-based. There is no definitive API signal for "developer input required." The content-based heuristic improves confidence but is not 100% reliable.

### 5.4 Metric 3 — Agent Phase

Phase describes what Claude Code was doing in its most recent response. It is derived from the response, not from the request.

| Phase | Condition |
|---|---|
| `thinking` | Request is currently in-flight (streaming not yet complete) |
| `reading` | `finish_reason == "tool_use"` AND at least one tool in `response_tool_calls` has name matching `read_file`, `list_directory`, `search_files`, or `grep` |
| `writing` | `finish_reason == "tool_use"` AND at least one tool name matches `write_file`, `edit_file`, `create_file`, `str_replace_editor` |
| `running commands` | `finish_reason == "tool_use"` AND at least one tool name matches `bash`, `run_command`, `execute`, `terminal` |
| `responding` | `finish_reason == "end_turn"` (model produced a text response with no tool call) |
| `unknown` | None of the above conditions match |

Tool name matching is case-insensitive substring match. Claude Code's tool names are consistent across versions but may change; the pattern list should be maintained as a configurable constant.

The phase is updated after each completed response. Between the end of one response and the start of the next request, the phase stays at whatever it was for the last completed response.

### 5.5 Metric 4 — Duration

Duration is the wall-clock time from when the proxy first saw a request for this session to the current moment.

```python
duration_seconds = (datetime.now(timezone.utc) - session.started_at).total_seconds()
```

**Formatting rules**:

| Duration | Display |
|---|---|
| 0 – 59 s | `42s` |
| 1 m – 59 m | `3m 14s` |
| 1 h + | `1h 12m` |

Duration is a live counter — the dashboard recomputes and re-renders it every second without reading from the database on each tick. The `started_at` timestamp is read once from SQLite and then held in memory by the dashboard process.

---

## 6. Storage

### 6.1 Database Location

The proxy writes to the same SQLite file the existing Textual dashboard already reads:

```
~/.cockpit/cockpit.sqlite
```

This path is controlled by the `COCKPIT_DB` environment variable (already implemented in `cockpit_copilot/config.py`). Setting the same env var for both the proxy and the dashboard keeps them synchronized.

### 6.2 Schema Reuse

The proxy reuses the existing `sessions` and `session_events` tables from `cockpit_copilot/db/database.py`. No schema migration needed.

The proxy writes to `sessions` using the following subset of columns:

| Column | Value written by proxy |
|---|---|
| `id` | The 8-character session hash (§5.1) |
| `title` | Cleaned first user message (§5.2) |
| `status` | `"RUNNING"` or `"WAITING_INPUT"` |
| `phase` | One of the Phase values in §5.4 |
| `started_at` | Timestamp of first request for this session |
| `updated_at` | Timestamp of most recent completed response |
| `last_activity_at` | Same as `updated_at` |
| `model` | Model ID from request body |

Columns the proxy does not touch: `workspace`, `branch`, `files_touched_count`, `files_touched_json`, `summary`, `error`, `finished_at`, `failed_at`, `archived_at`. These remain `NULL` for proxy-tracked sessions unless the MCP server also writes to the same session (future consideration).

### 6.3 Write Timing

The proxy performs one SQLite upsert per completed request. The upsert happens in the `on_stream_end` handler, after the last chunk has been forwarded to Claude Code.

The `status` and `phase` written to the database reflect the state after the response — i.e., what the session looks like at rest between requests. During an in-flight request, the database still shows the previous state; the dashboard overlays a `RUNNING` indicator based on a heartbeat row written at request start and cleared at request end (see §6.4).

### 6.4 In-Flight Indicator

To distinguish "request in flight" from "session is between requests," the proxy writes a lightweight marker:

- On request start: set `status = "RUNNING"` in the sessions row and write a `HEARTBEAT` event to `session_events`.
- On request end: update `status` to the inferred post-response status (`"RUNNING"` if another tool call is expected, `"WAITING_INPUT"` if `finish_reason == "end_turn"`).

If the proxy crashes mid-stream, the `status` column will be left as `"RUNNING"`. The dashboard detects stale `RUNNING` sessions using `last_activity_at`: if a session has `status == "RUNNING"` but `last_activity_at` was more than 60 seconds ago, it is displayed with a `(stale)` annotation.

---

## 7. The Dashboard

### 7.1 Implementation

The MVP dashboard is a stripped-down version of the existing `cockpit_copilot/dashboard/app.py` (Textual TUI). It reads from the same SQLite database. The only changes from the existing dashboard are:

- Columns reduced to exactly four: **TITLE**, **STATUS**, **PHASE**, **DURATION**.
- Model column removed.
- Status filter cycle simplified to: ALL → RUNNING → WAITING → IDLE.
- Auto-archive removed from keyboard shortcuts (MVP: sessions stay visible until the developer closes them).

### 7.2 Layout

```
┌──────────────────────────────────────────────────────────────────────┐
│  COCKPIT COPILOT                                        HH:MM:SS     │
├──────────────┬───────────────┬─────────────┬────────────────────────┤
│  ● RUNNING   │  ⧗ WAITING   │  ○ IDLE     │  X TOTAL               │
├──────────────┴───────────────┴─────────────┴────────────────────────┤
│  TITLE                        STATUS      PHASE         DURATION     │
│  Fix login redirect bug       ● Running   Writing       2m 14s       │
│  Add unit tests for auth      ⧗ Waiting   Responding    5m 02s       │
│  Refactor database layer      ○ Idle      —             28m 11s      │
├──────────────────────────────────────────────────────────────────────┤
│  ↑/↓ Navigate   r Refresh   f Filter   q Quit                        │
└──────────────────────────────────────────────────────────────────────┘
```

### 7.3 Status Display

| Status | Icon | Color | Label |
|---|---|---|---|
| `RUNNING` | `●` | Cyan | `Running` |
| `WAITING_INPUT` | `⧗` | Amber | `Waiting` |
| `IDLE` | `○` | Gray | `Idle` |
| `RUNNING (stale)` | `●` | Dim cyan | `Running (stale)` |

A session with `status == "RUNNING"` and `last_activity_at` more than 60 seconds ago is shown as `Running (stale)` — it means the proxy may have crashed or Claude Code closed without completing a response.

### 7.4 Refresh Behavior

The dashboard polls SQLite every 1 second, identical to the existing implementation. The `started_at` timestamp for each session is held in memory after the first read; the duration counter is recomputed client-side on every screen tick without re-reading from disk.

### 7.5 Keyboard Shortcuts

| Key | Action |
|---|---|
| `↑` / `↓` | Navigate rows |
| `r` | Force refresh from database |
| `f` | Cycle filter: ALL → RUNNING → WAITING → IDLE → ALL |
| `q` | Quit |

---

## 8. Developer Setup

### 8.1 Install

From the repository root:

```bash
pip install -e .
# or
uv pip install -e .
```

### 8.2 Start the Proxy

```bash
python -m cockpit_copilot.proxy.proxy
# or, after pyproject.toml is updated:
cockpit-proxy
```

The proxy prints the port it is listening on and the developer identity it resolved.

### 8.3 Configure Claude Code to Use the Proxy

Add this line to `~/.zshrc` or `~/.bashrc`:

```bash
export ANTHROPIC_BASE_URL=http://localhost:8080
```

Reload the shell:

```bash
source ~/.zshrc
```

All new Claude Code sessions in terminals opened after this point will route through the proxy automatically.

### 8.4 Open the Dashboard

```bash
python -m cockpit_copilot.proxy.dashboard
# or:
cockpit-proxy-dashboard
```

### 8.5 Verify It Is Working

Start a Claude Code task in any terminal. Within a few seconds, a row should appear in the dashboard showing the task title and `● Running`. If the row does not appear:

1. Check that `ANTHROPIC_BASE_URL` is set: `echo $ANTHROPIC_BASE_URL`
2. Check that the proxy is running: `curl http://localhost:8080/health` should return `{"ok": true}`.
3. Check the proxy logs for errors.

---

## 9. What Cannot Be Observed

### 9.1 Whether the User Actually Typed Anything

The proxy observes API calls. It cannot observe the Claude Code terminal. When `finish_reason == "end_turn"` and no new request has arrived, the proxy infers that Claude Code is waiting — but it cannot tell whether the developer is actively composing a response, stepped away, or abandoned the session. The status `WAITING` covers all three cases.

### 9.2 Whether Claude Code Asked for Tool Permission

Claude Code has a configuration for requiring user confirmation before running bash commands. When confirmation is required, Claude Code pauses after producing a `tool_use` response — no new API request is made until the user types `y` or `n` in the terminal. From the proxy's perspective, this pause looks identical to any other pause after a `tool_use` response. The proxy cannot distinguish "user confirmed and Claude is about to call the tool" from "user has not yet responded."

This is one case where the content-based waiting signal helps: if the response text immediately before the pause reads "I will run the following command — do you approve?", the pattern match increases confidence that the session is waiting for explicit user input.

### 9.3 Sessions Started Before the Proxy Was Running

The proxy only observes traffic that flows through it. If Claude Code was already running when the proxy started — or if `ANTHROPIC_BASE_URL` was not set when that terminal was opened — the session is invisible. It will not appear retroactively.

### 9.4 Sessions Where Claude Code Crashed Before the First Response

If Claude Code crashes or is killed after sending a request but before the first response chunk arrives, the upstream connection is torn down. The proxy receives an error on the upstream socket, writes nothing to the database, and the session never appears in the dashboard.

### 9.5 Internal Claude Code State

The proxy sees only what crosses the API boundary: the messages array, the model, and the response. It does not see:

- Which file is open in the editor when the agent was invoked.
- Whether the developer accepted or rejected a code suggestion.
- The contents of Claude Code's working memory or system configuration.
- Any Claude Code UI state.

---

*End of MVP technical documentation.*
