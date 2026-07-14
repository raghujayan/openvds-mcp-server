"""
OSDU Data Models — Typed Contracts for OSDU Integration

These Pydantic models define the data shapes for all OSDU interactions:
authentication, search, storage, seismic DDMS, and activity model.

All models follow OSDU schema conventions:
- Record IDs: {partition}:{type}:{unique-id}
- Kinds: {authority}:wks:{group-type}--{entity}:{version}
- ACLs: {group}@{partition}.dataservices.energy
"""

import os
from typing import Dict, List, Any, Optional, Literal
from pydantic import BaseModel, Field
from datetime import datetime
from enum import Enum


# =============================================================================
# Profile
# =============================================================================

ADME_URL = "https://bluwareadme.energy.azure.com"
ADME_TENANT = "242f3933-0d14-45d1-96f9-105765b32e6f"
ADME_CLIENT_ID = "6ce962ab-3b12-4045-b815-b10bac27b90e"
# Secret must come from the environment — never hardcode credentials.
ADME_CLIENT_SECRET = os.environ.get("ADME_CLIENT_SECRET", "")


class OSDUProfile(BaseModel):
    """An OSDU platform connection profile."""
    name: str
    url: str = ""
    tenant_id: str = ""
    client_id: str = ""
    client_secret: str = ""
    data_partition_id: str = "opendes"
    sdms_base_path: str = "/seistore-svc/api/v3"

    @property
    def has_credentials(self) -> bool:
        """True if this profile has client_credentials for auto-auth."""
        return bool(self.client_id and self.client_secret and self.tenant_id)


def _default_profiles() -> Dict[str, "OSDUProfile"]:
    return {
        "adme": OSDUProfile(
            name="OSDU (EDI)",
            url=ADME_URL,
            tenant_id=ADME_TENANT,
            client_id=ADME_CLIENT_ID,
            client_secret=ADME_CLIENT_SECRET,
            data_partition_id="opendes",
        ),
    }


# =============================================================================
# Settings
# =============================================================================

class OSDUSettings(BaseModel):
    """OSDU configuration settings — persisted in geoagent-settings.json"""
    active_profile: str = "adme"
    profiles: Dict[str, OSDUProfile] = Field(default_factory=_default_profiles)

    # Legacy flat fields kept for backward compatibility
    url: str = ""
    tenant_id: str = ""
    client_id: str = ""
    client_secret: str = ""
    data_partition_id: str = "opendes"
    sdms_base_path: str = "/seistore-svc/api/v3"

    def get_active_profile(self) -> Optional[OSDUProfile]:
        """Get the currently active profile."""
        return self.profiles.get(self.active_profile)

    def model_post_init(self, __context: Any) -> None:
        """After init, resolve flat fields from active profile.

        The active profile is the source of truth for credentials.
        Flat fields (url, tenant_id, etc.) are kept for backward compat
        but are always overwritten from the active profile when it has
        credentials.  This prevents stale empty-string values in
        geoagent-settings.json from masking the profile defaults.
        """
        profile = self.get_active_profile()
        if profile and profile.has_credentials:
            # Profile has real credentials — always use them
            self.url = profile.url
            self.tenant_id = profile.tenant_id
            self.client_id = profile.client_id
            self.client_secret = profile.client_secret
            self.data_partition_id = profile.data_partition_id
            self.sdms_base_path = profile.sdms_base_path
        elif profile and not self.url:
            # Profile exists but no credentials — use it for URL/partition only
            self.url = profile.url
            self.data_partition_id = profile.data_partition_id
            self.sdms_base_path = profile.sdms_base_path


# =============================================================================
# Authentication
# =============================================================================

class OSDUTokenResponse(BaseModel):
    """Azure AD OAuth2 token response."""
    token_type: str = "Bearer"
    expires_in: int
    ext_expires_in: Optional[int] = None
    access_token: str
    refresh_token: Optional[str] = None


