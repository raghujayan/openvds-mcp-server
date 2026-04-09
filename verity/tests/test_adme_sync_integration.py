"""Integration tests for ADME Activity Sync wiring.

TDD RED phase. Tests verify the full wiring:
- ValidationWrapper injects OSDUActivitySync when ActivityManager exists
- on_tool_call() triggers sync_node()
- Sync failure doesn't crash the chat loop
- Settings toggle disables sync

These tests mock OSDU network calls but test real object wiring.
"""

import os
import sys
import pytest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

# Add backend to path
_BACKEND_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..', 'mcp-ui-client', 'backend'
)
sys.path.insert(0, os.path.abspath(_BACKEND_PATH))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_mock_activity_manager():
    """Create a mock ActivityManager with async methods."""
    manager = MagicMock()
    manager.create_activity = AsyncMock(return_value="opendes:wpc--Activity:test-uuid:1")
    manager.partition = "opendes"
    manager.client = MagicMock()
    manager.client.search = AsyncMock(return_value={"results": []})
    return manager


# ---------------------------------------------------------------------------
# Test: ValidationWrapper injects OSDUActivitySync when manager exists
# ---------------------------------------------------------------------------

class TestSyncWiring:
    """Test that ValidationWrapper wires OSDUActivitySync into ChatInterceptor."""

    def test_validation_wrapper_injects_sync_when_manager_exists(self):
        """When ActivityManager singleton is set, ChatInterceptor gets a sync_adapter."""
        from app.osdu_activity import set_activity_manager, reset_activity_manager

        manager = _make_mock_activity_manager()
        set_activity_manager(manager)
        try:
            # Force re-creation of ValidationWrapper
            from app.validation_wrapper import ValidationWrapper
            wrapper = ValidationWrapper()

            # The interceptor should have a sync_adapter
            assert wrapper._verity_interceptor is not None
            assert wrapper._verity_interceptor._sync_adapter is not None
        finally:
            reset_activity_manager()

    def test_validation_wrapper_no_sync_when_no_manager(self):
        """When ActivityManager is not set, sync_adapter is None."""
        from app.osdu_activity import reset_activity_manager
        reset_activity_manager()

        from app.validation_wrapper import ValidationWrapper
        wrapper = ValidationWrapper()

        if wrapper._verity_interceptor is not None:
            assert wrapper._verity_interceptor._sync_adapter is None

    def test_sync_disabled_by_setting(self):
        """When activity_sync_enabled is false, no sync even with credentials."""
        from app.osdu_activity import set_activity_manager, reset_activity_manager
        from app.settings_store import get_settings_store

        manager = _make_mock_activity_manager()
        set_activity_manager(manager)
        try:
            # Disable sync in settings
            store = get_settings_store()
            original = store.get_all().activity_sync_enabled
            store.set_activity_sync_enabled(False)

            try:
                from app.validation_wrapper import ValidationWrapper
                wrapper = ValidationWrapper()

                if wrapper._verity_interceptor is not None:
                    assert wrapper._verity_interceptor._sync_adapter is None
            finally:
                store.set_activity_sync_enabled(original)
        finally:
            reset_activity_manager()


# ---------------------------------------------------------------------------
# Test: on_tool_call triggers sync_node
# ---------------------------------------------------------------------------

