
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
