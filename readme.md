# Cockpit Copilot

**Version:** 0.1  
**Target environment:** Visual Studio Code + GitHub Copilot Agent Mode  
**Product goal:** Reduce cognitive overload when developers run multiple AI coding agent sessions in parallel.

---

## 1. Product Summary

Cockpit Copilot is a terminal-style dashboard for monitoring AI coding agent sessions launched through GitHub Copilot in VS Code.

The MVP does **not** replace GitHub Copilot, does **not** build a custom coding agent, and does **not** attempt to read Copilot’s private internal state.

Instead, Cockpit Copilot provides an **MCP server** that GitHub Copilot Agent can call during its normal workflow. The agent reports lifecycle events such as:

- session started
- current task title
- current phase
- status updates
- waiting for user input
- completion
- failure
- archive state

These events are persisted locally and displayed in a lightweight terminal dashboard inside VS Code.

The core idea:

```text
User prompts GitHub Copilot normally
        ↓
Copilot Agent sees persistent instructions + Cockpit Copilot MCP tools
        ↓
Copilot calls Cockpit Copilot MCP tools during the task
        ↓
Cockpit Copilot stores session state/events
        ↓
VS Code dashboard renders all sessions
```

---

## 2. Why MCP?

### 2.1 Problem

We want to monitor Copilot agent sessions, but GitHub Copilot does not expose a stable public API that gives us full access to:

- all active native Copilot conversations
- internal prompt history
- model context saturation
- token usage
- internal agent state
- reasoning steps
- native session lifecycle events

Trying to scrape or reverse-engineer Copilot internals would be fragile, unsupported, and risky.

### 2.2 MCP-based Solution

MCP gives us a standard way to expose tools to Copilot Agent Mode. Instead of reading Copilot’s private state, we provide external tools that the agent can voluntarily call.

Cockpit Copilot becomes an **agent observability endpoint**.

```text
Instead of:
Dashboard ← reads hidden Copilot internals

We do:
Copilot Agent → calls MCP tools → Dashboard
```

### 2.3 Advantages of MCP

| Benefit | Why it matters |
|---|---|
| Official extension path | MCP is supported by VS Code/Copilot as a way to connect agents to external tools. |
| Agent-native | Copilot Agent can call MCP tools as part of its workflow. |
| Model/vendor agnostic | Later, the same MCP server can be used by Claude Code, Cursor, Codex, local agents, etc. |
| No private API dependency | We avoid relying on unstable Copilot internals. |
| Easy MVP | Tool calls map naturally to session lifecycle events. |
| Future-proof | MCP can support tools, resources, prompts, and richer integrations later. |

### 2.4 Key Limitation

MCP does **not** force the agent to call tools. The agent must be instructed to use Cockpit Copilot tools.

Therefore the MVP relies on:

1. user-configured Cockpit Copilot MCP server;
2. persistent Copilot instructions;
3. clear tool descriptions;
4. optional VS Code extension setup automation;
5. heartbeat/staleness detection as a fallback.

---

## 3. MVP Scope

### 3.1 In Scope

The MVP tracks and displays:

- all sessions reported to the Cockpit Copilot MCP server;
- small task title for each session;
- status:
  - `RUNNING`
  - `FINISHED`
  - `WAITING_INPUT`
  - `FAILED`
  - `ARCHIVED`
- runtime duration;
- current phase;
- last activity timestamp;
- LLM model in use, when available;
- files touched count, when reported by the agent or inferred by the extension;
- selected session details.

### 3.2 Out of Scope

The MVP does **not** include:

- custom Copilot replacement;
- token-level telemetry;
- exact context-window saturation;
- hidden Copilot prompt extraction;
- detailed reasoning capture;
- full trace replay;
- cost analytics;
- multi-user cloud sync;
- enterprise admin dashboard;
- automatic interception of every Copilot session without instructions/tool usage.

---

## 4. Technical Architecture

```text
┌─────────────────────────────────────────────────────────────┐
│ VS Code                                                     │
│                                                             │
│  ┌─────────────────────┐       ┌─────────────────────────┐  │
│  │ GitHub Copilot Agent│       │ Cockpit Copilot         │  │
│  │                     │       │ Textual TUI Dashboard   │  │
│  └─────────┬───────────┘       └───────────▲─────────────┘  │
│            │ MCP tool calls                │ reads SQLite    │
│            ▼                               │                 │
│  ┌─────────────────────────────────────────┴─────────────┐  │
│  │ Cockpit Copilot MCP Server (Python / stdio)            │  │
│  │ - start_session                                        │  │
│  │ - update_session                                       │  │
│  │ - heartbeat                                            │  │
│  │ - complete_session                                     │  │
│  │ - fail_session                                         │  │
│  │ - archive_session                                      │  │
│  └───────────────────────┬───────────────────────────────┘  │
│                          │ SQLite reads/writes               │
└──────────────────────────┼──────────────────────────────────┘
                           ▼
             ┌────────────────────────────┐
             │ cockpit.sqlite             │
             │ sessions table             │
             │ session_events table       │
             └────────────────────────────┘
```

