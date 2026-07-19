# Tech Stack — Cockpit Copilot

## Q: I know Python but not TypeScript. What do I actually need?

### Short answer

| Phase | What you write | Language |
|---|---|---|
| Phase 1 — MCP server (now) | MCP server + SQLite + terminal dashboard | **Python** |
| Phase 2 — VS Code extension (later) | Thin extension shell | **TypeScript (minimal)** |

The good news: the VS Code extension shell for Phase 2 can be kept very small — maybe 100–200 lines of TypeScript — because all the real logic stays in Python. You do not need to rewrite anything.

---

## Phase 1 — Python MCP Server

Python is a first-class citizen in the MCP ecosystem.

The official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) is maintained by Anthropic and works out of the box with VS Code + GitHub Copilot Agent Mode.

### Core dependencies

| Package | Role |
|---|---|
| `mcp[cli]` | Official MCP Python SDK — exposes tools to Copilot Agent |
| `sqlite3` | Built-in — session state persistence |
| `textual` | Terminal UI framework — the dashboard (think k9s aesthetic) |
| `pydantic` | Data validation for tool inputs/outputs |
| `uvicorn` / `anyio` | Async runtime (used internally by the MCP SDK) |

### Why `mcp` and not `fastmcp`?

`fastmcp` was a community library. As of late 2024, it was merged into the official `mcp` SDK under `mcp.server.fastmcp`. Use `from mcp.server.fastmcp import FastMCP` — this is now the official high-level API.

### How VS Code connects to it

VS Code's MCP support (via `.vscode/mcp.json`) can launch any command as a stdio MCP server:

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

VS Code starts your Python process, communicates over stdio (JSON-RPC), and Copilot Agent sees your tools. No HTTP server needed for the MVP.

---

## Phase 2 — VS Code Extension (later)

VS Code extensions **must** have a TypeScript/JavaScript entry point. This is a hard platform requirement — there is no way around it.

However, this does not mean you need to rewrite your Python code.

### The thin-shell pattern

The TypeScript extension acts only as a launcher and UI container:

```
TypeScript extension (thin shell)
  ├── Launches your Python MCP server as a child process
  ├── Renders a webview panel (HTML/CSS/JS)
  └── Bridges messages between webview and Python via a local HTTP or stdio channel

Python backend (your actual code)
  ├── MCP server (tool handlers)
  ├── SQLite database
  └── Business logic
```

The TypeScript code you would write for this:

1. `extension.ts` — activate/deactivate, launch Python subprocess, register commands (~80 lines)
2. `DashboardPanel.ts` — open a WebviewPanel, load HTML (~60 lines)
3. `webview/index.html` + vanilla JS — polls a local endpoint and renders the table

Total TypeScript: ~300–400 lines of boilerplate-level code. Most of it can be generated or scaffolded with `yo code` (the official VS Code extension generator) and then lightly adapted.

### Do you need to learn TypeScript deeply?

No. The patterns needed are:
- `vscode.window.createWebviewPanel(...)` — copy-paste from VS Code docs
- `cp.spawn('python', [...])` — standard Node.js child process
- `vscode.commands.registerCommand(...)` — copy-paste from docs
- Passing JSON over `postMessage` between webview and extension host

These are all mechanical patterns. You can implement them with minimal TypeScript knowledge and Copilot's help.

---

## Phase 1 Toolchain Summary

```text
Python 3.11+
uv (dependency management — faster than pip, recommended)
mcp[cli]          ← MCP server framework
pydantic          ← input validation
textual           ← terminal dashboard UI
sqlite3           ← built-in, no install needed
```

### Install

```bash
uv init cockpit-copilot
cd cockpit-copilot
uv add "mcp[cli]" pydantic textual
```

Or with pip:

```bash
pip install "mcp[cli]" pydantic textual
```

---

## Why not TypeScript for Phase 1?

The readme spec mentions TypeScript as the recommended option for VS Code ecosystem alignment, and that is a valid long-term argument. But given:

- you are comfortable in Python;
- the MCP Python SDK is first-class;
- the Phase 1 goal is a locally tested MCP server, not a published extension;
- the thin-shell pattern makes Phase 2 feasible without a full rewrite;

**Python is the right choice for Phase 1.** Start fast, validate the concept, then add the thin TypeScript shell later.
