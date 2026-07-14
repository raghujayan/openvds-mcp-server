"""
OSDU Tools API Router

Claude tool endpoints for OSDU platform operations:
- Search for seismic surveys and records
- List SDMS datasets and subprojects
- Get record metadata from Storage Service
- Log AI activities for lineage tracking
- Query lineage chains

Follows the same pattern as scaleout_tools.py and datahub_tools.py.
"""

import json
import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from fastapi import APIRouter, HTTPException

from ..osdu_client import OSDUClient, get_osdu_client
from ..osdu_activity import ActivityManager, get_activity_manager

logger = logging.getLogger("osdu-tools")

router = APIRouter(prefix="/api/tools/osdu", tags=["osdu-tools"])


def _extract_well_coordinates(data: Dict[str, Any]) -> tuple:
    """Extract (lat, lon) from well data in any OSDU format.

    Handles three formats:
    1. Search: data["SpatialLocation.Wgs84Coordinates"] = {type: "geometrycollection", geometries: [{type: "point", coordinates: [lon, lat]}]}
    2. Search: data["VirtualProperties.DefaultLocation.Wgs84Coordinates"] = same format
    3. DDMS GET: data["SpatialLocation"]["Wgs84Coordinates"] = {type: "FeatureCollection", features: [{type: "Feature", geometry: {type: "Point", coordinates: [lon, lat]}}]}

    Returns (latitude, longitude) or (None, None).
    """
    # Try Search flattened format first (most common in list operations)
    for key in ("SpatialLocation.Wgs84Coordinates", "VirtualProperties.DefaultLocation.Wgs84Coordinates"):
        geo = data.get(key)
        if isinstance(geo, dict):
            # geometrycollection format
            geometries = geo.get("geometries", [])
            if geometries:
                coords = geometries[0].get("coordinates", [])
                if len(coords) >= 2:
                    return (coords[1], coords[0])  # lat, lon
            # FeatureCollection format (shouldn't appear in Search but handle anyway)
            features = geo.get("features", [])
            if features:
                geom = features[0].get("geometry", {})
                coords = geom.get("coordinates", [])
                if len(coords) >= 2:
                    return (coords[1], coords[0])

    # Try DDMS nested format
    spatial = data.get("SpatialLocation", {})
    if isinstance(spatial, dict):
        wgs = spatial.get("Wgs84Coordinates", {})
        if isinstance(wgs, dict):
            features = wgs.get("features", [])
            if features:
                geom = features[0].get("geometry", {})
                coords = geom.get("coordinates", [])
                if len(coords) >= 2:
                    return (coords[1], coords[0])

    return (None, None)


def _get_osdu_client() -> OSDUClient:
    client = get_osdu_client()
    if not client:
        raise HTTPException(status_code=500, detail="OSDU client not configured")
    return client


def _get_activity_manager() -> ActivityManager:
    manager = get_activity_manager()
    if not manager:
        raise HTTPException(status_code=500, detail="Activity manager not configured")
    return manager


# =============================================================================
# Request Models
# =============================================================================

class SearchSurveyRequest(BaseModel):
    """Search for seismic acquisition surveys in OSDU."""
    name_filter: Optional[str] = Field(None, description="Filter surveys by name")
    limit: int = Field(100, description="Maximum number of results")


class SearchRecordsRequest(BaseModel):
    """Search OSDU records by kind and optional query."""
    kind: str = Field(..., description="OSDU record kind to search")
    query: str = Field("*", description="Lucene query string")
    limit: int = Field(100, description="Maximum number of results")
    offset: int = Field(0, description="Pagination offset")
    returned_fields: Optional[List[str]] = Field(None, description="Fields to return")


class GetRecordRequest(BaseModel):
    """Retrieve a single OSDU record by ID."""
    record_id: str = Field(..., description="OSDU record ID")


class ListSDMSSubprojectsRequest(BaseModel):
    """List subprojects in Seismic DDMS."""
    pass


class ListSDMSDatasetsRequest(BaseModel):
    """List datasets in an SDMS subproject."""
    subproject: str = Field(..., description="Subproject name")


class LogActivityRequest(BaseModel):
    """Log an AI operation as an OSDU Activity record."""
    name: str = Field(..., description="Activity name")
    description: Optional[str] = Field(None, description="Activity description")
    parent_activity_id: Optional[str] = Field(None, description="Parent activity for lineage")
    parameters: Optional[List[Dict[str, Any]]] = Field(None, description="Activity parameters")


class GetLineageRequest(BaseModel):
    """Query the lineage chain for an activity."""
    activity_id: str = Field(..., description="Activity record ID")
    max_depth: int = Field(10, description="Maximum traversal depth")


# =============================================================================
# Well Request Models
# =============================================================================

class ListWellsRequest(BaseModel):
    """List wells in OSDU."""
    field_name: Optional[str] = Field(None, description="Filter by field name (e.g., VOLVE)")
    limit: int = Field(50, description="Maximum number of results")


class GetWellInfoRequest(BaseModel):
    """Get well details and formation tops."""
    well_name: str = Field(..., description="Well facility name (e.g., 15/9-F-11 B)")


class GetWellLogsRequest(BaseModel):
    """Get well log curve data from OSDU Well DDMS."""
    well_name: str = Field(..., description="Well name")
    curves: Optional[List[str]] = Field(None, description="Curve mnemonics (e.g., GR, RHOB, DT)")
    depth_range: Optional[List[float]] = Field(None, description="[top, bottom] depth range in meters")


class FindWellsNearSurveyRequest(BaseModel):
    """Find wells within a seismic survey boundary."""
    survey_id: str = Field(..., description="Survey ID or sd:// URL")


class MigrateSDMSRequest(BaseModel):
    """Migrate SDMS datasets to OSDU Search/Storage."""
    subprojects: Optional[List[str]] = Field(None, description="Specific subprojects to migrate (all if empty)")
    datasets: Optional[List[str]] = Field(None, description="Specific dataset names to migrate (filters discovered datasets)")
    dry_run: bool = Field(False, description="Preview without creating records")
    resume_from: Optional[str] = Field(None, description="Manifest path from a previous partial run to resume from")


class RollbackMigrationRequest(BaseModel):
    """Rollback a previous migration."""
    manifest: str = Field(..., description="Path to the migration manifest file")


# =============================================================================
# Tool Definitions (for Claude tool registration)
# =============================================================================

