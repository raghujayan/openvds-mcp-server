"""E2E test for ADME Activity Sync pipeline.

Full pipeline: tool call → ChatInterceptor → DAG + sync → OSDU IDs accessible.

Mocks the OSDU network calls but tests the full object chain:
ValidationWrapper → ChatInterceptor → OSDUActivitySync → ActivityManager (mocked).

Mark: @pytest.mark.e2e
"""

import os
import sys
import pytest
from unittest.mock import AsyncMock, MagicMock

# Add backend to path
_BACKEND_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..', 'mcp-ui-client', 'backend'
)
sys.path.insert(0, os.path.abspath(_BACKEND_PATH))


def _setup_mock_activity_manager():
    """Set up a mock ActivityManager singleton and return the mock."""
    from app.osdu_activity import set_activity_manager

    call_count = 0

    async def create_activity(record, parent_activity_id=None):
        nonlocal call_count
        call_count += 1
        return f"opendes:wpc--Activity:e2e-{call_count}:1"

    manager = MagicMock()
    manager.create_activity = AsyncMock(side_effect=create_activity)
    manager.partition = "opendes"
    manager.client = MagicMock()
    manager.client.search = AsyncMock(return_value={"results": []})
    set_activity_manager(manager)
    return manager


def _teardown_mock_activity_manager():
    from app.osdu_activity import reset_activity_manager
    reset_activity_manager()


@pytest.mark.e2e
class TestADMESyncE2E:
    """End-to-end test: chat tool calls → OSDU Activity records."""

    def test_full_pipeline_tool_calls_produce_osdu_records(self):
        """Simulate a chat session with 3 tool calls and verify OSDU records."""
        manager = _setup_mock_activity_manager()
        try:
            from app.validation_wrapper import ValidationWrapper
            wrapper = ValidationWrapper()

            assert wrapper._verity_interceptor is not None
            assert wrapper._verity_interceptor._sync_adapter is not None

            session_id = "e2e-session-001"

            # Tool call 1: metadata query
            wrapper.on_tool_call(
                "get_survey_metadata",
                {"survey_id": "sd://opendes/test"},
                {"name": "Test Survey", "inline_range": [100, 200]},
                session_id,
            )

            # Tool call 2: seismic extraction
            wrapper.on_tool_call(
                "get_inline",
                {"survey_id": "sd://opendes/test", "inline_number": 150},
                {"statistics": {"dynamic_range_db": 42.0, "null_trace_ratio": 0.005}},
                session_id,
            )

            # Tool call 3: SNR computation
            wrapper.on_tool_call(
                "compute_snr",
                {"survey_id": "sd://opendes/test"},
                {"snr_db": 18.5},
                session_id,
            )

            # Wait for background sync threads to complete
            import time
            time.sleep(0.5)

            # Verify 3 OSDU records were created
            assert manager.create_activity.call_count == 3

            # Verify lineage data is available
            lineage = wrapper.get_lineage_data(session_id)
            assert lineage is not None
            assert lineage["summary"]["node_count"] == 3
            assert len(lineage["nodes"]) == 3

            # Verify OSDU activity data is available
            osdu_data = wrapper.get_osdu_activity_data(session_id)
            assert osdu_data is not None
            assert osdu_data["sync_enabled"] is True
            assert len(osdu_data["nodes"]) == 3

            # Verify all nodes have OSDU record IDs (background sync completed)
            synced = [n for n in osdu_data["nodes"] if n["osdu_record_id"] is not None]
            assert len(synced) == 3
            for node in synced:
                assert node["sync_status"] == "synced"

            # Verify VERITY extension is populated
            extraction_node = [n for n in osdu_data["nodes"] if n["template_id"] == "seismic_extraction"][0]
            ext = extraction_node["verity_extension"]
            # get_inline is a discovery tool — passthrough mass (zero belief)
            assert ext["belief"] == 0.0
            assert ext["session_id"] == session_id
            assert ext["evidence_group"] == "seismic_view"

        finally:
            _teardown_mock_activity_manager()

    def test_pipeline_with_sync_disabled(self):
        """When sync is disabled, DAG still works but no OSDU records."""
        manager = _setup_mock_activity_manager()
        try:
            from app.settings_store import get_settings_store
            store = get_settings_store()
            store.set_activity_sync_enabled(False)

            try:
                from app.validation_wrapper import ValidationWrapper
                wrapper = ValidationWrapper()

                session_id = "e2e-session-disabled"

                wrapper.on_tool_call(
                    "get_inline",
                    {"survey_id": "sd://test", "inline_number": 100},
                    {"statistics": {"dynamic_range_db": 45.0, "null_trace_ratio": 0.01}},
                    session_id,
                )

                # OSDU should NOT have been called
                manager.create_activity.assert_not_called()

                # But lineage DAG still works
                lineage = wrapper.get_lineage_data(session_id)
                assert lineage is not None
                assert lineage["summary"]["node_count"] == 1

                # OSDU data shows disabled
                osdu_data = wrapper.get_osdu_activity_data(session_id)
                assert osdu_data is not None
                assert osdu_data["sync_enabled"] is False
                assert osdu_data["nodes"][0]["sync_status"] == "disabled"

            finally:
                store.set_activity_sync_enabled(True)
        finally:
            _teardown_mock_activity_manager()

    def test_pipeline_ancestry_linking(self):
        """Verify OSDU parent IDs are mapped correctly through the pipeline."""
        manager = _setup_mock_activity_manager()
        try:
            from app.validation_wrapper import ValidationWrapper
            wrapper = ValidationWrapper()

            session_id = "e2e-session-ancestry"

            # metadata → extraction (child of metadata)
            wrapper.on_tool_call(
                "get_survey_metadata",
                {"survey_id": "sd://opendes/test"},
                {},
                session_id,
            )
            wrapper.on_tool_call(
                "get_inline",
                {"survey_id": "sd://opendes/test", "inline_number": 100},
                {"statistics": {"dynamic_range_db": 40.0, "null_trace_ratio": 0.02}},
                session_id,
            )

            # Wait for background sync threads
            import time
            time.sleep(0.5)

            osdu_data = wrapper.get_osdu_activity_data(session_id)
            assert len(osdu_data["nodes"]) == 2

            # First node (metadata) has no parents
            metadata_node = osdu_data["nodes"][0]
            assert metadata_node["parent_osdu_ids"] == []

            # Second node (extraction) has metadata as parent
            extraction_node = osdu_data["nodes"][1]
            assert len(extraction_node["parent_osdu_ids"]) == 1
            assert extraction_node["parent_osdu_ids"][0] == metadata_node["osdu_record_id"]

        finally:
            _teardown_mock_activity_manager()
