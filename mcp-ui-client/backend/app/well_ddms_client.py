"""
Well DDMS Client — Async client for OSDU Wellbore DDMS v3 API.

Creates/reads wells, wellbores, well logs, trajectories, and marker sets
via the OSDU Wellbore DDMS service.

Uses the same connection pooling and auth patterns as OSDUClient.
"""

import re
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional

import httpx

from .osdu_auth import TokenProvider

logger = logging.getLogger("well-ddms-client")

DDMS_PATH = "/api/os-wellbore-ddms/ddms/v3"


def _slugify(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]", "-", name).lower()


def _default_acl(partition: str) -> Dict[str, Any]:
    return {
        "viewers": [f"data.default.viewers@{partition}.dataservices.energy"],
        "owners": [f"data.default.owners@{partition}.dataservices.energy"],
    }


def _default_legal(partition: str) -> Dict[str, Any]:
    return {
        "legaltags": [f"{partition}-test"],
        "otherRelevantDataCountries": ["US"],
    }


# =============================================================================
# Record Models
# =============================================================================

@dataclass
class WellRecord:
    name: str
    field_name: str = ""
    operator: str = ""
    latitude: float = 0.0
    longitude: float = 0.0
    country: str = "Norway"

    def to_osdu_record(self, partition: str) -> Dict[str, Any]:
        slug = _slugify(f"volve-{self.name}")
        return {
            "id": f"{partition}:master-data--Well:{slug}",
            "kind": "osdu:wks:master-data--Well:1.0.0",
            "acl": _default_acl(partition),
            "legal": _default_legal(partition),
            "data": {
                "FacilityName": self.name,
                "FacilityOperator": self.operator,
                "FieldName": self.field_name,
                "CountryID": self.country,
                "VirtualProperties.DefaultName": self.name,
                "SpatialLocation": {
                    "Wgs84Coordinates": {
                        "type": "Point",
                        "coordinates": [self.longitude, self.latitude],
                    }
                } if self.latitude and self.longitude else None,
                "ExtensionProperties": {
                    "LoadedBy": "GeoAgent Well Loader",
                    "Source": "Equinor Volve Public Dataset",
                },
            },
        }


@dataclass
class WellboreRecord:
    name: str
    well_id: str
    total_md: float = 0.0
    total_tvd: float = 0.0
    datum_elevation: Optional[float] = None

    def to_osdu_record(self, partition: str) -> Dict[str, Any]:
        slug = _slugify(f"volve-{self.name}-wb")
        return {
            "id": f"{partition}:master-data--Wellbore:{slug}",
            "kind": "osdu:wks:master-data--Wellbore:1.0.0",
            "acl": _default_acl(partition),
            "legal": _default_legal(partition),
            "data": {
                "FacilityName": self.name,
                "WellID": self.well_id,
                "TotalMeasuredDepth": self.total_md,
                "TotalVerticalDepth": self.total_tvd,
                "DatumElevation": self.datum_elevation,
                "VirtualProperties.DefaultName": self.name,
            },
        }


@dataclass
class MarkerSetRecord:
    name: str
    wellbore_id: str
    markers: List[Dict[str, Any]] = field(default_factory=list)

    def to_osdu_record(self, partition: str) -> Dict[str, Any]:
        slug = _slugify(f"volve-{self.name}")
        return {
            "id": f"{partition}:work-product-component--WellboreMarkerSet:{slug}",
            "kind": "osdu:wks:work-product-component--WellboreMarkerSet:1.0.0",
            "acl": _default_acl(partition),
            "legal": _default_legal(partition),
            "data": {
                "Name": self.name,
                "WellboreID": self.wellbore_id,
                "Markers": self.markers,
                "VirtualProperties.DefaultName": self.name,
            },
        }


@dataclass
class TrajectoryRecord:
    name: str
    wellbore_id: str

    def to_osdu_record(self, partition: str) -> Dict[str, Any]:
        slug = _slugify(f"volve-{self.name}-traj")
        return {
            "id": f"{partition}:work-product-component--WellboreTrajectory:{slug}",
            "kind": "osdu:wks:work-product-component--WellboreTrajectory:1.0.0",
            "acl": _default_acl(partition),
            "legal": _default_legal(partition),
            "data": {
                "Name": f"{self.name} Trajectory",
                "WellboreID": self.wellbore_id,
                "VirtualProperties.DefaultName": f"{self.name} Trajectory",
            },
        }