class OSDUAuthConfig(BaseModel):
    """Configuration needed for OSDU authentication."""
    tenant_id: str
    client_id: str
    client_secret: str
    resource: Optional[str] = None  # defaults to client_id
    token_url: Optional[str] = None  # computed from tenant_id if not set

    @property
    def effective_token_url(self) -> str:
        if self.token_url:
            return self.token_url
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/token"

    @property
    def effective_resource(self) -> str:
        return self.resource or self.client_id


# =============================================================================
# OSDU Record Base
# =============================================================================

class OSDUAcl(BaseModel):
    """Access control list for an OSDU record."""
    viewers: List[str]
    owners: List[str]


class OSDULegal(BaseModel):
    """Legal compliance metadata for an OSDU record."""
    legaltags: List[str]
    otherRelevantDataCountries: List[str]
    status: Optional[str] = "compliant"


class OSDUAncestry(BaseModel):
    """Lineage ancestry for an OSDU record."""
    parents: List[str] = Field(default_factory=list)


class OSDURecordBase(BaseModel):
    """Base fields shared by all OSDU records."""
    id: Optional[str] = None  # auto-generated if omitted on create
    kind: str
    version: Optional[int] = None
    acl: OSDUAcl
    legal: OSDULegal
    ancestry: OSDUAncestry = Field(default_factory=OSDUAncestry)
    data: Dict[str, Any] = Field(default_factory=dict)


# =============================================================================
# Search
# =============================================================================

class OSDUSpatialBoundingBox(BaseModel):
    """Bounding box for spatial search."""
    topLeft: Dict[str, float]  # {"latitude": ..., "longitude": ...}
    bottomRight: Dict[str, float]


class OSDUSpatialFilter(BaseModel):
    """Spatial filter for OSDU search queries."""
    field: str = "data.SpatialLocation.Wgs84Coordinates"
    byBoundingBox: OSDUSpatialBoundingBox


class OSDUSortSpec(BaseModel):
    """Sort specification for search results."""
    field: List[str]
    order: List[Literal["ASC", "DESC"]]


class OSDUSearchRequest(BaseModel):
    """OSDU Search Service query request."""
    kind: str
    query: str = "*"
    offset: int = 0
    limit: int = 100
    returnedFields: Optional[List[str]] = None
    sort: Optional[OSDUSortSpec] = None
    spatialFilter: Optional[OSDUSpatialFilter] = None
    queryAsOwner: bool = False
    trackTotalCount: bool = True


class OSDUSearchResponse(BaseModel):
    """OSDU Search Service query response."""
    results: List[Dict[str, Any]] = Field(default_factory=list)
    totalCount: int = 0
    aggregations: Optional[List[Dict[str, Any]]] = None


# =============================================================================
# Storage
# =============================================================================

class OSDUStorageResponse(BaseModel):
    """Response from Storage Service record creation."""
    recordCount: int = 0
    recordIds: List[str] = Field(default_factory=list)
    skippedRecordIds: Optional[List[str]] = None
    recordIdVersions: Optional[List[str]] = None


# =============================================================================
# Seismic Survey (domain-specific projection)
# =============================================================================

class SeismicSurvey(BaseModel):
    """Projected view of an OSDU SeismicAcquisitionSurvey for GeoAgent use.

    Maps OSDU fields to the VDSSurvey shape expected by the frontend.
    """
    id: str
    name: str
    description: Optional[str] = None
    project_name: Optional[str] = None
    osdu_kind: str = "osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0"
    source: Literal["osdu"] = "osdu"

    # Geo-location for SurveyMap component
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    bounding_box: Optional[Dict[str, Any]] = None

    @classmethod
    def from_osdu_record(cls, record: Dict[str, Any]) -> "SeismicSurvey":
        """Create from raw OSDU search result."""
        data = record.get("data", {})
        geo = data.get("GeographicBoundingBox", {})
        coords = geo.get("Wgs84Coordinates", {}).get("coordinates", [[]])

        # Compute centroid from bounding polygon
        lat, lon = None, None
        if coords and coords[0]:
            polygon = coords[0]
            lons = [p[0] for p in polygon]
            lats = [p[1] for p in polygon]
            lon = sum(lons) / len(lons)
            lat = sum(lats) / len(lats)

        return cls(
            id=record.get("id", ""),
            name=data.get("Name", "Unknown"),
            description=data.get("Description"),
            project_name=data.get("ProjectName"),
            latitude=lat,
            longitude=lon,
            bounding_box=geo or None,
        )