---

## 5. Core Flow

### 5.1 Setup Flow

The user installs the VS Code extension and configures the MCP server.

The extension can help create or validate:

```text
.vscode/mcp.json
.github/copilot-instructions.md
```

The user’s Copilot Agent Mode now has access to Cockpit Copilot tools.

### 5.2 Normal User Flow

The user prompts Copilot normally:

```text
Refactor the authentication middleware and update the tests.
```

The user does **not** need to type `@mission`, `#mission_control`, or any special prefix.

Copilot receives the user prompt plus persistent repository instructions.

The instructions say:

```text
For every agent-mode coding task, use the Cockpit Copilot MCP server.
Before editing files, call start_session.
During the task, call update_session when phase or status changes.
If user input is required, call update_session with status WAITING_INPUT.
When finished, call complete_session.
If blocked or failed, call fail_session.
```

Copilot then calls the MCP tools during execution.

### 5.3 Dashboard Update Flow

Each MCP tool call writes to the local SQLite database.

The Textual TUI dashboard (`cockpit-dashboard`) runs as a separate process and polls the same SQLite file every 1 second, rerendering the session table automatically.

---

## 6. How the Agent Knows to Call Our MCP Server

The agent knows through **three layers**.

### Layer 1 — MCP Tool Availability

The MCP server exposes tools with clear names and descriptions:

```text
start_session
update_session
heartbeat
complete_session
fail_session
archive_session
```

Tool descriptions are explicit so the agent chooses the right tool based on prompt context and tool name.

### Layer 2 — Persistent Copilot Instructions

The repo contains `.github/copilot-instructions.md`.

This file is automatically included in Copilot Chat context for the workspace.

It instructs Copilot to use Cockpit Copilot for agent-mode tasks. The `cockpit-setup` CLI writes this file automatically on first run.

### Layer 3 — First-Time Setup

Run `cockpit-setup` once in the project root:

```bash
cockpit-setup
```

This writes:

1. `.vscode/mcp.json` — VS Code launches the Python MCP server automatically;
2. `.github/copilot-instructions.md` — Copilot Agent sees the tracking instructions.

After first-time setup, the server re-runs `setup_workspace()` on every startup (idempotent), keeping `copilot-instructions.md` in sync.

---

## 7. Proposed Workspace Files

### 7.1 `.vscode/mcp.json`

Generated automatically by `cockpit-setup`:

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

### 7.2 `.github/copilot-instructions.md`

Appended automatically by `cockpit-setup`:

```md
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
```

---

## 8. Session Lifecycle

### 8.1 State Machine

```text
RUNNING
  ↓          ↘
WAITING_INPUT  FAILED
  ↓             ↓
RUNNING       ARCHIVED
  ↓
FINISHED
  ↓
ARCHIVED
```

### 8.2 Status Definitions

| Status | Meaning |
|---|---|
| `RUNNING` | Agent is actively working or expected to continue. |
| `WAITING_INPUT` | Agent needs user input, approval, credentials, clarification, or manual action. |
| `FINISHED` | Agent completed the task successfully. |
| `FAILED` | Agent could not complete the task or hit a blocking error. |
| `ARCHIVED` | Session is hidden from active view but still stored. |

### 8.3 Phase Definitions

| Phase | Meaning |
|---|---|
| `STARTING` | Session has been registered; agent is initialising. |
| `PLANNING` | Agent is understanding the task and preparing steps. |
| `READING_CONTEXT` | Agent is reading files, docs, errors, or project state. |
| `EDITING_FILES` | Agent is modifying source files. |
| `RUNNING_COMMANDS` | Agent is executing commands other than tests. |
| `RUNNING_TESTS` | Agent is running tests, linters, builds, or validation. |
| `WAITING_INPUT` | Agent needs the user. |
| `COMPLETED` | Work is complete. |

---

## 9. MVP Metrics

### 9.1 Required Metrics