class TestSyncTriggering:
    """Test that tool calls propagate to sync_node."""

    def test_on_tool_call_triggers_sync_node(self):
        """on_tool_call() should call sync_adapter.sync_node() with the ActivityInstance."""
        from verity.integration.chat_interceptor import ChatInterceptor
        from verity.persistence.sync import SyncAdapter

        mock_sync = MagicMock(spec=SyncAdapter)
        mock_sync.sync_node = MagicMock(return_value="osdu-id-1")

        interceptor = ChatInterceptor(sync_adapter=mock_sync)

        # Simulate a tool call
        ai = interceptor.on_tool_call(
            tool_name="get_inline",
            tool_input={"survey_id": "sd://test", "inline_number": 100},
            tool_result={"statistics": {"dynamic_range_db": 45.0, "null_trace_ratio": 0.01}},
            session_id="test-session",
        )

        # sync_node should have been called with the ActivityInstance
        mock_sync.sync_node.assert_called_once()
        synced_ai = mock_sync.sync_node.call_args[0][0]
        assert synced_ai.id == ai.id
        assert synced_ai.template_id == "seismic_extraction"

    def test_sync_failure_does_not_crash_interceptor(self):
        """If sync_node() raises, on_tool_call() should still succeed.

        Note: ChatInterceptor does NOT catch sync failures itself (line 451).
        The ValidationWrapper.on_tool_call wraps the entire call in try/except.
        This test verifies that behavior at the wrapper level.
        """
        from app.osdu_activity import set_activity_manager, reset_activity_manager

        manager = _make_mock_activity_manager()
        manager.create_activity = AsyncMock(side_effect=Exception("OSDU Storage error"))
        set_activity_manager(manager)

        try:
            from app.validation_wrapper import ValidationWrapper
            wrapper = ValidationWrapper()

            # This should NOT raise even though sync will fail
            wrapper.on_tool_call(
                tool_name="get_inline",
                tool_input={"survey_id": "sd://test", "inline_number": 100},
                tool_result={"statistics": {"dynamic_range_db": 45.0, "null_trace_ratio": 0.01}},
                session_id="test-session",
            )
            # If we get here without exception, the test passes
        finally:
            reset_activity_manager()

    def test_sync_session_syncs_all_nodes_topologically(self):
        """sync_session() processes nodes in topological order."""
        import time
        from verity.integration.chat_interceptor import ChatInterceptor
        from app.osdu_activity_sync import OSDUActivitySync

        manager = _make_mock_activity_manager()
        sync = OSDUActivitySync(activity_manager=manager)

        interceptor = ChatInterceptor(sync_adapter=sync)

        # Build a multi-node DAG: metadata → extraction → attribute
        interceptor.on_tool_call(
            "get_survey_metadata", {"survey_id": "sd://test"}, {}, "sess-1",
        )
        interceptor.on_tool_call(
            "get_inline", {"survey_id": "sd://test", "inline_number": 100},
            {"statistics": {"dynamic_range_db": 40.0, "null_trace_ratio": 0.02}},
            "sess-1",
        )
        interceptor.on_tool_call(
            "compute_snr", {"survey_id": "sd://test"},
            {"snr_db": 15.0},
            "sess-1",
        )

        # Wait for background sync threads to complete
        time.sleep(0.5)

        # All 3 nodes should have been synced
        assert manager.create_activity.call_count == 3

        # Verify OSDU ID mapping was maintained
        dag = interceptor.get_dag("sess-1")
        for node in dag.topological_sort():
            assert node.id in sync._verity_to_osdu_ids


# ---------------------------------------------------------------------------
# Test: get_osdu_id accessor
# ---------------------------------------------------------------------------

class TestOSDUIdAccessor:
    """Test the get_osdu_id() method on OSDUActivitySync."""

    def test_get_osdu_id_returns_mapped_id(self):
        from app.osdu_activity_sync import OSDUActivitySync

        manager = _make_mock_activity_manager()
        sync = OSDUActivitySync(activity_manager=manager)

        sync._verity_to_osdu_ids["verity-123"] = "opendes:wpc--Activity:osdu-456:1"

        assert sync.get_osdu_id("verity-123") == "opendes:wpc--Activity:osdu-456:1"

    def test_get_osdu_id_returns_none_for_unknown(self):
        from app.osdu_activity_sync import OSDUActivitySync

        manager = _make_mock_activity_manager()
        sync = OSDUActivitySync(activity_manager=manager)

        assert sync.get_osdu_id("unknown-id") is None

    def test_get_all_osdu_ids_returns_full_mapping(self):
        from app.osdu_activity_sync import OSDUActivitySync

        manager = _make_mock_activity_manager()
        sync = OSDUActivitySync(activity_manager=manager)

        sync._verity_to_osdu_ids["v1"] = "osdu-1"
        sync._verity_to_osdu_ids["v2"] = "osdu-2"

        mapping = sync.get_all_osdu_ids()
        assert mapping == {"v1": "osdu-1", "v2": "osdu-2"}
        # Should be a copy, not the internal dict
        mapping["v3"] = "osdu-3"
        assert "v3" not in sync._verity_to_osdu_ids
