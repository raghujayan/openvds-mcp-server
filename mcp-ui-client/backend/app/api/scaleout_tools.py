"""
ScaleOut Tools API Router

Provides tool endpoints for Claude to interact with ScaleOut:
- List plugins and workflows
- Suggest processing chains
- Create and configure workflows
- Configure VDS inputs from GeoAgent
"""

import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from fastapi import APIRouter, HTTPException

from ..scaleout_client import get_scaleout_client
from ..settings_store import get_settings_store
from ..datahub_client import get_datahub_client


def get_vds_base_url() -> str:
    """Get the VDS base URL from settings, with fallback to default"""
    try:
        store = get_settings_store()
        url = store.get_scaleout_data_provider_url()
        if url:
            return url
    except Exception:
        pass
    # Fallback to default
    return "https://bluware-vds-us-east-1.s3.us-east-1.amazonaws.com"


# S3 base URL for VDS datasets used by ScaleOut
# This is the object store where VDS data is hosted
# NOTE: Now loaded from settings via get_vds_base_url()
VDS_S3_BASE_URL = "https://bluware-vds-us-east-1.s3.us-east-1.amazonaws.com"


def to_full_vds_url(path_or_url: str, base_url: Optional[str] = None) -> str:
    """
    Convert a VDS path to a full URL if needed.

    If the input is already a full URL (starts with http/https), returns as-is.
    Otherwise, prepends the configured base URL.

    Args:
        path_or_url: VDS path or full URL
        base_url: Optional base URL override. If not provided, uses settings.

    Examples:
        "_qa/BO_Parihaka3D_t10.00.vds" -> "https://bluware-vds-us-east-1.s3.us-east-1.amazonaws.com/_qa/BO_Parihaka3D_t10.00.vds"
        "https://..." -> "https://..." (unchanged)
    """
    if not path_or_url:
        return path_or_url

    if path_or_url.startswith("http://") or path_or_url.startswith("https://"):
        return path_or_url

    # Get base URL from parameter or settings
    vds_base = base_url or get_vds_base_url()

    # Remove leading slash if present
    clean_path = path_or_url.lstrip("/")
    return f"{vds_base}/{clean_path}"


def extract_vds_path_from_url(url: str, base_url: Optional[str] = None) -> str:
    """
    Extract the VDS path from a full URL.

    Args:
        url: Full VDS URL
        base_url: Optional base URL to strip. If not provided, uses settings.

    Example:
        "https://bluware-vds-us-east-1.s3.us-east-1.amazonaws.com/_qa/BO_Parihaka3D_t10.00.vds"
        -> "_qa/BO_Parihaka3D_t10.00.vds"
    """
    if not url:
        return url

    # Get base URL from parameter or settings
    vds_base = base_url or get_vds_base_url()

    if url.startswith(vds_base):
        return url[len(vds_base):].lstrip("/")

    # Also try the default hardcoded URL for backwards compatibility
    if url.startswith(VDS_S3_BASE_URL) and vds_base != VDS_S3_BASE_URL:
        return url[len(VDS_S3_BASE_URL):].lstrip("/")

    return url
from ..scaleout_catalog import get_plugin_catalog, suggest_plugins_for_goal
from ..workflow_templates import get_workflow_templates, get_template_by_id
from ..job_tracker import get_job_tracker, JobStatus

logger = logging.getLogger("scaleout-tools")

router = APIRouter(prefix="/api/tools/scaleout", tags=["scaleout-tools"])


# =============================================================================
# Request/Response Models
# =============================================================================

class ListPluginsRequest(BaseModel):
    category: Optional[str] = Field(None, description="Filter by category (e.g., 'attributes', 'filters')")
    search: Optional[str] = Field(None, description="Search in plugin names and descriptions")


class ListWorkflowsRequest(BaseModel):
    show_internal: bool = Field(False, description="Include internal workflows")


class SuggestWorkflowRequest(BaseModel):
    goal: str = Field(..., description="Analysis goal (e.g., 'fault detection', 'amplitude analysis')")
    survey_info: Optional[Dict[str, Any]] = Field(None, description="Optional survey metadata for context")


