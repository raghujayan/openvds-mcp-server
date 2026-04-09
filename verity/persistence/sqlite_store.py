"""SQLiteStore — PersistenceStore implementation using SQLite with WAL mode.

Write-through on every save_node/save_edge call. Uses SDD Section 8 schema.

Reference: SDD Section 8, Section 12.2
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from verity.core.activity import ActivityDAG
from verity.core.models import ActivityInstance
from verity.persistence.store import PersistenceStore, SessionSummary


_SCHEMA = """\
CREATE TABLE IF NOT EXISTS activity_instances (
    id TEXT PRIMARY KEY,
    template_id TEXT NOT NULL,
    name TEXT NOT NULL,
    compute_tier TEXT NOT NULL,
    session_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed',
    evidence_group TEXT NOT NULL DEFAULT 'seismic_view',
    m_h REAL NOT NULL,
    m_not_h REAL NOT NULL,
    m_theta REAL NOT NULL,
    belief REAL,
    plausibility REAL,
    conflict_k REAL,
    parent_ids_json TEXT,
    input_refs_json TEXT,
    output_refs_json TEXT,
    parameters_json TEXT,
    validation_json TEXT,
    timestamp_start TEXT NOT NULL,
    timestamp_end TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS activity_edges (
    parent_id TEXT NOT NULL,
    child_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    PRIMARY KEY (parent_id, child_id),
    FOREIGN KEY (parent_id) REFERENCES activity_instances(id),
    FOREIGN KEY (child_id) REFERENCES activity_instances(id)
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_query TEXT,
    final_belief REAL,
    final_plausibility REAL,
    final_conflict_k REAL,
    node_count INTEGER,
    remediation_count INTEGER,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_session ON activity_instances(session_id);
CREATE INDEX IF NOT EXISTS idx_template ON activity_instances(template_id);
CREATE INDEX IF NOT EXISTS idx_parent ON activity_edges(parent_id);
CREATE INDEX IF NOT EXISTS idx_child ON activity_edges(child_id);
CREATE INDEX IF NOT EXISTS idx_edge_session ON activity_edges(session_id);
"""


class SQLiteStore(PersistenceStore):
    """SQLite-backed persistence store with WAL mode."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def save_node(self, activity: ActivityInstance) -> None:
        d = activity.to_dict()
        self._conn.execute(
            """INSERT OR REPLACE INTO activity_instances
            (id, template_id, name, compute_tier, session_id, status,
             evidence_group, m_h, m_not_h, m_theta, belief, plausibility,
             conflict_k, parent_ids_json, input_refs_json, output_refs_json,
             parameters_json, validation_json, timestamp_start, timestamp_end)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                d["id"], d["template_id"], d["name"], d["compute_tier"],
                d["session_id"], d["status"], d["evidence_group"],
                d["mass"]["m_h"], d["mass"]["m_not_h"], d["mass"]["m_theta"],
                d["belief"], d["plausibility"], d["conflict_k"],
                json.dumps(d["parent_ids"]),
                json.dumps(d["input_refs"]),
                json.dumps(d["output_refs"]),
                json.dumps(d["parameters"]),
                json.dumps(d["validation"]),
                d["timestamp_start"], d["timestamp_end"],
            ),
        )
        self._conn.commit()

    def save_edge(self, parent_id: str, child_id: str, session_id: str) -> None:
        self._conn.execute(
            "INSERT OR IGNORE INTO activity_edges (parent_id, child_id, session_id) VALUES (?, ?, ?)",
            (parent_id, child_id, session_id),
        )
        self._conn.commit()

    def save_session_summary(self, summary: SessionSummary) -> None:
        self._conn.execute(
            """INSERT OR REPLACE INTO sessions
            (id, user_query, final_belief, final_plausibility, final_conflict_k,
             node_count, remediation_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                summary.session_id, summary.user_query,
                summary.final_belief, summary.final_plausibility,
                summary.final_conflict_k, summary.node_count,
                summary.remediation_count,
                summary.created_at.isoformat(),
            ),
        )
        self._conn.commit()

    def load_dag(self, session_id: str) -> ActivityDAG:
        dag = ActivityDAG()

        # Load nodes
        rows = self._conn.execute(
            "SELECT * FROM activity_instances WHERE session_id = ?",
            (session_id,),
        ).fetchall()

        col_names = [desc[0] for desc in self._conn.execute(
            "SELECT * FROM activity_instances LIMIT 0"
        ).description]

        for row in rows:
            row_dict = dict(zip(col_names, row))
            ai = self._row_to_activity(row_dict)
            dag.add_node(ai)

        # Load edges
        edges = self._conn.execute(
            "SELECT parent_id, child_id FROM activity_edges WHERE session_id = ?",
            (session_id,),
        ).fetchall()

        for parent_id, child_id in edges:
            dag.add_edge(parent_id, child_id)

        return dag

    def list_sessions(self) -> List[SessionSummary]:
        rows = self._conn.execute(
            "SELECT * FROM sessions ORDER BY created_at DESC"
        ).fetchall()
        col_names = [desc[0] for desc in self._conn.execute(
            "SELECT * FROM sessions LIMIT 0"
        ).description]
        return [self._row_to_summary(dict(zip(col_names, row))) for row in rows]

    def get_session_summary(self, session_id: str) -> Optional[SessionSummary]:
        row = self._conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            return None
        col_names = [desc[0] for desc in self._conn.execute(
            "SELECT * FROM sessions LIMIT 0"
        ).description]
        return self._row_to_summary(dict(zip(col_names, row)))

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_activity(row: dict) -> ActivityInstance:
        d = {
            "id": row["id"],
            "template_id": row["template_id"],
            "name": row["name"],
            "compute_tier": row["compute_tier"],
            "session_id": row["session_id"],
            "status": row["status"],
            "evidence_group": row["evidence_group"],
            "mass": {
                "m_h": row["m_h"],
                "m_not_h": row["m_not_h"],
                "m_theta": row["m_theta"],
            },
            "belief": row["belief"],
            "plausibility": row["plausibility"],
            "conflict_k": row["conflict_k"],
            "parent_ids": json.loads(row["parent_ids_json"]) if row["parent_ids_json"] else [],
            "input_refs": json.loads(row["input_refs_json"]) if row["input_refs_json"] else [],
            "output_refs": json.loads(row["output_refs_json"]) if row["output_refs_json"] else [],
            "parameters": json.loads(row["parameters_json"]) if row["parameters_json"] else {},
            "validation": json.loads(row["validation_json"]) if row["validation_json"] else {
                "rules_evaluated": [], "remediation_attempted": False, "remediation_succeeded": False,
            },
            "timestamp_start": row["timestamp_start"],
            "timestamp_end": row["timestamp_end"],
        }
        return ActivityInstance.from_dict(d)

    @staticmethod
    def _row_to_summary(row: dict) -> SessionSummary:
        return SessionSummary(
            session_id=row["id"],
            user_query=row["user_query"],
            final_belief=row["final_belief"],
            final_plausibility=row["final_plausibility"],
            final_conflict_k=row["final_conflict_k"],
            node_count=row["node_count"],
            remediation_count=row["remediation_count"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )
