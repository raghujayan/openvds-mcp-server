"""SyncAdapter ABC — platform sync interface for VERITY Activity data.

Speaks only in VERITY-native types. Platform-specific mapping
(e.g., ActivityInstance → OSDU Activity:1.2.0) lives in the
implementation, which resides OUTSIDE verity/.

Reference: SDD Section 12.4
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List

from verity.core.activity import ActivityDAG
from verity.core.models import ActivityInstance


class SyncAdapter(ABC):
    """Syncs VERITY Activity data to an external platform."""

    @abstractmethod
    def sync_node(self, activity: ActivityInstance) -> str:
        """Sync an ActivityInstance to the platform. Returns platform record ID."""

    @abstractmethod
    def sync_session(self, session_id: str, dag: ActivityDAG) -> None:
        """Batch-sync all nodes in a session."""

    @abstractmethod
    def query_activities(self, session_id: str) -> List[dict]:
        """Query platform for Activity records matching a session.

        Returns list of platform-native dicts.
        """
