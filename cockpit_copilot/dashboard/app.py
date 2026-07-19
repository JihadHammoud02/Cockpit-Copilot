from __future__ import annotations

from datetime import datetime, timezone

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import DataTable, Input, Static

from cockpit_copilot.config import STALENESS_THRESHOLD_SECONDS
from cockpit_copilot.services.session_service import SessionService

_service = SessionService()

# ── Status config ──────────────────────────────────────────────────────────────

# (symbol, color, table label)
STATUS_CONFIG: dict[str, tuple[str, str, str]] = {
    "RUNNING":       ("●", "#4d9de0", "Running"),
    "WAITING_INPUT": ("⚠", "#e8a838", "Waiting for input"),
    "FINISHED":      ("✓", "#3fb950", "Finished"),
    "FAILED":        ("✗", "#f85149", "Failed"),
    "ARCHIVED":      ("▪", "#6e7681", "Archived"),
}

# Chip symbols used in the status summary bar
CHIP_SYMBOLS: dict[str, str] = {
    "RUNNING":       "●",
    "WAITING_INPUT": "●",
    "FINISHED":      "⊙",
    "FAILED":        "✗",
    "ARCHIVED":      "·",
}

CHIP_LABELS: dict[str, str] = {
    "RUNNING":       "RUNNING",
    "WAITING_INPUT": "WAITING",
    "FINISHED":      "FINISHED",
    "FAILED":        "FAILED",
    "ARCHIVED":      "ARCHIVED",
}

STATUS_ORDER: dict[str, int] = {
    "RUNNING": 0, "WAITING_INPUT": 1, "FINISHED": 2, "FAILED": 3, "ARCHIVED": 4,
}

FILTER_CYCLE: list[str | None] = [
    None, "RUNNING", "WAITING_INPUT", "FINISHED", "FAILED", "ARCHIVED",
]


# ── Helpers ────────────────────────────────────────────────────────────────────

