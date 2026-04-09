"""PersistenceStore ABC and SessionSummary.

Defines the operational storage interface for VERITY Activity DAGs.
All methods use VERITY-native types — no platform-specific imports.

Reference: SDD Section 12.2
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

from verity.core.activity import ActivityDAG
from verity.core.models import ActivityInstance


@dataclass
class SessionSummary:
    session_id: str
    user_query: Optional[str]
    final_belief: float
    final_plausibility: float
    final_conflict_k: float
    node_count: int
    remediation_count: int
    created_at: datetime


class PersistenceStore(ABC):
    """Operational store for VERITY Activity DAGs.

    Implementations: InMemoryStore (tests), SQLiteStore (production).
    """

    @abstractmethod
    def save_node(self, activity: ActivityInstance) -> None:
        """Persist an ActivityInstance. Upsert semantics — safe to call twice."""

    @abstractmethod
    def save_edge(self, parent_id: str, child_id: str, session_id: str) -> None:
        """Persist a parent→child edge."""

    @abstractmethod
    def save_session_summary(self, summary: SessionSummary) -> None:
        """Persist or update a session summary."""

    @abstractmethod
    def load_dag(self, session_id: str) -> ActivityDAG:
        """Reconstruct an ActivityDAG from persisted data.

        Returns empty DAG if session not found (no error).
        """

    @abstractmethod
    def list_sessions(self) -> List[SessionSummary]:
        """Return all persisted session summaries, newest first."""

    @abstractmethod
    def get_session_summary(self, session_id: str) -> Optional[SessionSummary]:
        """Return summary for a specific session, or None."""