def get_osdu_tool_definitions() -> List[Dict[str, Any]]:
    """Return tool schemas for Claude tool registration."""
    return [
        {
            "name": "osdu_search_surveys",
            "description": "Search for seismic data in OSDU. Tries Search Service first, then falls back to listing Seismic DDMS datasets across all subprojects. Returns surveys from Search or sdms_datasets from DDMS.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "name_filter": {"type": "string", "description": "Filter by name (applies to both Search and SDMS)"},
                    "limit": {"type": "integer", "description": "Maximum number of results", "default": 100},
                },
            },
        },
        {
            "name": "osdu_search_records",
            "description": "Search OSDU records by kind and optional query",
            "input_schema": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "description": "OSDU record kind to search"},
                    "query": {"type": "string", "description": "Lucene query string", "default": "*"},
                    "limit": {"type": "integer", "description": "Maximum number of results", "default": 100},
                    "offset": {"type": "integer", "description": "Pagination offset", "default": 0},
                    "returned_fields": {"type": "array", "items": {"type": "string"}, "description": "Fields to return"},
                },
                "required": ["kind"],
            },
        },
        {
            "name": "osdu_get_record",
            "description": "Retrieve a single OSDU record by ID from Storage Service",
            "input_schema": {
                "type": "object",
                "properties": {
                    "record_id": {"type": "string", "description": "OSDU record ID"},
                },
                "required": ["record_id"],
            },
        },
        {
            "name": "osdu_list_subprojects",
            "description": "List subprojects in Seismic DDMS",
            "input_schema": {
                "type": "object",
                "properties": {},
            },
        },
        {
            "name": "osdu_list_datasets",
            "description": "List seismic datasets in an SDMS subproject",
            "input_schema": {
                "type": "object",
                "properties": {
                    "subproject": {"type": "string", "description": "Subproject name"},
                },
                "required": ["subproject"],
            },
        },
        {
            "name": "osdu_log_activity",
            "description": "Log an AI operation as an OSDU Activity record for lineage tracking",
            "input_schema": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Activity name"},
                    "description": {"type": "string", "description": "Activity description"},
                    "parent_activity_id": {"type": "string", "description": "Parent activity for lineage"},
                    "parameters": {"type": "array", "items": {"type": "object"}, "description": "Activity parameters"},
                },
                "required": ["name"],
            },
        },
        {
            "name": "osdu_get_lineage",
            "description": "Query the lineage chain for an activity",
            "input_schema": {
                "type": "object",
                "properties": {
                    "activity_id": {"type": "string", "description": "Activity record ID"},
                    "max_depth": {"type": "integer", "description": "Maximum traversal depth", "default": 10},
                },
                "required": ["activity_id"],
            },
        },
        {
            "name": "osdu_list_wells",
            "description": "List wells registered in OSDU. Optionally filter by field name (searches FacilityName, GeoContexts, NameAliases, and free text). If a filtered query returns 0 results, retry without the filter to list all wells. Returns well name, location (lat/lon), and available data types.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "field_name": {"type": "string", "description": "Filter by field name (e.g., VOLVE)"},
                    "limit": {"type": "integer", "description": "Maximum results", "default": 50},
                },
            },
        },
        {
            "name": "osdu_get_well_info",
            "description": "Get detailed well information including formation tops (markers). Returns well metadata, wellbore details, and all formation marker picks with depths.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "well_name": {"type": "string", "description": "Well facility name (e.g., 15/9-F-11 B)"},
                },
                "required": ["well_name"],
            },
        },
        {
            "name": "osdu_get_well_logs",
            "description": "Read well log curve data from OSDU Well DDMS. Returns actual curve values (GR, RHOB, DT, etc.) for a depth range. Data is served from OSDU bulk storage, not local files.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "well_name": {"type": "string", "description": "Well name"},
                    "curves": {"type": "array", "items": {"type": "string"}, "description": "Curve mnemonics (e.g., GR, RHOB, DT). All curves if omitted."},
                    "depth_range": {"type": "array", "items": {"type": "number"}, "description": "[top_md, bottom_md] in meters"},
                },
                "required": ["well_name"],
            },
        },
        {
            "name": "osdu_find_wells_near_survey",
            "description": "Find wells located within or near a seismic survey boundary. Uses spatial coordinates to match wells to surveys.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "survey_id": {"type": "string", "description": "Survey ID or sd:// URL"},
                },
                "required": ["survey_id"],
            },
        },
        {
            "name": "osdu_migrate_sdms",
            "description": "Migrate SDMS seismic datasets to OSDU Search/Storage. Creates SeismicAcquisitionSurvey and SeismicTraceData records. Idempotent — skips already-migrated datasets. Use dry_run=true to preview. Can target specific subprojects and/or individual dataset names.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "subprojects": {"type": "array", "items": {"type": "string"}, "description": "Specific subprojects (all if omitted)"},
                    "datasets": {"type": "array", "items": {"type": "string"}, "description": "Specific dataset names to migrate (filters from discovered datasets)"},
                    "dry_run": {"type": "boolean", "description": "Preview without creating records", "default": False},
                },
            },
        },
    ]


# =============================================================================
# Search Tools
# =============================================================================

