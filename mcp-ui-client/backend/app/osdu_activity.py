"""
OSDU Activity Manager — Lineage Tracking for AI Operations

Creates, links, and queries Activity records in OSDU Storage Service.
Supports configurable granularity: off, summary, or full (per tool call).

Usage:
    manager = ActivityManager(client=osdu_client, partition="opendes")
    activity_id = await manager.create_activity(
        ActivityRecord(name="Seismic QC", ...)
    )
"""

import logging
from typing import Dict, List, Any, Optional

from .osdu_client import OSDUClient
from .models.osdu import (
    ActivityRecord,
    ActivityGranularity,
    LineageDAG,
    LineageNode,
    OSDUAcl,
    OSDULegal,
)

logger = logging.getLogger("osdu-activity")


# =============================================================================
# Default OSDU record metadata
# =============================================================================

DEFAULT_ACL_TEMPLATE = "data.default.{role}@{partition}.dataservices.energy"
DEFAULT_LEGAL_TAG_TEMPLATE = "{partition}-public-usa-dataset"


class ActivityManager:
    """Manages OSDU Activity records for AI operation tracking."""

    def __init__(
        self,
        client: OSDUClient,
        data_partition_id: str = "opendes",
        granularity: ActivityGranularity = ActivityGranularity.SUMMARY,
    ):
        self.client = client
        self.partition = data_partition_id
        self.granularity = granularity
        # Cache: base record ID → versioned ID (for ancestry references)
        self._versioned_ids: Dict[str, str] = {}

    def _build_acl(self) -> OSDUAcl:
        """Build default ACL for the partition."""
        return OSDUAcl(
            viewers=[DEFAULT_ACL_TEMPLATE.format(role="viewers", partition=self.partition)],
            owners=[DEFAULT_ACL_TEMPLATE.format(role="owners", partition=self.partition)],
        )

    def _build_legal(self) -> OSDULegal:
        """Build default legal tags for the partition."""
        return OSDULegal(
            legaltags=[DEFAULT_LEGAL_TAG_TEMPLATE.format(partition=self.partition)],
            otherRelevantDataCountries=["US"],
        )

    async def create_activity(
        self,
        activity: ActivityRecord,
        parent_activity_id: Optional[str] = None,
    ) -> str:
        """Create an Activity record in OSDU. Returns the base record ID.

        For ancestry references (which require versioned IDs), call
        get_versioned_id() with the returned ID.
        """
        acl = self._build_acl()
        legal = self._build_legal()
        ancestry_parents: List[str] = []
        if parent_activity_id:
            # OSDU ancestry requires versioned IDs (e.g., "opendes:...:uuid:version")
            versioned = self._versioned_ids.get(parent_activity_id, parent_activity_id)
            ancestry_parents.append(versioned)

        record = {
            "kind": "osdu:wks:work-product-component--Activity:1.2.0",
            "acl": acl.model_dump(),
            "legal": legal.model_dump(),
            "ancestry": {"parents": ancestry_parents},
            "data": activity.to_osdu_data(),
        }

        result = await self.client.create_records([record])
        base_id = result.recordIds[0]

        # Cache the versioned ID for ancestry references in future records
        if result.recordIdVersions:
            self._versioned_ids[base_id] = result.recordIdVersions[0]

        return base_id

    async def link_activities(
        self,
        parent_id: str,
        child_id: str,
    ) -> None:
        """Link two activities via ancestry (child -> parent)."""
        child_record = await self.client.get_record(child_id)
        ancestry = child_record.get("ancestry", {"parents": []})
        if parent_id not in ancestry["parents"]:
            ancestry["parents"].append(parent_id)
        child_record["ancestry"] = ancestry
        await self.client.create_records([child_record])

    async def get_activity(self, activity_id: str) -> Dict[str, Any]:
        """Retrieve a single Activity record."""
        return await self.client.get_record(activity_id)

    async def get_lineage_chain(
        self,
        activity_id: str,
        max_depth: int = 10,
    ) -> LineageDAG:
        """Walk the ancestry chain to build a lineage DAG."""
        nodes: List[LineageNode] = []
        visited: set = set()
        queue = [activity_id]
        depth = 0

        while queue and depth < max_depth:
            next_queue: List[str] = []
            for aid in queue:
                if aid in visited:
                    continue
                visited.add(aid)
                try:
                    record = await self.client.get_record(aid)
                except Exception:
                    continue
                data = record.get("data", {})
                ancestry = record.get("ancestry", {})
                parent_ids = []
                for p in ancestry.get("parents", []):
                    # Strip version suffix from ancestry IDs (e.g., ":1")
                    base_id = ":".join(p.split(":")[:3]) if p.count(":") > 2 else p
                    parent_ids.append(base_id)
                    if base_id not in visited:
                        next_queue.append(base_id)

                nodes.append(LineageNode(
                    activity_id=aid,
                    name=data.get("Name", "Unknown"),
                    description=data.get("Description"),
                    parent_ids=parent_ids,
                ))
            queue = next_queue
            depth += 1

        return LineageDAG(root_id=activity_id, nodes=nodes)

    def should_log(self) -> bool:
        """Check if logging is enabled based on current granularity."""
        return self.granularity != ActivityGranularity.OFF


# =============================================================================
# Singleton
# =============================================================================

_activity_manager: Optional[ActivityManager] = None


def get_activity_manager() -> Optional[ActivityManager]:
    """Get the Activity Manager singleton."""
    return _activity_manager


def set_activity_manager(manager: ActivityManager) -> None:
    """Set the Activity Manager singleton."""
    global _activity_manager
    _activity_manager = manager


def reset_activity_manager() -> None:
    """Reset the Activity Manager singleton."""
    global _activity_manager
    _activity_manager = None
