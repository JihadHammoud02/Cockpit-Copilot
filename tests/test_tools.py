from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch

import cockpit_copilot.server as server_module
from cockpit_copilot.db.models import AgentSession
from cockpit_copilot.services.session_service import SessionNotFoundError


@pytest.fixture(autouse=True)
def mock_service(monkeypatch):
    """Replace the module-level _service with a mock for all tool tests."""
    svc = MagicMock()
    monkeypatch.setattr(server_module, "_service", svc)
    return svc


def test_start_session_returns_session_id(mock_service):
    from datetime import datetime
    session = AgentSession(title="Test")
    mock_service.create.return_value = session

    result = server_module.start_session(title="Test")

    mock_service.create.assert_called_once()
    assert result["session_id"] == session.id
    assert result["status"] == "RUNNING"


def test_update_session_ok(mock_service):
    result = server_module.update_session(session_id="abc", phase="EDITING_FILES")
    assert result == {"ok": True}


def test_update_session_not_found(mock_service):
    mock_service.update.side_effect = SessionNotFoundError("abc")
    result = server_module.update_session(session_id="abc")
    assert result["ok"] is False
    assert "not found" in result["error"]


def test_heartbeat_ok(mock_service):
    mock_service.heartbeat.return_value = "2026-01-01T00:00:00"
    result = server_module.heartbeat(session_id="abc")
    assert result["ok"] is True
    assert "last_activity_at" in result


def test_heartbeat_not_found(mock_service):
    mock_service.heartbeat.side_effect = SessionNotFoundError("abc")
    result = server_module.heartbeat(session_id="abc")
    assert result["ok"] is False


def test_complete_session(mock_service):
    result = server_module.complete_session(session_id="abc", summary="Done")
    assert result == {"ok": True, "status": "FINISHED"}
    mock_service.complete.assert_called_once_with("abc", "Done", None)


def test_fail_session(mock_service):
    result = server_module.fail_session(session_id="abc", error="Boom")
    assert result == {"ok": True, "status": "FAILED"}
    mock_service.fail.assert_called_once_with("abc", "Boom", False)


def test_archive_session(mock_service):
    result = server_module.archive_session(session_id="abc")
    assert result == {"ok": True, "status": "ARCHIVED"}
    mock_service.archive.assert_called_once_with("abc", None)
