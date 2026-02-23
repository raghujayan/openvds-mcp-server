"""
DataHub Tools API Router

Provides tool endpoints for Claude to interact with DataHub:
- List and inspect data providers
- Browse and search datasets
- List VDS datasets
- Get credentials for data access
- Request data (trigger conversions)
- Upload VDS to cloud storage
"""

import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from fastapi import APIRouter, HTTPException

from ..datahub_client import get_datahub_client
from ..settings_store import get_settings_store

logger = logging.getLogger("datahub-tools")

router = APIRouter(prefix="/api/tools/datahub", tags=["datahub-tools"])


# =============================================================================
# Helpers
# =============================================================================

def _get_authenticated_client():
    """Create a DataHubClient using the current settings and auth token."""
    from .settings import get_datahub_token
    store = get_settings_store()
    url = store.get_datahub_url()
    token = get_datahub_token()
    return get_datahub_client(base_url=url, token=token)


# =============================================================================
# Request Models
# =============================================================================

class ListProvidersRequest(BaseModel):
    pass  # No parameters needed


class GetProviderRequest(BaseModel):
    provider_id: str = Field(..., description="Data provider ID")


class BrowseDataRequest(BaseModel):
    provider_id: Optional[str] = Field(None, description="Data provider ID (uses default if not specified)")
    path: Optional[str] = Field("", description="Path within the provider to browse")
    folders_only: bool = Field(False, description="Only return folders")


class ListVDSRequest(BaseModel):
    provider_id: Optional[str] = Field(None, description="Data provider ID (uses default if not specified)")
    path: Optional[str] = Field("", description="Path prefix to filter")


class SearchDataRequest(BaseModel):
    provider_id: Optional[str] = Field(None, description="Data provider ID (uses default if not specified)")
    filter: Optional[str] = Field("", description="Filter objects by name")
    data_types: Optional[List[str]] = Field(None, description="Data types to filter (e.g., ['volume', 'fault', 'horizon'])")
    formats: Optional[List[str]] = Field(None, description="Data formats to filter (e.g., ['vds', 'segy'])")
    path: Optional[str] = Field("", description="Path prefix")
    limit: int = Field(100, description="Maximum results to return")
    offset: int = Field(0, description="Offset for pagination")


class GetCredentialsRequest(BaseModel):
    provider_id: Optional[str] = Field(None, description="Data provider ID (returns default provider credentials if not specified)")


class RequestDataRequest(BaseModel):
    name: str = Field("", description="Name of the data requested")
    path: str = Field("", description="Path to the data")
    dataset_id: str = Field("", description="Dataset ID (alternative to name+path)")
    format: str = Field("vds", description="Data format (e.g., 'vds', 'segy')")
    data_type: str = Field("volume", description="Data type (e.g., 'volume', 'fault', 'horizon')")
    force_new: bool = Field(False, description="Force new data request/conversion")


class GetDatasetInfoRequest(BaseModel):
    dataset_id: str = Field(..., description="DataHub dataset ID")


class UploadVDSRequest(BaseModel):
    source_path: str = Field(..., description="Local VDS path (e.g., /Volumes/FATSO/VDS/survey.vds)")
    data_provider_id: str = Field(..., description="Destination data provider ID")
    destination_name: Optional[str] = Field(None, description="Name for VDS in cloud (defaults to source name)")


# =============================================================================
# Tool Endpoints
# =============================================================================

@router.post("/list-providers")
async def list_providers(request: ListProvidersRequest) -> Dict[str, Any]:
    """
    List available cloud storage data providers from DataHub.

    Returns AWS S3 buckets, Azure containers, and other storage locations
    accessible through DataHub.
    """
    try:
        client = _get_authenticated_client()
        store = get_settings_store()
        default_provider = store.get_scaleout_data_provider_id()

        providers = await client.list_data_providers()

        return {
            "count": len(providers),
            "default_provider_id": default_provider,
            "providers": [
                {
                    "id": p.id,
                    "name": p.name,
                    "type": p.type,
                    "url": p.url,
                    "bucket": p.bucket,
                    "container": p.container,
                    "region": p.region,
                    "is_default": p.id == default_provider
                }
                for p in providers
            ]
        }
    except Exception as e:
        logger.error(f"Error listing data providers: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/get-provider")
async def get_provider(request: GetProviderRequest) -> Dict[str, Any]:
    """
    Get detailed information about a specific data provider.
    """
    try:
        client = _get_authenticated_client()
        result = await client.get_data_provider_by_id(request.provider_id)
        return result
    except Exception as e:
        logger.error(f"Error getting data provider {request.provider_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/browse-data")
