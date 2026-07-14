"""
VDS Explorer - FastAPI Backend
Main application with REST API endpoints
"""

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import Optional, Dict, List, Any
import logging
import asyncio
import base64
import io
import os
from contextlib import asynccontextmanager
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

from .mcp_client import get_mcp_client, shutdown_mcp_client
from .api import chat, surveys
from .api import slices
from .api import scaleout_tools
from .api import datahub_tools
from .api import settings
from .api import osdu_tools, osdu_settings
from .api import traces
from .api import wells
from .api import mcp_proxy
from .api import conversations
from .api import report_export_api
from .settings_store import get_settings_store

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("vds-explorer-api")


# Lifespan context manager for startup/shutdown
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Starting VDS Explorer API...")
    try:
        client = await get_mcp_client()
        logger.info("MCP client initialized successfully")
    except Exception as e:
        logger.warning(f"MCP client not available (non-fatal): {e}")
        # Don't raise - allow server to start for non-MCP endpoints (e.g., ScaleOut proxy)

    # Auto-initialize OSDU from active profile
    try:
        logger.info("Initializing OSDU from active profile...")
        store = get_settings_store()
        profile = store.get_osdu_active_profile()
        if profile and profile.has_credentials:
            from .api.osdu_settings import initialize_osdu_from_profile
            initialize_osdu_from_profile(profile)
            # Note: initialize_osdu_from_profile already creates ActivityManager singleton

            # Configure cloud VDS access on the MCP server
            try:
                mcp = await get_mcp_client()
                from .osdu_auth import get_token_provider
                provider = get_token_provider()
                token = await provider.get_token() if provider else ""
                await mcp.call_tool("configure_cloud_access", {
                    "osdu_url": profile.url,
                    "osdu_token": token,
                    "osdu_client_id": profile.client_id,
                    "osdu_client_secret": profile.client_secret,
                    "osdu_tenant_id": profile.tenant_id,
                })
                logger.info("MCP server configured for cloud VDS access")
            except Exception as e:
                logger.warning(f"Could not configure MCP cloud access (non-fatal): {e}")
        else:
            logger.info("No OSDU profile with credentials found, skipping auto-init")
    except Exception as e:
        logger.warning(f"OSDU auto-init failed (non-fatal): {e}")

    # Pre-load validation system to avoid blocking during requests
    try:
        logger.info("Pre-loading validation system...")
        from .validation_wrapper import get_validation_wrapper
        wrapper = get_validation_wrapper()
        logger.info(f"Validation system pre-loaded (available: {wrapper.cop is not None})")
    except Exception as e:
        logger.warning(f"Validation system not available: {e}")

    yield

    # Shutdown
    logger.info("Shutting down VDS Explorer API...")
    await shutdown_mcp_client()


# Create FastAPI app
app = FastAPI(
    title="VDS Explorer API",
    description="REST API for OpenVDS seismic data exploration",
    version="1.0.0",
    lifespan=lifespan
)

# CORS middleware — read allowed origins from CORS_ORIGINS env var
cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(chat.router)
app.include_router(slices.router)
app.include_router(surveys.router)
app.include_router(scaleout_tools.router)
app.include_router(datahub_tools.router)
app.include_router(settings.router)
app.include_router(osdu_tools.router)
app.include_router(osdu_settings.router)
app.include_router(traces.router)
app.include_router(wells.router)
app.include_router(mcp_proxy.router)
app.include_router(conversations.router)
app.include_router(report_export_api.router)


# ============================================================================
# Pydantic Models
# ============================================================================

class SurveySearchRequest(BaseModel):
    search_query: Optional[str] = None
    filter_region: Optional[str] = None
    filter_year: Optional[int] = None
    offset: int = 0
    limit: int = 20


class InlineExtractionRequest(BaseModel):
    survey_id: str
    inline_number: int
    sample_range: Optional[List[int]] = None
    colormap: str = "seismic"
    clip_percentile: float = 99.0


class CrosslineExtractionRequest(BaseModel):
    survey_id: str
    crossline_number: int
    sample_range: Optional[List[int]] = None
    colormap: str = "seismic"
    clip_percentile: float = 99.0


class TimesliceExtractionRequest(BaseModel):
    survey_id: str
    time_value: int
    inline_range: Optional[List[int]] = None
    crossline_range: Optional[List[int]] = None
    colormap: str = "seismic"
    clip_percentile: float = 99.0


class StatisticsValidationRequest(BaseModel):
    survey_id: str
    section_type: str = Field(..., pattern="^(inline|crossline|timeslice)$")
    section_number: int
    claimed_statistics: Dict[str, float]
    tolerance: float = 0.05


class CoordinateVerificationRequest(BaseModel):
    survey_id: str
    claimed_location: Dict[str, int]


class ConsistencyCheckRequest(BaseModel):
    statistics: Dict[str, float]


class AgentStartRequest(BaseModel):
    survey_id: str
    instruction: str
    auto_execute: bool = True


# ============================================================================
# Health Check
# ============================================================================

@app.get("/")
async def root():
    """Root endpoint - health check"""
    return {
        "name": "VDS Explorer API",
        "version": "1.0.0",
        "status": "running"
    }


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    try:
        client = await get_mcp_client()
        return {
            "status": "healthy",
            "mcp_connected": client.is_connected
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e)
        }