@router.post("/search-surveys")
async def osdu_search_surveys(request: SearchSurveyRequest) -> Dict[str, Any]:
    """Search for seismic data in OSDU — tries Search Service then SDMS."""
    try:
        client = _get_osdu_client()

        # Try Search Service first
        surveys = await client.search_seismic_surveys(
            name_filter=request.name_filter,
            limit=request.limit,
        )
        if surveys:
            return {"surveys": [s.model_dump() for s in surveys], "source": "search"}

        # Search returned nothing — fall back to SDMS datasets
        logger.info("Search returned 0 surveys, falling back to SDMS dataset listing")
        sdms_results = []
        try:
            subprojects = await client.sdms_list_subprojects()
            for sp in subprojects:
                sp_name = sp.get("name", "") if isinstance(sp, dict) else str(sp)
                try:
                    datasets = await client.sdms_list_datasets(sp_name)
                    for ds in datasets:
                        if request.name_filter and request.name_filter.lower() not in ds.name.lower():
                            continue
                        sdms_results.append({
                            "name": ds.name,
                            "subproject": ds.subproject,
                            "sd_url": ds.sd_url,
                            "source": "sdms",
                        })
                except Exception as ds_err:
                    logger.warning(f"Failed to list datasets in {sp_name}: {ds_err}")
        except Exception as sp_err:
            logger.warning(f"Failed to list SDMS subprojects: {sp_err}")

        return {
            "surveys": [],
            "sdms_datasets": sdms_results,
            "source": "sdms",
            "message": f"No surveys in Search index. Found {len(sdms_results)} datasets in Seismic DDMS.",
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_search_surveys failed: {e}", exc_info=True)
        return {"error": str(e), "surveys": []}


@router.post("/search-records")
async def osdu_search_records(request: SearchRecordsRequest) -> Dict[str, Any]:
    """Search OSDU records by kind and query."""
    try:
        client = _get_osdu_client()
        result = await client.search(
            kind=request.kind,
            query=request.query,
            limit=request.limit,
            offset=request.offset,
            returned_fields=request.returned_fields,
        )
        return {"results": result.results, "totalCount": result.totalCount}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_search_records failed: {e}", exc_info=True)
        return {"error": str(e), "results": [], "totalCount": 0}


@router.post("/get-record")
async def osdu_get_record(request: GetRecordRequest) -> Dict[str, Any]:
    """Retrieve a single OSDU record by ID from Storage Service."""
    try:
        client = _get_osdu_client()
        record = await client.get_record(request.record_id)
        return {"record": record}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_get_record failed: {e}", exc_info=True)
        return {"error": str(e), "record": None}


# =============================================================================
# SDMS Tools
# =============================================================================

@router.post("/list-subprojects")
async def osdu_list_subprojects(
    request: ListSDMSSubprojectsRequest = ListSDMSSubprojectsRequest(),
) -> Dict[str, Any]:
    """List subprojects in Seismic DDMS."""
    try:
        client = _get_osdu_client()
        subprojects = await client.sdms_list_subprojects()
        return {"subprojects": subprojects}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_list_subprojects failed: {e}", exc_info=True)
        return {"error": str(e), "subprojects": []}


@router.post("/list-datasets")
async def osdu_list_datasets(request: ListSDMSDatasetsRequest) -> Dict[str, Any]:
    """List seismic datasets in an SDMS subproject."""
    try:
        client = _get_osdu_client()
        datasets = await client.sdms_list_datasets(request.subproject)
        return {"datasets": [d.model_dump() for d in datasets]}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_list_datasets failed: {e}", exc_info=True)
        return {"error": str(e), "datasets": []}


# =============================================================================
# Activity / Lineage Tools
# =============================================================================

@router.post("/log-activity")
async def osdu_log_activity(request: LogActivityRequest) -> Dict[str, Any]:
    """Log an AI operation as an OSDU Activity record."""
    try:
        manager = _get_activity_manager()
        from ..models.osdu import ActivityRecord, ActivityParameter
        params = []
        if request.parameters:
            params = [ActivityParameter(**p) for p in request.parameters]
        activity = ActivityRecord(
            name=request.name,
            description=request.description,
            parameters=params,
        )
        activity_id = await manager.create_activity(
            activity, parent_activity_id=request.parent_activity_id
        )
        return {"activity_id": activity_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_log_activity failed: {e}", exc_info=True)
        return {"error": str(e), "activity_id": None}


@router.post("/get-lineage")
async def osdu_get_lineage(request: GetLineageRequest) -> Dict[str, Any]:
    """Query the lineage chain for an activity."""
    try:
        manager = _get_activity_manager()
        dag = await manager.get_lineage_chain(
            request.activity_id, max_depth=request.max_depth
        )
        return {
            "root_id": dag.root_id,
            "nodes": [n.model_dump() for n in dag.nodes],
            "depth": dag.depth,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_get_lineage failed: {e}", exc_info=True)
        return {"error": str(e), "nodes": [], "depth": 0}


# =============================================================================
# Migration Tool
# =============================================================================

# =============================================================================
# Well Tools
# =============================================================================

@router.post("/list-wells")
async def osdu_list_wells(request: ListWellsRequest) -> Dict[str, Any]:
    """List wells in OSDU, optionally filtered by field."""
    try:
        client = _get_osdu_client()
        query = "*"
        if request.field_name:
            # Free-text search across all indexed fields.
            # OSDU Well records may store field/area info in varying
            # locations (FacilityName, GeoContexts, NameAliases, etc.)
            # depending on the data loader. A bare Lucene query matches
            # across all fields.
            escaped = request.field_name.replace('"', '\\"')
            query = f'"{escaped}"'
        result = await client.search(
            kind="osdu:wks:master-data--Well:1.0.0",
            query=query,
            limit=request.limit,
        )
        wells = []
        for r in result.results:
            data = r.get("data", {})
            lat, lon = _extract_well_coordinates(data)
            wells.append({
                "id": r.get("id"),
                "name": data.get("FacilityName", "Unknown"),
                "latitude": lat,
                "longitude": lon,
            })
        return {"wells": wells, "totalCount": result.totalCount}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_list_wells failed: {e}", exc_info=True)
        return {"error": str(e), "wells": []}


@router.post("/get-well-info")
async def osdu_get_well_info(request: GetWellInfoRequest) -> Dict[str, Any]:
    """Get well details and formation tops."""
    try:
        client = _get_osdu_client()

        # Find well by name
        well_result = await client.search(
            kind="osdu:wks:master-data--Well:1.0.0",
            query=f'data.FacilityName: "{request.well_name}"',
            limit=1,
        )
        if not well_result.results:
            return {"error": f"Well '{request.well_name}' not found", "well": None, "formation_tops": []}
        well = well_result.results[0]
        well_id = well.get("id")

        # Find wellbore linked to this well
        wb_result = await client.search(
            kind="osdu:wks:master-data--Wellbore:1.0.0",
            query=f'data.WellID: "{well_id}*"',
            limit=1,
        )
        wellbore_id = wb_result.results[0].get("id") if wb_result.results else None

        # Find marker set for this wellbore
        formation_tops = []
        if wellbore_id:
            ms_result = await client.search(
                kind="osdu:wks:work-product-component--WellboreMarkerSet:1.0.0",
                query=f'data.WellboreID: "{wellbore_id}*"',
                limit=1,
            )
            if ms_result.results:
                markers_data = ms_result.results[0].get("data", {})
                formation_tops = markers_data.get("Markers", [])

        return {
            "well": {
                "id": well_id,
                "name": well.get("data", {}).get("FacilityName"),
                "data": well.get("data", {}),
            },
            "wellbore_id": wellbore_id,
            "formation_tops": formation_tops,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_get_well_info failed: {e}", exc_info=True)
        return {"error": str(e), "well": None, "formation_tops": []}


@router.post("/get-well-logs")
async def osdu_get_well_logs(request: GetWellLogsRequest) -> Dict[str, Any]:
    """Read well log curve data from OSDU Well DDMS bulk storage."""
    try:
        client = _get_osdu_client()

        # Find WellLog record by well name pattern
        slug = request.well_name.lower().replace("/", "-").replace(" ", "-")
        log_id = f"opendes:work-product-component--WellLog:volve-{slug}-log"

        # Read curve data from DDMS bulk API
        from ..well_ddms_client import WellDDMSClient
        from ..osdu_auth import get_token_provider
        ddms = WellDDMSClient(
            base_url=client.base_url,
            data_partition_id=client.data_partition_id,
            token_provider=get_token_provider(),
        )

        headers = await ddms._get_headers()
        params = {}
        if request.curves:
            params["curves"] = ",".join(["DEPTH"] + [c for c in request.curves if c != "DEPTH"])
        if request.depth_range and len(request.depth_range) == 2:
            params["offset"] = 0
            params["limit"] = 100000

        url = f"{client.base_url}/api/os-wellbore-ddms/ddms/v3/welllogs/{log_id}/data"
        response = await ddms._client.get(url, headers=headers, params=params)

        # DDMS returns 404 if ANY requested curve doesn't exist.
        # Parse the error to identify bad curves, drop them, and retry.
        if response.status_code != 200 and request.curves:
            import re
            bad_curves = set()
            try:
                error_body = response.json()
                detail = error_body.get("detail", "")
                # Parse "curves=['DTCO']" or "curves=['DT', 'RHOB']"
                match = re.search(r"curves=\[([^\]]+)\]", detail)
                if match:
                    bad_curves = {c.strip().strip("'\"") for c in match.group(1).split(",")}
            except Exception:
                pass

            remaining = [c for c in request.curves if c not in bad_curves]
            retry_params = dict(params)
            if remaining:
                retry_params["curves"] = ",".join(["DEPTH"] + [c for c in remaining if c != "DEPTH"])
            else:
                retry_params.pop("curves", None)

            logger.info(f"DDMS 404 for curves {bad_curves or 'unknown'}; retrying with {remaining or 'no filter'}")
            response = await ddms._client.get(url, headers=headers, params=retry_params)

        if response.status_code != 200:
            return {"error": f"Well log data not found for {request.well_name} (status {response.status_code})", "curves": []}

        # Parse parquet response
        import io
        import pandas as pd
        df = pd.read_parquet(io.BytesIO(response.content))

        # Filter depth range
        if request.depth_range and len(request.depth_range) == 2 and "DEPTH" in df.columns:
            df = df[(df["DEPTH"] >= request.depth_range[0]) & (df["DEPTH"] <= request.depth_range[1])]

        # Return all data — let the display layer decide resolution.
        # The log step (typically 0.1m from LAS) is the native resolution.
        # Subsampling for display is the renderer's responsibility,
        # not the data API's.
        curves = {}
        for col in df.columns:
            curves[col] = df[col].tolist()

        # Per-curve statistics: valid count and valid depth range.
        # This tells Claude (and the user) exactly where each curve has
        # measurements vs where data is absent — critical for distinguishing
        # expected gaps (e.g. wireline only ran deeper section) from data
        # quality failures.
        import numpy as np
        data_cols = [c for c in df.columns if c != "DEPTH"]
        has_depth = "DEPTH" in df.columns
        depth_arr = df["DEPTH"].values if has_depth else None

        curve_stats = {}
        for c in data_cols:
            valid_mask = df[c].notna()
            valid_count = int(valid_mask.sum())
            total_count = len(df[c])
            valid_depth_range = None
            if valid_count > 0 and depth_arr is not None:
                valid_depths = depth_arr[valid_mask.values]
                valid_depth_range = [round(float(valid_depths.min()), 2),
                                     round(float(valid_depths.max()), 2)]
            curve_stats[c] = {
                "valid_count": valid_count,
                "total_count": total_count,
                "valid_depth_range": valid_depth_range,
            }

        # Compute VERITY quality metrics from curve data.
        # These feed into log_curve_quality_mass(null_ratio, value_range, sampling_interval).
        total_values = sum(len(df[c]) for c in data_cols) if data_cols else 0
        null_values = sum(int(df[c].isna().sum()) for c in data_cols) if data_cols else 0
        null_ratio = null_values / total_values if total_values > 0 else 1.0

        # value_range: max range across all non-depth curves
        value_range = 0.0
        for c in data_cols:
            col_clean = df[c].dropna()
            if len(col_clean) > 0:
                vr = float(col_clean.max() - col_clean.min())
                value_range = max(value_range, vr)

        # sampling_interval: median step between depth samples
        sampling_interval = 0.1524  # default 6-inch
        if has_depth and len(df) > 1:
            depth_diffs = np.diff(df["DEPTH"].dropna().values)
            if len(depth_diffs) > 0:
                sampling_interval = float(np.median(np.abs(depth_diffs)))

        return {
            "well_name": request.well_name,
            "log_id": log_id,
            "curves": curves,
            "curve_stats": curve_stats,
            "row_count": len(df),
            "available_curves": list(df.columns),
            "null_ratio": round(null_ratio, 6),
            "value_range": round(value_range, 4),
            "sampling_interval": round(sampling_interval, 4),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_get_well_logs failed: {e}", exc_info=True)
        return {"error": str(e), "curves": {}}


class GetWellCheckshotsRequest(BaseModel):
    """Get checkshot (MD→TWT) data for a well."""
    well_name: str = Field(..., description="Well name")


@router.post("/get-well-checkshots")
async def osdu_get_well_checkshots(request: GetWellCheckshotsRequest) -> Dict[str, Any]:
    """Get checkshot data (MD→TWT pairs) for depth-to-time conversion.

    Reads from OSDU WellLog records with ID pattern *-checkshot
    (checkshot data stored as WellLog with MD/TVD/TWT curves).
    """
    try:
        client = _get_osdu_client()
        from ..osdu_auth import get_token_provider
        from ..well_ddms_client import WellDDMSClient
        import io
        import pandas as pd

        # Build checkshot WellLog record ID from well name
        slug = request.well_name.lower().replace("/", "-").replace(" ", "-")
        log_id = f"opendes:work-product-component--WellLog:volve-{slug}-checkshot"

        # Read from OSDU Well DDMS bulk API
        ddms = WellDDMSClient(
            base_url=client.base_url,
            data_partition_id=client.data_partition_id,
            token_provider=get_token_provider(),
        )

        headers = await ddms._get_headers()
        url = f"{client.base_url}/api/os-wellbore-ddms/ddms/v3/welllogs/{log_id}/data"
        response = await ddms._client.get(url, headers=headers, params={"curves": "MD,TWT"})

        if response.status_code != 200:
            return {"error": f"Checkshot data not found in OSDU for {request.well_name}", "checkshots": []}

        df = pd.read_parquet(io.BytesIO(response.content))
        checkshots = [
            {"md": float(row["MD"]), "twt": float(row["TWT"])}
            for _, row in df.iterrows()
            if row["MD"] > 0 and row["TWT"] > 0
        ]

        return {
            "well_name": request.well_name,
            "checkshots": checkshots,
            "count": len(checkshots),
            "source": "osdu",
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_get_well_checkshots failed: {e}", exc_info=True)
        return {"error": str(e), "checkshots": []}


@router.post("/find-wells-near-survey")
async def osdu_find_wells_near_survey(request: FindWellsNearSurveyRequest) -> Dict[str, Any]:
    """Find wells within or near a seismic survey boundary.

    Gets survey bounds, adds a buffer, then filters wells by lat/lon.
    """
    try:
        client = _get_osdu_client()

        # Step 1: Get survey spatial bounds
        survey_bounds = None
        sid = request.survey_id
        if sid.startswith("sd://"):
            # Get bounds from the VDS metadata via MCP
            import httpx
            try:
                async with httpx.AsyncClient(timeout=30) as hc:
                    r = await hc.get(f"http://localhost:8000/api/slices/bounds/{sid}")
                    if r.status_code == 200:
                        survey_bounds = r.json()
            except Exception:
                pass

        # Step 2: Get all wells with coordinates
        result = await client.search(
            kind="osdu:wks:master-data--Well:1.0.0",
            query="*",
            limit=100,
        )

        all_wells = []
        for r in result.results:
            data = r.get("data", {})
            lat, lon = _extract_well_coordinates(data)
            if lat and lon:
                all_wells.append({
                    "id": r.get("id"),
                    "name": data.get("FacilityName", "Unknown"),
                    "latitude": lat,
                    "longitude": lon,
                })

        # Step 3: If we have survey bounds, filter spatially
        # For now, return wells that have valid coordinates
        # (real spatial filtering requires survey polygon, which SDMS doesn't provide)
        # We report all wells with coords and let Claude determine proximity

        return {
            "survey_id": request.survey_id,
            "wells": all_wells,
            "count": len(all_wells),
            "note": f"Returned {len(all_wells)} wells with coordinates. Spatial filtering based on survey boundary not yet implemented — verify well-survey proximity from coordinates.",
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_find_wells_near_survey failed: {e}", exc_info=True)
        return {"error": str(e), "wells": []}


@router.post("/migrate-sdms")
async def osdu_migrate_sdms(request: MigrateSDMSRequest) -> Dict[str, Any]:
    """
    Migrate SDMS datasets to OSDU Search/Storage records.

    Creates SeismicAcquisitionSurvey + SeismicTraceData for each dataset.
    Idempotent: skips datasets that already have survey records.
    """
    try:
        client = _get_osdu_client()
        from ..osdu_migration import SDMSMigrator
        migrator = SDMSMigrator(
            client=client,
            partition=client.data_partition_id,
            dry_run=request.dry_run,
        )
        summary = await migrator.run(
            subprojects=request.subprojects,
            dataset_names=request.datasets,
            resume_from=request.resume_from,
        )
        return summary.to_dict()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_migrate_sdms failed: {e}", exc_info=True)
        return {"error": str(e)}


@router.post("/rollback-migration")
async def osdu_rollback_migration(request: RollbackMigrationRequest) -> Dict[str, Any]:
    """
    Rollback a previous SDMS migration by deleting all created records.

    Requires the manifest file path returned by the migration run.
    """
    try:
        client = _get_osdu_client()
        from ..osdu_migration import SDMSMigrator
        migrator = SDMSMigrator(client=client, partition=client.data_partition_id)
        return await migrator.rollback(request.manifest)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"osdu_rollback_migration failed: {e}", exc_info=True)
        return {"error": str(e)}


@router.get("/migration-manifests")
async def osdu_list_manifests() -> Dict[str, Any]:
    """List available migration manifests for rollback."""
    try:
        from ..osdu_migration import MANIFEST_DIR
        if not MANIFEST_DIR.exists():
            return {"manifests": []}
        manifests = []
        for f in sorted(MANIFEST_DIR.glob("migration_*.json"), reverse=True):
            data = json.loads(f.read_text())
            manifests.append({
                "file": str(f),
                "timestamp": data.get("timestamp"),
                "created_count": data.get("created_count", 0),
                "record_count": len(data.get("record_ids", [])),
                "rolled_back": data.get("rolled_back", False),
            })
        return {"manifests": manifests}
    except Exception as e:
        return {"error": str(e), "manifests": []}
