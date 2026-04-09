"""Tests for PersistenceStore ABC and InMemoryStore.

TDD RED phase — defines the contract for verity/persistence/store.py
and verity/persistence/memory_store.py.
"""

import pytest
from datetime import datetime

from verity.core.models import (
    ActivityInstance, DataRef, MassFunction, RuleOutcome, ValidationResult,
)


def _make_activity(id: str, session_id: str = "session-001", **overrides):
    defaults = dict(
        id=id,
        template_id="seismic_extraction",
        name=f"Activity {id}",
        compute_tier="local",
        parent_ids=[],
        input_refs=[],
        output_refs=[],
        parameters={},
        validation=ValidationResult(
            rules_evaluated=[],
            remediation_attempted=False,
            remediation_succeeded=False,
        ),
        mass=MassFunction(m_h=0.49, m_not_h=0.01, m_theta=0.50),
        timestamp_start=datetime(2026, 3, 22, 12, 0, 0),
        session_id=session_id,
        evidence_group="seismic_view",
    )
    defaults.update(overrides)
    return ActivityInstance(**defaults)


class TestPersistenceStoreContract:
    """Tests run against InMemoryStore to validate the PersistenceStore ABC contract."""

    def _make_store(self):
        from verity.persistence.memory_store import InMemoryStore
        return InMemoryStore()

    def test_save_and_load_node(self):
        store = self._make_store()
        ai = _make_activity("node-001")
        store.save_node(ai)

        dag = store.load_dag("session-001")
        assert dag.node_count == 1
        loaded = dag.get_node("node-001")
        assert loaded.id == "node-001"
        assert loaded.mass.m_h == 0.49

    def test_save_edge(self):
        store = self._make_store()
        parent = _make_activity("node-001")
        child = _make_activity("node-002", parent_ids=["node-001"])
        store.save_node(parent)
        store.save_node(child)
        store.save_edge("node-001", "node-002", "session-001")

        dag = store.load_dag("session-001")
        assert dag.node_count == 2
        parents = dag.get_parents("node-002")
        assert len(parents) == 1
        assert parents[0].id == "node-001"

    def test_load_dag_returns_empty_for_unknown_session(self):
        store = self._make_store()
        dag = store.load_dag("nonexistent-session")
        assert dag.node_count == 0

    def test_list_sessions(self):
        from verity.persistence.store import SessionSummary

        store = self._make_store()
        store.save_node(_make_activity("n1", session_id="sess-1"))
        store.save_node(_make_activity("n2", session_id="sess-2"))

        s1 = SessionSummary(
            session_id="sess-1", user_query="Test query 1",
            final_belief=0.8, final_plausibility=0.95,
            final_conflict_k=0.02, node_count=1,
            remediation_count=0, created_at=datetime(2026, 3, 22, 12, 0, 0),
        )
        s2 = SessionSummary(
            session_id="sess-2", user_query="Test query 2",
            final_belief=0.6, final_plausibility=0.85,
            final_conflict_k=0.1, node_count=1,
            remediation_count=0, created_at=datetime(2026, 3, 22, 13, 0, 0),
        )
        store.save_session_summary(s1)
        store.save_session_summary(s2)

        sessions = store.list_sessions()
        assert len(sessions) == 2
        # Newest first
        assert sessions[0].session_id == "sess-2"

    def test_get_session_summary(self):
        from verity.persistence.store import SessionSummary

        store = self._make_store()
        summary = SessionSummary(
            session_id="sess-1", user_query="Fault interpretation",
            final_belief=0.827, final_plausibility=0.992,
            final_conflict_k=0.038, node_count=10,
            remediation_count=0, created_at=datetime(2026, 3, 22, 12, 0, 0),
        )
        store.save_session_summary(summary)

        loaded = store.get_session_summary("sess-1")
        assert loaded is not None
        assert loaded.final_belief == 0.827
        assert loaded.node_count == 10

    def test_get_session_summary_returns_none_for_unknown(self):
        store = self._make_store()
        assert store.get_session_summary("nonexistent") is None

    def test_save_node_idempotent(self):
        """Saving the same node twice should upsert, not raise."""
        store = self._make_store()
        ai = _make_activity("node-001")
        store.save_node(ai)
        store.save_node(ai)  # should not raise

        dag = store.load_dag("session-001")
        assert dag.node_count == 1

    def test_save_session_summary_upsert(self):
        """Saving a summary for the same session_id should update, not duplicate."""
        from verity.persistence.store import SessionSummary

        store = self._make_store()
        s1 = SessionSummary(
            session_id="sess-1", user_query="Initial",
            final_belief=0.5, final_plausibility=0.8,
            final_conflict_k=0.1, node_count=3,
            remediation_count=0, created_at=datetime(2026, 3, 22, 12, 0, 0),
        )
        store.save_session_summary(s1)

        s2 = SessionSummary(
            session_id="sess-1", user_query="Updated",
            final_belief=0.8, final_plausibility=0.95,
            final_conflict_k=0.02, node_count=10,
            remediation_count=0, created_at=datetime(2026, 3, 22, 12, 0, 0),
        )
        store.save_session_summary(s2)

        sessions = store.list_sessions()
        assert len(sessions) == 1
        assert sessions[0].final_belief == 0.8
        assert sessions[0].user_query == "Updated"

    def test_multiple_nodes_same_session(self):
        store = self._make_store()
        store.save_node(_make_activity("n1", session_id="sess-1"))
        store.save_node(_make_activity("n2", session_id="sess-1"))
        store.save_node(_make_activity("n3", session_id="sess-1"))

        dag = store.load_dag("sess-1")
        assert dag.node_count == 3

    def test_nodes_filtered_by_session(self):
        store = self._make_store()
        store.save_node(_make_activity("n1", session_id="sess-1"))
        store.save_node(_make_activity("n2", session_id="sess-2"))

        dag1 = store.load_dag("sess-1")
        dag2 = store.load_dag("sess-2")
        assert dag1.node_count == 1
        assert dag2.node_count == 1
        assert dag1.get_node("n1").id == "n1"
        assert dag2.get_node("n2").id == "n2"