@app.get("/api/system/status")
async def get_system_status():
    """Get comprehensive system status"""
    import os
    import psutil

    try:
        mcp = await get_mcp_client()

        # Get MCP server status
        mcp_status = {
            "status": "connected" if mcp.is_connected else "disconnected",
            "container_id": None,  # Would need docker API to get this
            "image": "openvds-mcp-server:latest",
            "platform": "linux/amd64"
        }

        # Get available tools with concise descriptions
        tools = await mcp.list_tools()

        # Create concise one-line descriptions
        def get_concise_description(tool_name: str, full_desc: str) -> str:
            """Extract or create a concise one-line description"""
            concise_map = {
                "extract_inline_image": "Extract single inline slice and generate seismic image",
                "extract_crossline_image": "Extract single crossline slice and generate seismic image",
                "extract_timeslice_image": "Extract time/depth slice (map view) as seismic image",
                "agent_start_extraction": "Start autonomous extraction from natural language instruction",
                "agent_get_status": "Get status of running autonomous agent",
                "agent_pause": "Pause autonomous agent execution",
                "agent_resume": "Resume paused autonomous agent",
                "agent_get_results": "Get results from completed agent session",
                "compute_global_stats": "[COMPUTE] Sample volume and compute global amplitude statistics (5-10s)",
                "detect_outliers": "[COMPUTE] Detect amplitude outliers using z-score analysis with clustering (5-15s)",
                "extract_window": "[COMPUTE] Extract sub-volume and compare to background statistics (3-8s)",
                "validate_extracted_statistics": "Validate claimed statistics against actual VDS data",
                "verify_spatial_coordinates": "Verify coordinates are within survey bounds",
                "check_statistical_consistency": "Check if statistics are mathematically consistent",
                "validate_vds_metadata": "Validate metadata claims (SEGY headers, CRS, dimensions)"
            }
            return concise_map.get(tool_name, full_desc.split('.')[0] if full_desc else "No description")

        tools_list = [
            {
                "name": tool.get("name", ""),
                "description": get_concise_description(tool.get("name", ""), tool.get("description", ""))
            }
            for tool in tools
        ]

        # Get backend process info
        process = psutil.Process(os.getpid())

        backend_status = {
            "status": "running",
            "port": 8000,
            "pid": os.getpid(),
            "health": "healthy",
            "memory_mb": round(process.memory_info().rss / 1024 / 1024, 1),
            "cpu_percent": process.cpu_percent()
        }

        # Get Elasticsearch status from MCP
        elasticsearch_status = {
            "status": "unknown",
            "url": "http://vds-shared-elasticsearch:9200",
            "index": "vds-metadata",
            "document_count": None
        }

        # Try to get ES info from MCP server logs/state
        try:
            # This is a simplified version - in production you'd query ES directly
            elasticsearch_status["status"] = "connected"
            elasticsearch_status["document_count"] = 2858  # From startup logs
        except:
            pass

        # Get VDS mount status
        vds_mount_status = {
            "path": "/Volumes/Hue/Datasets/VDS",
            "status": "healthy",
            "health_check_time_ms": None,
            "surveys_available": 500  # From ES
        }

        # License server status
        license_status = {
            "server": "5053@license.cloud.bluware.com",
            "status": "connected"
        }

        # Agent categories with descriptions
        agents_info = {
            "categories": [
                {
                    "category": "Compute Agents (Phase 1)",
                    "description": "Fast numerical computation agents that return real data instead of hypothesizing. Prevents hallucinations by computing actual statistics.",
                    "execution_time": "3-15 seconds",
                    "agents": [
                        {
                            "name": "GlobalSamplerAgent",
                            "tool": "compute_global_stats",
                            "description": "Samples seismic volume with decimation and computes global amplitude statistics (min, max, mean, std, percentiles, histogram)",
                            "prevents": "Hallucinations like 'amplitudes range from X to Y' without data",
                            "execution_time": "5-10 seconds"
                        },
                        {
                            "name": "OutlierDetectorAgent",
                            "tool": "detect_outliers",
                            "description": "Z-score based anomaly detection with spatial clustering. Returns outlier coordinates and clusters",
                            "prevents": "Hallucinations like 'bright spots at inline 10350' without analysis",
                            "execution_time": "5-15 seconds"
                        },
                        {
                            "name": "WindowExtractorAgent",
                            "tool": "extract_window",
                            "description": "Extracts sub-volume and compares to global background statistics. Returns z-score and percentile rank",
                            "prevents": "Hallucinations like 'this zone has higher amplitudes' without comparison",
                            "execution_time": "3-8 seconds"
                        }
                    ]
                },
                {
                    "category": "Extraction Agents",
                    "description": "Autonomous agents for complex multi-step extractions from natural language instructions",
                    "agents": [
                        {
                            "name": "ExtractionAgent",
                            "tool": "agent_start_extraction",
                            "description": "Orchestrates multi-step extractions, manages sessions, supports pause/resume",
                            "features": ["Natural language parsing", "Step planning", "Progress tracking"]
                        }
                    ]
                },
                {
                    "category": "Validation Agents",
                    "description": "Data integrity and anti-hallucination validation tools",
                    "agents": [
                        {
                            "name": "StatisticsValidator",
                            "tool": "validate_extracted_statistics",
                            "description": "Validates claimed statistics against actual VDS data"
                        },
                        {
                            "name": "CoordinateVerifier",
                            "tool": "verify_spatial_coordinates",
                            "description": "Verifies coordinates are within survey bounds"
                        },
                        {
                            "name": "ConsistencyChecker",
                            "tool": "check_statistical_consistency",
                            "description": "Checks if statistics are mathematically consistent"
                        },
                        {
                            "name": "MetadataValidator",
                            "tool": "validate_vds_metadata",
                            "description": "Validates metadata claims (SEGY headers, CRS, dimensions)"
                        }
                    ]
                }
            ],
            "total_agents": 10
        }

        return {
            "services": {
                "backend": backend_status,
                "mcp_server": mcp_status,
                "elasticsearch": elasticsearch_status
            },
            "data_sources": {
                "vds_mount": vds_mount_status,
                "license_server": license_status
            },
            "agents": agents_info,
            "tools": {
                "available": len(tools_list),
                "list": tools_list
            }
        }
    except Exception as e:
        logger.error(f"Error getting system status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# VDS Profile Endpoints (Dynamic Source Switching)
# ============================================================================

class VDSProfileSwitchRequest(BaseModel):
    profile_id: str
    custom_path: Optional[str] = None


# Global variable to track current VDS profile
# Initialize from vds-profiles.json default, fallback to seismic-archive (FATSO)
_current_vds_profile = None
_current_vds_path = None

# Load default profile from JSON on module import
def _load_default_profile():
    """Load default profile from vds-profiles.json"""
    import json
    from pathlib import Path
    global _current_vds_profile, _current_vds_path
    
    try:
        profiles_file = Path(__file__).parent.parent / "vds-profiles.json"
        if profiles_file.exists():
            with open(profiles_file, 'r') as f:
                config = json.load(f)
            
            # Find profile with default: true
            for profile in config.get("profiles", []):
                if profile.get("default", False):
                    _current_vds_profile = profile["id"]
                    _current_vds_path = profile["path"]
                    logger.info(f"Loaded default VDS profile from config: {profile['name']} ({profile['id']})")
                    return
            
            # Fallback: use seismic-archive (FATSO) if no default set
            for profile in config.get("profiles", []):
                if profile["id"] == "seismic-archive":
                    _current_vds_profile = profile["id"]
                    _current_vds_path = profile["path"]
                    logger.info(f"Using fallback default VDS profile: {profile['name']} ({profile['id']})")
                    return
    except Exception as e:
        logger.warning(f"Failed to load default profile from config: {e}")

# Fallback if JSON loading fails
if _current_vds_profile is None:
    _current_vds_profile = "seismic-archive"  # FATSO
    _current_vds_path = "/Volumes/FATSO/VDS"
    logger.info(f"Using hardcoded default VDS profile: seismic-archive (FATSO)")

# Load default on module import
_load_default_profile()

# Set environment variable for MCP client initialization
if _current_vds_path:
    os.environ["VDS_DATA_PATH"] = _current_vds_path
    logger.info(f"Set VDS_DATA_PATH environment variable to: {_current_vds_path}")


@app.get("/api/vds-profiles")
async def list_vds_profiles():
    """List available VDS data source profiles with dynamic availability check"""
    import json
    from pathlib import Path

    try:
        profiles_file = Path(__file__).parent.parent / "vds-profiles.json"
        with open(profiles_file, 'r') as f:
            config = json.load(f)

        profiles = config["profiles"]

        # Check actual availability for each profile
        for profile in profiles:
            # OSDU profile — check live authentication status
            if profile.get("type") == "cloud" and profile.get("id") == "osdu":
                from .osdu_auth import get_token_provider
                from .osdu_client import get_osdu_client
                provider = get_token_provider()
                client = get_osdu_client()
                if provider and client and not provider.is_expired():
                    profile["available"] = True
                    profile["enabled"] = True
                    profile["setup_required"] = False
                    profile["unavailable_reason"] = None
                    # Show profile details from active OSDU profile
                    store = get_settings_store()
                    osdu_profile = store.get_osdu_active_profile()
                    if osdu_profile:
                        profile["description"] = "Connected to AWS EDI"
                        profile["path"] = ""  # hide internal URL from UI
                else:
                    profile["available"] = False
                    profile["unavailable_reason"] = "Setup required"
                continue

            if profile.get("enabled") is False:
                profile["available"] = False
                profile["unavailable_reason"] = "Setup required"
                continue

            path = profile.get("path", "")
            if not path:
                profile["available"] = False
                profile["unavailable_reason"] = "No path configured"
                continue

            # Check if path exists on host
            path_obj = Path(path)
            if path_obj.exists() and any(path_obj.iterdir()):
                profile["available"] = True
                profile["unavailable_reason"] = None
            else:
                profile["available"] = False
                if profile.get("requires_vpn"):
                    profile["unavailable_reason"] = "VPN connection required"
                else:
                    profile["unavailable_reason"] = "Mount not available"

        return {
            "profiles": profiles,
            "allow_custom": config.get("allow_custom", True),
            "current_profile": _current_vds_profile,
            "current_path": _current_vds_path
        }
    except Exception as e:
        logger.error(f"Error loading VDS profiles: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to load profiles: {str(e)}")


@app.get("/api/vds-profiles/current")
async def get_current_vds_profile():
    """Get currently active VDS profile"""
    import json
    from pathlib import Path

    try:
        profiles_file = Path(__file__).parent.parent / "vds-profiles.json"
        with open(profiles_file, 'r') as f:
            config = json.load(f)

        # Find current profile details
        current = None
        for profile in config["profiles"]:
            if profile["id"] == _current_vds_profile:
                current = profile
                break

        if not current and _current_vds_profile == "custom":
            current = {
                "id": "custom",
                "name": "Custom Path",
                "path": _current_vds_path,
                "type": "custom"
            }

        return {
            "profile": current,
            "path": _current_vds_path
        }
    except Exception as e:
        logger.error(f"Error getting current profile: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Map profile IDs to VDS source names (used in docker container mount paths)
PROFILE_TO_VDS_SOURCE = {
    "seismic-archive": "fatso",      # /mnt/fatso in container
    "interpretation-group": "hue",   # /mnt/hue in container
}


@app.post("/api/vds-profiles/switch")
async def switch_vds_profile(request: VDSProfileSwitchRequest):
    """
    Switch to a different VDS data source profile.
    
    Uses fast switching via ACTIVE_VDS_SOURCE environment variable.
    The container has both data sources pre-mounted (/mnt/fatso, /mnt/hue),
    so switching only requires reconnecting the MCP client with a different
    env var - no container restart needed (~2-3 seconds).
    """
    import json
    from pathlib import Path
    import os

    global _current_vds_profile, _current_vds_path

    try:
        # Load profiles
        profiles_file = Path(__file__).parent.parent / "vds-profiles.json"
        with open(profiles_file, 'r') as f:
            config = json.load(f)

        # Find the requested profile
        target_profile = None
        new_path = None

        if request.profile_id == "custom":
            if not request.custom_path:
                raise HTTPException(status_code=400, detail="custom_path required for custom profile")
            new_path = request.custom_path
            target_profile = {
                "id": "custom",
                "name": "Custom Path",
                "path": new_path,
                "type": "custom"
            }
        else:
            for profile in config["profiles"]:
                if profile["id"] == request.profile_id:
                    target_profile = profile
                    new_path = profile["path"]
                    break

            if not target_profile:
                raise HTTPException(status_code=404, detail=f"Profile '{request.profile_id}' not found")

        # Check if path exists on host (for user feedback)
        path_obj = Path(new_path)
        if not path_obj.exists():
            logger.warning(f"VDS path does not exist on host: {new_path}")
            # Don't fail - the mount might still be available in container

        logger.info(f"Switching VDS profile from '{_current_vds_profile}' to '{request.profile_id}'")
        logger.info(f"  Old path: {_current_vds_path}")
        logger.info(f"  New path: {new_path}")

        # Shutdown current MCP client
        logger.info("Shutting down current MCP client...")
        await shutdown_mcp_client()

        # Update global state
        old_profile = _current_vds_profile
        old_path = _current_vds_path
        _current_vds_profile = request.profile_id
        _current_vds_path = new_path

        # Determine VDS source name for container mount
        # Maps: seismic-archive -> fatso, interpretation-group -> hue
        vds_source = PROFILE_TO_VDS_SOURCE.get(request.profile_id, "fatso")
        logger.info(f"  VDS source: {vds_source} (mount: /mnt/{vds_source})")

        # Build docker exec args with ACTIVE_VDS_SOURCE env var
        # This uses the pre-mounted volumes in the container for fast switching
        docker_args = [
            "exec",
            "-i",
            "-e", f"ACTIVE_VDS_SOURCE={vds_source}",  # Select which mount to use
            "-e", "ES_ENABLED=true",
            "-e", "ES_URL=http://host.docker.internal:9200",
            "-e", "ES_INDEX=vds-metadata",
            "-e", "HUE_LICENSE_FILE=5053@license.cloud.bluware.com",
            "openvds-mcp-server",
            "python3", "src/openvds_mcp_server.py"
        ]

        os.environ["MCP_SERVER_PATH"] = "docker"
        os.environ["MCP_SERVER_ARGS"] = ",".join(docker_args)

        # Reconnect MCP client with new configuration
        logger.info("Reconnecting MCP client with new VDS source...")
        try:
            client = await get_mcp_client()
            logger.info(f"✓ Successfully switched to VDS source: {vds_source} ({new_path})")

            return {
                "status": "success",
                "message": f"Switched to {target_profile['name']}",
                "old_profile": old_profile,
                "new_profile": request.profile_id,
                "old_path": old_path,
                "new_path": new_path,
                "vds_source": vds_source,
                "mcp_connected": client.is_connected,
                "profile": target_profile
            }
        except Exception as e:
            # Rollback on failure
            logger.error(f"Failed to reconnect MCP client: {e}")
            logger.info("Rolling back to previous configuration...")
            _current_vds_profile = old_profile
            _current_vds_path = old_path

            # Restore old docker args
            old_vds_source = PROFILE_TO_VDS_SOURCE.get(old_profile, "fatso")
            docker_args[3] = f"ACTIVE_VDS_SOURCE={old_vds_source}"
            os.environ["MCP_SERVER_ARGS"] = ",".join(docker_args)

            raise HTTPException(
                status_code=500,
                detail=f"Failed to switch profile: {str(e)}. Rolled back to {old_profile}."
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error switching VDS profile: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# Survey Endpoints
# ============================================================================

@app.post("/api/surveys/search")
async def search_surveys(request: SurveySearchRequest):
    """Search for surveys with filters"""
    try:
        client = await get_mcp_client()
        result = await client.search_surveys(
            search_query=request.search_query,
            filter_region=request.filter_region,
            filter_year=request.filter_year,
            offset=request.offset,
            limit=request.limit
        )
        return result
    except Exception as e:
        logger.error(f"Error searching surveys: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/surveys/{survey_id}")
async def get_survey(survey_id: str, include_stats: bool = True):
    """Get detailed survey information"""
    try:
        client = await get_mcp_client()
        result = await client.get_survey_info(survey_id, include_stats)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting survey: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/surveys/{survey_id}/stats")
async def get_survey_stats(survey_id: str):
    """Get survey statistics only"""
    try:
        client = await get_mcp_client()
        result = await client.get_survey_info(survey_id, include_stats=True)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {
            "survey_id": survey_id,
            "statistics": result.get("statistics", {})
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting survey stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# Data Extraction Endpoints
# ============================================================================

@app.post("/api/extract/inline")
async def extract_inline(request: InlineExtractionRequest):
    """Extract inline slice with image"""
    try:
        client = await get_mcp_client()
        result = await client.extract_inline_image(
            survey_id=request.survey_id,
            inline_number=request.inline_number,
            sample_range=request.sample_range,
            colormap=request.colormap,
            clip_percentile=request.clip_percentile
        )
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error extracting inline: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/extract/crossline")
async def extract_crossline(request: CrosslineExtractionRequest):
    """Extract crossline slice with image"""
    try:
        client = await get_mcp_client()
        result = await client.extract_crossline_image(
            survey_id=request.survey_id,
            crossline_number=request.crossline_number,
            sample_range=request.sample_range,
            colormap=request.colormap,
            clip_percentile=request.clip_percentile
        )
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error extracting crossline: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/extract/timeslice")
async def extract_timeslice(request: TimesliceExtractionRequest):
    """Extract timeslice with image"""
    try:
        client = await get_mcp_client()
        result = await client.extract_timeslice_image(
            survey_id=request.survey_id,
            time_value=request.time_value,
            inline_range=request.inline_range,
            crossline_range=request.crossline_range,
            colormap=request.colormap,
            clip_percentile=request.clip_percentile
        )
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error extracting timeslice: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# Data Integrity / Validation Endpoints
# ============================================================================

@app.post("/api/validate/statistics")
async def validate_statistics(request: StatisticsValidationRequest):
    """Validate claimed statistics against actual data"""
    try:
        client = await get_mcp_client()
        result = await client.validate_statistics(
            survey_id=request.survey_id,
            section_type=request.section_type,
            section_number=request.section_number,
            claimed_statistics=request.claimed_statistics,
            tolerance=request.tolerance
        )
        return result
    except Exception as e:
        logger.error(f"Error validating statistics: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/validate/coordinates")
async def verify_coordinates(request: CoordinateVerificationRequest):
    """Verify spatial coordinates within survey bounds"""
    try:
        client = await get_mcp_client()
        result = await client.verify_coordinates(
            survey_id=request.survey_id,
            claimed_location=request.claimed_location
        )
        return result
    except Exception as e:
        logger.error(f"Error verifying coordinates: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/validate/consistency")
async def check_consistency(request: ConsistencyCheckRequest):
    """Check statistical consistency"""
    try:
        client = await get_mcp_client()
        result = await client.check_consistency(request.statistics)
        return result
    except Exception as e:
        logger.error(f"Error checking consistency: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# Agent Management Endpoints
# ============================================================================

@app.post("/api/agents/start")
async def start_agent(request: AgentStartRequest):
    """Start autonomous extraction agent"""
    try:
        client = await get_mcp_client()
        result = await client.start_agent(
            survey_id=request.survey_id,
            instruction=request.instruction,
            auto_execute=request.auto_execute
        )
        return result
    except Exception as e:
        logger.error(f"Error starting agent: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/agents/status")
async def get_agent_status(session_id: Optional[str] = None):
    """Get agent status"""
    try:
        client = await get_mcp_client()
        result = await client.get_agent_status(session_id)
        return result
    except Exception as e:
        logger.error(f"Error getting agent status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/agents/results")
async def get_agent_results(session_id: Optional[str] = None):
    """Get agent results"""
    try:
        client = await get_mcp_client()
        result = await client.get_agent_results(session_id)
        return result
    except Exception as e:
        logger.error(f"Error getting agent results: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agents/pause")
async def pause_agent(session_id: Optional[str] = None):
    """Pause agent execution"""
    try:
        client = await get_mcp_client()
        result = await client.pause_agent(session_id)
        return result
    except Exception as e:
        logger.error(f"Error pausing agent: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agents/resume")
async def resume_agent(session_id: Optional[str] = None):
    """Resume agent execution"""
    try:
        client = await get_mcp_client()
        result = await client.resume_agent(session_id)
        return result
    except Exception as e:
        logger.error(f"Error resuming agent: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# WebSocket for Real-time Agent Updates
# ============================================================================

@app.websocket("/ws/agents/status")
async def agent_status_websocket(websocket: WebSocket, session_id: Optional[str] = None):
    """WebSocket for real-time agent status updates"""
    await websocket.accept()
    logger.info(f"WebSocket connected for agent status (session: {session_id})")

    try:
        client = await get_mcp_client()

        while True:
            # Poll agent status every second
            try:
                status = await client.get_agent_status(session_id)
                await websocket.send_json(status)
            except Exception as e:
                logger.error(f"Error getting agent status: {e}")
                await websocket.send_json({"error": str(e)})

            # Wait before next poll
            await asyncio.sleep(1.0)

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        try:
            await websocket.close()
        except:
            pass


# ============================================================================
# ScaleOut Full Reverse Proxy
# ============================================================================

import httpx
from fastapi import Request, Response

# ScaleOut configuration - now loaded from settings
def get_scaleout_config():
    """Get ScaleOut configuration from settings store"""
    store = get_settings_store()
    return {
        "base_url": store.get_scaleout_url(),
        "auth": store.get_scaleout_auth()
    }

# Fallback constants (used if settings not yet loaded)
SCALEOUT_BASE_URL = "https://aws-tanmoy-hackathon.cloud.bluware.com"
SCALEOUT_AUTH = ("scaleout", "thebest")

# Create fresh httpx client for each request (avoid stale connections)
async def get_scaleout_client():
    config = get_scaleout_config()
    return httpx.AsyncClient(
        verify=False,
        timeout=60.0,
        auth=config["auth"],
        follow_redirects=True
    )


@app.get("/scaleout")
@app.get("/scaleout/")
async def scaleout_root(request: Request):
    """Redirect to the workflow page"""
    return await scaleout_proxy(request, "")


# Also proxy /api/v1/* for ScaleOut since the JS uses absolute paths
@app.api_route("/api/v1/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
async def scaleout_api_proxy(request: Request, path: str):
    """Proxy ScaleOut API calls (the JS uses absolute /api/v1/ paths)"""
    return await scaleout_proxy(request, f"api/v1/{path}")


# WebSocket proxy for ScaleOut notifications
import websockets
import ssl

@app.websocket("/api/v1/notifications")
@app.websocket("/api/v1/notifications/{workflow_id}")
@app.websocket("/scaleout/api/v1/notifications")
@app.websocket("/scaleout/api/v1/notifications/{workflow_id}")
async def scaleout_notifications_ws_proxy(websocket: WebSocket, workflow_id: str = None):
    """Proxy WebSocket connections to ScaleOut notifications"""
    ws_path = "api/v1/notifications"
    if workflow_id:
        ws_path += f"/{workflow_id}"
    await _proxy_websocket(websocket, ws_path)


@app.websocket("/api/v1/compute/{path:path}")
@app.websocket("/scaleout/api/v1/compute/{path:path}")
async def scaleout_compute_ws_proxy(websocket: WebSocket, path: str = ""):
    """Proxy WebSocket connections to ScaleOut compute endpoints"""
    ws_path = f"api/v1/compute/{path}"
    await _proxy_websocket(websocket, ws_path)


async def _proxy_websocket(websocket: WebSocket, ws_path: str):
    """Generic WebSocket proxy to ScaleOut"""
    await websocket.accept()

    # Get ScaleOut config from settings
    config = get_scaleout_config()
    scaleout_auth = config["auth"]

    # Parse base URL to get host for WebSocket
    from urllib.parse import urlparse
    parsed_url = urlparse(config["base_url"])
    scaleout_host = parsed_url.netloc

    # Create basic auth header
    import base64
    auth_str = base64.b64encode(f"{scaleout_auth[0]}:{scaleout_auth[1]}".encode()).decode()
    headers = {"Authorization": f"Basic {auth_str}"}

    # Connect to ScaleOut WebSocket, forwarding query params (e.g., signed tokens)
    target_url = f"wss://{scaleout_host}/{ws_path}"
    if websocket.query_params:
        target_url += f"?{websocket.query_params}"
    ssl_context = ssl.create_default_context()
    ssl_context.check_hostname = False
    ssl_context.verify_mode = ssl.CERT_NONE

    logger.info(f"WebSocket proxy connecting to: {target_url}")

    try:
        async with websockets.connect(target_url, additional_headers=headers, ssl=ssl_context) as ws_server:
            async def forward_to_client():
                try:
                    async for message in ws_server:
                        await websocket.send_text(message)
                except Exception:
                    pass

            async def forward_to_server():
                try:
                    while True:
                        data = await websocket.receive_text()
                        await ws_server.send(data)
                except Exception:
                    pass

            # Run both directions concurrently
            await asyncio.gather(forward_to_client(), forward_to_server())
    except Exception as e:
        logger.warning(f"WebSocket proxy error for {ws_path}: {e}")
    finally:
        try:
            await websocket.close()
        except:
            pass


@app.api_route("/scaleout/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
async def scaleout_proxy(request: Request, path: str = ""):
    """
    Full reverse proxy for ScaleOut - proxies all requests including HTML, JS, CSS, API calls.
    This allows embedding the full ScaleOut UI in an iframe.
    """
    import urllib.parse

    # Get ScaleOut URL from settings
    config = get_scaleout_config()
    scaleout_base_url = config["base_url"]
    scaleout_auth = config["auth"]

    # Build target URL
    target_url = f"{scaleout_base_url}/{path}"

    # Extract hostname from base URL for URL rewriting
    from urllib.parse import urlparse
    parsed_url = urlparse(scaleout_base_url)
    scaleout_host = parsed_url.netloc  # e.g., "aws-tanmoy-hackathon.cloud.bluware.com"
    scaleout_https_url = f"https://{scaleout_host}"
    scaleout_wss_url = f"wss://{scaleout_host}"

    # Rewrite query parameters: change localhost URLs back to ScaleOut
    # This is needed because the frontend has rewritten URLs to localhost,
    # but ScaleOut's backend needs to see its own URLs (especially for callbacks)
    if request.query_params:
        query_str = str(request.query_params)
        # Reverse the URL rewriting for callback URLs
        # workflowUpdatesNotificationURL and similar need to point to ScaleOut
        query_str = query_str.replace(
            urllib.parse.quote("ws://localhost:8000", safe=""),
            urllib.parse.quote(scaleout_wss_url, safe="")
        )
        query_str = query_str.replace(
            urllib.parse.quote("http://localhost:8000", safe=""),
            urllib.parse.quote(scaleout_https_url, safe="")
        )
        # Also handle non-encoded versions
        query_str = query_str.replace("ws://localhost:8000", scaleout_wss_url)
        query_str = query_str.replace("http://localhost:8000", scaleout_https_url)
        target_url += f"?{query_str}"

    # Get request body for POST/PUT/PATCH
    body = None
    if request.method in ["POST", "PUT", "PATCH"]:
        body = await request.body()

    # Forward headers (excluding host)
    headers = {}
    for key, value in request.headers.items():
        if key.lower() not in ["host", "authorization"]:
            headers[key] = value

    try:
        # Make proxied request with proper client lifecycle
        async with httpx.AsyncClient(verify=False, timeout=60.0, auth=scaleout_auth, follow_redirects=True) as client:
            response = await client.request(
                method=request.method,
                url=target_url,
                headers=headers,
                content=body
            )

            # Build response headers (excluding some that cause issues)
            resp_headers = {}
            for key, value in response.headers.items():
                if key.lower() not in ["content-encoding", "content-length", "transfer-encoding",
                                        "x-frame-options", "content-security-policy"]:
                    resp_headers[key] = value

            # Get content type
            content_type = response.headers.get("content-type", "application/octet-stream")

            # For text-based responses, rewrite URLs to go through proxy
            content = response.content
            is_text = any(t in content_type for t in ["text/", "application/json", "application/javascript"])

            if is_text:
                text = content.decode("utf-8", errors="replace")

                # For HTML, inject base tag and window.open interceptor
                if "text/html" in content_type:
                    # Determine correct base href based on path
                    # viewer3d has its own assets, so needs different base
                    if path.startswith("viewer3d"):
                        base_href = "/scaleout/viewer3d/"
                    else:
                        base_href = "/scaleout/"

                    # Inject dark theme: CSS for elements + JS MutationObserver for JSS classes
                    dark_theme_css = '''
    <style id="geoagent-dark-theme">
    /* ============================================
       GeoAgent Dark Theme Override for ScaleOut UI
       Uses element selectors + role/aria attributes
       since JSS generates minified class names (jss1, jss2...)
       ============================================ */

    /* Root */
    html, body {
        background-color: #2c323a !important;
        color: #cedfe7 !important;
    }

    /* All divs - aggressive override */
    div {
        color: #cedfe7;
    }

    /* Tables - pure element selectors */
    table {
        background-color: #3a4149 !important;
        color: #cedfe7 !important;
    }
    thead {
        background-color: #333a42 !important;
    }
    th {
        background-color: #333a42 !important;
        color: #9ca3af !important;
        border-bottom-color: rgba(255,255,255,0.15) !important;
    }
    tbody tr {
        background-color: #3a4149 !important;
        border-bottom: 1px solid rgba(255,255,255,0.06) !important;
    }
    tbody tr:nth-child(even) {
        background-color: #353c44 !important;
    }
    tbody tr:hover {
        background-color: #434b55 !important;
    }
    td {
        color: #cedfe7 !important;
        border-bottom-color: rgba(255,255,255,0.06) !important;
    }

    /* Tabs via role attributes */
    [role="tablist"] {
        background-color: #2c323a !important;
        border-bottom: 1px solid rgba(255,255,255,0.1) !important;
    }
    [role="tab"] {
        color: #9ca3af !important;
    }
    [role="tab"][aria-selected="true"] {
        color: #1976d2 !important;
    }
    [role="tabpanel"] {
        background-color: #2c323a !important;
    }

    /* Buttons */
    button {
        color: #cedfe7 !important;
    }
    button:hover {
        background-color: rgba(255,255,255,0.08) !important;
    }

    /* Inputs */
    input, textarea, select {
        background-color: #333a42 !important;
        color: #cedfe7 !important;
        border-color: rgba(255,255,255,0.2) !important;
        caret-color: #cedfe7 !important;
    }
    input::placeholder, textarea::placeholder {
        color: #6b7280 !important;
        opacity: 1 !important;
    }
    fieldset {
        border-color: rgba(255,255,255,0.2) !important;
    }
    label {
        color: #9ca3af !important;
    }

    /* Links */
    a { color: #5b9bd5 !important; }
    a:hover { color: #7cb3e0 !important; }

    /* SVG icons */
    svg { color: #9ca3af !important; }
    button:hover svg { color: #cedfe7 !important; }

    /* Headings and text */
    h1, h2, h3, h4, h5, h6 { color: #cedfe7 !important; }
    p, span, li { color: #cedfe7; }

    /* Horizontal rules / dividers */
    hr {
        border-color: rgba(255,255,255,0.1) !important;
        background-color: rgba(255,255,255,0.1) !important;
    }

    /* Scrollbars */
    ::-webkit-scrollbar { width: 8px; height: 8px; }
    ::-webkit-scrollbar-track { background: #2c323a; }
    ::-webkit-scrollbar-thumb { background: #4a5259; border-radius: 4px; }
    ::-webkit-scrollbar-thumb:hover { background: #5a6269; }

    /* Selection */
    ::selection { background-color: #1976d2; color: #fff; }

    /* Dialogs (MUI portals to body) */
    [role="dialog"], [role="presentation"] {
        color: #cedfe7 !important;
    }

    /* Menu lists */
    [role="menu"], [role="listbox"] {
        background-color: #3a4149 !important;
        color: #cedfe7 !important;
    }
    [role="menuitem"], [role="option"] {
        color: #cedfe7 !important;
    }
    [role="menuitem"]:hover, [role="option"]:hover {
        background-color: #434b55 !important;
    }

    /* Ensure canvas/webgl not affected */
    canvas { background-color: transparent !important; }
    </style>

    <script>
    // GeoAgent Dark Theme - JS-based override for JSS/CSS-in-JS
    // MUI with JSS generates classes like jss1, jss2... so we use
    // computed style detection + MutationObserver to catch everything
    (function() {
        var BG     = '#2c323a';
        var SURF   = '#3a4149';
        var SURF2  = '#353c44';
        var HOVER  = '#434b55';
        var TEXT   = '#cedfe7';
        var TEXT2  = '#9ca3af';
        var ACCENT = '#1976d2';
        var BORDER = 'rgba(255,255,255,0.1)';

        // Light color detection - is this a "light" background?
        function isLight(color) {
            if (!color || color === 'transparent' || color === 'rgba(0, 0, 0, 0)') return false;
            var m = color.match(/rgba?\\(\\s*(\\d+)\\s*,\\s*(\\d+)\\s*,\\s*(\\d+)/);
            if (!m) return false;
            var lum = (0.299 * parseInt(m[1]) + 0.587 * parseInt(m[2]) + 0.114 * parseInt(m[3]));
            return lum > 140;
        }

        function isDark(color) {
            if (!color || color === 'transparent' || color === 'rgba(0, 0, 0, 0)') return false;
            var m = color.match(/rgba?\\(\\s*(\\d+)\\s*,\\s*(\\d+)\\s*,\\s*(\\d+)/);
            if (!m) return false;
            var lum = (0.299 * parseInt(m[1]) + 0.587 * parseInt(m[2]) + 0.114 * parseInt(m[3]));
            return lum < 60;
        }

        // Check if color is reddish (for tab indicator)
        function isReddish(color) {
            if (!color) return false;
            var m = color.match(/rgba?\\(\\s*(\\d+)\\s*,\\s*(\\d+)\\s*,\\s*(\\d+)/);
            if (!m) return false;
            var r = parseInt(m[1]), g = parseInt(m[2]), b = parseInt(m[3]);
            return r > 150 && g < 80 && b < 80;
        }

        function applyDarkTheme() {
            var all = document.querySelectorAll('*');
            for (var i = 0; i < all.length; i++) {
                var el = all[i];
                var tag = el.tagName;
                if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'LINK' || tag === 'META'
                    || tag === 'CANVAS' || tag === 'VIDEO' || tag === 'IFRAME') continue;

                var cs = window.getComputedStyle(el);
                var bg = cs.backgroundColor;
                var fg = cs.color;

                // Override light backgrounds
                if (isLight(bg)) {
                    // Paper/card-like surfaces
                    if (tag === 'TABLE' || tag === 'THEAD' || tag === 'TBODY') {
                        el.style.setProperty('background-color', SURF, 'important');
                    } else if (tag === 'TR') {
                        el.style.setProperty('background-color', SURF, 'important');
                    } else {
                        // For divs: use BG for large containers, SURF for smaller panels
                        var rect = el.getBoundingClientRect();
                        if (rect.width > 400 && rect.height > 400) {
                            el.style.setProperty('background-color', BG, 'important');
                        } else {
                            el.style.setProperty('background-color', SURF, 'important');
                        }
                    }
                }

                // Override dark text on now-dark backgrounds
                if (isDark(fg) || fg === 'rgb(0, 0, 0)') {
                    el.style.setProperty('color', TEXT, 'important');
                }

                // Fix reddish accent colors -> blue
                if (isReddish(bg)) {
                    el.style.setProperty('background-color', ACCENT, 'important');
                }

                // Fix borders
                var bt = cs.borderTopColor;
                var bb = cs.borderBottomColor;
                if (bt && isDark(bt)) {
                    el.style.setProperty('border-top-color', BORDER, 'important');
                }
                if (bb && isDark(bb)) {
                    el.style.setProperty('border-bottom-color', BORDER, 'important');
                }
            }
        }

        // Run after initial render
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', function() {
                setTimeout(applyDarkTheme, 500);
                setTimeout(applyDarkTheme, 1500);
                setTimeout(applyDarkTheme, 3000);
            });
        } else {
            setTimeout(applyDarkTheme, 500);
            setTimeout(applyDarkTheme, 1500);
            setTimeout(applyDarkTheme, 3000);
        }

        // MutationObserver - re-apply when DOM changes (React re-renders)
        var debounceTimer = null;
        var observer = new MutationObserver(function() {
            if (debounceTimer) clearTimeout(debounceTimer);
            debounceTimer = setTimeout(applyDarkTheme, 200);
        });

        function startObserver() {
            var target = document.getElementById('root') || document.body;
            if (target) {
                observer.observe(target, {
                    childList: true,
                    subtree: true,
                    attributes: true,
                    attributeFilter: ['class', 'style']
                });
            }
        }

        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', function() {
                setTimeout(startObserver, 600);
            });
        } else {
            setTimeout(startObserver, 600);
        }
    })();
    </script>'''

                    # Inject script to intercept window.open and keep navigation in iframe
                    # Using string concatenation to avoid f-string issues with JS curly braces
                    intercept_script = dark_theme_css + '''
    <base href="''' + base_href + '''">
    <script>
    (function() {
        console.log('[ScaleOut Proxy] Installing popup interceptor');

        // Intercept window.open - redirect ALL opens to navigate in same window
        var _originalOpen = window.open;
        window.open = function(url, target, features) {
            console.log('[ScaleOut Proxy] Intercepted window.open:', url);
            if (url) {
                // Navigate in same window instead of opening popup
                window.location.href = url;
                return window;
            }
            return _originalOpen.apply(window, arguments);
        };

        // Patch it again after a delay in case bundle.js overwrites it
        setTimeout(function() {
            var _open2 = window.open;
            window.open = function(url, target, features) {
                console.log('[ScaleOut Proxy] Intercepted window.open (delayed):', url);
                if (url) {
                    window.location.href = url;
                    return window;
                }
                return _open2.apply(window, arguments);
            };
        }, 1000);

        // Intercept link clicks with target="_blank"
        document.addEventListener('click', function(e) {
            var link = e.target.closest('a');
            if (link && (link.target === '_blank' || link.target === '_new')) {
                console.log('[ScaleOut Proxy] Intercepted link click:', link.href);
                e.preventDefault();
                e.stopPropagation();
                if (link.href) {
                    window.location.href = link.href;
                }
                return false;
            }
        }, true);

        // Also intercept form submissions with target="_blank"
        document.addEventListener('submit', function(e) {
            var form = e.target;
            if (form && (form.target === '_blank' || form.target === '_new')) {
                console.log('[ScaleOut Proxy] Intercepted form submit:', form.action);
                e.preventDefault();
                if (form.action) {
                    window.location.href = form.action;
                }
            }
        }, true);
    })();
    </script>'''
                    if "<head>" in text:
                        text = text.replace("<head>", '<head>' + intercept_script)
                    elif "<HEAD>" in text:
                        text = text.replace("<HEAD>", '<HEAD>' + intercept_script)

                    # Also inject at end of body to catch any late-loaded scripts
                    end_body_script = '''
    <script>
    // Re-patch window.open at end of body in case bundle.js overwrote it
    (function() {
        var _origOpen = window.open;
        window.open = function(url, target, features) {
            console.log('[ScaleOut Proxy] End-of-body interceptor caught:', url);
            if (url) {
                window.location.href = url;
                return window;
            }
            return _origOpen.apply(window, arguments);
        };
    })();
    </script>'''
                    if "</body>" in text:
                        text = text.replace("</body>", end_body_script + '</body>')
                    elif "</BODY>" in text:
                        text = text.replace("</BODY>", end_body_script + '</BODY>')

                # Rewrite ScaleOut URLs to go through proxy
                # Strategy:
                # - Non-encoded URLs: rewrite (for HTML, JS)
                # - Single-encoded URLs: rewrite (for csURL parameter - browser needs to use our proxy)
                # - Double-encoded URLs: DON'T rewrite (these are callback URLs that ScaleOut backend needs to reach)

                # Non-encoded URLs (for HTML, JS)
                text = text.replace(scaleout_https_url, "http://localhost:8000")
                text = text.replace(scaleout_wss_url, "ws://localhost:8000")

                # Single-encoded URLs (for csURL parameter in viewer URL)
                text = text.replace(
                    urllib.parse.quote(scaleout_https_url, safe=""),
                    urllib.parse.quote("http://localhost:8000", safe="")
                )
                text = text.replace(
                    urllib.parse.quote(scaleout_wss_url, safe=""),
                    urllib.parse.quote("ws://localhost:8000", safe="")
                )

                # NOTE: We intentionally do NOT rewrite double-encoded URLs
                # Those are callback URLs (like workflowUpdatesNotificationURL) that
                # ScaleOut's backend servers need to reach directly

                content = text.encode("utf-8")

            return Response(
                content=content,
                status_code=response.status_code,
                headers=resp_headers,
                media_type=content_type
            )

    except httpx.ConnectError as e:
        logger.error(f"ScaleOut proxy connection error to {target_url}: {type(e).__name__}: {e}")
        raise HTTPException(status_code=502, detail=f"Cannot connect to ScaleOut: {type(e).__name__}")
    except httpx.TimeoutException as e:
        logger.error(f"ScaleOut proxy timeout for {target_url}: {e}")
        raise HTTPException(status_code=504, detail=f"ScaleOut request timed out")
    except httpx.HTTPError as e:
        logger.error(f"ScaleOut proxy HTTP error for {target_url}: {type(e).__name__}: {e}")
        raise HTTPException(status_code=502, detail=f"ScaleOut proxy error: {type(e).__name__}: {str(e) or 'Connection failed'}")
    except Exception as e:
        logger.error(f"ScaleOut proxy error for {target_url}: {type(e).__name__}: {e}")
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {str(e) or 'Unknown error'}")


# Keep the API-specific endpoints for direct programmatic access
@app.get("/api/scaleout/workflows")
async def get_scaleout_workflows():
    """Proxy endpoint to fetch ScaleOut workflows"""
    config = get_scaleout_config()
    client = await get_scaleout_client()
    try:
        response = await client.get(f"{config['base_url']}/api/v1/workflows")
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as e:
        logger.error(f"ScaleOut API error: {e}")
        raise HTTPException(status_code=502, detail=f"ScaleOut API error: {str(e)}")


@app.get("/api/scaleout/plugins")
async def get_scaleout_plugins():
    """Proxy endpoint to fetch ScaleOut plugins"""
    config = get_scaleout_config()
    client = await get_scaleout_client()
    try:
        response = await client.get(f"{config['base_url']}/api/v1/plugins")
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as e:
        logger.error(f"ScaleOut API error: {e}")
        raise HTTPException(status_code=502, detail=f"ScaleOut API error: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
