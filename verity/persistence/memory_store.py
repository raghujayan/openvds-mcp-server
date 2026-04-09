"""InMemoryStore — PersistenceStore implementation for tests and fallback.

Holds all data in Python dicts. Data is lost when the process exits.

Reference: SDD Section 12.2
"""

from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional, Set, Tuple

from verity.core.activity import ActivityDAG
from verity.core.models import ActivityInstance
from verity.persistence.store import PersistenceStore, SessionSummary


class InMemoryStore(PersistenceStore):
    """In-memory implementation of PersistenceStore."""

    def __init__(self) -> None:
        self._nodes: Dict[str, ActivityInstance] = {}
        self._node_sessions: Dict[str, Set[str]] = defaultdict(set)  # session_id → node_ids
        self._edges: List[Tuple[str, str, str]] = []  # (parent_id, child_id, session_id)
        self._summaries: Dict[str, SessionSummary] = {}

    def save_node(self, activity: ActivityInstance) -> None:
        self._nodes[activity.id] = activity
        self._node_sessions[activity.session_id].add(activity.id)

    def save_edge(self, parent_id: str, child_id: str, session_id: str) -> None:
        self._edges.append((parent_id, child_id, session_id))

    def save_session_summary(self, summary: SessionSummary) -> None:
        self._summaries[summary.session_id] = summary

    def load_dag(self, session_id: str) -> ActivityDAG:
        dag = ActivityDAG()
        node_ids = self._node_sessions.get(session_id, set())
        for nid in node_ids:
            dag.add_node(self._nodes[nid])
        for parent_id, child_id, sid in self._edges:
            if sid == session_id and parent_id in node_ids and child_id in node_ids:
                dag.add_edge(parent_id, child_id)
        return dag

    def list_sessions(self) -> List[SessionSummary]:
        return sorted(
            self._summaries.values(),
            key=lambda s: s.created_at,
            reverse=True,
        )

    def get_session_summary(self, session_id: str) -> Optional[SessionSummary]:
        return self._summaries.get(session_id)