| Metric | Source | Notes |
|---|---|---|
| Session ID | MCP server | Generated by `start_session`. |
| Title | Agent-reported | Short task title. |
| Status | Agent-reported | Updated by lifecycle tools. |
| Phase | Agent-reported | More granular than status. |
| Runtime | Server-computed | `now - started_at`. |
| Last activity | Server-computed | Last event timestamp. |
| Model | Agent-reported when available | Not always reliable or available. |
| Files touched | Agent-reported or extension-inferred | Optional for MVP but high-value. |

### 9.2 Recommended Sorting

Default sort:

```text
1. WAITING_INPUT
2. FAILED
3. RUNNING by runtime descending
4. FINISHED by finished_at descending
5. ARCHIVED hidden by default
```

Reason:

The dashboard should answer:

```text
Where does the developer need to pay attention first?
```

not:

```text
Which session was created first?
```

### 9.3 Staleness Detection

If a session is `RUNNING` but no heartbeat/update was received for a threshold:

```text
last_activity > 10 minutes
```

Mark it visually as:

```text
STALE
```

or:

```text
RUNNING · no activity 10m
```

This avoids relying 100% on the agent to honestly report failure.

---

## 10. MCP Tool Specification

### 10.1 `start_session`

Creates a new tracked session.

Input:

```ts
{
  title: string;
  initial_phase?: Phase;
  model?: string;
  workspace?: string;
  branch?: string;
}
```

Output:

```ts
{
  session_id: string;
  status: "RUNNING";
  started_at: string;
}
```

Server behavior:

- generate `session_id`;
- set status to `RUNNING`;
- set phase to `initial_phase || STARTING`;
- store first event;
- return `session_id`.

---

### 10.2 `update_session`

Updates status, phase, and visible message.

Input:

```ts
{
  session_id: string;
  status?: "RUNNING" | "WAITING_INPUT" | "FAILED" | "FINISHED";
  phase?: Phase;
  message?: string;
  files_touched?: string[];
  model?: string;
}
```

Output:

```ts
{
  ok: true;
}
```

Server behavior:

- validate session exists;
- append event;
- update current snapshot;
- update `last_activity_at`.

---

### 10.3 `heartbeat`

Keeps a session alive during long work.

Input:

```ts
{
  session_id: string;
  message?: string;
}
```

Output:

```ts
{
  ok: true;
  last_activity_at: string;
}
```

Server behavior:

- append heartbeat event;
- update `last_activity_at`;
- do not change title/status unless provided.

---

### 10.4 `complete_session`

Marks a session successful.

Input:

```ts
{
  session_id: string;
  summary?: string;
  files_touched?: string[];
}
```

Output:

```ts
{
  ok: true;
  status: "FINISHED";
}
```

Server behavior:

- set status to `FINISHED`;
- set phase to `COMPLETED`;
- set `finished_at`;
- append completion event.

---

### 10.5 `fail_session`

Marks a session failed.

Input:

```ts
{
  session_id: string;
  error: string;
  recoverable?: boolean;
}
```

Output:

```ts
{
  ok: true;
  status: "FAILED";
}
```

Server behavior:

- set status to `FAILED`;
- leave phase unchanged;
- store error;
- append failure event.

---

### 10.6 `archive_session`

Archives a completed/failed/stale session.

Input:

```ts
{
  session_id: string;
  reason?: string;
}
```

Output:

```ts
{
  ok: true;
  status: "ARCHIVED";
  archived_at: string;
}
```

Server behavior:

- set status to `ARCHIVED`;
- remove from active default view;
- keep history.

---

## 11. Data Model

### 11.1 Session Snapshot

```ts
type AgentSession = {
  id: string;

  title: string;
  status: "RUNNING" | "WAITING_INPUT" | "FINISHED" | "FAILED" | "ARCHIVED";
  phase:
    | "STARTING"
    | "PLANNING"
    | "READING_CONTEXT"
    | "EDITING_FILES"
    | "RUNNING_COMMANDS"
    | "RUNNING_TESTS"
    | "WAITING_INPUT"
    | "COMPLETED";

  startedAt: string;
  updatedAt: string;
  lastActivityAt: string;
  finishedAt?: string;
  failedAt?: string;
  archivedAt?: string;

  runtimeSeconds: number;

  model?: string;
  workspace?: string;
  branch?: string;

  filesTouchedCount?: number;
  filesTouched?: string[];

  lastMessage?: string;
  summary?: string;
  error?: string;
};
```

### 11.2 Event Log

```ts
type AgentSessionEvent = {
  id: string;
  sessionId: string;
  timestamp: string;

  type:
    | "SESSION_STARTED"
    | "STATUS_UPDATED"
    | "PHASE_CHANGED"
    | "HEARTBEAT"
    | "SESSION_COMPLETED"
    | "SESSION_FAILED"
    | "SESSION_ARCHIVED";

  status?: string;
  phase?: string;
  message?: string;
  payload?: Record<string, unknown>;
};
```