async def browse_data(request: BrowseDataRequest) -> Dict[str, Any]:
    """
    Browse folders and datasets in a data provider path.

    Returns the contents of a directory in the data provider,
    including subfolders and data items.
    """
    try:
        client = _get_authenticated_client()
        store = get_settings_store()

        provider_id = request.provider_id or store.get_scaleout_data_provider_id()
        if not provider_id:
            return {
                "error": "No data provider specified and no default configured. Use datahub_list_providers first.",
                "items": []
            }

        result = await client.list_data_items(
            dp_id=provider_id,
            path=request.path or "",
            data_type=None
        )

        items = result.get("result", [])

        # Separate folders and datasets
        folders = []
        datasets = []
        for item in items:
            item_info = {
                "name": item.get("name", ""),
                "path": item.get("path", ""),
                "type": item.get("type", ""),
                "size": item.get("size"),
                "modified": item.get("modified"),
            }

            if item.get("type") == "folder" or item.get("is_folder"):
                if not request.folders_only or True:
                    folders.append(item_info)
            else:
                if not request.folders_only:
                    datasets.append(item_info)

        return {
            "provider_id": provider_id,
            "path": request.path or "/",
            "folder_count": len(folders),
            "dataset_count": len(datasets),
            "folders": folders,
            "datasets": datasets
        }
    except Exception as e:
        logger.error(f"Error browsing data: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/list-vds")
async def list_vds(request: ListVDSRequest) -> Dict[str, Any]:
    """
    List VDS datasets available in a data provider.

    VDS datasets are identified by having a VolumeDataLayout.json file
    or a .vds extension.
    """
    try:
        client = _get_authenticated_client()
        store = get_settings_store()

        provider_id = request.provider_id or store.get_scaleout_data_provider_id()
        if not provider_id:
            return {
                "error": "No data provider specified and no default configured. Use datahub_list_providers first.",
                "count": 0,
                "datasets": []
            }

        datasets = await client.list_vds_datasets(
            dp_id=provider_id,
            path=request.path or ""
        )

        return {
            "provider_id": provider_id,
            "path": request.path,
            "count": len(datasets),
            "datasets": [
                {
                    "name": d.name,
                    "path": d.path,
                    "url": d.url,
                    "size": d.size,
                    "modified": d.modified
                }
                for d in datasets
            ],
            "note": "Use the 'url' field as 'vds_url' when creating ScaleOut workflows"
        }
    except Exception as e:
        logger.error(f"Error listing VDS datasets: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/search-data")
async def search_data(request: SearchDataRequest) -> Dict[str, Any]:
    """
    Search data items in a provider with optional type and format filters.
    """
    try:
        client = _get_authenticated_client()
        store = get_settings_store()

        provider_id = request.provider_id or store.get_scaleout_data_provider_id()
        if not provider_id:
            return {
                "error": "No data provider specified and no default configured.",
                "items": []
            }

        # Build params for the raw request
        params: Dict[str, Any] = {"dp_id": provider_id}
        if request.path:
            params["path"] = request.path
        if request.filter:
            params["filter"] = request.filter
        if request.data_types:
            params["types"] = request.data_types
        if request.formats:
            params["formats"] = request.formats
        if request.limit:
            params["limit"] = request.limit
        if request.offset:
            params["offset"] = request.offset

        result = await client._request("GET", "/request-data-list", params=params)

        items = result.get("result", [])

        return {
            "provider_id": provider_id,
            "filter": request.filter,
            "count": len(items),
            "items": [
                {
                    "name": item.get("name", ""),
                    "path": item.get("path", ""),
                    "type": item.get("type", ""),
                    "format": item.get("format", ""),
                    "size": item.get("size"),
                    "modified": item.get("modified"),
                    "dataset_id": item.get("dataset_id", ""),
                }
                for item in items
            ]
        }
    except Exception as e:
        logger.error(f"Error searching data: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/get-credentials")
async def get_credentials(request: GetCredentialsRequest) -> Dict[str, Any]:
    """
    Get access credentials for a data provider.

    Returns temporary credentials (access keys, tokens) for direct
    access to the provider's storage (S3, Azure, etc.).
    """
    try:
        client = _get_authenticated_client()
        result = await client.get_credentials(dp_id=request.provider_id)
        return result
    except Exception as e:
        logger.error(f"Error getting credentials: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/request-data")
