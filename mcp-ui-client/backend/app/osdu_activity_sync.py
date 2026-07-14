"""OSDUActivitySync — SyncAdapter implementation for OSDU Activity:1.2.0.

Maps VERITY ActivityInstance to OSDU Activity records via the existing
ActivityManager. Lives OUTSIDE verity/ — VERITY core has zero OSDU imports.

Design note: This module avoids module-level imports of backend deps (httpx,
pydantic models) so it can be tested in the verity test environment. The
ActivityManager and OSDU models are injected at runtime.

Reference: SDD Section 9, Section 12.4, Section 12.8
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from verity.core.activity import ActivityDAG
from verity.core.models import ActivityInstance
from verity.persistence.sync import SyncAdapter

if TYPE_CHECKING:
    from .osdu_activity import ActivityManager

logger = logging.getLogger("osdu-activity-sync")

# Template ID prefix for OSDU master-data references
_TEMPLATE_PREFIX = "opendes:master-data--ActivityTemplate:VERITY"


class OSDUActivitySync(SyncAdapter):
    """Syncs VERITY ActivityInstances to OSDU Activity:1.2.0 records.

    Uses the existing ActivityManager for OSDU REST calls.
    Maintains a mapping of VERITY node IDs → OSDU record IDs for ancestry linking.
    """

    def __init__(self, activity_manager: Any) -> None:
        self._manager = activity_manager
        self._verity_to_osdu_ids: Dict[str, str] = {}

    def get_osdu_id(self, verity_id: str) -> Optional[str]:
        """Get the OSDU record ID for a VERITY node ID, or None if not synced."""
        return self._verity_to_osdu_ids.get(verity_id)

    def get_all_osdu_ids(self) -> Dict[str, str]:
        """Return a copy of the full VERITY→OSDU ID mapping."""
        return dict(self._verity_to_osdu_ids)

    # ------------------------------------------------------------------
    # SyncAdapter interface (synchronous wrappers)
    # ------------------------------------------------------------------

    def sync_node(self, activity: ActivityInstance) -> str:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop and loop.is_running():
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                return pool.submit(
                    asyncio.run, self._async_sync_node(activity)
                ).result()
        else:
            return asyncio.run(self._async_sync_node(activity))

    def sync_session(self, session_id: str, dag: ActivityDAG) -> None:
        for node in dag.topological_sort():
            if node.session_id == session_id:
                self.sync_node(node)

    def query_activities(self, session_id: str) -> List[dict]:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop and loop.is_running():
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                return pool.submit(
                    asyncio.run, self._async_query_activities(session_id)
                ).result()
        else:
            return asyncio.run(self._async_query_activities(session_id))

    # ------------------------------------------------------------------
    # Async implementations
    # ------------------------------------------------------------------

    async def _async_sync_node(self, activity: ActivityInstance) -> str:
        record = self.build_osdu_record(activity)

        parent_osdu_id = None
        if activity.parent_ids:
            parent_osdu_id = self._verity_to_osdu_ids.get(activity.parent_ids[0])

        osdu_id = await self._manager.create_activity(
            record, parent_activity_id=parent_osdu_id,
        )

        self._verity_to_osdu_ids[activity.id] = osdu_id
        logger.info(f"Synced VERITY {activity.id} → OSDU {osdu_id}")
        return osdu_id

    async def _async_query_activities(self, session_id: str) -> List[dict]:
        query = {
            "kind": "osdu:wks:work-product-component--Activity:1.2.0",
            "query": f'data.ExtensionProperties.VERITY.session_id:"{session_id}"',
            "limit": 100,
        }
        result = await self._manager.client.search(query)
        return result.get("results", [])

    # ------------------------------------------------------------------
    # Mapping logic
    # ------------------------------------------------------------------

    def build_osdu_record(self, activity: ActivityInstance) -> _VerityOSDURecord:
        """Map a VERITY ActivityInstance to an OSDU-compatible record.

        Returns a _VerityOSDURecord with VERITY extension properties.
        """
        # Map parent IDs to OSDU IDs
        parent_osdu_id: Optional[str] = None
        prior_osdu_ids: List[str] = []
        for i, pid in enumerate(activity.parent_ids):
            osdu_pid = self._verity_to_osdu_ids.get(pid)
            if osdu_pid:
                if i == 0:
                    parent_osdu_id = osdu_pid
                else:
                    prior_osdu_ids.append(osdu_pid)

        # Build parameters — include provenance dimensions
        description = activity.parameters.get("description", activity.name)
        actor = activity.parameters.get("actor", "GeoAgent/VERITY")
        trigger_query = activity.parameters.get("trigger_query")

        parameters = [
            _Param(Title="ComputeTier", StringParameter=activity.compute_tier),
            _Param(Title="TemplateID", StringParameter=activity.template_id),
            _Param(Title="EvidenceGroup", StringParameter=activity.evidence_group),
            _Param(Title="Actor", StringParameter=actor),
            # VERITY search tags — duplicated from ExtensionProperties so OSDU
            # Search indexes them without requiring extension schema registration.
            _Param(Title="VERITY_SessionID", StringParameter=activity.session_id),
            _Param(Title="VERITY_ValidationTier", StringParameter=activity.validation.overall_tier),
            _Param(Title="VERITY_Status", StringParameter=activity.status),
            _Param(Title="VERITY_Belief", StringParameter=f"{activity.belief:.4f}"),
            _Param(Title="VERITY_ConflictK", StringParameter=f"{activity.conflict_k:.4f}"),
        ]
        if activity.validation.remediation_attempted:
            parameters.append(_Param(
                Title="VERITY_Remediation",
                StringParameter="succeeded" if activity.validation.remediation_succeeded else "failed",
            ))
        if trigger_query:
            parameters.append(_Param(Title="TriggerQuery", StringParameter=str(trigger_query)[:500]))
        for i, ref in enumerate(activity.input_refs):
            parameters.append(_Param(Title=f"InputRef_{i}_{ref.ref_type}", StringParameter=ref.uri))
        for i, ref in enumerate(activity.output_refs):
            parameters.append(_Param(Title=f"OutputRef_{i}_{ref.ref_type}", StringParameter=ref.uri))

        verity_ext = {
            "mass_function": activity.mass.to_dict(),
            "belief": activity.belief,
            "plausibility": activity.plausibility,
            "conflict_k": activity.conflict_k,
            "validation_tier": activity.validation.overall_tier,
            "remediation_attempted": activity.validation.remediation_attempted,
            "remediation_succeeded": activity.validation.remediation_succeeded,
            "session_id": activity.session_id,
            "evidence_group": activity.evidence_group,
            "status": activity.status,
        }

        return _VerityOSDURecord(
            name=activity.name,
            description=description,
            activity_template_id=f"{_TEMPLATE_PREFIX}:{activity.template_id}:1.0.0",
            parent_activity_id=parent_osdu_id,
            prior_activity_ids=prior_osdu_ids,
            parameters=parameters,
            source="GeoAgent/VERITY",
            verity_extension=verity_ext,
        )


# ---------------------------------------------------------------------------
# Lightweight record types (no pydantic dependency for testing)
# ---------------------------------------------------------------------------

class _Param:
    """Minimal parameter object compatible with OSDU ActivityParameter."""

    def __init__(self, Title: str, StringParameter: Optional[str] = None, **kwargs):
        self.Title = Title
        self.StringParameter = StringParameter
        for k, v in kwargs.items():
            setattr(self, k, v)

    def model_dump(self, exclude_none: bool = False) -> dict:
        d = {"Title": self.Title}
        if self.StringParameter is not None or not exclude_none:
            d["StringParameter"] = self.StringParameter
        return d


class _VerityOSDURecord:
    """Lightweight OSDU Activity record — compatible with ActivityManager.create_activity().

    At runtime in the backend, can be replaced with the full pydantic ActivityRecord
    via the adapter pattern. For testing, this minimal version avoids pydantic imports.
    """

    def __init__(
        self,
        name: str,
        source: str = "GeoAgent/VERITY",
        description: Optional[str] = None,
        activity_template_id: Optional[str] = None,
        parent_activity_id: Optional[str] = None,
        prior_activity_ids: Optional[List[str]] = None,
        parameters: Optional[List[_Param]] = None,
        verity_extension: Optional[Dict] = None,
    ):
        self.name = name
        self.source = source
        self.description = description
        self.activity_template_id = activity_template_id
        self.parent_activity_id = parent_activity_id
        self.prior_activity_ids = prior_activity_ids or []
        self.parameters = parameters or []
        self.verity_extension = verity_extension or {}

    def to_osdu_data(self) -> Dict[str, Any]:
        """Convert to OSDU Activity 'data' block."""
        data: Dict[str, Any] = {
            "Name": self.name,
            "Source": self.source,
        }
        if self.description:
            data["Description"] = self.description
        if self.activity_template_id:
            data["ActivityTemplateID"] = self.activity_template_id
        if self.parent_activity_id:
            data["ParentActivityID"] = self.parent_activity_id
        if self.prior_activity_ids:
            data["PriorActivityIDs"] = self.prior_activity_ids
        if self.parameters:
            data["Parameters"] = [p.model_dump(exclude_none=True) for p in self.parameters]
        if self.verity_extension:
            data["ExtensionProperties"] = {"VERITY": self.verity_extension}
        return data
