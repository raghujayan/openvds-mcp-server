"""Tests for OSDU Activity manual re-sync endpoints.

Covers POST /api/chat/{conversation_id}/osdu-activities/{verity_id}/retry
and POST /api/chat/{conversation_id}/osdu-activities/sync-all.
"""

import os
import sys
import pytest
from unittest.mock import AsyncMock, MagicMock
from fastapi.testclient import TestClient

_BACKEND_PATH = os.path.join(os.path.dirname(__file__), '..')
sys.path.insert(0, os.path.abspath(_BACKEND_PATH))


def _setup_manager(raise_on_call=False, error_message="mock OSDU failure"):
    """Install a mock ActivityManager and return it."""
    from app.osdu_activity import set_activity_manager

    call_count = 0

    async def create_activity(record, parent_activity_id=None):
        nonlocal call_count
        call_count += 1
        if raise_on_call:
            raise RuntimeError(error_message)
        return f"opendes:wpc--Activity:retry-{call_count}:1"

    manager = MagicMock()
    manager.create_activity = AsyncMock(side_effect=create_activity)
    manager.partition = "opendes"
    manager.client = MagicMock()
    manager.client.search = AsyncMock(return_value={"results": []})
    set_activity_manager(manager)
    return manager


def _teardown():
    from app.osdu_activity import reset_activity_manager
    reset_activity_manager()
    # Reset ValidationWrapper singleton so the next test picks up a fresh
    # sync adapter wired to the current ActivityManager / settings.
    import app.validation_wrapper as vw_mod
    vw_mod._validation_wrapper = None


def _reset_wrapper():
    """Force a fresh ValidationWrapper singleton for this test."""
    import app.validation_wrapper as vw_mod
    vw_mod._validation_wrapper = None


def _make_client():
    from app.main import app
    return TestClient(app)


def _make_failing_node(wrapper, session_id):
    """Create a node that has failed to sync (via mock raise)."""
    wrapper.on_tool_call(
        "get_survey_metadata",
        {"survey_id": "sd://opendes/test"},
        {"name": "Test"},
        session_id,
    )
    import time
    time.sleep(0.3)