async def request_data(request: RequestDataRequest) -> Dict[str, Any]:
    """
    Request data access, which may trigger data conversion for some providers.

    For example, requesting SEG-Y data in VDS format will start a conversion job.
    """
    try:
        client = _get_authenticated_client()
        result = await client.request_data(
            name=request.name,
            path=request.path,
            dataset_id=request.dataset_id,
            format=request.format,
            data_type=request.data_type,
            force_new=request.force_new
        )
        return result
    except Exception as e:
        logger.error(f"Error requesting data: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/get-dataset-info")
async def get_dataset_info(request: GetDatasetInfoRequest) -> Dict[str, Any]:
    """
    Get information about a specific dataset including its URL and provider.
    """
    try:
        client = _get_authenticated_client()
        result = await client.get_dataset_info(dataset_id=request.dataset_id)
        return result
    except Exception as e:
        logger.error(f"Error getting dataset info: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/upload-vds")
async def upload_vds_to_cloud(request: UploadVDSRequest) -> Dict[str, Any]:
    """
    Upload a VDS dataset from local storage to a cloud data provider.

    Uses VDSCopy to transfer VDS data from local sources (e.g., FATSO)
    to cloud storage for ScaleOut processing.
    """
    try:
        from ..vds_object_store import get_vds_object_store_manager
        from ..job_tracker import get_job_tracker
        from pathlib import Path

        # Validate source path exists
        source_path = Path(request.source_path)
        if not source_path.exists():
            raise HTTPException(
                status_code=400,
                detail=f"Source path does not exist: {request.source_path}"
            )

        # Determine destination name
        dest_name = request.destination_name or source_path.name

        # Get DataHub client for credentials
        client = _get_authenticated_client()

        # Get destination credentials from DataHub
        try:
            creds = await client.get_credentials(request.data_provider_id)
        except Exception as e:
            logger.warning(f"Could not get credentials from DataHub: {e}")
            creds = {}

        # Get destination URL
        dest_base_url = await client.get_data_provider_url(request.data_provider_id)
        if not dest_base_url:
            raise HTTPException(
                status_code=400,
                detail=f"Could not determine URL for data provider: {request.data_provider_id}"
            )

        dest_url = f"{dest_base_url}/{dest_name}"

        # Start VDSCopy job
        manager = get_vds_object_store_manager()
        job_id = await manager.start_upload(
            survey_id=dest_name,
            source_path=str(source_path),
            destination_url=dest_url,
            credentials=creds
        )

        return {
            "status": "started",
            "job_id": job_id,
            "source_path": str(source_path),
            "destination_url": dest_url,
            "data_provider_id": request.data_provider_id,
            "message": f"VDSCopy job started. Check status with datahub_job_status or scaleout_job_status tool.",
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading VDS: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Tool Definitions for Claude
# =============================================================================

def get_datahub_tool_definitions() -> List[Dict[str, Any]]:
    """
    Get DataHub tool definitions in Claude/Anthropic format for chat integration.
    """
    return [
        {
            "name": "datahub_list_providers",
            "description": "List available cloud storage data providers (AWS S3 buckets, Azure containers, etc.) from DataHub. Use this to discover what storage locations are available for browsing data or uploading VDS.",
            "input_schema": {
                "type": "object",
                "properties": {},
                "required": []
            }
        },
        {
            "name": "datahub_get_provider",
            "description": "Get detailed information about a specific data provider by ID, including its type, URL, bucket, region, and capabilities.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "provider_id": {
                        "type": "string",
                        "description": "Data provider ID (from datahub_list_providers)"
                    }
                },
                "required": ["provider_id"]
            }
        },
        {
            "name": "datahub_browse_data",
            "description": "Browse folders and datasets in a data provider path. Use this to navigate the directory structure of a cloud storage location.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "provider_id": {
                        "type": "string",
                        "description": "Data provider ID (uses default if not specified)"
                    },
                    "path": {
                        "type": "string",
                        "description": "Path within the provider to browse (e.g., '_qa/' or 'surveys/2024/')"
                    },
                    "folders_only": {
                        "type": "boolean",
                        "description": "Only return folders (skip individual files)"
                    }
                },
                "required": []
            }
        },
        {
            "name": "datahub_list_vds",
            "description": "List VDS datasets available in a cloud data provider. VDS datasets are identified by having a VolumeDataLayout.json file or .vds extension. Use this to find VDS data for ScaleOut workflows.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "provider_id": {
                        "type": "string",
                        "description": "Data provider ID (uses default if not specified)"
                    },
                    "path": {
                        "type": "string",
                        "description": "Optional path prefix to filter datasets"
                    }
                },
                "required": []
            }
        },
        {
            "name": "datahub_search_data",
            "description": "Search data items in a provider with optional type/format filters. Supports filtering by data type (volume, fault, horizon) and format (vds, segy).",
            "input_schema": {
                "type": "object",
                "properties": {
                    "provider_id": {
                        "type": "string",
                        "description": "Data provider ID (uses default if not specified)"
                    },
                    "filter": {
                        "type": "string",
                        "description": "Filter objects by name (search term)"
                    },
                    "data_types": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Data types to filter (e.g., ['volume', 'fault', 'horizon'])"
                    },
                    "formats": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Data formats to filter (e.g., ['vds', 'segy'])"
                    },
                    "path": {
                        "type": "string",
                        "description": "Path prefix to search within"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum results to return (default 100)"
                    },
                    "offset": {
                        "type": "integer",
                        "description": "Offset for pagination"
                    }
                },
                "required": []
            }
        },
        {
            "name": "datahub_get_credentials",
            "description": "Get temporary access credentials for a data provider's cloud storage. Returns access keys, tokens, etc. for direct S3/Azure access.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "provider_id": {
                        "type": "string",
                        "description": "Data provider ID (returns default provider credentials if not specified)"
                    }
                },
                "required": []
            }
        },
        {
            "name": "datahub_request_data",
            "description": "Request data access from DataHub, which may trigger data conversion (e.g., SEG-Y to VDS). Returns access information for the requested data.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Name of the data requested"
                    },
                    "path": {
                        "type": "string",
                        "description": "Path to the data"
                    },
                    "dataset_id": {
                        "type": "string",
                        "description": "Dataset ID (alternative to name+path)"
                    },
                    "format": {
                        "type": "string",
                        "description": "Desired data format (e.g., 'vds', 'segy'). Default: 'vds'"
                    },
                    "data_type": {
                        "type": "string",
                        "description": "Data type (e.g., 'volume', 'fault', 'horizon'). Default: 'volume'"
                    },
                    "force_new": {
                        "type": "boolean",
                        "description": "Force new data request/conversion even if cached"
                    }
                },
                "required": []
            }
        },
        {
            "name": "datahub_get_dataset_info",
            "description": "Get information about a specific dataset by its ID, including the data URL and provider details.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "dataset_id": {
                        "type": "string",
                        "description": "DataHub dataset ID"
                    }
                },
                "required": ["dataset_id"]
            }
        },
        {
            "name": "datahub_upload_vds",
            "description": "Upload a VDS dataset from local storage (e.g., FATSO, Hue) to a cloud data provider using VDSCopy. Use datahub_list_providers first to find the destination.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "source_path": {
                        "type": "string",
                        "description": "Local VDS path (e.g., /Volumes/FATSO/VDS/survey.vds)"
                    },
                    "data_provider_id": {
                        "type": "string",
                        "description": "Destination data provider ID from datahub_list_providers"
                    },
                    "destination_name": {
                        "type": "string",
                        "description": "Optional name for the VDS in cloud storage (defaults to source file name)"
                    }
                },
                "required": ["source_path", "data_provider_id"]
            }
        }
    ]


