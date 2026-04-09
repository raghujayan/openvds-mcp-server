"""E2E tests for VERITY persistence layer.

Full round-trip: ChatInterceptor → PersistenceStore → load_dag → verify
belief computation matches in-memory DAG.

Reference: SDD Section 12
"""

import pytest
from datetime import datetime
from unittest.mock import MagicMock

from verity.integration.chat_interceptor import ChatInterceptor
from verity.core.models import ThresholdConfig


@pytest.mark.e2e
class TestSessionPersistsToSQLite:
    """Full round-trip through SQLiteStore."""

    def test_three_tool_calls_persist(self, tmp_path):
        from verity.persistence.sqlite_store import SQLiteStore

        db_path = str(tmp_path / "verity.db")
        store = SQLiteStore(db_path)
        ci = ChatInterceptor(store=store)

        # Simulate 3-tool-call scenario: metadata → extraction → attribute
        ci.on_tool_call(
            "get_survey_info",
            {"survey_id": "test"},
            {"survey_id": "test"},
            "sess-e2e",
        )
        ci.on_tool_call(
            "get_inline",
            {"survey_id": "test", "inline_number": 2150},
            {"survey_id": "test", "statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
            "sess-e2e",
        )
        ci.on_tool_call(
            "compute_snr",
            {"survey_id": "test"},
            {"snr_db": 22.0},
            "sess-e2e",
        )

        # Verify store has all nodes and edges
        dag = store.load_dag("sess-e2e")
        assert dag.node_count == 3
        assert dag.edge_count == 2  # metadata→extraction, extraction→attribute
        store.close()

    def test_load_dag_matches_in_memory(self, tmp_path):
        """Belief computation from loaded DAG must match in-memory DAG."""
        from verity.persistence.sqlite_store import SQLiteStore

        db_path = str(tmp_path / "verity.db")
        store = SQLiteStore(db_path)
        ci = ChatInterceptor(store=store)

        ci.on_tool_call(
            "get_inline", {},
            {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}},
            "sess-e2e",
        )
        ci.on_tool_call(
            "compute_amplitude_stats", {},
            {"anomaly_mean": 0.5, "background_mean": 0.1, "background_std": 0.1},
            "sess-e2e",
        )

        # Get in-memory DAG belief
        in_memory_dag = ci.get_dag("sess-e2e")
        leaves = in_memory_dag.get_leaves()
        assert len(leaves) == 1
        in_memory_belief = in_memory_dag.compute_combined_belief(leaves[0].id)

        # Get loaded DAG belief
        loaded_dag = store.load_dag("sess-e2e")
        loaded_leaves = loaded_dag.get_leaves()
        assert len(loaded_leaves) == 1
        loaded_belief = loaded_dag.compute_combined_belief(loaded_leaves[0].id)

        # Must be identical
        assert abs(in_memory_belief["belief"] - loaded_belief["belief"]) < 1e-9
        assert abs(in_memory_belief["plausibility"] - loaded_belief["plausibility"]) < 1e-9
        assert abs(in_memory_belief["conflict_k"] - loaded_belief["conflict_k"]) < 1e-9
        store.close()

    def test_persistence_survives_restart(self, tmp_path):
        """Data persists across SQLiteStore instances (simulates restart)."""
        from verity.persistence.sqlite_store import SQLiteStore

        db_path = str(tmp_path / "verity.db")

        # Session 1: write data
        store1 = SQLiteStore(db_path)
        ci = ChatInterceptor(store=store1)
        ci.on_tool_call("get_inline", {}, {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}, "sess-1")
        ci.on_tool_call("compute_snr", {}, {"snr_db": 20}, "sess-1")
        store1.close()

        # Session 2: read data (simulates restart)
        store2 = SQLiteStore(db_path)
        dag = store2.load_dag("sess-1")
        assert dag.node_count == 2
        assert dag.edge_count == 1
        store2.close()


@pytest.mark.e2e
class TestOSDUSyncIntegration:
    """Mock OSDU HTTP and verify all nodes synced with correct structure."""

    def test_all_nodes_synced(self):
        mock_sync = MagicMock()
        mock_sync.sync_node.return_value = "osdu:id"

        ci = ChatInterceptor(sync_adapter=mock_sync)
        ci.on_tool_call("get_inline", {}, {}, "sess-1")
        ci.on_tool_call("compute_snr", {}, {"snr_db": 20}, "sess-1")
        ci.on_tool_call("get_crossline", {}, {}, "sess-1")

        assert mock_sync.sync_node.call_count == 3

    def test_sync_receives_activity_instances(self):
        from verity.core.models import ActivityInstance

        synced = []
        mock_sync = MagicMock()
        mock_sync.sync_node.side_effect = lambda ai: synced.append(ai) or "osdu:id"

        ci = ChatInterceptor(sync_adapter=mock_sync)
        ci.on_tool_call("get_inline", {}, {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}, "sess-1")

        assert len(synced) == 1
        assert isinstance(synced[0], ActivityInstance)
        assert synced[0].template_id == "seismic_extraction"


@pytest.mark.e2e
class TestSessionSummary:
    """Session summary persistence through the integration layer."""

    def test_session_summary_written(self, tmp_path):
        from verity.persistence.sqlite_store import SQLiteStore
        from verity.persistence.store import SessionSummary

        db_path = str(tmp_path / "verity.db")
        store = SQLiteStore(db_path)
        ci = ChatInterceptor(store=store)

        ai1 = ci.on_tool_call("get_inline", {}, {"statistics": {"dynamic_range_db": 38, "null_trace_ratio": 0.0}}, "sess-1")
        ai2 = ci.on_tool_call("compute_snr", {}, {"snr_db": 20}, "sess-1")

        # Compute belief and save summary
        dag = ci.get_dag("sess-1")
        leaves = dag.get_leaves()
        result = dag.compute_combined_belief(leaves[0].id)

        summary = SessionSummary(
            session_id="sess-1",
            user_query="Is there a fault?",
            final_belief=result["belief"],
            final_plausibility=result["plausibility"],
            final_conflict_k=result["conflict_k"],
            node_count=dag.node_count,
            remediation_count=result["remediation_count"],
            created_at=datetime(2026, 3, 22, 12, 0, 0),
        )
        store.save_session_summary(summary)

        # Verify
        loaded = store.get_session_summary("sess-1")
        assert loaded is not None
        assert loaded.final_belief == result["belief"]
        assert loaded.node_count == 2
        store.close()