def _parse_dt(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _fmt_runtime(started_at_str: str) -> str:
    try:
        secs = int((datetime.now(timezone.utc) - _parse_dt(started_at_str)).total_seconds())
        h, rem = divmod(abs(secs), 3600)
        m, s = divmod(rem, 60)
        return f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s"
    except Exception:
        return "—"


def _runtime_secs(started_at_str: str) -> int:
    try:
        return int((datetime.now(timezone.utc) - _parse_dt(started_at_str)).total_seconds())
    except Exception:
        return 0


def _is_stale(session: dict) -> bool:
    try:
        elapsed = (
            datetime.now(timezone.utc) - _parse_dt(session["last_activity_at"])
        ).total_seconds()
        return session["status"] == "RUNNING" and elapsed > STALENESS_THRESHOLD_SECONDS
    except Exception:
        return False


def _status_cell(status: str, stale: bool = False) -> Text:
    sym, color, label = STATUS_CONFIG.get(status, ("?", "#c9d1d9", status.title()))
    t = Text(no_wrap=True)
    t.append(f"{sym}  ", style=color)
    t.append(f"{label}{'  (stale)' if stale else ''}", style=color)
    return t


# ── Custom widgets ─────────────────────────────────────────────────────────────

class ClockWidget(Static):
    """Live HH:MM:SS clock rendered in the header."""

    def on_mount(self) -> None:
        self.set_interval(1, self._tick)
        self._tick()

    def _tick(self) -> None:
        t = datetime.now().strftime("%H:%M:%S")
        self.update(Text.assemble(("Time  ", "#6e7681"), (t, "#c9d1d9")))


class StatusChip(Static):
    """One status-count cell in the summary bar."""

    def __init__(self, status: str | None, **kwargs) -> None:
        super().__init__("", **kwargs)
        self._status = status

    def refresh_count(self, sessions: list[dict]) -> None:
        if self._status is None:
            t = Text()
            t.append(str(len(sessions)), style="bold #c9d1d9")
            t.append("  TOTAL SESSIONS", style="#6e7681")
        else:
            count = sum(1 for s in sessions if s["status"] == self._status)
            _, color, _ = STATUS_CONFIG.get(self._status, ("?", "#ffffff", ""))
            sym = CHIP_SYMBOLS.get(self._status, "●")
            label = CHIP_LABELS.get(self._status, self._status)
            t = Text()
            t.append(f"{sym}  ", style=color)
            t.append(str(count), style=f"bold {color}")
            t.append(f"  {label}", style="#6e7681")
        self.update(t)


# ── App ────────────────────────────────────────────────────────────────────────

class CockpitApp(App):
    """Cockpit Copilot — AI Agent Session Dashboard."""

    CSS = """
    Screen {
        background: #0d1117;
        color: #c9d1d9;
    }

    /* ── Header ── */
    #header-outer {
        height: 4;
        background: #161b22;
        border-bottom: solid #21262d;
        padding: 1 2;
    }
    #header-text {
        width: 1fr;
        content-align: left middle;
    }
    ClockWidget {
        width: auto;
        content-align: right middle;
    }

    /* ── Status bar ── */
    #status-bar {
        height: 3;
        background: #161b22;
        border-bottom: solid #21262d;
    }
    StatusChip {
        width: 1fr;
        height: 3;
        content-align: center middle;
        background: #161b22;
        border-right: solid #21262d;
    }
    #chip-total {
        border-right: none;
    }

    /* ── Data table ── */
    DataTable {
        height: 1fr;
        background: #0d1117;
    }
    DataTable > .datatable--header {
        background: #0d1117;
        color: #6e7681;
        text-style: none;
    }
    DataTable > .datatable--header-hover {
        background: #0d1117;
        color: #8b949e;
    }
    DataTable > .datatable--cursor {
        background: #1c2d40;
    }
    DataTable > .datatable--even-row {
        background: #0d1117;
    }
    DataTable > .datatable--odd-row {
        background: #111820;
    }
    DataTable > .datatable--even-row .datatable--cursor {
        background: #1c2d40;
    }
    DataTable > .datatable--odd-row .datatable--cursor {
        background: #1c2d40;
    }

    /* ── Search bar (hidden by default) ── */
    #search-bar {
        height: 3;
        background: #161b22;
        border-top: solid #21262d;
        padding: 0 2;
        align: left middle;
        display: none;
    }
    #search-bar.visible {
        display: block;
    }
    #search-bar Input {
        background: #0d1117;
        border: solid #30363d;
        color: #c9d1d9;
        width: 1fr;
    }

    /* ── Footer ── */
    #footer-bar {
        height: 1;
        background: #161b22;
        border-top: solid #21262d;
        padding: 0 2;
        align: left middle;
    }
    #nav-hints {
        width: 1fr;
        color: #6e7681;
    }
    #help-hint {
        width: auto;
        color: #6e7681;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit", show=False),
        Binding("r", "refresh", "Refresh", show=False),
        Binding("a", "archive_selected", "Archive", show=False),
        Binding("f", "cycle_filter", "Filter", show=False),
        Binding("s", "cycle_sort", "Sort", show=False),
        Binding("slash", "toggle_search", "Search", show=False),
        Binding("escape", "dismiss_overlay", "Dismiss", show=False),
    ]

    _filter_idx: int = 0
    _sort_by_time: bool = False
    _search_query: str = ""
    _sessions: list[dict] = []

    def compose(self) -> ComposeResult:
        # Header
        title_text = Text()
        title_text.append("🚀  MISSION CONTROL\n", style="bold #79c0ff")
        title_text.append("   AI Agent Sessions", style="#6e7681")

        with Horizontal(id="header-outer"):
            yield Static(title_text, id="header-text")
            yield ClockWidget()

        # Status summary bar
        with Horizontal(id="status-bar"):
            yield StatusChip("RUNNING",       id="chip-running")
            yield StatusChip("WAITING_INPUT", id="chip-waiting")
            yield StatusChip("FINISHED",      id="chip-finished")
            yield StatusChip("ARCHIVED",      id="chip-archived")
            yield StatusChip(None,            id="chip-total")

        # Session table
        yield DataTable(cursor_type="row", id="session-table")

        # Search bar
        with Horizontal(id="search-bar"):
            yield Input(placeholder="Search sessions…", id="search-input")

        # Footer
        with Horizontal(id="footer-bar"):
            yield Static(
                "↑/↓ Navigate   r Refresh   f Filter   s Sort (time)   / Search   q Quit",
                id="nav-hints",
            )
            yield Static("Press ? for help", id="help-hint")

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("ID", "TITLE", "STATUS", "TIME RUNNING", "MODEL")
        self._load_and_render()
        self.set_interval(1, self._load_and_render)

    # ── Data loading ───────────────────────────────────────────────────────────

    def _load_and_render(self) -> None:
        try:
            self._sessions = _service.list_all()
        except AttributeError:
            self._sessions = _service.list_active()
        self._render_chips()
        self._render_table()

    def _render_chips(self) -> None:
        s = self._sessions
        self.query_one("#chip-running",  StatusChip).refresh_count(s)
        self.query_one("#chip-waiting",  StatusChip).refresh_count(s)
        self.query_one("#chip-finished", StatusChip).refresh_count(s)
        self.query_one("#chip-archived", StatusChip).refresh_count(s)
        self.query_one("#chip-total",    StatusChip).refresh_count(s)

    def _render_table(self) -> None:
        table = self.query_one(DataTable)
        sessions = list(self._sessions)

        # Filter
        active_filter = FILTER_CYCLE[self._filter_idx]
        if active_filter:
            sessions = [s for s in sessions if s["status"] == active_filter]

        # Search
        if self._search_query:
            q = self._search_query.lower()
            sessions = [s for s in sessions if q in s["title"].lower()]

        # Sort
        if self._sort_by_time:
            sessions.sort(key=lambda s: _runtime_secs(s["started_at"]), reverse=True)
        else:
            sessions.sort(
                key=lambda s: (
                    STATUS_ORDER.get(s["status"], 9),
                    -_runtime_secs(s["started_at"]),
                )
            )

        # Preserve cursor position
        cursor_id: str | None = None
        row_keys = list(table.rows.keys())
        if row_keys and 0 <= table.cursor_row < len(row_keys):
            cursor_id = str(row_keys[table.cursor_row].value)

        table.clear()
        target_row = 0
        for i, s in enumerate(sessions):
            stale = _is_stale(s)
            table.add_row(
                s["id"][:4],
                s["title"],
                _status_cell(s["status"], stale),
                _fmt_runtime(s["started_at"]),
                s["model"] or "—",
                key=s["id"],
            )
            if cursor_id and s["id"] == cursor_id:
                target_row = i

        if sessions:
            table.move_cursor(row=target_row)

    # ── Actions ────────────────────────────────────────────────────────────────

    def action_refresh(self) -> None:
        self._load_and_render()

    def action_cycle_filter(self) -> None:
        self._filter_idx = (self._filter_idx + 1) % len(FILTER_CYCLE)
        self._render_table()
        active = FILTER_CYCLE[self._filter_idx]
        label = CHIP_LABELS.get(active, "ALL") if active else "ALL"
        self.notify(f"Filter: {label}", timeout=1.5)

    def action_cycle_sort(self) -> None:
        self._sort_by_time = not self._sort_by_time
        self._render_table()
        self.notify(
            f"Sort: {'time running ↓' if self._sort_by_time else 'default'}",
            timeout=1.5,
        )

    def action_toggle_search(self) -> None:
        bar = self.query_one("#search-bar")
        inp = self.query_one("#search-input", Input)
        if "visible" in bar.classes:
            bar.remove_class("visible")
            self._search_query = ""
            inp.value = ""
            self._render_table()
            self.query_one(DataTable).focus()
        else:
            bar.add_class("visible")
            inp.focus()

    def action_dismiss_overlay(self) -> None:
        bar = self.query_one("#search-bar")
        if "visible" in bar.classes:
            bar.remove_class("visible")
            self._search_query = ""
            self.query_one("#search-input", Input).value = ""
            self._render_table()
            self.query_one(DataTable).focus()

    def action_archive_selected(self) -> None:
        table = self.query_one(DataTable)
        row_keys = list(table.rows.keys())
        if not row_keys or not (0 <= table.cursor_row < len(row_keys)):
            return
        session_id = str(row_keys[table.cursor_row].value)
        try:
            _service.archive(session_id)
            self._load_and_render()
            self.notify("Session archived", timeout=2)
        except Exception as exc:
            self.notify(f"Error: {exc}", severity="error", timeout=3)

    # ── Event handlers ─────────────────────────────────────────────────────────

    @on(Input.Changed, "#search-input")
    def _on_search_changed(self, event: Input.Changed) -> None:
        self._search_query = event.value
        self._render_table()

    @on(Input.Submitted, "#search-input")
    def _on_search_submitted(self, _: Input.Submitted) -> None:
        self.action_dismiss_overlay()


def main() -> None:
    import os
    os.environ.setdefault("TERM", "xterm-256color")
    CockpitApp().run()


if __name__ == "__main__":
    main()
