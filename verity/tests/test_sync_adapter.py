"""Tests for SyncAdapter ABC.

TDD RED phase — validates the abstract interface contract.
"""

import pytest
from datetime import datetime
from unittest.mock import MagicMock

from verity.core.models import (
    ActivityInstance, MassFunction, ValidationResult,
)


def _make_activity(id: str = "node-001", session_id: str = "session-001"):
    return ActivityInstance(
        id=id,
        template_id="seismic_extraction",
        name=f"Activity {id}",
        compute_tier="local",
        parent_ids=[],
        input_refs=[],
        output_refs=[],
        parameters={},
        validation=ValidationResult(
            rules_evaluated=[], remediation_attempted=False, remediation_succeeded=False,
        ),
        mass=MassFunction(m_h=0.49, m_not_h=0.01, m_theta=0.50),
        timestamp_start=datetime(2026, 3, 22, 12, 0, 0),
        session_id=session_id,
    )


class TestSyncAdapterABC:
    def test_cannot_instantiate_directly(self):
        from verity.persistence.sync import SyncAdapter

        with pytest.raises(TypeError):
            SyncAdapter()

    def test_concrete_implementation_works(self):
        from verity.persistence.sync import SyncAdapter
        from verity.core.activity import ActivityDAG

        class StubSync(SyncAdapter):
            def __init__(self):
                self.synced_nodes = []

            def sync_node(self, activity):
                self.synced_nodes.append(activity.id)
                return f"platform-{activity.id}"

            def sync_session(self, session_id, dag):
                pass

            def query_activities(self, session_id):
                return [{"id": nid} for nid in self.synced_nodes]

        stub = StubSync()
        ai = _make_activity()
        result = stub.sync_node(ai)
        assert result == "platform-node-001"
        assert stub.synced_nodes == ["node-001"]

    def test_sync_node_returns_platform_id(self):
        from verity.persistence.sync import SyncAdapter
        from verity.core.activity import ActivityDAG

        class StubSync(SyncAdapter):
            def sync_node(self, activity):
                return f"osdu:{activity.id}"
            def sync_session(self, session_id, dag):
                pass
            def query_activities(self, session_id):
                return []

        stub = StubSync()
        platform_id = stub.sync_node(_make_activity())
        assert isinstance(platform_id, str)
        assert platform_id == "osdu:node-001"

    def test_query_activities_returns_list(self):
        from verity.persistence.sync import SyncAdapter
        from verity.core.activity import ActivityDAG

        class StubSync(SyncAdapter):
            def sync_node(self, activity):
                return activity.id
            def sync_session(self, session_id, dag):
                pass
            def query_activities(self, session_id):
                return [{"id": "r1"}, {"id": "r2"}]

        stub = StubSync()
        result = stub.query_activities("session-001")
        assert isinstance(result, list)
        assert len(result) == 2