@dataclass
class WellLogRecord:
    name: str
    wellbore_id: str
    top_md: float = 0.0
    bottom_md: float = 0.0
    curves: List[Dict[str, str]] = field(default_factory=list)

    def to_osdu_record(self, partition: str) -> Dict[str, Any]:
        slug = _slugify(f"volve-{self.name}-log")
        return {
            "id": f"{partition}:work-product-component--WellLog:{slug}",
            "kind": "osdu:wks:work-product-component--WellLog:1.0.0",
            "acl": _default_acl(partition),
            "legal": _default_legal(partition),
            "data": {
                "Name": f"{self.name} Petrophysical Log",
                "WellboreID": self.wellbore_id,
                "TopMeasuredDepth": self.top_md,
                "BottomMeasuredDepth": self.bottom_md,
                "Curves": self.curves,
                "VirtualProperties.DefaultName": f"{self.name} Petrophysical Log",
            },
        }


# =============================================================================
# Client
# =============================================================================

class WellDDMSClient:
    """Async client for OSDU Wellbore DDMS v3 API."""

    def __init__(
        self,
        base_url: str,
        data_partition_id: str = "opendes",
        token_provider: Optional[TokenProvider] = None,
        timeout: float = 60.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.data_partition_id = data_partition_id
        self.token_provider = token_provider
        self._client = httpx.AsyncClient(verify=False, timeout=timeout)

    async def _get_headers(self) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Data-Partition-Id": self.data_partition_id,
        }
        if self.token_provider:
            token = await self.token_provider.get_token()
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def _post(self, path: str, json_data: Any) -> Any:
        url = f"{self.base_url}{DDMS_PATH}{path}"
        headers = await self._get_headers()
        response = await self._client.post(url, json=json_data, headers=headers)
        if response.status_code >= 400:
            try:
                body = response.json()
            except Exception:
                body = response.text
            logger.error(f"Well DDMS error {response.status_code} POST {path}: {body}")
            response.raise_for_status()
        return response.json()

    async def create_well(self, record: WellRecord) -> Dict[str, Any]:
        """Create a well record via DDMS."""
        osdu = record.to_osdu_record(self.data_partition_id)
        result = await self._post("/wells", [osdu])
        if isinstance(result, list) and len(result) > 0:
            return result[0]
        return {"id": osdu["id"]}

    async def create_wellbore(self, record: WellboreRecord) -> Dict[str, Any]:
        """Create a wellbore record via DDMS."""
        osdu = record.to_osdu_record(self.data_partition_id)
        result = await self._post("/wellbores", [osdu])
        if isinstance(result, list) and len(result) > 0:
            return result[0]
        return {"id": osdu["id"]}

    async def create_marker_set(self, record: MarkerSetRecord) -> Dict[str, Any]:
        """Create a wellbore marker set via DDMS."""
        osdu = record.to_osdu_record(self.data_partition_id)
        result = await self._post("/wellboremarkersets", [osdu])
        if isinstance(result, list) and len(result) > 0:
            return result[0]
        return {"id": osdu["id"]}

    async def create_trajectory(self, record: TrajectoryRecord) -> Dict[str, Any]:
        """Create a wellbore trajectory record via DDMS."""
        osdu = record.to_osdu_record(self.data_partition_id)
        result = await self._post("/wellboretrajectories", [osdu])
        if isinstance(result, list) and len(result) > 0:
            return result[0]
        return {"id": osdu["id"]}

    async def create_well_log(self, record: WellLogRecord) -> Dict[str, Any]:
        """Create a well log metadata record via DDMS."""
        osdu = record.to_osdu_record(self.data_partition_id)
        result = await self._post("/welllogs", [osdu])
        if isinstance(result, list) and len(result) > 0:
            return result[0]
        return {"id": osdu["id"]}