### 11.3 SQLite Tables

```sql
CREATE TABLE sessions (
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

CREATE TABLE session_events (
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
```

---

## 12. Dashboard UI Specification

### 12.1 UI Style

The dashboard should feel like:

- `k9s`
- `lazygit`
- `htop`
- a calm Kubernetes terminal dashboard

It should **not** feel like:

- Datadog
- Grafana
- a noisy SaaS analytics page
- a glowing cyberpunk dashboard

### 12.2 Design Principle

The UI exists to reduce cognitive overload.

The developer should answer in less than one second:

```text
Which agents are running?
Which ones need me?
Which ones are suspiciously long?
Which ones are done?
```

### 12.3 Main Screen

```text
COCKPIT COPILOT — AI AGENT SESSIONS

5 running | 2 waiting | 1 failed | 12 archived

STATUS     TASK                                PHASE            RUNTIME   LAST       MODEL              FILES
RUNNING    Refactor auth middleware            running tests    18m42s    12s ago    Claude Sonnet      6
RUNNING    Optimize SQL queries                 editing files    32m11s    8s ago     GPT-4o             12
WAITING    Add unit tests for payment svc        waiting input    42m07s    3m ago     Claude Sonnet      8
RUNNING    Migrate PostgreSQL 15                 executing        55m23s    15s ago    GPT-4o             15
FAILED     Update logging infra                  test failed      09m31s    20s ago    Claude Haiku       2
FINISHED   Fix CI pipeline issues                completed        12m09s    1h ago     GPT-4o             5
```

### 12.4 Right Inspector

When the user selects a row:

```text
Selected: Refactor auth middleware
Status: RUNNING
Phase: RUNNING_TESTS
Runtime: 18m42s
Last activity: 12s ago
Model: Claude Sonnet
Branch: feature/auth-refactor
Files changed: 6
Last event: Running npm test
```

### 12.5 Keyboard Navigation

Recommended shortcuts:

| Key | Action |
|---|---|
| `↑ / ↓` | Navigate sessions |
| `Enter` | Open details |
| `r` | Refresh |
| `s` | Sort by runtime |
| `f` | Filter by status |
| `/` | Search |
| `a` | Archive selected |
| `q` | Close dashboard |

---

## 13. Visual Design Rules

Use human-vision-friendly design:

- dark background, but not pure black;
- muted low-saturation colors;
- no neon glow;
- no heavy gradients;
- no large cards in MVP;
- monospaced typography;
- strong alignment;
- subtle separators;
- status encoded by both color and text/symbol;
- waiting/failed states should be visually discoverable but not stressful;
- runtime should be easy to scan;
- details should be progressively disclosed.

Recommended color semantics:

| Status | Visual |
|---|---|
| `RUNNING` | muted blue/green dot |
| `WAITING_INPUT` | soft amber |
| `FAILED` | soft red |
| `FINISHED` | muted green |
| `ARCHIVED` | gray |

---

## 14. Reliability Strategy

Because tool usage is instruction-based, reliability must be designed.

### 14.1 Good Tool Names

Prefer:

```text
mission_control.start_session
mission_control.update_session
mission_control.complete_session
```

Avoid vague names like:

```text
log
track
send
```

### 14.2 Good Tool Descriptions

Each tool must explain when to use it.

Example:

```text
Call this before making code changes in any Copilot Agent Mode coding task.
```

### 14.3 Idempotency

`start_session` should support an optional `external_task_id` or idempotency key in V2.

For MVP, duplicate sessions can be manually archived.

### 14.4 Heartbeat

Long-running sessions should call:

```text
heartbeat(session_id)
```

every few minutes.

If no heartbeat/update arrives, mark as stale.

### 14.5 Graceful Degradation

If the agent does not call the MCP tool:

- no session appears;
- extension can show:
  - “No reported sessions yet”
  - “Check MCP server config”
  - “Check Copilot instructions”
  - “Try asking Copilot to use Mission Control once”

---

## 15. VS Code Extension Responsibilities

The VS Code extension should handle:

1. Dashboard webview;
2. setup command;
3. validation of MCP config;
4. validation of instruction file;
5. optional creation of `.mission-control/`;
6. local connection to MCP server state;
7. optional file watcher for current workspace;
8. optional git branch detection.

### 15.1 Setup Command

```text
Cockpit Copilot: Setup Workspace
```

