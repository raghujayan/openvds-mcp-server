"""Tests for OSDUActivitySync — maps VERITY ActivityInstance to OSDU Activity:1.2.0.

TDD RED phase. Tests mock the OSDU ActivityManager to verify mapping logic.

NOTE: OSDUActivitySync lives in mcp-ui-client/backend/app/ (outside verity/).
We add the backend path to sys.path for import.
"""

import asyncio
import os
import sys
import pytest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

# Add backend to path so we can import app.osdu_activity_sync
_BACKEND_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..', 'mcp-ui-client', 'backend'
)
sys.path.insert(0, os.path.abspath(_BACKEND_PATH))

from verity.core.models import (
    ActivityInstance, DataRef, MassFunction, RuleOutcome, ValidationResult,
)
from verity.core.activity import ActivityDAG


def _make_activity(id: str = "node-001", session_id: str = "session-001", **overrides):
    defaults = dict(
        id=id,
        template_id="seismic_extraction",
        name="Extract inline 2150",
        compute_tier="local",
        parent_ids=[],
        input_refs=[DataRef(ref_type="survey", uri="sd://opendes/test", parameters={})],
        output_refs=[DataRef(ref_type="inline", uri="sd://opendes/test", parameters={"inline": 2150})],
        parameters={"inline_number": 2150},
        validation=ValidationResult(
            rules_evaluated=[
                RuleOutcome(rule_id="VR-C01", passed=True, message="OK", enforcement_tier="CRITICAL"),
            ],
            remediation_attempted=False,
            remediation_succeeded=False,
        ),
        mass=MassFunction(m_h=0.49, m_not_h=0.01, m_theta=0.50),
        timestamp_start=datetime(2026, 3, 22, 12, 0, 0),
        session_id=session_id,
        evidence_group="seismic_view",
        conflict_k=0.015,
    )
    defaults.update(overrides)
    return ActivityInstance(**defaults)


def _make_sync():
    from app.osdu_activity_sync import OSDUActivitySync

    mock_manager = MagicMock()
    mock_manager.create_activity = AsyncMock(return_value="opendes:wpc--Activity:uuid:1")
    mock_manager.partition = "opendes"
    mock_manager.client = MagicMock()
    return OSDUActivitySync(activity_manager=mock_manager), mock_manager