class CreateWorkflowRequest(BaseModel):
    name: str = Field(..., description="Workflow name")
    template_id: Optional[str] = Field(None, description="Template to use")
    vds_url: Optional[str] = Field(None, description="Remote VDS path (e.g., '_qa/BO_Parihaka3D_t10.00.vds')")


class ListAvailableVDSRequest(BaseModel):
    pass  # No parameters needed


class AddPluginRequest(BaseModel):
    workflow_id: str = Field(..., description="Workflow ID")
    plugin_name: str = Field(..., description="Plugin internal name")
    properties: Optional[Dict[str, Any]] = Field(None, description="Plugin properties")
    connect_to: Optional[str] = Field(None, description="ScopedID to connect input to")


class ConfigureVDSInputRequest(BaseModel):
    workflow_id: str = Field(..., description="Workflow ID")
    survey_id: str = Field(..., description="GeoAgent survey ID")
    wait_for_upload: bool = Field(False, description="Wait for VDSCopy to complete if upload needed")


class GetWorkflowRequest(BaseModel):
    workflow_id: str = Field(..., description="Workflow ID")


# =============================================================================
# Tool Endpoints
# =============================================================================

@router.post("/list-plugins")
async def list_plugins(request: ListPluginsRequest) -> Dict[str, Any]:
    """
    List available ScaleOut processing plugins.

    Returns categorized list of 82+ seismic processing plugins including:
    - Seismic attributes (coherence, variance, curvature, etc.)
    - Filters (bandpass, AGC, structure-oriented)
    - Spectral decomposition
    - And many more
    """
    try:
        client = get_scaleout_client()
        plugins = await client.list_plugins()

        # Get catalog for categorization
        catalog = get_plugin_catalog()

        # Apply filters
        if request.category:
            plugins = [p for p in plugins if catalog.get_category(p.get("internalName", "")) == request.category]

        if request.search:
            search_lower = request.search.lower()
            plugins = [
                p for p in plugins
                if search_lower in p.get("name", "").lower()
                or search_lower in p.get("description", "").lower()
                or search_lower in p.get("internalName", "").lower()
            ]

        # Group by category
        categorized = {}
        for plugin in plugins:
            internal_name = plugin.get("internalName", "")
            category = catalog.get_category(internal_name) or "other"
            if category not in categorized:
                categorized[category] = []
            categorized[category].append({
                "name": plugin.get("name", ""),
                "internal_name": internal_name,
                "description": plugin.get("description", ""),
                "use_cases": catalog.get_use_cases(internal_name)
            })

        return {
            "total_count": len(plugins),
            "categories": list(categorized.keys()),
            "plugins_by_category": categorized
        }

    except Exception as e:
        logger.error(f"Error listing plugins: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/list-workflows")
async def list_workflows(request: ListWorkflowsRequest) -> Dict[str, Any]:
    """
    List existing ScaleOut workflows.

    Returns all workflows with their basic information.
    """
    try:
        client = get_scaleout_client()
        workflows = await client.list_workflows(show_internal=request.show_internal)

        workflow_list = []
        for wf in workflows:
            workflow_list.append({
                "id": wf.get("workflowID") or wf.get("_id") or wf.get("id"),
                "name": wf.get("workflowName") or wf.get("name", "Unnamed"),
                "revision": wf.get("latestWorkflowRevision") or wf.get("revision", 0),
                "plugin_count": len(wf.get("plugins", [])),
                "internal": wf.get("internal", False),
                "created_at": wf.get("createdAt"),
                "updated_at": wf.get("updatedAt")
            })

        return {
            "count": len(workflow_list),
            "workflows": workflow_list
        }

    except Exception as e:
        logger.error(f"Error listing workflows: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/get-workflow")