Actions:

```text
- create .cockpit/
- create/patch .vscode/mcp.json
- create/patch .github/copilot-instructions.md
- initialize SQLite DB
- open dashboard
```

### 15.2 Dashboard Command

```text
Cockpit Copilot: Open Dashboard
```

Opens terminal-style dashboard inside a VS Code webview.

---

## 16. Backend Implementation Options

### Option A — TypeScript MCP Server

Recommended for VS Code ecosystem alignment.

```text
packages/
  mcp-server/
    src/
      index.ts
      tools/
      db/
      session-service.ts
  vscode-extension/
    src/
      extension.ts
      webview/
```

Pros:

- natural VS Code integration;
- easy npm packaging;
- one language for extension and server.

### Option B — Python MCP Server

Good if faster for prototyping.

Pros:

- simple SQLite handling;
- fast iteration;
- good for internal prototype.

Cons:

- packaging with VS Code extension can be slightly more awkward.

### MVP Recommendation

Use **TypeScript** for both VS Code extension and MCP server.

---

## 17. Proposed Monorepo Structure

```text
mission-control/
  README.md

  packages/
    vscode-extension/
      package.json
      src/
        extension.ts
        setup/
          ensureMcpConfig.ts
          ensureCopilotInstructions.ts
        dashboard/
          DashboardPanel.ts
          webviewHtml.ts

    mcp-server/
      package.json
      src/
        index.ts
        tools/
          startSession.ts
          updateSession.ts
          heartbeat.ts
          completeSession.ts
          failSession.ts
          archiveSession.ts
        db/
          sqlite.ts
          migrations.ts
        services/
          sessionService.ts
        types/
          session.ts

  .github/
    copilot-instructions.example.md

  docs/
    architecture.md
    mcp-tools.md
    dashboard-ui.md
```

---

## 18. Implementation Milestones

### Milestone 1 — Local Session Store

Build:

- SQLite schema;
- session service;
- create/update/list/archive functions;
- CLI script to test session lifecycle.

Success criteria:

```text
npm run dev creates and updates sessions locally.
```

### Milestone 2 — MCP Server

Build MCP tools:

- `start_session`
- `update_session`
- `heartbeat`
- `complete_session`
- `fail_session`
- `archive_session`

Success criteria:

```text
Copilot Agent can see Cockpit Copilot tools and call them.
```

### Milestone 3 — VS Code Dashboard

Build terminal-style dashboard webview.

Success criteria:

```text
Sessions reported through MCP appear in VS Code dashboard.
```

### Milestone 4 — Workspace Setup Automation

Build command:

```text
Cockpit Copilot: Setup Workspace
```

Success criteria:

```text
One command installs/patches MCP config + Copilot instructions.
```

### Milestone 5 — Reliability Polish

Add:

- stale session detection;
- sorting by runtime;
- archive action;
- selected session inspector;
- better empty/error states.

---

## 19. Main Technical Risk

The main technical risk is not the dashboard or the database.

The main risk is:

```text
Will Copilot consistently call our MCP tools without the user explicitly mentioning them?
```

Mitigation:

1. use always-on Copilot instructions;
2. use clear MCP tool names/descriptions;
3. add setup validation;
4. provide an optional prompt file for testing;
5. support manual retry:
   ```text
   Use Cockpit Copilot tracking for this task.
   ```
6. later add a custom agent/profile if needed.

---

## 20. Strategic Positioning

Initial product description:

```text
Cockpit Copilot is a terminal dashboard for AI coding sessions in VS Code.
It helps developers see what each Copilot agent is doing, which sessions need input, and which tasks may be stuck.
```

Avoid early positioning as:

```text
Full AI observability platform
```

Better MVP positioning:

```text
k9s for AI coding agents
```

or:

```text
A calm terminal dashboard for parallel Copilot work.
```

---

## 21. References

Official documentation used to validate the technical direction:

- VS Code — Add and manage MCP servers: https://code.visualstudio.com/docs/copilot/customization/mcp-servers
- VS Code — Use tools with agents: https://code.visualstudio.com/docs/copilot/agents/agent-tools
- VS Code — Use custom instructions: https://code.visualstudio.com/docs/copilot/customization/custom-instructions
- VS Code — Customize AI for your project: https://code.visualstudio.com/docs/copilot/guides/customize-copilot-guide
- GitHub Docs — About Model Context Protocol with Copilot: https://docs.github.com/en/copilot/concepts/context/mcp
- VS Code — Copilot CLI sessions: https://code.visualstudio.com/docs/copilot/agents/copilot-cli