# =============================================================================
# Tool Dispatcher
# =============================================================================

async def execute_datahub_tool(tool_name: str, tool_input: Dict[str, Any]) -> Dict[str, Any]:
    """
    Execute a DataHub tool and return the result.

    Args:
        tool_name: Name of the DataHub tool
        tool_input: Tool input parameters

    Returns:
        Tool result as a dict
    """
    try:
        if tool_name == "datahub_list_providers":
            return await list_providers(ListProvidersRequest(**tool_input))

        elif tool_name == "datahub_get_provider":
            return await get_provider(GetProviderRequest(**tool_input))

        elif tool_name == "datahub_browse_data":
            return await browse_data(BrowseDataRequest(**tool_input))

        elif tool_name == "datahub_list_vds":
            return await list_vds(ListVDSRequest(**tool_input))

        elif tool_name == "datahub_search_data":
            return await search_data(SearchDataRequest(**tool_input))

        elif tool_name == "datahub_get_credentials":
            return await get_credentials(GetCredentialsRequest(**tool_input))

        elif tool_name == "datahub_request_data":
            return await request_data(RequestDataRequest(**tool_input))

        elif tool_name == "datahub_get_dataset_info":
            return await get_dataset_info(GetDatasetInfoRequest(**tool_input))

        elif tool_name == "datahub_upload_vds":
            return await upload_vds_to_cloud(UploadVDSRequest(**tool_input))

        else:
            return {"error": f"Unknown DataHub tool: {tool_name}"}

    except Exception as e:
        logger.error(f"DataHub tool error ({tool_name}): {e}", exc_info=True)
        return {"error": str(e)}
