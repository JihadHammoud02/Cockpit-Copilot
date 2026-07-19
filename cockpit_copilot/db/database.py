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