class SeismicDataset(BaseModel):
    """Projected view of a seismic dataset registered in SDMS."""
    name: str
    subproject: str
    path: str
    sd_url: str  # sd://<tenant>/<subproject>/<path>
    created: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


# =============================================================================
# Activity Model
# =============================================================================

class ActivityGranularity(str, Enum):
    """Configurable logging granularity per interaction."""
    OFF = "off"
    SUMMARY = "summary"  # one Activity per conversation turn
    FULL = "full"  # one Activity per tool call


class ActivityParameter(BaseModel):
    """A single parameter in an Activity record."""
    Title: str
    Index: int = 0
    StringParameter: Optional[str] = None
    DataObjectParameter: Optional[Dict[str, Any]] = None
    DataQuantityParameter: Optional[Dict[str, Any]] = None
    IntegerQuantityParameter: Optional[Dict[str, Any]] = None
    ParameterKindID: Optional[str] = None
    ParameterRoleID: Optional[str] = None


class ActivityRecord(BaseModel):
    """An OSDU Activity record for AI operation tracking.

    Kind: osdu:wks:work-product-component--Activity:1.2.0
    """
    name: str
    description: Optional[str] = None
    activity_template_id: Optional[str] = None
    parent_activity_id: Optional[str] = None
    prior_activity_ids: List[str] = Field(default_factory=list)
    parameters: List[ActivityParameter] = Field(default_factory=list)
    source: str = "GeoAgent"
    software_specs: Optional[List[Dict[str, str]]] = None

    def to_osdu_data(self) -> Dict[str, Any]:
        """Convert to the 'data' block of an OSDU Activity record."""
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
        if self.software_specs:
            data["SoftwareSpecifications"] = self.software_specs
        return data


class ActivityTemplateRecord(BaseModel):
    """An OSDU ActivityTemplate for defining AI operation parameter signatures."""
    name: str
    description: Optional[str] = None
    parameters: List[Dict[str, Any]] = Field(default_factory=list)
    source: str = "GeoAgent"


# =============================================================================
# Lineage
# =============================================================================

class LineageNode(BaseModel):
    """A node in a lineage DAG."""
    activity_id: str
    name: str
    description: Optional[str] = None
    parent_ids: List[str] = Field(default_factory=list)
    child_ids: List[str] = Field(default_factory=list)
    parameters: Optional[List[ActivityParameter]] = None
    timestamp: Optional[str] = None


class LineageDAG(BaseModel):
    """A directed acyclic graph of Activity records."""
    root_id: str
    nodes: List[LineageNode] = Field(default_factory=list)

    @property
    def depth(self) -> int:
        """Maximum depth of the DAG."""
        if not self.nodes:
            return 0
        node_map = {n.activity_id: n for n in self.nodes}
        depths: Dict[str, int] = {}

        def _depth(nid: str) -> int:
            if nid in depths:
                return depths[nid]
            node = node_map.get(nid)
            if not node or not node.parent_ids:
                depths[nid] = 0
                return 0
            d = 1 + max(_depth(pid) for pid in node.parent_ids if pid in node_map)
            depths[nid] = d
            return d

        return max(_depth(n.activity_id) for n in self.nodes)


# =============================================================================
# Error
# =============================================================================

class OSDUError(BaseModel):
    """Structured error from OSDU API."""
    code: int
    reason: str
    message: str