class TestOSDUActivitySyncMapping:
    """Test the VERITY → OSDU mapping logic."""

    def test_activity_instance_maps_to_osdu_record(self):
        sync, _ = _make_sync()
        ai = _make_activity()

        record = sync.build_osdu_record(ai)

        assert record.name == "Extract inline 2150"
        assert record.source == "GeoAgent/VERITY"

    def test_osdu_record_has_extension_properties(self):
        sync, _ = _make_sync()
        ai = _make_activity()

        record = sync.build_osdu_record(ai)
        data = record.to_osdu_data()

        ext = data.get("ExtensionProperties", {}).get("VERITY", {})
        assert ext["mass_function"]["m_h"] == 0.49
        assert ext["mass_function"]["m_not_h"] == 0.01
        assert ext["mass_function"]["m_theta"] == 0.50
        assert ext["belief"] == 0.49
        assert ext["plausibility"] == 0.99
        assert ext["conflict_k"] == 0.015
        assert ext["validation_tier"] == "PASS"
        assert ext["session_id"] == "session-001"

    def test_osdu_record_has_template_id(self):
        sync, _ = _make_sync()
        ai = _make_activity(template_id="amplitude_analysis")

        record = sync.build_osdu_record(ai)
        assert record.activity_template_id is not None
        assert "amplitude_analysis" in record.activity_template_id

    def test_osdu_record_maps_parent_ids(self):
        sync, _ = _make_sync()
        sync._verity_to_osdu_ids["parent-001"] = "opendes:wpc--Activity:parent-osdu:1"

        ai = _make_activity(parent_ids=["parent-001"])
        record = sync.build_osdu_record(ai)

        assert record.parent_activity_id == "opendes:wpc--Activity:parent-osdu:1"

    def test_osdu_record_maps_multiple_parents(self):
        sync, _ = _make_sync()
        sync._verity_to_osdu_ids["p1"] = "opendes:wpc--Activity:p1-osdu:1"
        sync._verity_to_osdu_ids["p2"] = "opendes:wpc--Activity:p2-osdu:1"

        ai = _make_activity(parent_ids=["p1", "p2"])
        record = sync.build_osdu_record(ai)

        assert record.parent_activity_id == "opendes:wpc--Activity:p1-osdu:1"
        assert "opendes:wpc--Activity:p2-osdu:1" in record.prior_activity_ids

    def test_osdu_record_has_compute_tier_parameter(self):
        sync, _ = _make_sync()
        ai = _make_activity()

        record = sync.build_osdu_record(ai)
        param_titles = [p.Title for p in record.parameters]
        assert "ComputeTier" in param_titles

    def test_osdu_record_has_indexable_verity_search_tags(self):
        """VERITY fields duplicated into Parameters so OSDU Search indexes them.

        Without this, session_id / belief / validation_tier live only in
        ExtensionProperties, which OSDU does not index by default.
        """
        sync, _ = _make_sync()
        ai = _make_activity(id="node-x", session_id="sess-search-demo")

        record = sync.build_osdu_record(ai)
        by_title = {p.Title: p.StringParameter for p in record.parameters}

        assert by_title["VERITY_SessionID"] == "sess-search-demo"
        assert by_title["VERITY_ValidationTier"] == "PASS"
        assert by_title["VERITY_Status"] == ai.status
        assert by_title["VERITY_Belief"] == "0.4900"
        assert by_title["VERITY_ConflictK"] == "0.0150"
        # Remediation tag only appears if remediation was attempted.
        assert "VERITY_Remediation" not in by_title

    def test_osdu_record_tags_remediation_when_attempted(self):
        sync, _ = _make_sync()
        ai = _make_activity(
            validation=ValidationResult(
                rules_evaluated=[
                    RuleOutcome(rule_id="VR-C03", passed=False, message="fail", enforcement_tier="CRITICAL"),
                ],
                remediation_attempted=True,
                remediation_succeeded=True,
            ),
        )

        record = sync.build_osdu_record(ai)
        by_title = {p.Title: p.StringParameter for p in record.parameters}
        assert by_title["VERITY_Remediation"] == "succeeded"

    def test_sync_node_returns_osdu_id(self):
        sync, manager = _make_sync()
        ai = _make_activity()

        osdu_id = asyncio.run(
            sync._async_sync_node(ai)
        )

        assert osdu_id == "opendes:wpc--Activity:uuid:1"
        manager.create_activity.assert_called_once()

    def test_sync_node_stores_id_mapping(self):
        sync, manager = _make_sync()
        ai = _make_activity(id="verity-123")

        asyncio.run(sync._async_sync_node(ai))

        assert sync._verity_to_osdu_ids["verity-123"] == "opendes:wpc--Activity:uuid:1"

    def test_sync_failure_raises(self):
        sync, manager = _make_sync()
        manager.create_activity = AsyncMock(side_effect=Exception("OSDU Storage Service error"))

        ai = _make_activity()

        with pytest.raises(Exception, match="OSDU Storage Service error"):
            asyncio.run(sync._async_sync_node(ai))

    def test_query_activities_searches_by_session(self):
        sync, manager = _make_sync()
        manager.client.search = AsyncMock(return_value={"results": [
            {"id": "osdu-1", "data": {"ExtensionProperties": {"VERITY": {"session_id": "sess-1"}}}},
        ]})

        results = asyncio.run(
            sync._async_query_activities("sess-1")
        )
        assert len(results) == 1
        assert results[0]["id"] == "osdu-1"


class TestOSDUActivitySyncInterface:
    """Test that OSDUActivitySync implements SyncAdapter correctly."""

    def test_implements_sync_adapter(self):
        from app.osdu_activity_sync import OSDUActivitySync
        from verity.persistence.sync import SyncAdapter

        assert issubclass(OSDUActivitySync, SyncAdapter)

    def test_sync_node_is_synchronous_wrapper(self):
        """sync_node() must be synchronous (SyncAdapter contract) wrapping async OSDU calls."""
        from app.osdu_activity_sync import OSDUActivitySync

        mock_manager = MagicMock()
        mock_manager.create_activity = AsyncMock(return_value="osdu:id:1")
        mock_manager.partition = "opendes"
        mock_manager.client = MagicMock()
        sync = OSDUActivitySync(activity_manager=mock_manager)

        ai = _make_activity()
        result = sync.sync_node(ai)
        assert isinstance(result, str)