async def get_workflow(request: GetWorkflowRequest) -> Dict[str, Any]:
    """
    Get detailed workflow information including all plugins and connections.
    """
    try:
        client = get_scaleout_client()
        response = await client.get_workflow(request.workflow_id)

        # Handle nested workflow structure
        workflow = response.get("workflow", response)

        # Parse plugins from nodes
        plugins = []
        for node in workflow.get("nodes", []):
            plugin_info = node.get("pluginInfo", {})
            plugins.append({
                "scoped_id": node.get("scopedID"),
                "internal_name": plugin_info.get("internalName"),
                "name": node.get("name") or plugin_info.get("name"),
                "plugin_type": plugin_info.get("pluginType"),
                "description": plugin_info.get("description"),
                "inputs_count": node.get("inputsCount", 0),
                "outputs_count": node.get("outputsCount", 0),
                "connected": node.get("connected", False),
                "error": node.get("errorString", "")
            })

        # Parse connections from edges
        connections = []
        for edge in workflow.get("edges", []):
            connections.append({
                "source_id": edge.get("sourceScopedID"),
                "target_id": edge.get("destinationScopedID"),
                "input_name": edge.get("destinationInputDescriptorID")
            })

        return {
            "id": request.workflow_id,
            "plugin_count": len(plugins),
            "connection_count": len(connections),
            "plugins": plugins,
            "connections": connections
        }

    except Exception as e:
        logger.error(f"Error getting workflow: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/suggest-workflow")
async def suggest_workflow(request: SuggestWorkflowRequest) -> Dict[str, Any]:
    """
    Suggest a processing workflow based on analysis goal.

    Analyzes the user's goal and recommends appropriate plugins and connections.
    """
    try:
        # Get suggestions from catalog
        suggestions = suggest_plugins_for_goal(request.goal)

        # Get matching templates
        templates = get_workflow_templates()
        matching_templates = []
        goal_lower = request.goal.lower()

        for template in templates:
            if any(kw in goal_lower for kw in template.get("keywords", [])):
                matching_templates.append({
                    "id": template["id"],
                    "name": template["name"],
                    "description": template["description"],
                    "plugins": template["plugins"]
                })

        return {
            "goal": request.goal,
            "suggested_plugins": suggestions["plugins"],
            "processing_chain": suggestions["chain"],
            "explanation": suggestions["explanation"],
            "matching_templates": matching_templates,
            "recommendations": suggestions.get("recommendations", [])
        }

    except Exception as e:
        logger.error(f"Error suggesting workflow: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/create-workflow")
