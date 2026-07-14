"""Tests for OSDU Activity sync error surfacing via ValidationWrapper.

Covers: failed sync records propagate error messages through
ValidationWrapper.get_osdu_activity_data() for the OSDU Activity tab.
"""

import os
import sys
import pytest
from unittest.mock import AsyncMock, MagicMock

# Add backend to path (test runs from repo root or backend dir)
_BACKEND_PATH = os.path.join(
    os.path.dirname(__file__), '..',
)
sys.path.insert(0, os.path.abspath(_BACKEND_PATH))


def _mock_activity_manager(raise_on_call=False, error_message="mock OSDU failure"):
    from app.osdu_activity import set_activity_manager

    async def create_activity(record, parent_activity_id=None):
        if raise_on_call:
            raise RuntimeError(error_message)
        return "opendes:wpc--Activity:test-id:1"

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


class TestSyncErrorSurfacing:
    """Failed syncs must expose their error message in get_osdu_activity_data()."""

    def test_failed_node_includes_sync_error_message(self):
        """When a sync adapter fails, the node dict carries sync_error."""
        _mock_activity_manager(raise_on_call=True, error_message="401 Unauthorized")
        try:
            from app.validation_wrapper import ValidationWrapper
            wrapper = ValidationWrapper()
            assert wrapper._verity_interceptor is not None

            session_id = "test-sync-error-001"

            wrapper.on_tool_call(
                "get_survey_metadata",
                {"survey_id": "sd://opendes/test"},
                {"name": "Test"},
                session_id,
            )

            import time
            time.sleep(0.5)  # let background sync run + fail

            data = wrapper.get_osdu_activity_data(session_id)
            assert data is not None
            assert len(data["nodes"]) == 1

            node = data["nodes"][0]
            assert node["sync_status"] == "failed"
            assert node["sync_error"] is not None
            assert "401 Unauthorized" in node["sync_error"]
        finally:
            _teardown()

    def test_synced_node_has_none_sync_error(self):
        """Successfully synced nodes have sync_error = None."""
        _mock_activity_manager(raise_on_call=False)
        try:
            from app.validation_wrapper import ValidationWrapper
            wrapper = ValidationWrapper()

            session_id = "test-sync-error-002"

            wrapper.on_tool_call(
                "get_survey_metadata",
                {"survey_id": "sd://opendes/test"},
                {"name": "Test"},
                session_id,
            )

            import time
            time.sleep(0.5)

            data = wrapper.get_osdu_activity_data(session_id)
            node = data["nodes"][0]
            assert node["sync_status"] == "synced"
            assert node["sync_error"] is None
        finally:
            _teardown()

    def test_disabled_sync_has_none_sync_error(self):
        """When sync is disabled, sync_error is None (no attempt was made)."""
        _mock_activity_manager(raise_on_call=False)
        try:
            from app.settings_store import get_settings_store
            store = get_settings_store()
            store.set_activity_sync_enabled(False)
            try:
                from app.validation_wrapper import ValidationWrapper
                wrapper = ValidationWrapper()

                session_id = "test-sync-error-003"
                wrapper.on_tool_call(
                    "get_survey_metadata",
                    {"survey_id": "sd://opendes/test"},
                    {"name": "Test"},
                    session_id,
                )

                data = wrapper.get_osdu_activity_data(session_id)
                node = data["nodes"][0]
                assert node["sync_status"] == "disabled"
                assert node["sync_error"] is None
            finally:
                store.set_activity_sync_enabled(True)
        finally:
            _teardown()