class TestRetryEndpoint:
    def test_retry_returns_400_when_sync_disabled(self):
        _setup_manager()
        try:
            from app.settings_store import get_settings_store
            store = get_settings_store()
            store.set_activity_sync_enabled(False)
            try:
                _reset_wrapper()
                from app.validation_wrapper import get_validation_wrapper
                wrapper = get_validation_wrapper()
                session_id = "test-retry-disabled"
                wrapper.reset_session(session_id)
                wrapper.on_tool_call(
                    "get_survey_metadata",
                    {"survey_id": "sd://opendes/test"},
                    {"name": "Test"},
                    session_id,
                )
                node_id = list(wrapper._verity_interceptor.get_dag(session_id)._nodes.keys())[0]

                client = _make_client()
                resp = client.post(
                    f"/api/chat/{session_id}/osdu-activities/{node_id}/retry"
                )
                assert resp.status_code == 400
            finally:
                store.set_activity_sync_enabled(True)
        finally:
            _teardown()

    def test_retry_returns_404_for_unknown_node(self):
        _setup_manager()
        try:
            _reset_wrapper()
            from app.validation_wrapper import get_validation_wrapper
            wrapper = get_validation_wrapper()
            session_id = "test-retry-unknown"
            wrapper.reset_session(session_id)
            wrapper.on_tool_call(
                "get_survey_metadata",
                {"survey_id": "sd://opendes/test"},
                {"name": "Test"},
                session_id,
            )

            client = _make_client()
            resp = client.post(
                f"/api/chat/{session_id}/osdu-activities/nonexistent-node-id/retry"
            )
            assert resp.status_code == 404
        finally:
            _teardown()

    def test_retry_success_returns_synced_status(self):
        # First install a failing manager so the initial sync fails.
        manager = _setup_manager(raise_on_call=True, error_message="transient failure")
        try:
            _reset_wrapper()
            from app.validation_wrapper import get_validation_wrapper
            wrapper = get_validation_wrapper()
            session_id = "test-retry-success"
            wrapper.reset_session(session_id)
            _make_failing_node(wrapper, session_id)

            # Confirm it failed
            data = wrapper.get_osdu_activity_data(session_id)
            assert data["nodes"][0]["sync_status"] == "failed"
            node_id = data["nodes"][0]["verity_id"]

            # Swap manager to one that succeeds
            manager.create_activity.side_effect = None
            manager.create_activity.return_value = "opendes:wpc--Activity:retry-ok:1"

            client = _make_client()
            resp = client.post(
                f"/api/chat/{session_id}/osdu-activities/{node_id}/retry"
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["status"] == "synced"
            assert body["osdu_record_id"] == "opendes:wpc--Activity:retry-ok:1"
        finally:
            _teardown()

    def test_retry_failure_returns_error(self):
        manager = _setup_manager(raise_on_call=True, error_message="still broken")
        try:
            _reset_wrapper()
            from app.validation_wrapper import get_validation_wrapper
            wrapper = get_validation_wrapper()
            session_id = "test-retry-failure"
            wrapper.reset_session(session_id)
            _make_failing_node(wrapper, session_id)

            data = wrapper.get_osdu_activity_data(session_id)
            node_id = data["nodes"][0]["verity_id"]

            client = _make_client()
            resp = client.post(
                f"/api/chat/{session_id}/osdu-activities/{node_id}/retry"
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["status"] == "failed"
            assert "still broken" in body["error"]
        finally:
            _teardown()


class TestSyncAllEndpoint:
    def test_sync_all_skips_already_synced(self):
        manager = _setup_manager(raise_on_call=False)
        try:
            _reset_wrapper()
            from app.validation_wrapper import get_validation_wrapper
            wrapper = get_validation_wrapper()
            session_id = "test-syncall-skip"
            wrapper.reset_session(session_id)

            # First tool call succeeds (default manager).
            wrapper.on_tool_call(
                "get_survey_metadata",
                {"survey_id": "sd://opendes/test"},
                {"name": "Test"},
                session_id,
            )
            import time
            time.sleep(0.3)

            # Confirm 1 node already synced.
            data = wrapper.get_osdu_activity_data(session_id)
            assert data["nodes"][0]["sync_status"] == "synced"
            synced_before = manager.create_activity.call_count

            client = _make_client()
            resp = client.post(f"/api/chat/{session_id}/osdu-activities/sync-all")
            assert resp.status_code == 200
            body = resp.json()
            assert body["skipped"] >= 1
            # Already-synced nodes should not cause additional OSDU calls.
            assert manager.create_activity.call_count == synced_before
        finally:
            _teardown()

    def test_sync_all_returns_counts(self):
        manager = _setup_manager(raise_on_call=True, error_message="fail")
        try:
            _reset_wrapper()
            from app.validation_wrapper import get_validation_wrapper
            wrapper = get_validation_wrapper()
            session_id = "test-syncall-counts"
            wrapper.reset_session(session_id)

            wrapper.on_tool_call(
                "get_survey_metadata",
                {"survey_id": "sd://opendes/test"},
                {"name": "Test"},
                session_id,
            )
            import time
            time.sleep(0.3)

            # Confirm failed.
            data = wrapper.get_osdu_activity_data(session_id)
            assert data["nodes"][0]["sync_status"] == "failed"

            # Now swap to a succeeding manager.
            manager.create_activity.side_effect = None
            manager.create_activity.return_value = "opendes:wpc--Activity:counts-ok:1"

            client = _make_client()
            resp = client.post(f"/api/chat/{session_id}/osdu-activities/sync-all")
            assert resp.status_code == 200
            body = resp.json()
            assert "synced" in body
            assert "failed" in body
            assert "skipped" in body
            # At least one node went through — either synced or failed.
            assert body["synced"] + body["failed"] + body["skipped"] >= 1
        finally:
            _teardown()