async def create_workflow(request: CreateWorkflowRequest) -> Dict[str, Any]:
    """
    Create a new ScaleOut workflow.

    Optionally creates from a template and/or connects a Remote VDS input.
    The vds_url can be a relative path or full URL - it will be converted to full URL automatically.
    """
    try:
        client = get_scaleout_client()

        # Create the workflow
        workflow = await client.create_workflow(name=request.name)
        workflow_id = workflow.get("workflowID") or workflow.get("_id") or workflow.get("id")

        if not workflow_id:
            logger.error(f"Failed to get workflow ID from response: {workflow}")
            raise HTTPException(status_code=500, detail="Failed to get workflow ID")

        created_plugins = []
        vds_scoped_id = None

        # Add Remote VDS if URL provided
        if request.vds_url:
            # Convert relative path to full URL if needed
            full_vds_url = to_full_vds_url(request.vds_url)
            logger.info(f"Creating Remote VDS with URL: {full_vds_url}")

            vds_plugin = await client.add_remote_vds(
                workflow_id=workflow_id,
                vds_url=full_vds_url,
                position={"x": 100, "y": 200}
            )
            vds_scoped_id = vds_plugin.get("scopedID") or vds_plugin.get("ScopedID")
            created_plugins.append({
                "name": "HueVDSRemote",
                "scoped_id": vds_scoped_id,
                "url": full_vds_url
            })

        # Apply template if specified
        if request.template_id:
            template = get_template_by_id(request.template_id)
            if template and vds_scoped_id:
                # Create processing chain from template
                chain_plugins = await client.create_processing_chain(
                    workflow_id=workflow_id,
                    source_scoped_id=vds_scoped_id,
                    plugins=template["plugins"]
                )
                for p in chain_plugins:
                    created_plugins.append({
                        "name": p.get("internalName"),
                        "scoped_id": p.get("scopedID") or p.get("ScopedID")
                    })

        return {
            "workflow_id": workflow_id,
            "name": request.name,
            "plugins_created": created_plugins,
            "template_applied": request.template_id,
            "view_url": f"http://localhost:8000/scaleout/?workflowId={workflow_id}"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating workflow: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/add-plugin")
async def add_plugin(request: AddPluginRequest) -> Dict[str, Any]:
    """
    Add a plugin to an existing workflow.

    Optionally connects to an existing plugin's output.
    """
    try:
        client = get_scaleout_client()

        # Add the plugin
        plugin = await client.add_plugin_to_workflow(
            workflow_id=request.workflow_id,
            plugin_name=request.plugin_name,
            properties=request.properties
        )

        scoped_id = plugin.get("scopedID") or plugin.get("ScopedID")

        # Connect if specified
        if request.connect_to and scoped_id:
            await client.connect_plugins(
                workflow_id=request.workflow_id,
                source_scoped_id=request.connect_to,
                target_scoped_id=scoped_id,
                input_name="VDS"
            )

        return {
            "success": True,
            "plugin_name": request.plugin_name,
            "scoped_id": scoped_id,
            "connected_to": request.connect_to
        }

    except Exception as e:
        logger.error(f"Error adding plugin: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/configure-vds-input")
async def configure_vds_input(request: ConfigureVDSInputRequest) -> Dict[str, Any]:
    """
    Configure a VDS input from GeoAgent for ScaleOut processing.

    This tool checks if the VDS is available in the object store:
    1. If available: Returns the object store URL for Remote VDS
    2. If not available: Starts a VDSCopy job to upload it

    Args:
        workflow_id: ScaleOut workflow to configure
        survey_id: GeoAgent survey identifier
        wait_for_upload: Whether to wait for upload completion

    Returns:
        VDS URL ready for ScaleOut, or upload job status
    """
    try:
        from ..vds_object_store import get_vds_object_store_manager

        manager = get_vds_object_store_manager()

        # Check if VDS exists in object store
        exists = await manager.check_exists(request.survey_id)

        if exists:
            # Get the object store URL
            vds_url = await manager.get_object_store_url(request.survey_id)

            # Add Remote VDS to workflow
            client = get_scaleout_client()
            vds_plugin = await client.add_remote_vds(
                workflow_id=request.workflow_id,
                vds_url=vds_url,
                position={"x": 100, "y": 200}
            )

            return {
                "status": "ready",
                "vds_url": vds_url,
                "scoped_id": vds_plugin.get("scopedID") or vds_plugin.get("ScopedID"),
                "message": f"VDS {request.survey_id} is available in object store"
            }

        else:
            # Need to upload - start VDSCopy job
            job_id = await manager.start_upload(request.survey_id)

            if request.wait_for_upload:
                # Wait for completion (with timeout)
                import asyncio
                max_wait = 300  # 5 minutes
                waited = 0
                interval = 5

                while waited < max_wait:
                    status = await manager.get_upload_status(job_id)
                    if status["status"] in ["completed", "failed"]:
                        break
                    await asyncio.sleep(interval)
                    waited += interval

                if status["status"] == "completed":
                    vds_url = await manager.get_object_store_url(request.survey_id)

                    # Add Remote VDS to workflow
                    client = get_scaleout_client()
                    vds_plugin = await client.add_remote_vds(
                        workflow_id=request.workflow_id,
                        vds_url=vds_url,
                        position={"x": 100, "y": 200}
                    )

                    return {
                        "status": "ready",
                        "vds_url": vds_url,
                        "scoped_id": vds_plugin.get("scopedID") or vds_plugin.get("ScopedID"),
                        "message": f"VDS {request.survey_id} uploaded successfully"
                    }
                else:
                    return {
                        "status": "upload_failed",
                        "job_id": job_id,
                        "error": status.get("error", "Upload failed"),
                        "message": "VDS upload failed"
                    }

            return {
                "status": "uploading",
                "job_id": job_id,
                "message": f"Started upload job for VDS {request.survey_id}. Check status with /api/tools/scaleout/job-status",
                "check_status_url": f"/api/tools/scaleout/job-status?job_id={job_id}"
            }

    except Exception as e:
        logger.error(f"Error configuring VDS input: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/job-status")
async def get_job_status(job_id: str) -> Dict[str, Any]:
    """
    Get status of a background job (e.g., VDSCopy upload).
    """
    try:
        tracker = get_job_tracker()
        status = await tracker.get_status(job_id)

        if not status:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

        return {
            "job_id": job_id,
            "status": status.status,
            "progress": status.progress,
            "message": status.message,
            "started_at": status.started_at.isoformat() if status.started_at else None,
            "completed_at": status.completed_at.isoformat() if status.completed_at else None,
            "result": status.result,
            "error": status.error
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting job status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/templates")
async def list_templates() -> Dict[str, Any]:
    """
    List available workflow templates.
    """
    templates = get_workflow_templates()
    return {
        "count": len(templates),
        "templates": [
            {
                "id": t["id"],
                "name": t["name"],
                "description": t["description"],
                "keywords": t.get("keywords", []),
                "plugin_count": len(t.get("plugins", []))
            }
            for t in templates
        ]
    }


@router.get("/available-vds")
async def list_available_vds() -> Dict[str, Any]:
    """
    List available VDS datasets that can be used as workflow inputs.

    Scans existing workflows to find VDS datasets that are already configured.
    Returns full URLs that can be used directly with create_workflow.
    """
    try:
        client = get_scaleout_client()
        workflows = await client.list_workflows(show_internal=False)

        vds_datasets = []
        seen_urls = set()

        for wf in workflows:
            workflow_id = wf.get("workflowID") or wf.get("_id")
            if not workflow_id:
                continue

            try:
                response = await client.get_workflow(workflow_id)
                workflow = response.get("workflow", response)

                for node in workflow.get("nodes", []):
                    plugin_info = node.get("pluginInfo", {})
                    if plugin_info.get("pluginType") == "VDSRemotePlugin":
                        # Extract ConnectionString from properties
                        properties = node.get("properties", {})
                        conn_string_prop = properties.get("ConnectionString", {})
                        vds_url = conn_string_prop.get("default") or conn_string_prop.get("value") or node.get("name", "")

                        # Convert to full URL if needed
                        full_url = to_full_vds_url(vds_url)

                        if full_url and full_url not in seen_urls:
                            seen_urls.add(full_url)
                            vds_datasets.append({
                                "url": full_url,
                                "path": extract_vds_path_from_url(full_url),
                                "from_workflow": wf.get("workflowName") or wf.get("name"),
                                "workflow_id": workflow_id
                            })
            except Exception as e:
                logger.warning(f"Error scanning workflow {workflow_id}: {e}")
                continue

        # Add known VDS datasets that are always available
        known_vds = [
            {
                "path": "_qa/BO_Parihaka3D_t10.00.vds",
                "description": "Parihaka 3D seismic survey (New Zealand)"
            },
        ]

        for kv in known_vds:
            full_url = to_full_vds_url(kv["path"])
            if full_url not in seen_urls:
                vds_datasets.append({
                    "url": full_url,
                    "path": kv["path"],
                    "description": kv.get("description", ""),
                    "from_workflow": None
                })

        return {
            "count": len(vds_datasets),
            "vds_datasets": vds_datasets,
            "note": "Use the 'url' field as 'vds_url' when creating workflows"
        }

    except Exception as e:
        logger.error(f"Error listing available VDS: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# DataHub Integration Endpoints
# =============================================================================

class ListDataProvidersRequest(BaseModel):
    pass  # No parameters needed


class ListVDSDatasetsRequest(BaseModel):
    data_provider_id: Optional[str] = Field(None, description="Data provider ID (uses default if not specified)")
    path: Optional[str] = Field("", description="Path prefix to filter")


class UploadVDSRequest(BaseModel):
    source_path: str = Field(..., description="Local VDS path (e.g., /Volumes/FATSO/VDS/survey.vds)")
    data_provider_id: str = Field(..., description="Destination data provider ID")
    destination_name: Optional[str] = Field(None, description="Name for VDS in cloud (defaults to source name)")


@router.post("/list-data-providers")
async def list_data_providers(request: ListDataProvidersRequest) -> Dict[str, Any]:
    """
    List available cloud storage locations (data providers) from DataHub.

    Returns AWS S3 buckets, Azure containers, and other storage locations
    that can store VDS datasets for ScaleOut processing.
    """
    try:
        store = get_settings_store()
        datahub_url = store.get_datahub_url()
        default_provider = store.get_scaleout_data_provider_id()

        client = get_datahub_client(base_url=datahub_url)
        providers = await client.list_data_providers()

        return {
            "datahub_url": datahub_url,
            "default_provider_id": default_provider,
            "count": len(providers),
            "providers": [
                {
                    "id": p.id,
                    "name": p.name,
                    "type": p.type,
                    "url": p.url,
                    "bucket": p.bucket,
                    "region": p.region,
                    "is_default": p.id == default_provider
                }
                for p in providers
            ]
        }
    except Exception as e:
        logger.error(f"Error listing data providers: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/list-vds-datasets")
async def list_vds_datasets_from_datahub(request: ListVDSDatasetsRequest) -> Dict[str, Any]:
    """
    List VDS datasets available in a cloud data provider via DataHub.

    VDS datasets are identified by having a VolumeDataLayout.json file.
    """
    try:
        store = get_settings_store()
        datahub_url = store.get_datahub_url()

        # Use specified provider or fall back to default
        provider_id = request.data_provider_id or store.get_scaleout_data_provider_id()

        if not provider_id:
            return {
                "error": "No data provider specified and no default configured",
                "count": 0,
                "datasets": []
            }

        client = get_datahub_client(base_url=datahub_url)

        # Get datasets from DataHub
        datasets = await client.list_vds_datasets(dp_id=provider_id, path=request.path or "")

        return {
            "data_provider_id": provider_id,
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


@router.post("/upload-vds")
async def upload_vds_to_cloud(request: UploadVDSRequest) -> Dict[str, Any]:
    """
    Upload a VDS dataset from local storage to a cloud data provider.

    Uses VDSCopy to transfer VDS data from local sources (e.g., FATSO)
    to cloud storage for ScaleOut processing.
    """
    try:
        from ..vds_object_store import get_vds_object_store_manager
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
        store = get_settings_store()
        datahub_url = store.get_datahub_url()
        client = get_datahub_client(base_url=datahub_url)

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
            "message": f"VDSCopy job started. Check status at /api/tools/scaleout/job-status?job_id={job_id}",
            "check_status_url": f"/api/tools/scaleout/job-status?job_id={job_id}"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading VDS: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Tool Definitions for Claude
# =============================================================================

def get_scaleout_tool_definitions() -> List[Dict[str, Any]]:
    """
    Get tool definitions in Claude/Anthropic format for chat integration.
    """
    return [
        {
            "name": "scaleout_list_plugins",
            "description": "List available ScaleOut seismic processing plugins. Returns 82+ plugins including attributes, filters, spectral decomposition. Use to see what processing options are available.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "Filter by category: 'attributes', 'filters', 'spectral', 'structural', 'other'"
                    },
                    "search": {
                        "type": "string",
                        "description": "Search in plugin names and descriptions"
                    }
                },
                "required": []
            }
        },
        {
            "name": "scaleout_list_workflows",
            "description": "List existing ScaleOut workflows. Shows workflow names, IDs, and plugin counts.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "show_internal": {
                        "type": "boolean",
                        "description": "Include internal/system workflows"
                    }
                },
                "required": []
            }
        },
        {
            "name": "scaleout_get_workflow",
            "description": "Get detailed information about a specific ScaleOut workflow, including all plugins and their connections.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "workflow_id": {
                        "type": "string",
                        "description": "Workflow ID"
                    }
                },
                "required": ["workflow_id"]
            }
        },
        {
            "name": "scaleout_suggest_workflow",
            "description": "Get workflow suggestions based on analysis goal. Recommends plugins and processing chains for goals like 'fault detection', 'amplitude analysis', 'spectral decomposition'.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "goal": {
                        "type": "string",
                        "description": "Analysis goal (e.g., 'fault detection', 'identify bright spots', 'enhance resolution')"
                    },
                    "survey_info": {
                        "type": "object",
                        "description": "Optional survey metadata for context-aware suggestions"
                    }
                },
                "required": ["goal"]
            }
        },
        {
            "name": "scaleout_list_available_vds",
            "description": "List available VDS datasets that can be used as workflow inputs. CALL THIS FIRST before creating a workflow to know what VDS data is available.",
            "input_schema": {
                "type": "object",
                "properties": {},
                "required": []
            }
        },
        {
            "name": "scaleout_create_workflow",
            "description": "Create a new ScaleOut processing workflow. IMPORTANT: You MUST provide a vds_url (VDS input URL) for the workflow to have data to process. Use scaleout_list_available_vds first to find available VDS datasets and their URLs.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Workflow name"
                    },
                    "template_id": {
                        "type": "string",
                        "description": "Template ID to use (from scaleout_list_templates)"
                    },
                    "vds_url": {
                        "type": "string",
                        "description": "Full VDS URL from scaleout_list_available_vds (e.g., 'https://bluware-vds-us-east-1.s3.us-east-1.amazonaws.com/_qa/BO_Parihaka3D_t10.00.vds'). Can also be a relative path which will be auto-converted."
                    }
                },
                "required": ["name", "vds_url"]
            }
        },
        {
            "name": "scaleout_add_plugin",
            "description": "Add a processing plugin to a workflow. Can connect to an existing plugin's output.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "workflow_id": {
                        "type": "string",
                        "description": "Workflow ID"
                    },
                    "plugin_name": {
                        "type": "string",
                        "description": "Plugin internal name (e.g., 'VDSFilterPlugin:Coherence')"
                    },
                    "properties": {
                        "type": "object",
                        "description": "Plugin property values"
                    },
                    "connect_to": {
                        "type": "string",
                        "description": "ScopedID of plugin to connect input to"
                    }
                },
                "required": ["workflow_id", "plugin_name"]
            }
        },
        {
            "name": "scaleout_configure_vds_input",
            "description": "Configure a GeoAgent VDS survey as input for ScaleOut processing. Checks if VDS exists in object store, uploads if needed, and connects to workflow.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "workflow_id": {
                        "type": "string",
                        "description": "ScaleOut workflow ID"
                    },
                    "survey_id": {
                        "type": "string",
                        "description": "GeoAgent survey ID"
                    },
                    "wait_for_upload": {
                        "type": "boolean",
                        "description": "Wait for VDSCopy upload to complete (up to 5 minutes)"
                    }
                },
                "required": ["workflow_id", "survey_id"]
            }
        },
        {
            "name": "scaleout_job_status",
            "description": "Check status of a background job (VDSCopy upload, etc.)",
            "input_schema": {
                "type": "object",
                "properties": {
                    "job_id": {
                        "type": "string",
                        "description": "Job ID to check"
                    }
                },
                "required": ["job_id"]
            }
        },
        {
            "name": "scaleout_list_templates",
            "description": "List available workflow templates for common seismic analysis tasks like fault detection, amplitude analysis, spectral decomposition.",
            "input_schema": {
                "type": "object",
                "properties": {},
                "required": []
            }
        },
        {
            "name": "scaleout_list_data_providers",
            "description": "List available cloud storage locations (AWS S3 buckets, Azure containers) from DataHub that can store VDS datasets for ScaleOut processing.",
            "input_schema": {
                "type": "object",
                "properties": {},
                "required": []
            }
        },
        {
            "name": "scaleout_list_vds_datasets",
            "description": "List VDS datasets available in a cloud data provider. VDS datasets are identified by having a VolumeDataLayout.json file. Uses DataHub for cloud storage access.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "data_provider_id": {
                        "type": "string",
                        "description": "Data provider ID from scaleout_list_data_providers. Uses default if not specified."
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
            "name": "scaleout_upload_vds",
            "description": "Upload a VDS dataset from local storage (e.g., FATSO) to a cloud data provider for ScaleOut processing. Uses VDSCopy to transfer the data.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "source_path": {
                        "type": "string",
                        "description": "Local VDS path (e.g., /Volumes/FATSO/VDS/survey.vds)"
                    },
                    "data_provider_id": {
                        "type": "string",
                        "description": "Destination data provider ID from scaleout_list_data_providers"
                    },
                    "destination_name": {
                        "type": "string",
                        "description": "Optional name for the VDS in cloud storage (defaults to source name)"
                    }
                },
                "required": ["source_path", "data_provider_id"]
            }
        }
    ]
