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
