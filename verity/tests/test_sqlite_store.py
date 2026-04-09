"""Tests for SQLiteStore.

TDD RED phase — same contract as InMemoryStore plus SQLite-specific behavior.
"""

import pytest
import threading
from datetime import datetime

from verity.core.models import (
    ActivityInstance, MassFunction, ValidationResult,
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


class TestSQLiteStoreContract:
    """Same contract tests as InMemoryStore, against SQLiteStore."""

    def _make_store(self, tmp_path):
        from verity.persistence.sqlite_store import SQLiteStore
        return SQLiteStore(str(tmp_path / "verity.db"))

    def test_save_and_load_node(self, tmp_path):
        store = self._make_store(tmp_path)
        ai = _make_activity("node-001")
        store.save_node(ai)

        dag = store.load_dag("session-001")
        assert dag.node_count == 1
        loaded = dag.get_node("node-001")
        assert loaded.id == "node-001"
        assert loaded.mass.m_h == 0.49

    def test_save_edge(self, tmp_path):
        store = self._make_store(tmp_path)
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

    def test_load_dag_returns_empty_for_unknown_session(self, tmp_path):
        store = self._make_store(tmp_path)
        dag = store.load_dag("nonexistent")
        assert dag.node_count == 0

    def test_list_sessions(self, tmp_path):
        from verity.persistence.store import SessionSummary

        store = self._make_store(tmp_path)
        s1 = SessionSummary(
            session_id="sess-1", user_query="Query 1",
            final_belief=0.8, final_plausibility=0.95,
            final_conflict_k=0.02, node_count=5,
            remediation_count=0, created_at=datetime(2026, 3, 22, 12, 0, 0),
        )
        s2 = SessionSummary(
            session_id="sess-2", user_query="Query 2",
            final_belief=0.6, final_plausibility=0.85,
            final_conflict_k=0.1, node_count=3,
            remediation_count=1, created_at=datetime(2026, 3, 22, 13, 0, 0),
        )
        store.save_session_summary(s1)
        store.save_session_summary(s2)

        sessions = store.list_sessions()
        assert len(sessions) == 2
        assert sessions[0].session_id == "sess-2"  # newest first

    def test_get_session_summary(self, tmp_path):
        from verity.persistence.store import SessionSummary

        store = self._make_store(tmp_path)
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

    def test_get_session_summary_returns_none_for_unknown(self, tmp_path):
        store = self._make_store(tmp_path)
        assert store.get_session_summary("nonexistent") is None

    def test_save_node_idempotent(self, tmp_path):
        store = self._make_store(tmp_path)
        ai = _make_activity("node-001")
        store.save_node(ai)
        store.save_node(ai)  # upsert, no error

        dag = store.load_dag("session-001")
        assert dag.node_count == 1

    def test_nodes_filtered_by_session(self, tmp_path):
        store = self._make_store(tmp_path)
        store.save_node(_make_activity("n1", session_id="sess-1"))
        store.save_node(_make_activity("n2", session_id="sess-2"))

        dag1 = store.load_dag("sess-1")
        dag2 = store.load_dag("sess-2")
        assert dag1.node_count == 1
        assert dag2.node_count == 1


class TestSQLiteSpecific:
    """SQLite-specific behavior tests."""

    def _make_store(self, tmp_path):
        from verity.persistence.sqlite_store import SQLiteStore
        return SQLiteStore(str(tmp_path / "verity.db"))

    def test_persistence_across_connections(self, tmp_path):
        """Data survives closing and reopening the store."""
        from verity.persistence.sqlite_store import SQLiteStore

        db_path = str(tmp_path / "verity.db")
        store1 = SQLiteStore(db_path)
        store1.save_node(_make_activity("node-001"))
        store1.save_node(_make_activity("node-002", parent_ids=["node-001"]))
        store1.save_edge("node-001", "node-002", "session-001")
        store1.close()

        store2 = SQLiteStore(db_path)
        dag = store2.load_dag("session-001")
        assert dag.node_count == 2
        parents = dag.get_parents("node-002")
        assert len(parents) == 1
        store2.close()

    def test_wal_mode_enabled(self, tmp_path):
        """SQLite should use WAL journal mode for concurrent access."""
        from verity.persistence.sqlite_store import SQLiteStore
        import sqlite3

        db_path = str(tmp_path / "verity.db")
        store = SQLiteStore(db_path)

        conn = sqlite3.connect(db_path)
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        conn.close()
        store.close()

        assert mode == "wal"

    def test_schema_creation_on_init(self, tmp_path):
        """Tables and indexes exist after initialization."""
        from verity.persistence.sqlite_store import SQLiteStore
        import sqlite3

        db_path = str(tmp_path / "verity.db")
        store = SQLiteStore(db_path)

        conn = sqlite3.connect(db_path)
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        conn.close()
        store.close()

        assert "activity_instances" in tables
        assert "activity_edges" in tables
        assert "sessions" in tables

    def test_concurrent_read_write(self, tmp_path):
        """WAL mode allows concurrent reads and writes."""
        from verity.persistence.sqlite_store import SQLiteStore

        db_path = str(tmp_path / "verity.db")
        store = SQLiteStore(db_path)
        store.save_node(_make_activity("node-001"))

        results = {}

        def writer():
            s = SQLiteStore(db_path)
            s.save_node(_make_activity("node-002"))
            s.close()
            results["write"] = True

        def reader():
            s = SQLiteStore(db_path)
            dag = s.load_dag("session-001")
            results["read_count"] = dag.node_count
            s.close()

        t1 = threading.Thread(target=writer)
        t2 = threading.Thread(target=reader)
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)
        store.close()

        assert results.get("write") is True
        assert results.get("read_count", 0) >= 1  # at least the first node

    def test_roundtrip_preserves_all_fields(self, tmp_path):
        """Full ActivityInstance fidelity through SQLite serialize/deserialize."""
        from verity.core.models import DataRef, RuleOutcome
        from verity.persistence.sqlite_store import SQLiteStore

        db_path = str(tmp_path / "verity.db")
        store = SQLiteStore(db_path)

        ai = ActivityInstance(
            id="full-001",
            template_id="amplitude_analysis",
            name="Amplitude stats",
            compute_tier="local",
            parent_ids=["parent-001"],
            input_refs=[DataRef(ref_type="inline", uri="sd://test", parameters={"inline": 2150})],
            output_refs=[DataRef(ref_type="statistics", uri="computed://stats", parameters={})],
            parameters={"anomaly_zone": [7800, 7850]},
            validation=ValidationResult(
                rules_evaluated=[
                    RuleOutcome(rule_id="VR-C03", passed=True, message="OK", enforcement_tier="CRITICAL"),
                ],
                remediation_attempted=False,
                remediation_succeeded=False,
            ),
            mass=MassFunction(m_h=0.65, m_not_h=0.03, m_theta=0.32),
            timestamp_start=datetime(2026, 3, 22, 12, 5, 30),
            timestamp_end=datetime(2026, 3, 22, 12, 5, 31),
            session_id="session-001",
            evidence_group="seismic_attribute",
            status="completed",
            conflict_k=0.025,
        )
        store.save_node(ai)

        dag = store.load_dag("session-001")
        loaded = dag.get_node("full-001")

        assert loaded.template_id == "amplitude_analysis"
        assert loaded.name == "Amplitude stats"
        assert loaded.compute_tier == "local"
        assert loaded.parent_ids == ["parent-001"]
        assert len(loaded.input_refs) == 1
        assert loaded.input_refs[0].ref_type == "inline"
        assert loaded.input_refs[0].parameters == {"inline": 2150}
        assert len(loaded.output_refs) == 1
        assert loaded.parameters == {"anomaly_zone": [7800, 7850]}
        assert loaded.mass.m_h == 0.65
        assert loaded.mass.m_not_h == 0.03
        assert loaded.validation.rules_evaluated[0].rule_id == "VR-C03"
        assert loaded.evidence_group == "seismic_attribute"
        assert loaded.conflict_k == 0.025
        assert loaded.timestamp_end == datetime(2026, 3, 22, 12, 5, 31)
        store.close()
