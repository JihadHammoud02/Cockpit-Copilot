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
      "type": "stdio",
      "command": "python3",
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

    # .vscode/mcp.json
    mcp_path = workspace / ".vscode" / "mcp.json"
    if not mcp_path.exists():
        mcp_path.parent.mkdir(parents=True, exist_ok=True)
        mcp_path.write_text(MCP_CONFIG)

    # .github/copilot-instructions.md — append block if not already present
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
