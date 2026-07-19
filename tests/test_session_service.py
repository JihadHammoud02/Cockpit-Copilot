from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from cockpit_copilot.db.database import init_db, get_connection
from cockpit_copilot.services.session_service import SessionNotFoundError, SessionService


@pytest.fixture
def service(tmp_path, monkeypatch):
    """Return a SessionService wired to a temporary database."""
    db_path = tmp_path / "test.sqlite"
    init_db(db_path)

    import cockpit_copilot.db.database as db_module
    import cockpit_copilot.services.session_service as svc_module

    monkeypatch.setattr(db_module, "DB_PATH", db_path)
    return SessionService()


def test_create_session(service):
    session = service.create(title="Test task")
    assert session.id
    assert session.status == "RUNNING"
    assert session.phase == "STARTING"
    assert session.title == "Test task"


def test_list_active_returns_created_session(service):
    service.create(title="Task A")
    sessions = service.list_active()
    assert len(sessions) == 1
    assert sessions[0]["title"] == "Task A"


def test_update_session_changes_phase(service):
    session = service.create(title="Task B")
    service.update(session.id, phase="EDITING_FILES")
    rows = service.list_active()
    assert rows[0]["phase"] == "EDITING_FILES"


def test_complete_session(service):
    session = service.create(title="Task C")
    service.complete(session.id, summary="All done")
    rows = service.list_active()
    assert rows[0]["status"] == "FINISHED"
    assert rows[0]["phase"] == "COMPLETED"
    assert rows[0]["summary"] == "All done"


def test_fail_session_does_not_change_phase(service):
    session = service.create(title="Task D")
    service.update(session.id, phase="RUNNING_TESTS")
    service.fail(session.id, error="Tests failed")
    rows = service.list_active()
    assert rows[0]["status"] == "FAILED"
    assert rows[0]["phase"] == "RUNNING_TESTS"  # phase unchanged


def test_archive_session_hidden_from_list_active(service):
    session = service.create(title="Task E")
    service.archive(session.id)
    rows = service.list_active()
    assert len(rows) == 0


def test_update_unknown_session_raises(service):
    with pytest.raises(SessionNotFoundError):
        service.update("nonexistent-id", phase="PLANNING")


def test_heartbeat_unknown_session_raises(service):
    with pytest.raises(SessionNotFoundError):
        service.heartbeat("nonexistent-id")


def test_heartbeat_updates_last_activity(service):
    session = service.create(title="Task F")
    original = service.list_active()[0]["last_activity_at"]
    import time; time.sleep(0.01)
    service.heartbeat(session.id, message="still going")
    updated = service.list_active()[0]["last_activity_at"]
    assert updated >= original
