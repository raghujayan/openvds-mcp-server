#!/usr/bin/env python3
"""
OpenVDS MCP Server

An MCP (Model Context Protocol) server that enables AI-assisted access to 
Bluware OpenVDS seismic and volumetric data through natural language queries.
"""

import asyncio
import logging
import base64
from typing import Any, Optional
from pathlib import Path

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import (
    Resource,
    Tool,
    TextContent,
    ImageContent,
    EmbeddedResource,
    Prompt,
    PromptArgument,
    GetPromptResult,
    PromptMessage,
)
from pydantic import BaseModel, Field, AnyUrl
import json


def detect_image_format(img_bytes: bytes) -> str:
    """Detect image format from magic bytes"""
    if img_bytes[:8] == b'\x89PNG\r\n\x1a\n':
        return "image/png"
    elif img_bytes[:3] == b'\xff\xd8\xff':
        return "image/jpeg"
    else:
        return "image/png"  # Default to PNG


try:
    from .vds_client import VDSClient
    from .agent_manager import SeismicAgentManager
    from .data_integrity import get_integrity_agent
    from .bulk_operation_router import get_router
    from .automatic_validation import validate_response, get_validation_wrapper, ValidationContext
except ImportError:
    from vds_client import VDSClient
    from agent_manager import SeismicAgentManager
    from data_integrity import get_integrity_agent
    from bulk_operation_router import get_router
    from automatic_validation import validate_response, get_validation_wrapper, ValidationContext

# Import documentation search
try:
    from doc_search import search_documentation, list_available_documents
except ImportError:
    # Fallback if doc_search module not available
    def search_documentation(*args, **kwargs):
        return {"error": "Documentation search not available"}
    def list_available_documents(*args, **kwargs):
        return {"error": "Documentation search not available"}

# Import InteractivAI Advisor
try:
    from iai_advisor import get_interactivai_advice
except ImportError:
    def get_interactivai_advice(*args, **kwargs):
        return {"error": "InteractivAI Advisor not available"}

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("openvds-mcp-server")


class OpenVDSMCPServer:
    """MCP Server for OpenVDS data access"""

    def __init__(self):
        self.server = Server("openvds-mcp-server")
        self.vds_client: Optional[VDSClient] = None
        self.agent_manager: Optional[SeismicAgentManager] = None
        self.bulk_router = get_router()  # Automatic bulk operation routing
        self.setup_handlers()

    def _enrich_with_validation_metadata(
        self,
        result: dict,
        survey_id: Optional[str] = None,
        tool_name: Optional[str] = None
    ) -> dict:
        """
        Enrich tool result with COMPLETE Seismic Cop validation metadata

        Adds ALL metadata needed for comprehensive validation:
        - VDS CRS metadata (SOURCE OF TRUTH for CRS validation)
        - Survey bounds (for coordinate validation)
        - Survey metadata (for cross-survey checks)
        - Tool provenance (for tracking data sources)

        Args:
            result: Tool result dictionary
            survey_id: Survey identifier
            tool_name: Name of the tool that generated this result

        Returns:
            Enriched result with comprehensive validation metadata
        """
        validation_metadata = {
            "enabled": True,
            "survey_id": survey_id,
            "tool_name": tool_name,
            "vds_crs_metadata": None,
            "survey_metadata": None,
            "survey_bounds": None
        }

        # Extract comprehensive metadata if survey_id provided
        if survey_id and self.vds_client:
            try:
                # 1. VDS CRS Metadata (SOURCE OF TRUTH for CRS validation)
                vds_handle = self.vds_client._get_vds_handle(survey_id)
                vds_crs_metadata = self.vds_client.extract_crs_from_vds(vds_handle)
                if vds_crs_metadata:
                    validation_metadata["vds_crs_metadata"] = vds_crs_metadata
                    logger.info(f"✅ Extracted VDS CRS metadata for {survey_id}: {vds_crs_metadata.get('crs_id')}")

                # 2. Survey Metadata (for all validations)
                # Get from result if already present, otherwise extract
                survey_metadata = result if "dimensions" in result else None
                if survey_metadata:
                    validation_metadata["survey_metadata"] = survey_metadata

                    # 3. Survey Bounds (for coordinate validation)
                    if "dimensions" in survey_metadata:
                        dims = survey_metadata["dimensions"]
                        validation_metadata["survey_bounds"] = {
                            "inline_range": (dims.get("inline_min"), dims.get("inline_max")),
                            "crossline_range": (dims.get("crossline_min"), dims.get("crossline_max")),
                            "sample_range": (dims.get("sample_min"), dims.get("sample_max"))
                        }

            except Exception as e:
                logger.warning(f"Could not extract complete validation metadata: {e}")

        # Add comprehensive validation metadata to result
        enriched_result = {
            **result,
            "_seismic_cop_validation": {
                **validation_metadata,
                "instructions": (
                    "IMPORTANT: You MUST apply Seismic Cop validation to your response. "
                    "This includes ALL 9 cop categories:\n"
                    "1. No Computation Without Data Access\n"
                    "2. Tool Provenance Verification\n"
                    "3. Statistical Consistency\n"
                    "4. Coordinate Bounds Validation\n"
                    "5. Units Declaration\n"
                    "6. Cross-Survey Comparison Rules\n"
                    "7. Amplitude Interpretation\n"
                    "8. Edge Cases & Error Handling\n"
                    "9. CRS Validation (using VDS internal metadata as SOURCE OF TRUTH)\n\n"
                    "Use: validate_response(response_text, vds_crs_metadata=..., survey_metadata=..., tool_outputs=...)\n"
                    "Include the validation footer showing which cops were applied and their verdicts."
                )
            }
        }

        return enriched_result

    def setup_handlers(self):
        """Set up MCP protocol handlers"""
        
        @self.server.list_resources()
        async def list_resources() -> list[Resource]:
            """List available VDS resources (surveys, metadata)"""
            resources = []
            
            if self.vds_client and self.vds_client.is_connected:
                try:
                    surveys = await self.vds_client.list_surveys()
                    for survey in surveys:
                        resources.append(
                            Resource(
                                uri=AnyUrl(f"vds://survey/{survey['id']}"),
                                name=f"Survey: {survey['name']}",
                                description=f"Seismic survey metadata for {survey['name']}",
                                mimeType="application/json"
                            )
                        )
                except Exception as e:
                    logger.error(f"Error listing surveys: {e}")
            
            resources.append(
                Resource(
                    uri=AnyUrl("vds://info/capabilities"),
                    name="VDS Server Capabilities",
                    description="Information about VDS server capabilities and configuration",
                    mimeType="application/json"
                )
            )
            
            return resources
        
        @self.server.read_resource()
        async def read_resource(uri: AnyUrl) -> str:
            """Read a specific VDS resource"""
            uri_str = str(uri)
            logger.info(f"Reading resource: {uri_str}")
            
            if uri_str == "vds://info/capabilities":
                capabilities = {
                    "server_version": "1.0.0",
                    "openvds_version": "3.4.8",
                    "connected": self.vds_client.is_connected if self.vds_client else False,
                    "supported_formats": ["VDS", "SEG-Y (via conversion)"],
                    "supported_operations": [
                        "metadata_query",
                        "inline_extraction",
                        "crossline_extraction",
                        "volume_subsetting",
                        "survey_listing"
                    ]
                }
                return json.dumps(capabilities, indent=2)
            
            if uri_str.startswith("vds://survey/"):
                survey_id = uri_str.replace("vds://survey/", "")
                if self.vds_client:
                    metadata = await self.vds_client.get_survey_metadata(survey_id)
                    return json.dumps(metadata, indent=2)
                else:
                    return json.dumps({"error": "VDS client not connected"})
            
            return json.dumps({"error": f"Unknown resource: {uri}"})
        
        @self.server.list_tools()
        async def list_tools() -> list[Tool]:
            """List available VDS data extraction tools"""
            return [
                Tool(
                    name="extract_inline",
                    description="Extract a specific inline slice from a seismic survey",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier or path to VDS file"
                            },
                            "inline_number": {
                                "type": "integer",
                                "description": "Inline number to extract"
                            },
                            "sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [start, end] sample range",
                                "minItems": 2,
                                "maxItems": 2
                            }
                        },
                        "required": ["survey_id", "inline_number"]
                    }
                ),
                Tool(
                    name="extract_crossline",
                    description="Extract a specific crossline slice from a seismic survey",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier or path to VDS file"
                            },
                            "crossline_number": {
                                "type": "integer",
                                "description": "Crossline number to extract"
                            },
                            "sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [start, end] sample range",
                                "minItems": 2,
                                "maxItems": 2
                            }
                        },
                        "required": ["survey_id", "crossline_number"]
                    }
                ),
                Tool(
                    name="extract_volume_subset",
                    description="Extract a volumetric subset from a seismic survey",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier or path to VDS file"
                            },
                            "inline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[start, end] inline range",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "crossline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[start, end] crossline range",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [start, end] sample range",
                                "minItems": 2,
                                "maxItems": 2
                            }
                        },
                        "required": ["survey_id", "inline_range", "crossline_range"]
                    }
                ),
                Tool(
                    name="extract_formation_interval_volume",
                    description=(
                        "Crop a seismic survey to a formation interval's Z-window (e.g. the Hugin "
                        "top–base window from formation_get_interval). Provide the interval's TWT "
                        "bounds (ms) and/or TVDSS bounds (m); the tool auto-selects time vs depth "
                        "from the VDS's own vertical axis and refuses to crop on a domain mismatch "
                        "(it will not silently apply depth metres to a time-domain volume). Returns "
                        "volume statistics plus the resolved z_window provenance."
                    ),
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier or path to VDS file"
                            },
                            "twt_bounds": {
                                "type": "array",
                                "items": {"type": "number"},
                                "description": "[top, base] two-way time in ms (for a time-domain VDS)",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "tvdss_bounds": {
                                "type": "array",
                                "items": {"type": "number"},
                                "description": "[top, base] TVD sub-sea in m, negative below datum (for a depth-domain VDS)",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "inline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [start, end] inline range; defaults to full survey extent",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "crossline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [start, end] crossline range; defaults to full survey extent",
                                "minItems": 2,
                                "maxItems": 2
                            }
                        },
                        "required": ["survey_id"]
                    }
                ),
                Tool(
                    name="get_survey_info",
                    description="Get detailed metadata and statistics for a seismic survey",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier or path to VDS file"
                            },
                            "include_stats": {
                                "type": "boolean",
                                "description": "Include statistical analysis (min/max/mean amplitudes)",
                                "default": True
                            }
                        },
                        "required": ["survey_id"]
                    }
                ),
                Tool(
                    name="search_surveys",
                    description="Search and explore VDS surveys interactively. Use this for initial discovery and filtering. Returns summary statistics and sample results to help users refine their search.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "search_query": {
                                "type": "string",
                                "description": "Free-text search query (searches file paths, names, regions). Examples: 'Brazil', 'Santos Basin', '2023', 'PSTM'"
                            },
                            "filter_region": {
                                "type": "string",
                                "description": "Filter by region/location in file path"
                            },
                            "filter_year": {
                                "type": "integer",
                                "description": "Filter by year in file path or metadata"
                            },
                            "offset": {
                                "type": "integer",
                                "description": "Offset for pagination (default 0). Use this to get next batch of results.",
                                "default": 0,
                                "minimum": 0
                            },
                            "limit": {
                                "type": "integer",
                                "description": "Number of results per page (default 20, max 100)",
                                "default": 20,
                                "minimum": 1,
                                "maximum": 100
                            }
                        }
                    }
                ),
                Tool(
                    name="get_survey_stats",
                    description="Get aggregate statistics about available surveys without loading individual records. Use this to understand the dataset before querying.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "filter_region": {
                                "type": "string",
                                "description": "Optional region filter"
                            },
                            "filter_year": {
                                "type": "integer",
                                "description": "Optional year filter"
                            }
                        }
                    }
                ),
                Tool(
                    name="get_facets",
                    description="Get pre-computed facets (filters) for instant filtering. Returns available regions, years, data types, and counts. MUCH faster than search_surveys for initial exploration.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "filter_region": {
                                "type": "string",
                                "description": "Pre-filter by region before computing facets"
                            },
                            "filter_year": {
                                "type": "integer",
                                "description": "Pre-filter by year before computing facets"
                            }
                        }
                    }
                ),
                Tool(
                    name="get_cache_stats",
                    description="Get cache performance statistics to understand query performance",
                    inputSchema={
                        "type": "object",
                        "properties": {}
                    }
                ),
                Tool(
                    name="extract_inline_image",
                    description="""⚠️ SINGLE INLINE ONLY ⚠️ Extract ONE inline slice and generate seismic image. Returns PNG for visual analysis.

IMPORTANT: This tool is ONLY for extracting a SINGLE inline. If the user wants multiple inlines, ranges (e.g. '51000 to 59000'), patterns (e.g. 'every 100th'), or any bulk operation, you MUST use 'agent_start_extraction' instead. The system will automatically detect and route bulk operations to the agent.

PRIVACY: Set send_to_claude=true when user wants to SEE or ANALYZE images. Set to false only for programmatic/API usage where images aren't needed.

📊 UNITS REQUIREMENT:
ALL statistics returned include units or explicit "(unitless)" notation:
- Amplitude values: (unitless) - arbitrary scaling from acquisition/processing
- Sample numbers: (samples)
- Inline/crossline numbers: (line numbers)
- Frequencies (if computed): Hz
- Dimensions: (pixels), (traces), (samples)

⚠️ DOMAIN KNOWLEDGE - AMPLITUDE INTERPRETATION:

CRITICAL: Seismic amplitude values are UNITLESS and have NO absolute physical meaning.
They are relative values that depend on:
- Acquisition equipment (receivers, sources, geometry)
- Processing workflows (gain, filters, migration, scaling)
- Arbitrary normalization applied during processing

SAFE INTERPRETATIONS (within ONE survey only):
✓ "Inline 55000 shows 2x higher amplitude than inline 54000"
✓ "Amplitude contrast at this location is 3σ above background"
✓ "Relative amplitude pattern indicates bright spot"
✓ "Amplitude range: -1247.3 to 2487.3 (unitless)"

UNSAFE INTERPRETATIONS (NEVER do this):
✗ "This survey has higher amplitudes than another survey" (meaningless without normalization)
✗ "Amplitude is 2487" without stating (unitless)
✗ "Compare raw amplitude values between different surveys"

FOR CROSS-SURVEY COMPARISONS:
- Use 'compare_survey_quality_metrics' (compares SNR, frequency, continuity)
- Use 'get_normalized_amplitude_statistics' (RMS-normalized, comparable)
- NEVER compare raw amplitude values between surveys

ALWAYS specify units or explicitly state (unitless) in all responses!""",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "inline_number": {
                                "type": "integer",
                                "description": "Inline number to extract"
                            },
                            "sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [start, end] sample range",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "colormap": {
                                "type": "string",
                                "description": "Color scheme: 'seismic' (red-white-blue), 'gray', or 'petrel'",
                                "default": "seismic",
                                "enum": ["seismic", "gray", "petrel"]
                            },
                            "clip_percentile": {
                                "type": "number",
                                "description": "Amplitude clipping percentile (default 99.0)",
                                "default": 99.0,
                                "minimum": 90.0,
                                "maximum": 100.0
                            },
                            "send_to_claude": {
                                "type": "boolean",
                                "description": "Set to true when user wants to SEE images (visual QC, analysis, display). Set to false only for programmatic use where images aren't needed. Default true for conversational use.",
                                "default": True
                            },
                            "well_name": {
                                "type": "string",
                                "description": "Optional well name to overlay formation tops on the section (e.g., '15/9-F-11 B'). Fetches markers from OSDU and draws tick marks at the well's real crossline position."
                            },
                            "log_curve_name": {
                                "type": "string",
                                "description": "Optional log curve to display alongside the well trajectory (e.g., 'GR', 'RHOB', 'DT'). Requires well_name. Draws filled wiggle at the well position."
                            },
                            "_skip_formation_tops": {
                                "type": "boolean",
                                "description": "Internal: when true, skip rendering formation tops but still compute well position for log curve display.",
                                "default": False
                            }
                        },
                        "required": ["survey_id", "inline_number"]
                    }
                ),
                Tool(
                    name="extract_crossline_image",
                    description="""⚠️ SINGLE CROSSLINE ONLY ⚠️ Extract ONE crossline slice and generate seismic image. Returns PNG for visual analysis.

IMPORTANT: This tool is ONLY for extracting a SINGLE crossline. If the user wants multiple crosslines, ranges, patterns (e.g. 'every Nth', 'skipping 100'), or any bulk operation, you MUST use 'agent_start_extraction' instead. The system will automatically detect and route bulk operations to the agent.

PRIVACY: Set send_to_claude=true when user wants to SEE or ANALYZE images. Set to false only for programmatic/API usage where images aren't needed.

📊 UNITS REQUIREMENT:
ALL statistics returned include units or explicit "(unitless)" notation:
- Amplitude values: (unitless) - arbitrary scaling from acquisition/processing
- Sample numbers: (samples)
- Inline/crossline numbers: (line numbers)
- Dimensions: (pixels), (traces), (samples)

⚠️ DOMAIN KNOWLEDGE - AMPLITUDE INTERPRETATION:

CRITICAL: Seismic amplitude values are UNITLESS and have NO absolute physical meaning.
Amplitudes vary arbitrarily between surveys due to different acquisition/processing.

SAFE: Compare within ONE survey only
UNSAFE: Compare raw amplitudes between different surveys
FOR CROSS-SURVEY: Use 'compare_survey_quality_metrics' or 'get_normalized_amplitude_statistics'

ALWAYS specify units or explicitly state (unitless) in all responses!""",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "crossline_number": {
                                "type": "integer",
                                "description": "Crossline number to extract"
                            },
                            "sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [start, end] sample range",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "colormap": {
                                "type": "string",
                                "description": "Color scheme: 'seismic', 'gray', or 'petrel'",
                                "default": "seismic",
                                "enum": ["seismic", "gray", "petrel"]
                            },
                            "clip_percentile": {
                                "type": "number",
                                "description": "Amplitude clipping percentile (default 99.0)",
                                "default": 99.0,
                                "minimum": 90.0,
                                "maximum": 100.0
                            },
                            "send_to_claude": {
                                "type": "boolean",
                                "description": "Set to true when user wants to SEE images (visual QC, analysis, display). Set to false only for programmatic use where images aren't needed. Default true for conversational use.",
                                "default": True
                            }
                        },
                        "required": ["survey_id", "crossline_number"]
                    }
                ),
                Tool(
                    name="extract_timeslice_image",
                    description="""Extract a time/depth slice (map view) and generate a seismic image visualization. Returns PNG image showing amplitude distribution across the survey area at a specific time/depth.

PRIVACY: Set send_to_claude=true when user wants to SEE or ANALYZE images. Set to false only for programmatic/API usage where images aren't needed.

📊 UNITS REQUIREMENT:
ALL statistics returned include units or explicit "(unitless)" notation:
- Amplitude values: (unitless) - arbitrary scaling from acquisition/processing
- Time/depth values: (samples) or (ms) or (m) depending on domain
- Inline/crossline ranges: (line numbers)

⚠️ DOMAIN KNOWLEDGE - AMPLITUDE INTERPRETATION:

CRITICAL: Seismic amplitude values are UNITLESS and have NO absolute physical meaning.
Amplitudes vary arbitrarily between surveys due to different acquisition/processing.

SAFE: Compare within ONE survey only
UNSAFE: Compare raw amplitudes between different surveys
FOR CROSS-SURVEY: Use 'compare_survey_quality_metrics' or 'get_normalized_amplitude_statistics'

ALWAYS specify units or explicitly state (unitless) in all responses!""",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "time_value": {
                                "type": "integer",
                                "description": "Time/depth value to extract"
                            },
                            "inline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [start, end] inline range",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "crossline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [start, end] crossline range",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "colormap": {
                                "type": "string",
                                "description": "Color scheme: 'seismic', 'gray', or 'petrel'",
                                "default": "seismic",
                                "enum": ["seismic", "gray", "petrel"]
                            },
                            "clip_percentile": {
                                "type": "number",
                                "description": "Amplitude clipping percentile (default 99.0)",
                                "default": 99.0,
                                "minimum": 90.0,
                                "maximum": 100.0
                            },
                            "send_to_claude": {
                                "type": "boolean",
                                "description": "Set to true when user wants to SEE images (visual QC, analysis, display). Set to false only for programmatic use where images aren't needed. Default true for conversational use.",
                                "default": True
                            }
                        },
                        "required": ["survey_id", "time_value"]
                    }
                ),
                # Agent tools
                Tool(
                    name="agent_start_extraction",
                    description="""**USE THIS FOR BULK/MULTIPLE EXTRACTIONS** - Start autonomous extraction from natural language instruction.

The agent will parse the instruction and execute extractions in the background (non-blocking).

USE THIS FOR: multiple slices, ranges, patterns (every Nth, skipping N), or any instruction with 'all', 'every', 'multiple'.

Check progress with agent_get_status.

EXAMPLES:
- 'Extract all inlines from 51000 to 59000 at 2000 spacing'
- 'Extract crosslines skipping 100 for QC'
- 'Extract every 500th inline'
- 'Extract 3 representative inlines'

📊 UNITS IN RESULTS:
Agent results include units for all quantities:
- Amplitudes: (unitless)
- Line numbers: (line numbers)
- Sample numbers: (samples)
- Dimensions: (pixels), (traces), (samples)

⚠️ DOMAIN NOTE:
Agent extracts images for SINGLE SURVEY only. Images stored in container memory (not sent to Anthropic).
For cross-survey comparisons, use 'compare_survey_quality_metrics' AFTER extraction.""",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "VDS survey identifier"
                            },
                            "instruction": {
                                "type": "string",
                                "description": "Natural language extraction instruction"
                            },
                            "auto_execute": {
                                "type": "boolean",
                                "description": "Start execution immediately (default: True)",
                                "default": True
                            }
                        },
                        "required": ["survey_id", "instruction"]
                    }
                ),
                Tool(
                    name="agent_get_status",
                    description="⚠️ ONLY USE WHEN USER EXPLICITLY ASKS ⚠️ Get status of autonomous agent. The agent runs in background - DO NOT automatically poll status. Only call this when the user specifically asks to check progress. The agent will continue working whether you check or not.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "session_id": {
                                "type": "string",
                                "description": "Optional session ID (defaults to active session)"
                            }
                        }
                    }
                ),
                Tool(
                    name="agent_pause",
                    description="Pause agent execution. The agent will pause after completing the current task. Use agent_resume to continue.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "session_id": {
                                "type": "string",
                                "description": "Optional session ID (defaults to active session)"
                            }
                        }
                    }
                ),
                Tool(
                    name="agent_resume",
                    description="Resume paused agent execution",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "session_id": {
                                "type": "string",
                                "description": "Optional session ID (defaults to active session)"
                            }
                        }
                    }
                ),
                Tool(
                    name="agent_get_results",
                    description="⚠️ ONLY USE WHEN USER EXPLICITLY ASKS ⚠️ Get results from agent session. DO NOT automatically call this after starting agent. Only use when user specifically asks for results (e.g. 'show me the results', 'what did the agent find'). The agent works independently.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "session_id": {
                                "type": "string",
                                "description": "Optional session ID (defaults to active session)"
                            }
                        }
                    }
                ),
                # Data Integrity / Validation Tools
                Tool(
                    name="validate_extracted_statistics",
                    description="""⚠️ CRITICAL - Use this to validate claimed statistics against actual data.

This prevents hallucinations by re-computing statistics from raw data and comparing to claims.

WHEN TO USE:
✅ After extracting data and making statistical claims
✅ To verify any numeric claim about seismic data (max amplitude, mean, std, etc.)
✅ Before reporting statistics to users

IMPORTANT:
- All statistics are re-computed from raw data (not estimated)
- Default tolerance: ±5% (configurable)
- Returns PASS/FAIL for each claim with actual values
- If validation FAILS, use the corrected values provided

Example:
  Claimed: max amplitude = 2500
  Agent validates: max = 2487.3 (within 5% tolerance) → PASS

  Claimed: mean amplitude = 145
  Agent validates: mean = 12.4 (error too large) → FAIL
  Correction: "Mean amplitude is 12.4 (not 145)"
""",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "section_type": {
                                "type": "string",
                                "description": "Type of section: 'inline', 'crossline', or 'timeslice'",
                                "enum": ["inline", "crossline", "timeslice"]
                            },
                            "section_number": {
                                "type": "integer",
                                "description": "Section number (inline number, crossline number, or time value)"
                            },
                            "claimed_statistics": {
                                "type": "object",
                                "description": "Statistics to validate (e.g., {'max': 2500, 'mean': 145, 'std': 490})",
                                "additionalProperties": {"type": "number"}
                            },
                            "tolerance": {
                                "type": "number",
                                "description": "Tolerance as decimal (default 0.05 = 5%)",
                                "default": 0.05,
                                "minimum": 0.0,
                                "maximum": 1.0
                            }
                        },
                        "required": ["survey_id", "section_type", "section_number", "claimed_statistics"]
                    }
                ),
                Tool(
                    name="verify_spatial_coordinates",
                    description="""Verify spatial coordinates are within survey bounds.

Prevents hallucinations about feature locations by checking against actual survey dimensions.

WHEN TO USE:
✅ When claiming a feature is at specific inline/crossline/sample coordinates
✅ To verify locations before reporting to users
✅ When analyzing spatial patterns

Example:
  Claimed: "Fault at inline 55000, crossline 8250"
  Agent checks: Both are within survey bounds → VALID

  Claimed: "Feature at inline 60000"
  Agent checks: Survey ends at 59001 → OUT_OF_BOUNDS (corrects the user)
""",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "claimed_location": {
                                "type": "object",
                                "description": "Location to verify (e.g., {'inline': 55000, 'crossline': 8250, 'sample': 6200})",
                                "properties": {
                                    "inline": {"type": "integer"},
                                    "crossline": {"type": "integer"},
                                    "sample": {"type": "integer"}
                                }
                            }
                        },
                        "required": ["survey_id", "claimed_location"]
                    }
                ),
                Tool(
                    name="check_statistical_consistency",
                    description="""Check if reported statistics are internally consistent.

Catches mathematically impossible combinations (e.g., mean > max, percentiles out of order).

WHEN TO USE:
✅ Before reporting a set of statistics to verify they make sense
✅ To catch computation errors or data quality issues
✅ As a sanity check on any statistical summary

Example checks:
- min ≤ mean ≤ max
- p10 ≤ p25 ≤ p50 ≤ p75 ≤ p90 (monotonically increasing)
- std ≥ 0
- RMS ≥ |mean| (approximately)

Example:
  Statistics: {min: 100, max: 500, mean: 600}
  Agent: FAIL - "Mean (600) cannot be greater than max (500)"
""",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "statistics": {
                                "type": "object",
                                "description": "Statistics to check for consistency",
                                "additionalProperties": {"type": "number"}
                            }
                        },
                        "required": ["statistics"]
                    }
                ),
                Tool(
                    name="validate_vds_metadata",
                    description="""⚠️ CRITICAL ENHANCED - Validate metadata claims with intelligent field matching and WKT parsing.

NEW FEATURES (v2.0):
🎯 Smart field matching - Automatically searches multiple locations and aliases
🗺️ WKT parsing - Extracts EPSG codes, datum, projection from WKT strings
🔍 Fuzzy matching - Handles case variations and unit equivalents (ms=milliseconds)
📊 Confidence scoring - Returns confidence levels for partial matches
💡 Suggestions - Provides helpful suggestions when fields not found
🔬 Discovery mode - Explore available metadata without validation

WHEN TO USE:
✅ Validating CRS claims (projection, UTM zone, EPSG, datum)
✅ Validating dimension ranges (inline/crossline/sample extent)
✅ Validating import metadata (filenames, timestamps)
✅ Exploring what metadata is available (discovery mode)

VALIDATION MODES:
- "crs": Validates CRS/projection claims with WKT parsing
- "dimensions": Validates dimension ranges and counts
- "import_info": Validates import metadata
- "discover": Explores available metadata (no claims needed)
- "all": Validates all provided claims (default)

SMART MATCHING FEATURES:
- Searches multiple locations: root, nested paths, WKT strings
- Field aliases: "epsg" = "epsg_code" = "srs_code"
- Unit equivalence: "ms" = "milliseconds", "m" = "meters"
- Case-insensitive: "WGS84" = "wgs84" = "WGS 84"
- Fuzzy matching: "ED50 / UTM zone 31N" ≈ "ED50 / UTM Zone 31N"

RESPONSE FORMAT:
{
  "overall_status": "PASS" | "MOSTLY_VALID" | "PARTIALLY_VALID" | "FAIL",
  "validation_score": 0.85,  // 0.0-1.0
  "total_claims": 10,
  "passed": 7,
  "partial": 2,
  "failed": 1,
  "details": {
    "crs.epsg_code": {
      "status": "PASS",
      "claimed": 23031,
      "actual": 23031,
      "source": "crs_info.crsWkt (parsed from WKT)",
      "confidence": 1.0,
      "match_type": "exact"
    }
  }
}

DISCOVERY MODE EXAMPLE:
validation_type="discover" → Returns all available CRS metadata with WKT parsing

Example:
  Claimed: {"crs": {"projection": "UTM 31N", "epsg_code": 23031}}
  Tool finds: Parses WKT string, extracts EPSG:23031 → PASS with confidence 1.0
  Tool suggests: If not found, shows similar fields and alternative paths
""",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "claimed_metadata": {
                                "type": "object",
                                "description": """Metadata claims to validate (optional for discovery mode). Structure:
{
  "crs": {"utm_zone": 31, "hemisphere": "N", "datum": "WGS84", "epsg_code": 23031, ...},
  "dimensions": {"Inline": {"min": 51000, "max": 59001, "count": 8002}, ...},
  "import_info": {"input_filename": "survey.sgy", ...}
}""",
                                "additionalProperties": True
                            },
                            "validation_type": {
                                "type": "string",
                                "description": "Validation type: 'crs', 'dimensions', 'import_info', 'discover' (explore metadata), or 'all'",
                                "enum": ["crs", "dimensions", "import_info", "discover", "all"],
                                "default": "all"
                            },
                            "smart_matching": {
                                "type": "boolean",
                                "description": "Enable intelligent field matching with aliases and fuzzy matching (default: true)",
                                "default": True
                            },
                            "parse_wkt": {
                                "type": "boolean",
                                "description": "Enable WKT (Well-Known Text) parsing for CRS data (default: true)",
                                "default": True
                            },
                            "discovery_mode": {
                                "type": "boolean",
                                "description": "Explore available metadata without validation (default: false). Can also use validation_type='discover'",
                                "default": False
                            }
                        },
                        "required": ["survey_id"]
                    }
                )
,
                Tool(
                    name="compute_global_stats",
                    description="[COMPUTE AGENT] Sample seismic volume and compute global amplitude statistics. Returns real numerical results - no hallucination. Execution: 5-10 seconds.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "decimation_factor": {
                                "type": "integer",
                                "description": "Sample every Nth inline/crossline (default: 10 for speed)",
                                "default": 10,
                                "minimum": 1,
                                "maximum": 50
                            },
                            "compute_histogram": {
                                "type": "boolean",
                                "description": "Whether to compute amplitude histogram (default: true)",
                                "default": True
                            },
                            "num_bins": {
                                "type": "integer",
                                "description": "Number of histogram bins (default: 100)",
                                "default": 100,
                                "minimum": 10,
                                "maximum": 500
                            }
                        },
                        "required": ["survey_id"]
                    }
                ),
                Tool(
                    name="detect_outliers",
                    description="[COMPUTE AGENT] Systematically detect amplitude outliers using z-score analysis. Returns outlier coordinates and spatial clusters - no hypothesizing. Execution: 5-15 seconds.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "z_threshold": {
                                "type": "number",
                                "description": "Z-score threshold for outlier detection (default: 3.0 = mean ± 3σ)",
                                "default": 3.0,
                                "minimum": 1.0,
                                "maximum": 10.0
                            },
                            "decimation_factor": {
                                "type": "integer",
                                "description": "Sample every Nth inline/crossline (default: 5)",
                                "default": 5,
                                "minimum": 1,
                                "maximum": 20
                            },
                            "max_outliers": {
                                "type": "integer",
                                "description": "Maximum number of outliers to report (default: 1000)",
                                "default": 1000,
                                "minimum": 10,
                                "maximum": 10000
                            },
                            "cluster_distance": {
                                "type": "number",
                                "description": "Distance threshold for spatial clustering in samples (default: 50.0)",
                                "default": 50.0
                            },
                            "min_cluster_size": {
                                "type": "integer",
                                "description": "Minimum cluster size to report (default: 5)",
                                "default": 5,
                                "minimum": 1
                            }
                        },
                        "required": ["survey_id"]
                    }
                ),
                Tool(
                    name="extract_window",
                    description="[COMPUTE AGENT] Extract and analyze a sub-volume with background comparison. Returns window stats + z-score vs global mean - no guessing. Execution: 3-8 seconds.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "inline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_inline, max_inline] in world coordinates",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "crossline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_crossline, max_crossline] in world coordinates",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [min_sample, max_sample] indices (null = full depth)",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "compute_background": {
                                "type": "boolean",
                                "description": "Whether to compute background statistics for comparison (default: true)",
                                "default": True
                            },
                            "background_decimation": {
                                "type": "integer",
                                "description": "Decimation for background sampling (default: 10)",
                                "default": 10,
                                "minimum": 1,
                                "maximum": 50
                            }
                        },
                        "required": ["survey_id", "inline_range", "crossline_range"]
                    }
                ),
                Tool(
                    name="compute_coherence",
                    description="[COMPUTE AGENT] Zone-based seismic coherence analysis. Scans a sub-volume in BOTH inline and crossline directions to FIND discontinuities (faults, edges). Returns coherence_drop, trace_count, 2D coherence maps, and low-coherence region locations. Execution: 2-8 seconds depending on zone size.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "inline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_inline, max_inline] in world coordinates — zone to scan",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "crossline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_crossline, max_crossline] in world coordinates — zone to scan",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [min_sample, max_sample] indices (null = full depth)",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "window_size": {
                                "type": "integer",
                                "description": "Sliding window size in samples for semblance computation (default: 21, odd recommended)",
                                "default": 21,
                                "minimum": 3,
                                "maximum": 101
                            },
                            "coherence_threshold": {
                                "type": "number",
                                "description": "Coherence below this is classified as low-coherence / discontinuity (default: 0.6)",
                                "default": 0.6,
                                "minimum": 0.1,
                                "maximum": 0.95
                            }
                        },
                        "required": ["survey_id", "inline_range", "crossline_range"]
                    }
                ),
                Tool(
                    name="compute_snr",
                    description="[COMPUTE AGENT] Compute signal-to-noise ratio (SNR) from seismic data. Compares RMS amplitude of a signal window (target zone) to a noise window (quiet zone). Returns snr_db that feeds into VERITY confidence. If noise window is omitted, auto-picks from the shallowest 10% of samples. Execution: 1-4 seconds.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "signal_inline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_inline, max_inline] world coordinates for signal window",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "signal_crossline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_crossline, max_crossline] world coordinates for signal window",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "signal_sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_sample, max_sample] indices for signal window",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "noise_inline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [min_inline, max_inline] for noise window (auto-picked if omitted)",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "noise_crossline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [min_crossline, max_crossline] for noise window",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "noise_sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [min_sample, max_sample] indices for noise window",
                                "minItems": 2,
                                "maxItems": 2
                            }
                        },
                        "required": ["survey_id", "signal_inline_range", "signal_crossline_range", "signal_sample_range"]
                    }
                ),
                Tool(
                    name="compute_lateral_continuity",
                    description="[COMPUTE AGENT] Compute lateral continuity along a seismic line by measuring trace-to-trace correlation. Returns continuity_ratio (fraction of trace pairs above threshold) and amplitude_correlation (mean correlation). Different from coherence: coherence detects discontinuities, this measures reflector tracking. Execution: 1-5 seconds.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "direction": {
                                "type": "string",
                                "enum": ["inline", "crossline"],
                                "description": "Fixed direction — traces are extracted perpendicular to this"
                            },
                            "line_number": {
                                "type": "integer",
                                "description": "World coordinate of the line to analyze"
                            },
                            "sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [min_sample, max_sample] indices (null = full depth)",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "correlation_threshold": {
                                "type": "number",
                                "description": "Trace pairs with correlation above this are counted as continuous (default: 0.7)",
                                "default": 0.7,
                                "minimum": 0.0,
                                "maximum": 1.0
                            }
                        },
                        "required": ["survey_id", "direction", "line_number"]
                    }
                ),
                # =============================================================================
                # PHASE 4: ADVANCED SEISMIC ATTRIBUTES
                # =============================================================================
                Tool(
                    name="compute_spectral_decomp",
                    description="[COMPUTE AGENT] Short-window spectral decomposition at target frequencies. Returns dominant_frequency_hz, spectral_bandwidth_hz, peak_amplitude, and per-frequency amplitude map. Use for thin-bed detection, DHI identification, and stratigraphic analysis. Execution: 2-8 seconds.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "inline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_inline, max_inline] world coordinates",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "crossline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_crossline, max_crossline] world coordinates",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [min_sample, max_sample] indices (null = full depth)",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "target_frequencies": {
                                "type": "array",
                                "items": {"type": "number"},
                                "description": "Frequencies to evaluate in Hz (default: [10, 20, 30, 40, 50, 60])"
                            },
                            "window_ms": {
                                "type": "number",
                                "description": "DFT window length in milliseconds (default: 40)",
                                "default": 40,
                                "minimum": 10,
                                "maximum": 200
                            }
                        },
                        "required": ["survey_id", "inline_range", "crossline_range"]
                    }
                ),
                Tool(
                    name="compute_rms_amplitude",
                    description="[COMPUTE AGENT] Root-mean-square amplitude per trace in a time window. Returns rms_mean, rms_std, anomalous_trace_ratio (traces > 2σ from mean), and dynamic_range_db. Standard DHI attribute for mapping amplitude anomalies at horizon level. Execution: 1-4 seconds.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "inline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_inline, max_inline] world coordinates",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "crossline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_crossline, max_crossline] world coordinates",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [min_sample, max_sample] indices (null = full depth)",
                                "minItems": 2,
                                "maxItems": 2
                            }
                        },
                        "required": ["survey_id", "inline_range", "crossline_range"]
                    }
                ),
                Tool(
                    name="compute_instantaneous_attributes",
                    description="[COMPUTE AGENT] Hilbert transform → instantaneous envelope (amplitude), phase, and frequency. Returns envelope_mean, phase_stability (fraction of traces with smooth phase), frequency_mean_hz, frequency_bandwidth_hz. Three attributes from one computation — core interpretation tools. Execution: 2-6 seconds.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier"
                            },
                            "inline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_inline, max_inline] world coordinates",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "crossline_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "[min_crossline, max_crossline] world coordinates",
                                "minItems": 2,
                                "maxItems": 2
                            },
                            "sample_range": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Optional [min_sample, max_sample] indices (null = full depth)",
                                "minItems": 2,
                                "maxItems": 2
                            }
                        },
                        "required": ["survey_id", "inline_range", "crossline_range"]
                    }
                ),
                # =============================================================================
                # PHASE 2: WELL-SEISMIC INTEGRATION TOOLS
                # =============================================================================
                Tool(
                    name="compute_well_tie",
                    description="[COMPUTE AGENT] Compute well-to-seismic synthetic tie. Fetches sonic (DT) + density (RHOB) logs and checkshots from OSDU, generates synthetic seismogram, and cross-correlates with seismic trace at well location. Returns correlation_coefficient and time_shift_ms that feed into VERITY well_seismic_tie_mass(). Execution: 2-5 seconds.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier (VDS path or sd:// URL)"
                            },
                            "well_name": {
                                "type": "string",
                                "description": "Well name in OSDU (e.g., '15/9-F-11 B')"
                            },
                            "wavelet_freq_hz": {
                                "type": "number",
                                "description": "Ricker wavelet dominant frequency in Hz (default: 25)",
                                "default": 25.0,
                                "minimum": 5.0,
                                "maximum": 80.0
                            },
                            "max_shift_samples": {
                                "type": "integer",
                                "description": "Maximum lag in samples for cross-correlation shift search (default: 20)",
                                "default": 20,
                                "minimum": 1,
                                "maximum": 100
                            },
                            "twt_window": {
                                "type": "array",
                                "items": {"type": "number"},
                                "description": "Optional [min_ms, max_ms] TWT window to scope the tie to a formation interval (e.g. Hugin top–base, from formation_get_interval). Omit to tie the full overlapping range.",
                                "minItems": 2,
                                "maxItems": 2
                            }
                        },
                        "required": ["survey_id", "well_name"]
                    }
                ),
                Tool(
                    name="track_horizon",
                    description="[COMPUTE AGENT] Auto-track a seismic horizon from a real formation-top seed and validate it against the well tie. Seeds from the formation marker TWT at the well (MD→TWT via real checkshots), follows the same-polarity amplitude reflector across the real inline section through the well, and returns the tracked horizon, a residual (|horizon TWT at well − seed TWT|), coverage, and a section image with the horizon overlaid. Feeds VERITY horizon_consistency_mass(). Untracked traces are reported as gaps, never interpolated. Execution: 2-5 seconds.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier (VDS path or sd:// URL)"
                            },
                            "well_name": {
                                "type": "string",
                                "description": "Well providing the seed marker in OSDU (e.g., '15/9-19 A')"
                            },
                            "formation_name": {
                                "type": "string",
                                "description": "Formation marker to seed from (e.g., 'Hugin Fm. Top'). Matched case-insensitively against the well's markers. Provide this OR seed_twt_ms."
                            },
                            "seed_twt_ms": {
                                "type": "number",
                                "description": "Explicit seed TWT in ms (overrides formation_name lookup). Use when the seed TWT is already known (e.g., from compute_well_tie)."
                            },
                            "search_radius_ms": {
                                "type": "number",
                                "description": "Half-window in ms for snapping the seed and following the reflector trace-to-trace (default: 12).",
                                "default": 12.0,
                                "minimum": 2.0,
                                "maximum": 50.0
                            }
                        },
                        "required": ["survey_id", "well_name"]
                    }
                ),
                Tool(
                    name="confirm_formation_tops",
                    description="[COMPUTE AGENT] Confirm formation top picks using multi-curve gradient analysis. For each formation top, checks how many log curves show a character change at the pick depth. Returns num_confirming_curves and pick_method per top, feeding into VERITY formation_top_mass(). Supports cross-well confirmation: formation tops from well_name, log curves from log_well_name (e.g., tops from F-11 B, logs from sidetrack F-11 T2). Execution: 1-2 seconds.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "well_name": {
                                "type": "string",
                                "description": "Well with formation tops in OSDU (e.g., '15/9-F-11 B')"
                            },
                            "log_well_name": {
                                "type": "string",
                                "description": "Well to fetch log curves from, if different from well_name (e.g., '15/9-F-11 T2' sidetrack with DT). Defaults to well_name.",
                            },
                            "curve_names": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Log curve mnemonics to check (e.g., ['GR', 'RHOB', 'DT']). If omitted, checks all available curves.",
                            },
                            "window_m": {
                                "type": "number",
                                "description": "Half-window in meters around pick depth for gradient check (default: 5.0)",
                                "default": 5.0,
                                "minimum": 1.0,
                                "maximum": 50.0
                            },
                            "gradient_threshold_sigma": {
                                "type": "number",
                                "description": "Gradient must exceed this many standard deviations to confirm (default: 2.0)",
                                "default": 2.0,
                                "minimum": 0.5,
                                "maximum": 5.0
                            }
                        },
                        "required": ["well_name"]
                    }
                ),
                # =============================================================================
                # INTERACTIVAI DOCUMENTATION SEARCH
                # =============================================================================
                Tool(
                    name="search_interactivai_docs",
                    description="""Search InteractivAI documentation including Best Practices Guide and User Guide.
                    
Use this tool when users ask about:
- InteractivAI workflows and best practices
- How to use InteractivAI features
- ML-based seismic interpretation guidance
- Recommended settings and parameters
- Troubleshooting InteractivAI issues

Returns relevant sections with citations (document name, page number, section).""",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": "Natural language search query about InteractivAI"
                            },
                            "top_k": {
                                "type": "integer",
                                "description": "Number of results to return (default: 5)",
                                "default": 5,
                                "minimum": 1,
                                "maximum": 10
                            },
                            "doc_filter": {
                                "type": "string",
                                "description": "Optional: filter by document name (e.g., 'best-practices' or 'user-guide')"
                            }
                        },
                        "required": ["query"]
                    }
                ),
                Tool(
                    name="list_interactivai_docs",
                    description="List all available InteractivAI documentation files that can be searched.",
                    inputSchema={
                        "type": "object",
                        "properties": {}
                    }
                ),
                Tool(
                    name="get_interactivai_advice",
                    description="""Get context-aware InteractivAI recommendations based on the CURRENT SURVEY.
                    
This tool analyzes the user's seismic survey and provides TAILORED recommendations for:
- Labeling strategies (Regional vs Focused vs Sparse)
- Best practices specific to their survey size and characteristics
- Feature-specific guidance (faults, reservoirs, horizons)

USE THIS TOOL when users ask about:
- "How should I label this seismic?"
- "What labeling strategy should I use?"
- "How do I approach faults/reservoirs in InteractivAI?"
- Any InteractivAI workflow question related to their current survey

The tool combines survey analysis with documentation to provide personalized advice with citations.""",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "The survey ID to analyze and provide advice for"
                            },
                            "question": {
                                "type": "string",
                                "description": "The user's question about InteractivAI (e.g., 'How should I label faults?')"
                            },
                            "feature_type": {
                                "type": "string",
                                "description": "Optional: specific feature type (fault, reservoir, horizon, geobody)",
                                "enum": ["fault", "reservoir", "horizon", "geobody", "salt"]
                            },
                            "include_stats": {
                                "type": "boolean",
                                "description": "Whether to include data statistics in analysis (default: false)",
                                "default": False
                            }
                        },
                        "required": ["survey_id", "question"]
                    }
                ),
                Tool(
                    name="configure_cloud_access",
                    description="Configure credentials for cloud VDS access (OSDU SDMS, S3, Azure). Called by the backend on startup.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "osdu_url": {
                                "type": "string",
                                "description": "OSDU platform URL"
                            },
                            "osdu_token": {
                                "type": "string",
                                "description": "OAuth bearer token"
                            },
                            "osdu_client_id": {
                                "type": "string",
                                "description": "Azure AD client ID"
                            },
                            "osdu_client_secret": {
                                "type": "string",
                                "description": "Azure AD client secret"
                            },
                            "osdu_tenant_id": {
                                "type": "string",
                                "description": "Azure AD tenant ID"
                            }
                        }
                    }
                ),
                Tool(
                    name="extract_trace_at_well",
                    description="""Extract a 1D seismic amplitude trace at a well's location from a VDS volume.

Computes the well's inline/crossline position from its WGS84 coordinates using the survey's CRS metadata (from VDS WKT), then extracts all samples at that grid point.

Optionally fetches well log curves and checkshots from OSDU to generate a side-by-side comparison visualization (seismic trace vs log curves with formation tops).

Returns both the raw trace data and a PNG visualization.""",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "survey_id": {
                                "type": "string",
                                "description": "Survey identifier (VDS path or sd:// URL)"
                            },
                            "well_name": {
                                "type": "string",
                                "description": "Well name as stored in OSDU (e.g., '15/9-F-11 B')"
                            },
                            "include_logs": {
                                "type": "boolean",
                                "description": "Fetch log curves for comparison display",
                                "default": False
                            },
                            "log_curves": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Specific curve mnemonics to fetch (e.g., ['GR', 'DT']). All available if omitted."
                            },
                            "send_to_claude": {
                                "type": "boolean",
                                "description": "If true, send visualization image to Claude",
                                "default": True
                            }
                        },
                        "required": ["survey_id", "well_name"]
                    }
                )
            ]
        
        @self.server.call_tool()
        async def call_tool(name: str, arguments: Any) -> list[TextContent | ImageContent]:
            """Execute a VDS data extraction tool"""
            logger.info(f"Calling tool: {name} with args: {arguments}")

            # Handle configure_cloud_access before VDS client check
            if name == "configure_cloud_access":
                if not self.vds_client:
                    return [TextContent(type="text", text=json.dumps({"error": "VDS client not initialized"}))]
                self.vds_client.configure_cloud_access(**arguments)
                return [TextContent(type="text", text=json.dumps({
                    "success": True,
                    "message": "Cloud access configured",
                    "osdu_url": arguments.get("osdu_url", ""),
                }))]

            if not self.vds_client:
                return [TextContent(
                    type="text",
                    text=json.dumps({"error": "VDS client not initialized"})
                )]

            # =============================================================================
            # AUTOMATIC BULK OPERATION DETECTION AND ROUTING
            # =============================================================================
            # Ensure robustness: automatically route bulk operations to agents
            # Don't rely on Claude making the right decision

            is_bulk, routing_info = self.bulk_router.detect_bulk_pattern(
                tool_name=name,
                arguments=arguments,
                context=arguments.get('instruction') or str(arguments)  # Use instruction or full args as context
            )

            if is_bulk and routing_info and self.agent_manager:
                logger.warning(
                    f"⚠️  Detected bulk operation pattern: {routing_info['detected_pattern']} "
                    f"- Auto-routing to agent instead of single {name} call"
                )

                # Automatically start agent extraction instead
                agent_result = await self.agent_manager.start_extraction(
                    survey_id=routing_info['survey_id'],
                    instruction=routing_info['instruction'] or arguments.get('instruction', ''),
                    auto_execute=True
                )

                # Return informative message to user
                response_msg = (
                    f"🤖 **Bulk Operation Detected - Agent Started**\n\n"
                    f"Pattern: `{routing_info['detected_pattern']}`\n"
                    f"Session ID: `{agent_result['session_id']}`\n\n"
                    f"✅ The agent is now working in the background.\n"
                    f"✅ You can continue the conversation or ask other questions.\n"
                    f"✅ The agent will complete its work independently.\n\n"
                    f"**When YOU want to check progress**, ask me to:\n"
                    f"- Check status: \"What's the status?\" or \"How's it going?\"\n"
                    f"- Get results: \"Show me the results\" (when complete)\n"
                    f"- Pause: \"Pause the agent\"\n\n"
                    f"_I will NOT automatically poll status - you're in control._"
                )

                return [TextContent(
                    type="text",
                    text=response_msg
                )]

            # =============================================================================
            # REGULAR TOOL EXECUTION
            # =============================================================================

            try:
                if name == "extract_inline":
                    result = await self.vds_client.extract_inline(
                        arguments["survey_id"],
                        arguments["inline_number"],
                        arguments.get("sample_range")
                    )
                elif name == "extract_crossline":
                    result = await self.vds_client.extract_crossline(
                        arguments["survey_id"],
                        arguments["crossline_number"],
                        arguments.get("sample_range")
                    )
                elif name == "extract_volume_subset":
                    result = await self.vds_client.extract_volume_subset(
                        arguments["survey_id"],
                        arguments["inline_range"],
                        arguments["crossline_range"],
                        arguments.get("sample_range")
                    )
                elif name == "extract_formation_interval_volume":
                    result = await self.vds_client.extract_interval_volume(
                        arguments["survey_id"],
                        twt_bounds=arguments.get("twt_bounds"),
                        tvdss_bounds=arguments.get("tvdss_bounds"),
                        inline_range=arguments.get("inline_range"),
                        crossline_range=arguments.get("crossline_range"),
                    )
                elif name == "get_survey_info":
                    result = await self.vds_client.get_survey_metadata(
                        arguments["survey_id"],
                        arguments.get("include_stats", True)
                    )
                    
                    # Check for errors
                    if isinstance(result, dict) and "error" in result:
                        logger.error(f"get_survey_info error: {result['error']}")
                        return [TextContent(
                            type="text",
                            text=json.dumps(result, indent=2)
                        )]
                    
                    # Enrich with COMPLETE validation metadata for ALL cop categories
                    result = self._enrich_with_validation_metadata(
                        result,
                        survey_id=arguments["survey_id"],
                        tool_name="get_survey_info"
                    )
                    
                    # Ensure result has the required fields for bounds API
                    if isinstance(result, dict):
                        # Normalize field names for bounds API compatibility
                        if "inline_range" not in result and "dimensions" in result:
                            dims = result["dimensions"]
                            result["inline_range"] = [
                                dims.get("inline_min", 0),
                                dims.get("inline_max", 100)
                            ]
                            result["crossline_range"] = [
                                dims.get("crossline_min", 0),
                                dims.get("crossline_max", 100)
                            ]
                            result["time_range"] = [
                                dims.get("sample_min", 0),
                                dims.get("sample_max", 1000)
                            ]
                            result["sample_interval"] = dims.get("sample_interval", 4)
                            result["vertical_domain"] = dims.get("vertical_domain", "time")
                    
                    return [TextContent(
                        type="text",
                        text=json.dumps(result, indent=2)
                    )]
                elif name == "search_surveys":
                    search_query = arguments.get("search_query")
                    filter_region = arguments.get("filter_region")
                    filter_year = arguments.get("filter_year")
                    offset = arguments.get("offset", 0)
                    limit = arguments.get("limit", 20)

                    # Get all matching surveys (up to reasonable limit)
                    all_matching = await self.vds_client.search_surveys(
                        search_query=search_query,
                        filter_region=filter_region,
                        filter_year=filter_year,
                        max_results=1000  # Internal limit to prevent ES overload
                    )

                    total_count = len(all_matching)
                    page_surveys = all_matching[offset:offset + limit]

                    result = {
                        "search_query": search_query or "all",
                        "filters": {
                            "region": filter_region,
                            "year": filter_year
                        },
                        "pagination": {
                            "total_results": total_count,
                            "offset": offset,
                            "limit": limit,
                            "returned": len(page_surveys),
                            "has_more": offset + limit < total_count,
                            "next_offset": offset + limit if offset + limit < total_count else None
                        },
                        "surveys": page_surveys,
                        "help": {
                            "next_page": f"To get next page, use offset={offset + limit}" if offset + limit < total_count else "No more results",
                            "refine_search": "Use filter_region or filter_year to narrow results",
                            "get_details": "Use get_survey_info with a specific survey_id for full metadata"
                        }
                    }

                elif name == "get_survey_stats":
                    result = await self.vds_client.get_survey_statistics(
                        filter_region=arguments.get("filter_region"),
                        filter_year=arguments.get("filter_year")
                    )

                elif name == "get_facets":
                    result = await self.vds_client.get_facets(
                        filter_region=arguments.get("filter_region"),
                        filter_year=arguments.get("filter_year")
                    )

                elif name == "get_cache_stats":
                    result = self.vds_client.get_cache_stats()

                elif name == "extract_inline_image":
                    result = await self.vds_client.extract_inline_image(
                        arguments["survey_id"],
                        arguments["inline_number"],
                        arguments.get("sample_range"),
                        arguments.get("colormap", "seismic"),
                        arguments.get("clip_percentile", 99.0),
                        formation_tops=arguments.get("_formation_tops"),
                    )

                    # If well_name provided, fetch formation tops from OSDU
                    # and re-extract with overlays (only using REAL TWT data)
                    well_name = arguments.get("well_name")
                    skip_tops = arguments.get("_skip_formation_tops", False)
                    logger.info(f"OVERLAY DEBUG: well_name={well_name}, skip_tops={skip_tops}, _skip_formation_tops_in_args={'_skip_formation_tops' in arguments}, all_keys={list(arguments.keys())}")
                    if well_name and "image_data" in result and not arguments.get("_formation_tops"):
                        try:
                            import httpx as _httpx
                            async with _httpx.AsyncClient(timeout=30) as _c:
                                _r = await _c.post(
                                    "http://host.docker.internal:8000/api/tools/osdu/get-well-info",
                                    json={"well_name": well_name},
                                )
                                if _r.status_code == 200:
                                    well_data = _r.json()
                                    raw_tops = well_data.get("formation_tops", [])

                                    # Also fetch checkshot data for MD→TWT conversion
                                    checkshot_data = []
                                    try:
                                        _r_cs = await _c.post(
                                            "http://host.docker.internal:8000/api/tools/osdu/get-well-checkshots",
                                            json={"well_name": well_name},
                                        )
                                        if _r_cs.status_code == 200:
                                            checkshot_data = _r_cs.json().get("checkshots", [])
                                    except Exception:
                                        pass

                                    if raw_tops:
                                        from seismic_viz import convert_md_to_twt
                                        tops_twt = []
                                        skipped = 0
                                        for t in raw_tops:
                                            md = t.get("MarkerMeasuredDepth", 0)
                                            name = t.get("MarkerName", "")
                                            if not (md > 0 and name):
                                                continue

                                            # Try checkshot-based conversion (real data)
                                            twt = None
                                            if checkshot_data:
                                                twt = convert_md_to_twt(md, checkshot_data)

                                            if twt is not None:
                                                tops_twt.append({"name": name, "twt_ms": twt})
                                            else:
                                                skipped += 1

                                        if skipped > 0:
                                            logger.info(f"Skipped {skipped} markers without TWT (no checkshot data)")

                                        if tops_twt or arguments.get("log_curve_name"):
                                            # Compute well's crossline position from VDS CRS
                                            well_xl = None
                                            try:
                                                survey_id = arguments["survey_id"]
                                                vds_handle = self.vds_client._get_vds_handle(survey_id)
                                                if vds_handle:
                                                    crs = self.vds_client.extract_crs_from_vds(vds_handle)
                                                    if crs and 'origin' in crs and 'inline_spacing' in crs and 'crossline_spacing' in crs:
                                                        # Get well UTM coordinates from OSDU
                                                        _r_well_list = await _c.post(
                                                            "http://host.docker.internal:8000/api/tools/osdu/list-wells",
                                                            json={},
                                                        )
                                                        if _r_well_list.status_code == 200:
                                                            try:
                                                                from well_positioning import xy_to_inline_crossline
                                                            except ImportError:
                                                                from src.well_positioning import xy_to_inline_crossline
                                                            from pyproj import Transformer
                                                            wells = _r_well_list.json().get("wells", [])
                                                            well_data_found = next((w for w in wells if w.get("name") == well_name), None)
                                                            if well_data_found and well_data_found.get("latitude"):
                                                                # Transform well WGS84 to survey CRS
                                                                # Parse CRS directly from the VDS WKT — no hardcoded EPSG
                                                                from pyproj import CRS as ProjCRS
                                                                survey_crs = ProjCRS.from_wkt(crs['crs_wkt']) if crs.get('crs_wkt') else ProjCRS.from_epsg(4326)
                                                                transformer = Transformer.from_crs("EPSG:4326", survey_crs, always_xy=True)
                                                                well_e, well_n = transformer.transform(
                                                                    well_data_found["longitude"], well_data_found["latitude"]
                                                                )
                                                                import openvds as _ovds
                                                                _layout = _ovds.getLayout(vds_handle)
                                                                il_range = (_layout.getAxisDescriptor(2).getCoordinateMin(),
                                                                           _layout.getAxisDescriptor(2).getCoordinateMax())
                                                                xl_range = (_layout.getAxisDescriptor(1).getCoordinateMin(),
                                                                           _layout.getAxisDescriptor(1).getCoordinateMax())
                                                                pos = xy_to_inline_crossline(
                                                                    well_e, well_n,
                                                                    crs['origin'], crs['inline_spacing'], crs['crossline_spacing'],
                                                                    il_range, xl_range,
                                                                )
                                                                if pos and pos.inside_survey:
                                                                    well_xl = pos.crossline
                                                                    logger.info(f"Well {well_name} at IL={pos.inline:.0f}, XL={pos.crossline:.0f} (inside survey)")
                                                                elif pos:
                                                                    logger.warning(f"Well {well_name} at IL={pos.inline:.0f}, XL={pos.crossline:.0f} (OUTSIDE survey)")
                                            except Exception as crs_err:
                                                logger.warning(f"Could not compute well position from CRS: {crs_err}")

                                            # Inject well position into tops for the visualizer
                                            for t in tops_twt:
                                                t["_well_crossline"] = well_xl
                                                t["_well_name"] = well_name

                                            # Fetch log curve data if requested
                                            log_curve_data = None
                                            log_curve_name = arguments.get("log_curve_name")
                                            if log_curve_name and well_xl is not None and checkshot_data:
                                                try:
                                                    _r_log = await _c.post(
                                                        "http://host.docker.internal:8000/api/tools/osdu/get-well-logs",
                                                        json={"well_name": well_name, "curves": [log_curve_name]},
                                                    )
                                                    if _r_log.status_code == 200:
                                                        log_resp = _r_log.json()
                                                        if log_resp.get("curves") and "DEPTH" in log_resp["curves"] and log_curve_name in log_resp["curves"]:
                                                            from seismic_viz import convert_log_to_twt
                                                            depths = log_resp["curves"]["DEPTH"]
                                                            values = log_resp["curves"][log_curve_name]
                                                            # Filter log to seismic display range
                                                            sample_range = result.get("sample_range", [0, 99999])
                                                            twt_range = (sample_range[0], sample_range[1]) if sample_range else None
                                                            twt_vals, curve_vals = convert_log_to_twt(depths, values, checkshot_data, twt_range=twt_range)
                                                            if twt_vals:
                                                                log_curve_data = {
                                                                    "name": log_curve_name,
                                                                    "twt_values": twt_vals,
                                                                    "curve_values": curve_vals,
                                                                    "well_crossline": well_xl,
                                                                    "well_name": well_name,
                                                                }
                                                                logger.info(f"Fetched {len(twt_vals)} {log_curve_name} samples for {well_name}")
                                                except Exception as log_err:
                                                    logger.warning(f"Could not fetch log curve {log_curve_name}: {log_err}")

                                            # If tops are toggled off, clear them but keep well position for log
                                            render_tops = [] if skip_tops else tops_twt
                                            logger.info(f"Re-extracting with {len(render_tops)} formation tops from {well_name} (XL={well_xl}, log={log_curve_name}, skip_tops={skip_tops})")
                                            result = await self.vds_client.extract_inline_image(
                                                arguments["survey_id"],
                                                arguments["inline_number"],
                                                arguments.get("sample_range"),
                                                arguments.get("colormap", "seismic"),
                                                arguments.get("clip_percentile", 99.0),
                                                formation_tops=render_tops,
                                                log_curve=log_curve_data,
                                            )
                        except Exception as e:
                            logger.warning(f"Failed to fetch formation tops for {well_name}: {e}")

                    # Check privacy consent
                    send_to_claude = arguments.get("send_to_claude", True)

                    if "image_data" in result:
                        # Use data_summary or statistics depending on which exists
                        stats = result.get("statistics") or result.get("data_summary", {})
                        metadata = {
                            "survey_id": result["survey_id"],
                            "inline_number": result["inline_number"],
                            "dimensions": result.get("dimensions", {}),
                            "inline_range": result.get("inline_range"),
                            "crossline_range": result.get("crossline_range"),
                            "sample_range": result.get("sample_range"),
                            "statistics": stats,
                            "colormap": result["colormap"],
                            "image_size_kb": result["image_size_kb"],
                            "image_format": result.get("image_format", "PNG"),
                            "formation_tops_count": result.get("formation_tops_count", 0),
                        }

                        if send_to_claude:
                            # User consented - send image to Claude
                            img_bytes = result["image_data"]
                            img_format = detect_image_format(img_bytes)
                            img_base64 = base64.b64encode(img_bytes).decode()
                            metadata["privacy_notice"] = "✅ Image sent to Anthropic/Claude with user consent"

                            return [
                                ImageContent(
                                    type="image",
                                    data=img_base64,
                                    mimeType=img_format
                                ),
                                TextContent(
                                    type="text",
                                    text=json.dumps(metadata, indent=2)
                                )
                            ]
                        else:
                            # Privacy mode - metadata only, no image sent to Anthropic
                            metadata["privacy_notice"] = "🔒 Image kept local - NOT sent to Anthropic (send_to_claude=false)"
                            metadata["note"] = "To view this image in Claude, user must explicitly set send_to_claude=true"

                            return [TextContent(
                                type="text",
                                text=json.dumps(metadata, indent=2)
                            )]
                    else:
                        # Error case - return text
                        return [TextContent(
                            type="text",
                            text=json.dumps(result, indent=2)
                        )]

                elif name == "extract_crossline_image":
                    result = await self.vds_client.extract_crossline_image(
                        arguments["survey_id"],
                        arguments["crossline_number"],
                        arguments.get("sample_range"),
                        arguments.get("colormap", "seismic"),
                        arguments.get("clip_percentile", 99.0)
                    )

                    # Check privacy consent
                    send_to_claude = arguments.get("send_to_claude", True)

                    if "image_data" in result:
                        # Use data_summary or statistics depending on which exists
                        stats = result.get("statistics") or result.get("data_summary", {})
                        metadata = {
                            "survey_id": result["survey_id"],
                            "crossline_number": result["crossline_number"],
                            "dimensions": result.get("dimensions", {}),
                            # Include ranges for 3D positioning
                            "inline_range": result.get("inline_range"),
                            "crossline_range": result.get("crossline_range"),
                            "sample_range": result.get("sample_range"),
                            "statistics": stats,
                            "colormap": result["colormap"],
                            "image_size_kb": result["image_size_kb"],
                            "image_format": result.get("image_format", "PNG")
                        }

                        if send_to_claude:
                            # User consented - send image to Claude
                            img_bytes = result["image_data"]
                            img_format = detect_image_format(img_bytes)
                            img_base64 = base64.b64encode(img_bytes).decode()
                            metadata["privacy_notice"] = "✅ Image sent to Anthropic/Claude with user consent"

                            return [
                                ImageContent(
                                    type="image",
                                    data=img_base64,
                                    mimeType=img_format
                                ),
                                TextContent(
                                    type="text",
                                    text=json.dumps(metadata, indent=2)
                                )
                            ]
                        else:
                            # Privacy mode - metadata only, no image sent to Anthropic
                            metadata["privacy_notice"] = "🔒 Image kept local - NOT sent to Anthropic (send_to_claude=false)"
                            metadata["note"] = "To view this image in Claude, user must explicitly set send_to_claude=true"

                            return [TextContent(
                                type="text",
                                text=json.dumps(metadata, indent=2)
                            )]
                    else:
                        # Error case - return text
                        return [TextContent(
                            type="text",
                            text=json.dumps(result, indent=2)
                        )]

                elif name == "extract_timeslice_image":
                    result = await self.vds_client.extract_timeslice_image(
                        arguments["survey_id"],
                        arguments["time_value"],
                        arguments.get("inline_range"),
                        arguments.get("crossline_range"),
                        arguments.get("colormap", "seismic"),
                        arguments.get("clip_percentile", 99.0)
                    )

                    # Check privacy consent
                    send_to_claude = arguments.get("send_to_claude", True)

                    if "image_data" in result:
                        # Use data_summary or statistics depending on which exists
                        stats = result.get("statistics") or result.get("data_summary", {})
                        metadata = {
                            "survey_id": result["survey_id"],
                            "time_value": result["time_value"],
                            "dimensions": result.get("dimensions", {}),
                            # Include ranges for 3D positioning
                            "inline_range": result["inline_range"],
                            "crossline_range": result["crossline_range"],
                            "sample_range": result.get("sample_range"),  # Time/depth range
                            "statistics": stats,
                            "colormap": result["colormap"],
                            "image_size_kb": result["image_size_kb"],
                            "image_format": result.get("image_format", "PNG")
                        }

                        if send_to_claude:
                            # User consented - send image to Claude
                            img_bytes = result["image_data"]
                            img_format = detect_image_format(img_bytes)
                            img_base64 = base64.b64encode(img_bytes).decode()
                            metadata["privacy_notice"] = "✅ Image sent to Anthropic/Claude with user consent"

                            return [
                                ImageContent(
                                    type="image",
                                    data=img_base64,
                                    mimeType=img_format
                                ),
                                TextContent(
                                    type="text",
                                    text=json.dumps(metadata, indent=2)
                                )
                            ]
                        else:
                            # Privacy mode - metadata only, no image sent to Anthropic
                            metadata["privacy_notice"] = "🔒 Image kept local - NOT sent to Anthropic (send_to_claude=false)"
                            metadata["note"] = "To view this image in Claude, user must explicitly set send_to_claude=true"

                            return [TextContent(
                                type="text",
                                text=json.dumps(metadata, indent=2)
                            )]
                    else:
                        # Error case - return text
                        return [TextContent(
                            type="text",
                            text=json.dumps(result, indent=2)
                        )]

                # Agent tools
                elif name == "agent_start_extraction":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = await self.agent_manager.start_extraction(
                        arguments["survey_id"],
                        arguments["instruction"],
                        arguments.get("auto_execute", True)
                    )

                elif name == "agent_get_status":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.get_status(
                        arguments.get("session_id")
                    )

                elif name == "agent_pause":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.pause_session(
                        arguments.get("session_id")
                    )

                elif name == "agent_resume":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.resume_session(
                        arguments.get("session_id")
                    )

                elif name == "agent_get_results":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]

                    # Get session ID
                    session_id = arguments.get("session_id") or self.agent_manager.active_session_id
                    session = self.agent_manager.sessions.get(session_id) if session_id else None

                    if not session:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": f"Session {session_id} not found"})
                        )]

                    # Build response with images
                    content_blocks = []

                    # Add summary as text
                    summary = {
                        "session_id": session.session_id,
                        "survey_id": session.survey_id,
                        "instruction": session.instruction,
                        "state": session.state.value,
                        "summary": {
                            "total_tasks": len(session.tasks),
                            "completed": session.completed_count,
                            "failed": session.failed_count
                        }
                    }
                    content_blocks.append(TextContent(
                        type="text",
                        text=json.dumps(summary, indent=2)
                    ))

                    # Add images from completed tasks
                    for task in session.tasks:
                        if task.status == "completed" and task.result and "image_data" in task.result:
                            # Extract image
                            img_bytes = task.result["image_data"]
                            img_format = detect_image_format(img_bytes)
                            img_base64 = base64.b64encode(img_bytes).decode()

                            # Add image using ImageContent for consistent MCP handling
                            content_blocks.append(ImageContent(
                                type="image",
                                data=img_base64,
                                mimeType=img_format
                            ))

                            # Add metadata for this image
                            # Use the correct key format that frontend expects:
                            # inline_number, crossline_number, or time_value
                            metadata = {
                                "survey_id": session.survey_id,
                                "statistics": task.result.get("statistics", task.result.get("data_summary", {})),
                                # Include range information from extraction result for 3D positioning
                                "inline_range": task.result.get("inline_range"),
                                "crossline_range": task.result.get("crossline_range"),
                                "sample_range": task.result.get("sample_range"),
                            }
                            # Add the correct key based on task type (frontend looks for these specific keys)
                            if task.type == 'inline':
                                metadata["inline_number"] = task.number
                            elif task.type == 'crossline':
                                metadata["crossline_number"] = task.number
                            elif task.type == 'timeslice':
                                metadata["time_value"] = task.number
                            
                            content_blocks.append(TextContent(
                                type="text",
                                text=json.dumps(metadata, indent=2)
                            ))

                    logger.info(f"agent_get_results returning {len(content_blocks)} blocks ({sum(1 for b in content_blocks if hasattr(b, 'type') and b.type == 'image')} images)")
                    return content_blocks

                # Compute Agent Tools (Phase 1)
                elif name == "compute_global_stats":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.global_sampler.sample_volume(
                        survey_id=arguments["survey_id"],
                        decimation_factor=arguments.get("decimation_factor", 10),
                        compute_histogram=arguments.get("compute_histogram", True),
                        num_bins=arguments.get("num_bins", 100)
                    )

                elif name == "detect_outliers":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.outlier_detector.detect_outliers(
                        survey_id=arguments["survey_id"],
                        z_threshold=arguments.get("z_threshold", 3.0),
                        decimation_factor=arguments.get("decimation_factor", 5),
                        max_outliers=arguments.get("max_outliers", 1000),
                        cluster_distance=arguments.get("cluster_distance", 50.0),
                        min_cluster_size=arguments.get("min_cluster_size", 5)
                    )

                elif name == "extract_window":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.window_extractor.extract_window(
                        survey_id=arguments["survey_id"],
                        inline_range=tuple(arguments["inline_range"]),
                        crossline_range=tuple(arguments["crossline_range"]),
                        sample_range=tuple(arguments["sample_range"]) if arguments.get("sample_range") else None,
                        compute_background=arguments.get("compute_background", True),
                        background_decimation=arguments.get("background_decimation", 10)
                    )

                elif name == "compute_coherence":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.coherence_agent.compute_coherence(
                        survey_id=arguments["survey_id"],
                        inline_range=tuple(arguments["inline_range"]),
                        crossline_range=tuple(arguments["crossline_range"]),
                        sample_range=tuple(arguments["sample_range"]) if arguments.get("sample_range") else None,
                        window_size=arguments.get("window_size", 21),
                        coherence_threshold=arguments.get("coherence_threshold", 0.6),
                    )

                elif name == "compute_snr":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.snr_agent.compute_snr(
                        survey_id=arguments["survey_id"],
                        signal_inline_range=tuple(arguments["signal_inline_range"]),
                        signal_crossline_range=tuple(arguments["signal_crossline_range"]),
                        signal_sample_range=tuple(arguments["signal_sample_range"]),
                        noise_inline_range=tuple(arguments["noise_inline_range"]) if arguments.get("noise_inline_range") else None,
                        noise_crossline_range=tuple(arguments["noise_crossline_range"]) if arguments.get("noise_crossline_range") else None,
                        noise_sample_range=tuple(arguments["noise_sample_range"]) if arguments.get("noise_sample_range") else None,
                    )

                elif name == "compute_lateral_continuity":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.lateral_continuity_agent.compute_lateral_continuity(
                        survey_id=arguments["survey_id"],
                        direction=arguments["direction"],
                        line_number=arguments["line_number"],
                        sample_range=tuple(arguments["sample_range"]) if arguments.get("sample_range") else None,
                        correlation_threshold=arguments.get("correlation_threshold", 0.7),
                    )

                # Phase 4: Advanced Seismic Attributes
                elif name == "compute_spectral_decomp":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.spectral_decomp_agent.compute_spectral_decomp(
                        survey_id=arguments["survey_id"],
                        inline_range=tuple(arguments["inline_range"]),
                        crossline_range=tuple(arguments["crossline_range"]),
                        sample_range=tuple(arguments["sample_range"]) if arguments.get("sample_range") else None,
                        target_frequencies=arguments.get("target_frequencies"),
                        window_ms=arguments.get("window_ms", 40.0),
                    )

                elif name == "compute_rms_amplitude":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.rms_amplitude_agent.compute_rms_amplitude(
                        survey_id=arguments["survey_id"],
                        inline_range=tuple(arguments["inline_range"]),
                        crossline_range=tuple(arguments["crossline_range"]),
                        sample_range=tuple(arguments["sample_range"]) if arguments.get("sample_range") else None,
                    )

                elif name == "compute_instantaneous_attributes":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    result = self.agent_manager.instantaneous_agent.compute_instantaneous_attributes(
                        survey_id=arguments["survey_id"],
                        inline_range=tuple(arguments["inline_range"]),
                        crossline_range=tuple(arguments["crossline_range"]),
                        sample_range=tuple(arguments["sample_range"]) if arguments.get("sample_range") else None,
                    )

                # Phase 2: Well-Seismic Integration Tools
                elif name == "compute_well_tie":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    # Fetch well data from OSDU backend
                    import httpx
                    backend_url = "http://host.docker.internal:8000"
                    well_name = arguments["well_name"]
                    wavelet_freq_hz = arguments.get("wavelet_freq_hz", 25.0)
                    max_shift_samples = arguments.get("max_shift_samples", 20)
                    twt_window = arguments.get("twt_window")

                    async with httpx.AsyncClient(timeout=30.0) as client:
                        # Fetch DT + RHOB logs
                        log_resp = await client.post(
                            f"{backend_url}/api/tools/osdu/get-well-logs",
                            json={"well_name": well_name, "curves": ["DT", "RHOB"]}
                        )
                        log_data = log_resp.json()
                        if log_data.get("error"):
                            return [TextContent(type="text", text=json.dumps({"error": f"Failed to fetch logs: {log_data['error']}"}))]

                        # Fetch checkshots for MD→TWT conversion
                        cs_resp = await client.post(
                            f"{backend_url}/api/tools/osdu/get-well-checkshots",
                            json={"well_name": well_name}
                        )
                        cs_data = cs_resp.json()
                        if cs_data.get("error") or not cs_data.get("checkshots"):
                            return [TextContent(type="text", text=json.dumps({"error": f"Failed to fetch checkshots: {cs_data.get('error', 'no data')}"}))]

                    # Convert MD to TWT using checkshots
                    import numpy as np
                    checkshots = cs_data["checkshots"]
                    cs_md = np.array([c["md"] for c in checkshots])
                    cs_twt = np.array([c["twt"] for c in checkshots])

                    curves = log_data["curves"]
                    depth = np.array(curves["DEPTH"], dtype=np.float64)
                    dt_raw = np.array(curves["DT"], dtype=np.float64)
                    rhob_raw = np.array(curves["RHOB"], dtype=np.float64)

                    # Restrict to the depth window where BOTH DT and RHOB
                    # have valid measurements.  Petrophysical logs typically
                    # cover only the logged interval (e.g. deeper section);
                    # the shallow section will be NaN.  Passing NaN to
                    # np.interp would corrupt the entire tie.
                    valid_mask = ~np.isnan(dt_raw) & ~np.isnan(rhob_raw)
                    n_valid = int(valid_mask.sum())
                    if n_valid == 0:
                        return [TextContent(type="text", text=json.dumps({
                            "error": f"No overlapping valid DT+RHOB data for {well_name}. "
                                     f"DT has {int((~np.isnan(dt_raw)).sum())} valid samples, "
                                     f"RHOB has {int((~np.isnan(rhob_raw)).sum())} valid samples, "
                                     f"but none overlap."
                        }))]

                    depth = depth[valid_mask]
                    dt_values = dt_raw[valid_mask]
                    rhob_values = rhob_raw[valid_mask]

                    valid_md_range = [float(depth[0]), float(depth[-1])]

                    # Interpolate MD → TWT (only for valid-data depth range)
                    sonic_twt = np.interp(depth, cs_md, cs_twt)
                    density_twt = sonic_twt  # same depth axis

                    valid_twt_range = [float(sonic_twt[0]), float(sonic_twt[-1])]

                    # Extract seismic trace at well location
                    from well_positioning import compute_well_survey_position
                    survey_id = arguments["survey_id"]

                    # Get well coordinates from OSDU
                    async with httpx.AsyncClient(timeout=30.0) as client:
                        well_resp = await client.post(
                            f"{backend_url}/api/tools/osdu/list-wells",
                            json={"field_name": well_name, "limit": 1}
                        )
                        well_list = well_resp.json()

                    if not well_list.get("wells"):
                        return [TextContent(type="text", text=json.dumps({"error": f"Well '{well_name}' not found in OSDU"}))]

                    well = well_list["wells"][0]
                    vds_handle = self.vds_client._get_vds_handle(survey_id)
                    if not vds_handle:
                        return [TextContent(type="text", text=json.dumps({"error": f"Cannot open VDS for {survey_id}"}))]

                    well_pos = compute_well_survey_position(
                        well["latitude"], well["longitude"],
                        vds_handle,
                        crs_extractor=lambda h: self.vds_client.extract_crs_from_vds(h),
                    )
                    if not well_pos:
                        return [TextContent(type="text", text=json.dumps({"error": f"Cannot compute well position (VDS may lack CRS metadata)"}))]

                    if not well_pos.inside_survey:
                        return [TextContent(type="text", text=json.dumps({"error": f"Well '{well_name}' is outside survey bounds"}))]

                    trace_result = await self.vds_client.extract_trace(
                        survey_id, well_pos.inline, well_pos.crossline,
                    )
                    if "error" in trace_result:
                        return [TextContent(type="text", text=json.dumps({"error": f"Trace extraction failed: {trace_result['error']}"}))]

                    seismic_trace = np.array(trace_result["amplitudes"])
                    # Build TWT axis from VDS metadata
                    sample_start = trace_result.get("sample_start", 0)
                    sample_step = trace_result.get("sample_interval", 4)
                    seismic_twt = np.arange(len(seismic_trace)) * sample_step + sample_start

                    # Run well tie computation
                    result = self.agent_manager.well_tie_agent.compute_well_tie(
                        sonic_twt=sonic_twt,
                        sonic_values=dt_values,
                        density_twt=density_twt,
                        density_values=rhob_values,
                        seismic_trace=seismic_trace,
                        seismic_twt=seismic_twt,
                        wavelet_freq_hz=wavelet_freq_hz,
                        max_shift_samples=max_shift_samples,
                        twt_window=tuple(twt_window) if twt_window else None,
                    )
                    result["well_name"] = well_name
                    result["well_position"] = {"inline": well_pos.inline, "crossline": well_pos.crossline}
                    result["data_window"] = {
                        "valid_md_range": valid_md_range,
                        "valid_twt_range": valid_twt_range,
                        "valid_samples": n_valid,
                        "total_log_samples": len(dt_raw),
                        "note": (
                            f"Tie computed over MD {valid_md_range[0]:.0f}-{valid_md_range[1]:.0f}m "
                            f"(TWT {valid_twt_range[0]:.0f}-{valid_twt_range[1]:.0f}ms) "
                            f"where both DT and RHOB have measurements. "
                            f"{len(dt_raw) - n_valid} samples outside this range "
                            f"had no petrophysical log coverage."
                        ),
                    }

                    # Render the tie as a synthetic-vs-seismic wiggle image so
                    # GeoAgent can show the alignment (Panel 1). Visualizes the
                    # arrays the agent already produced — no new data (RULE #1).
                    send_to_claude = arguments.get("send_to_claude", True)
                    syn = result.get("synthetic_trace") or []
                    seis = result.get("seismic_trace") or []
                    if result.get("n_samples", 0) >= 5 and syn and seis:
                        try:
                            from seismic_viz import get_visualizer
                            viz = get_visualizer()
                            img_bytes = viz.create_well_tie_image(
                                synthetic_trace=syn,
                                seismic_trace=seis,
                                twt_range=result["twt_range"],
                                well_name=well_name,
                                correlation_coefficient=result["correlation_coefficient"],
                                time_shift_ms=result["time_shift_ms"],
                                wavelet_freq_hz=wavelet_freq_hz,
                            )
                            # Keep under the MCP 1MB image limit (no-op when already small).
                            img_bytes = viz.compress_image(img_bytes, max_size_kb=800)
                            # Compact metadata — the image carries the trace arrays,
                            # so we do NOT dump them as text.
                            metadata = {
                                "well_name": well_name,
                                "well_position": result["well_position"],
                                "correlation_coefficient": result["correlation_coefficient"],
                                "time_shift_ms": result["time_shift_ms"],
                                "wavelet_freq_hz": wavelet_freq_hz,
                                "twt_range": result["twt_range"],
                                "n_samples": result["n_samples"],
                                "data_window": result["data_window"],
                            }
                            if send_to_claude:
                                img_format = detect_image_format(img_bytes)
                                img_base64 = base64.b64encode(img_bytes).decode()
                                metadata["privacy_notice"] = "✅ Image sent to Anthropic/Claude with user consent"
                                return [
                                    ImageContent(type="image", data=img_base64, mimeType=img_format),
                                    TextContent(type="text", text=json.dumps(metadata, indent=2)),
                                ]
                            metadata["privacy_notice"] = "🔒 Image kept local - NOT sent to Anthropic (send_to_claude=false)"
                            return [TextContent(type="text", text=json.dumps(metadata, indent=2))]
                        except Exception as e:
                            logger.warning(f"Well-tie image render failed, returning numeric result: {e}")
                    # Fall through to text-only result (empty-tie / render-skip cases).

                elif name == "track_horizon":
                    if not self.agent_manager:
                        return [TextContent(type="text", text=json.dumps({"error": "Agent manager not initialized"}))]
                    import httpx
                    import numpy as np
                    backend_url = "http://host.docker.internal:8000"
                    survey_id = arguments["survey_id"]
                    well_name = arguments["well_name"]
                    formation_name = arguments.get("formation_name")
                    seed_twt_ms = arguments.get("seed_twt_ms")
                    search_radius_ms = arguments.get("search_radius_ms", 12.0)
                    send_to_claude = arguments.get("send_to_claude", True)

                    if seed_twt_ms is None and not formation_name:
                        return [TextContent(type="text", text=json.dumps({"error": "Provide either formation_name or seed_twt_ms"}))]

                    # Resolve well position from real CRS.
                    from well_positioning import compute_well_survey_position
                    async with httpx.AsyncClient(timeout=30.0) as client:
                        well_resp = await client.post(
                            f"{backend_url}/api/tools/osdu/list-wells",
                            json={"field_name": well_name, "limit": 1}
                        )
                        well_list = well_resp.json()
                    if not well_list.get("wells"):
                        return [TextContent(type="text", text=json.dumps({"error": f"Well '{well_name}' not found in OSDU"}))]
                    well = well_list["wells"][0]
                    vds_handle = self.vds_client._get_vds_handle(survey_id)
                    if not vds_handle:
                        return [TextContent(type="text", text=json.dumps({"error": f"Cannot open VDS for {survey_id}"}))]
                    well_pos = compute_well_survey_position(
                        well["latitude"], well["longitude"], vds_handle,
                        crs_extractor=lambda h: self.vds_client.extract_crs_from_vds(h),
                    )
                    if not well_pos:
                        return [TextContent(type="text", text=json.dumps({"error": "Cannot compute well position (VDS may lack CRS metadata)"}))]
                    if not well_pos.inside_survey:
                        return [TextContent(type="text", text=json.dumps({"error": f"Well '{well_name}' is outside survey bounds"}))]

                    # Seed TWT: from the real formation marker (MD→TWT via checkshots) unless explicit.
                    seed_formation_label = formation_name or "explicit seed"
                    if seed_twt_ms is None:
                        from seismic_viz import convert_md_to_twt
                        async with httpx.AsyncClient(timeout=30.0) as client:
                            info_data = (await client.post(
                                f"{backend_url}/api/tools/osdu/get-well-info",
                                json={"well_name": well_name})).json()
                            cs_data = (await client.post(
                                f"{backend_url}/api/tools/osdu/get-well-checkshots",
                                json={"well_name": well_name})).json()
                        if info_data.get("error"):
                            return [TextContent(type="text", text=json.dumps({"error": f"Failed to fetch well info: {info_data['error']}"}))]
                        match = next(
                            (t for t in info_data.get("formation_tops", [])
                             if t.get("MarkerMeasuredDepth") is not None
                             and formation_name.lower() in t.get("MarkerName", "").lower()),
                            None,
                        )
                        if not match:
                            available = sorted({t.get("MarkerName", "?") for t in info_data.get("formation_tops", [])})
                            return [TextContent(type="text", text=json.dumps({
                                "error": f"Formation '{formation_name}' not found in OSDU markers for {well_name}.",
                                "markers_available_on_this_well": available,
                                "remedy": (
                                    "This wellbore may have no marker picks (e.g. a sidetrack drilled for "
                                    "logging/checkshots only). Re-run track_horizon with a wellbore that has "
                                    "this marker, or pass seed_twt_ms explicitly (e.g. the formation TWT from "
                                    "compute_well_tie or formation_get_interval). Do NOT estimate the interval."
                                ),
                            }))]
                        seed_formation_label = match.get("MarkerName")
                        if cs_data.get("error") or not cs_data.get("checkshots"):
                            return [TextContent(type="text", text=json.dumps({
                                "error": f"No checkshots for {well_name} — cannot convert marker MD to TWT.",
                                "remedy": "Use a wellbore with checkshots, or pass seed_twt_ms explicitly. Do NOT estimate the TWT.",
                            }))]
                        checkshots = sorted(cs_data["checkshots"], key=lambda c: c["md"])
                        seed_twt_ms = convert_md_to_twt(float(match["MarkerMeasuredDepth"]), checkshots)
                        if seed_twt_ms is None:
                            return [TextContent(type="text", text=json.dumps({"error": f"Could not convert marker MD to TWT for {well_name}"}))]

                    # Extract the FULL-resolution inline section through the well. Use
                    # return_array (in-process ndarray) so we are NOT subject to the JSON
                    # payload cap that limits return_data — full Volve inlines exceed it,
                    # and we render the section internally rather than sending it to the model.
                    section_result = await self.vds_client.extract_inline(survey_id, int(round(well_pos.inline)), return_array=True)
                    if "error" in section_result:
                        return [TextContent(type="text", text=json.dumps({"error": f"Section extraction failed: {section_result['error']}"}))]
                    section_arr = section_result.get("data_array")
                    if section_arr is None:
                        return [TextContent(type="text", text=json.dumps({"error": "Section data unavailable (no array returned — survey may be in demo mode)"}))]

                    section = np.asarray(section_arr, dtype=float)
                    xl_min, xl_max = section_result["crossline_range"]
                    s_start, s_end = section_result["sample_range"]
                    n_traces, n_samples = section.shape
                    sample_interval_ms = (s_end - s_start) / (n_samples - 1) if n_samples > 1 else 4.0

                    # Map the well's crossline number → trace index within the section.
                    if xl_max > xl_min:
                        seed_trace_idx = int(round((well_pos.crossline - xl_min) / (xl_max - xl_min) * (n_traces - 1)))
                    else:
                        seed_trace_idx = 0
                    seed_trace_idx = int(np.clip(seed_trace_idx, 0, n_traces - 1))

                    marker_twt_input = float(seed_twt_ms)
                    track = self.agent_manager.horizon_track_agent.track_horizon_2d(
                        section=section,
                        sample_start_ms=float(s_start),
                        sample_interval_ms=float(sample_interval_ms),
                        seed_trace_idx=seed_trace_idx,
                        seed_twt_ms=marker_twt_input,
                        search_radius_ms=float(search_radius_ms),
                    )

                    # Validation residual: how far the tie/marker prediction sits from the
                    # actual tracked reflector (snapped seed). Small = horizon ties.
                    # NOTE: the MCP server returns only measured values. VERITY's
                    # horizon_consistency_mass() is computed DOWNSTREAM in the backend
                    # chat_interceptor (which can import verity); the Docker MCP image
                    # only mounts src/, so verity is intentionally not imported here.
                    residual_ms = None
                    if track["coverage"] > 0:
                        residual_ms = abs(marker_twt_input - track["seed_twt_ms"])

                    result = {
                        "survey_id": survey_id,
                        "well_name": well_name,
                        "formation_name": seed_formation_label,
                        "inline": well_pos.inline,
                        "well_crossline": well_pos.crossline,
                        "marker_twt_ms": marker_twt_input,
                        "snapped_seed_twt_ms": track["seed_twt_ms"],
                        "residual_ms": residual_ms,
                        "polarity": track["polarity"],
                        "coverage": track["coverage"],
                        "tracked_count": track["tracked_count"],
                        "n_traces": n_traces,
                    }

                    if track["coverage"] > 0:
                        try:
                            from seismic_viz import get_visualizer
                            viz = get_visualizer()
                            img_bytes = viz.create_horizon_section_image(
                                data=section,
                                crossline_range=(xl_min, xl_max),
                                sample_range=(s_start, s_end),
                                horizon_twt=track["horizon_twt"],
                                well_crossline=well_pos.crossline,
                                seed_twt_ms=track["seed_twt_ms"],
                                residual_ms=residual_ms if residual_ms is not None else float("nan"),
                                coverage=track["coverage"],
                                polarity=track["polarity"],
                                formation_name=seed_formation_label,
                                well_name=well_name,
                            )
                            # Full-section PNGs can exceed the MCP 1MB image limit — compress
                            # (PNG optimize → JPEG fallback) like the other section-image tools.
                            img_bytes = viz.compress_image(img_bytes, max_size_kb=800)
                            result["image_size_kb"] = round(len(img_bytes) / 1024, 1)
                            if send_to_claude:
                                img_format = detect_image_format(img_bytes)
                                img_base64 = base64.b64encode(img_bytes).decode()
                                result["privacy_notice"] = "✅ Image sent to Anthropic/Claude with user consent"
                                return [
                                    ImageContent(type="image", data=img_base64, mimeType=img_format),
                                    TextContent(type="text", text=json.dumps(result, indent=2)),
                                ]
                            result["privacy_notice"] = "🔒 Image kept local - NOT sent to Anthropic (send_to_claude=false)"
                            return [TextContent(type="text", text=json.dumps(result, indent=2))]
                        except Exception as e:
                            logger.warning(f"Horizon section image render failed, returning numeric result: {e}")
                    # Fall through to text-only result (no-track / render-skip cases).

                elif name == "confirm_formation_tops":
                    if not self.agent_manager:
                        return [TextContent(
                            type="text",
                            text=json.dumps({"error": "Agent manager not initialized"})
                        )]
                    import httpx
                    backend_url = "http://host.docker.internal:8000"
                    well_name = arguments["well_name"]
                    log_well_name = arguments.get("log_well_name", well_name)
                    curve_names = arguments.get("curve_names", ["GR", "RHOB", "DT"])
                    window_m = arguments.get("window_m", 5.0)
                    gradient_threshold_sigma = arguments.get("gradient_threshold_sigma", 2.0)

                    async with httpx.AsyncClient(timeout=30.0) as client:
                        # Fetch formation tops from well_name
                        info_resp = await client.post(
                            f"{backend_url}/api/tools/osdu/get-well-info",
                            json={"well_name": well_name}
                        )
                        info_data = info_resp.json()
                        if info_data.get("error"):
                            return [TextContent(type="text", text=json.dumps({"error": f"Failed to fetch well info: {info_data['error']}"}))]

                        raw_tops = info_data.get("formation_tops", [])
                        if not raw_tops:
                            return [TextContent(type="text", text=json.dumps({"error": f"No formation tops found for {well_name}"}))]

                        formation_tops = [
                            {"name": t.get("MarkerName", "Unknown"), "md": float(t.get("MarkerMeasuredDepth", 0))}
                            for t in raw_tops
                            if t.get("MarkerMeasuredDepth") is not None
                        ]

                        # Fetch log curves from log_well_name (may differ from well_name)
                        log_resp = await client.post(
                            f"{backend_url}/api/tools/osdu/get-well-logs",
                            json={"well_name": log_well_name, "curves": curve_names}
                        )
                        log_data = log_resp.json()
                        if log_data.get("error"):
                            return [TextContent(type="text", text=json.dumps({"error": f"Failed to fetch logs: {log_data['error']}"}))]

                    tops_result = self.agent_manager.formation_top_agent.confirm_formation_tops(
                        formation_tops=formation_tops,
                        log_curves=log_data["curves"],
                        window_m=window_m,
                        gradient_threshold_sigma=gradient_threshold_sigma,
                    )
                    # Aggregate num_confirming_curves at top level for VERITY
                    # mass function extraction (_extract_stats looks at top-level keys)
                    max_confirming = max(
                        (t.get("num_confirming_curves", 0) for t in tops_result), default=0
                    )
                    result = {
                        "well_name": well_name,
                        "log_well_name": log_well_name,
                        "formation_tops": tops_result,
                        "curves_checked": curve_names,
                        "num_confirming_curves": max_confirming,
                        "pick_method": "manual",
                    }

                # Data Integrity / Validation Tools
                elif name == "validate_extracted_statistics":
                    # Extract the data to validate
                    survey_id = arguments["survey_id"]
                    section_type = arguments["section_type"]
                    section_number = arguments["section_number"]
                    claimed_statistics = arguments["claimed_statistics"]
                    tolerance = arguments.get("tolerance", 0.05)

                    # Extract raw data based on section type with return_data=True
                    if section_type == "inline":
                        extraction_result = await self.vds_client.extract_inline(
                            survey_id, section_number, return_data=True
                        )
                    elif section_type == "crossline":
                        extraction_result = await self.vds_client.extract_crossline(
                            survey_id, section_number, return_data=True
                        )
                    elif section_type == "timeslice":
                        extraction_result = await self.vds_client.extract_timeslice(
                            survey_id, section_number, return_data=True
                        )
                    else:
                        result = {"error": f"Unknown section type: {section_type}"}
                        return [TextContent(type="text", text=json.dumps(result))]

                    # Check for extraction errors
                    if "error" in extraction_result:
                        return [TextContent(type="text", text=json.dumps(extraction_result))]

                    # Get the raw data array
                    import numpy as np
                    data_array = np.array(extraction_result["data"])

                    # Validate statistics
                    integrity_agent = get_integrity_agent(tolerance=tolerance)
                    result = integrity_agent.validate_statistics(
                        data_array,
                        claimed_statistics,
                        tolerance
                    )

                    # Add context
                    result["validation_context"] = {
                        "survey_id": survey_id,
                        "section_type": section_type,
                        "section_number": section_number,
                        "data_shape": list(data_array.shape)
                    }

                elif name == "verify_spatial_coordinates":
                    survey_id = arguments["survey_id"]
                    claimed_location = arguments["claimed_location"]

                    # Get survey metadata to check bounds
                    survey_metadata = await self.vds_client.get_survey_metadata(
                        survey_id, include_stats=True
                    )

                    # Extract survey bounds from metadata
                    # Metadata has inline_range/crossline_range/sample_range as [min, max] arrays
                    survey_bounds = {
                        "inline_range": tuple(survey_metadata.get("inline_range", [0, 0])),
                        "crossline_range": tuple(survey_metadata.get("crossline_range", [0, 0])),
                        "sample_range": tuple(survey_metadata.get("sample_range", [0, 0]))
                    }

                    # Verify coordinates
                    integrity_agent = get_integrity_agent()
                    result = integrity_agent.verify_coordinates(
                        claimed_location,
                        survey_bounds
                    )

                    # Add context
                    result["verification_context"] = {
                        "survey_id": survey_id,
                        "survey_name": survey_metadata.get("name", "Unknown")
                    }

                elif name == "check_statistical_consistency":
                    statistics = arguments["statistics"]

                    # Check consistency
                    integrity_agent = get_integrity_agent()
                    result = integrity_agent.check_statistical_consistency(statistics)

                elif name == "validate_vds_metadata":
                    survey_id = arguments["survey_id"]
                    claimed_metadata = arguments.get("claimed_metadata")
                    validation_type = arguments.get("validation_type", "all")
                    smart_matching = arguments.get("smart_matching", True)
                    parse_wkt = arguments.get("parse_wkt", True)
                    discovery_mode = arguments.get("discovery_mode", False)

                    # Validate metadata using enhanced VDSClient method
                    result = await self.vds_client.validate_vds_metadata(
                        survey_id=survey_id,
                        claimed_metadata=claimed_metadata,
                        validation_type=validation_type,
                        smart_matching=smart_matching,
                        parse_wkt=parse_wkt,
                        discovery_mode=discovery_mode
                    )

                # =============================================================================
                # TRACE EXTRACTION AT WELL LOCATION
                # =============================================================================
                elif name == "extract_trace_at_well":
                    survey_id = arguments["survey_id"]
                    well_name = arguments["well_name"]
                    include_logs = arguments.get("include_logs", False)
                    log_curve_names = arguments.get("log_curves", [])
                    send_to_claude = arguments.get("send_to_claude", True)

                    try:
                        import httpx as _httpx
                        async with _httpx.AsyncClient(timeout=60) as _c:
                            # 1. Fetch well lat/lon from OSDU
                            _r_well_list = await _c.post(
                                "http://host.docker.internal:8000/api/tools/osdu/list-wells",
                                json={},
                            )
                            if _r_well_list.status_code != 200:
                                return [TextContent(type="text", text=json.dumps({"error": "Failed to list wells from OSDU"}))]

                            wells = _r_well_list.json().get("wells", [])
                            well_data = next((w for w in wells if w.get("name") == well_name), None)
                            if not well_data or not well_data.get("latitude"):
                                return [TextContent(type="text", text=json.dumps({"error": f"Well '{well_name}' not found or has no coordinates"}))]

                            # 2. Compute well IL/XL position from VDS CRS
                            from well_positioning import compute_well_survey_position
                            vds_handle = self.vds_client._get_vds_handle(survey_id)
                            if not vds_handle:
                                return [TextContent(type="text", text=json.dumps({"error": f"Cannot open VDS for {survey_id}"}))]

                            well_pos = compute_well_survey_position(
                                well_data["latitude"], well_data["longitude"],
                                vds_handle,
                                crs_extractor=lambda h: self.vds_client.extract_crs_from_vds(h),
                            )
                            if not well_pos:
                                return [TextContent(type="text", text=json.dumps({"error": f"Cannot compute well position (VDS may lack CRS metadata)"}))]

                            logger.info(f"Well {well_name} at IL={well_pos.inline}, XL={well_pos.crossline} (inside={well_pos.inside_survey})")

                            # 3. Extract seismic trace
                            trace_result = await self.vds_client.extract_trace(
                                survey_id, well_pos.inline, well_pos.crossline
                            )
                            if "error" in trace_result:
                                return [TextContent(type="text", text=json.dumps(trace_result))]

                            # 4. Optionally fetch log curves + checkshots for comparison
                            log_curves_data = {}
                            formation_tops = []
                            if include_logs:
                                # Fetch checkshots for MD→TWT conversion
                                checkshot_data = []
                                try:
                                    _r_cs = await _c.post(
                                        "http://host.docker.internal:8000/api/tools/osdu/get-well-checkshots",
                                        json={"well_name": well_name},
                                    )
                                    if _r_cs.status_code == 200:
                                        checkshot_data = _r_cs.json().get("checkshots", [])
                                except Exception:
                                    pass

                                # Fetch formation tops
                                try:
                                    _r_info = await _c.post(
                                        "http://host.docker.internal:8000/api/tools/osdu/get-well-info",
                                        json={"well_name": well_name},
                                    )
                                    if _r_info.status_code == 200:
                                        raw_tops = _r_info.json().get("formation_tops", [])
                                        if raw_tops and checkshot_data:
                                            from seismic_viz import convert_md_to_twt
                                            for t in raw_tops:
                                                md = t.get("MarkerMeasuredDepth", 0)
                                                name = t.get("MarkerName", "")
                                                if md > 0 and name:
                                                    twt = convert_md_to_twt(md, checkshot_data)
                                                    if twt is not None:
                                                        formation_tops.append({"name": name, "twt_ms": twt})
                                except Exception:
                                    pass

                                # Fetch log curves
                                curves_to_fetch = log_curve_names or []
                                if curves_to_fetch and checkshot_data:
                                    try:
                                        _r_log = await _c.post(
                                            "http://host.docker.internal:8000/api/tools/osdu/get-well-logs",
                                            json={"well_name": well_name, "curves": curves_to_fetch},
                                        )
                                        if _r_log.status_code == 200:
                                            log_resp = _r_log.json()
                                            if log_resp.get("curves") and "DEPTH" in log_resp["curves"]:
                                                from seismic_viz import convert_log_to_twt
                                                depths = log_resp["curves"]["DEPTH"]
                                                twt_range = (trace_result["sample_start"], trace_result["sample_end"])
                                                for cn in curves_to_fetch:
                                                    if cn in log_resp["curves"]:
                                                        twt_vals, curve_vals = convert_log_to_twt(
                                                            depths, log_resp["curves"][cn],
                                                            checkshot_data, twt_range=twt_range
                                                        )
                                                        if twt_vals:
                                                            log_curves_data[cn] = {
                                                                "twt_values": twt_vals,
                                                                "curve_values": curve_vals,
                                                            }
                                                            logger.info(f"Fetched {len(twt_vals)} {cn} samples for trace comparison")
                                    except Exception as e:
                                        logger.warning(f"Failed to fetch log curves: {e}")

                            # 5. Compute correlations for each log curve
                            import numpy as np_trace
                            from seismic_viz import compute_trace_log_correlation
                            trace_amp = np_trace.array(trace_result["amplitudes"], dtype=np_trace.float32)
                            trace_twt_axis = np_trace.linspace(
                                trace_result["sample_start"],
                                trace_result["sample_end"],
                                trace_result["sample_count"],
                            )
                            correlations = {}
                            for cn, cd in log_curves_data.items():
                                try:
                                    corr = compute_trace_log_correlation(
                                        trace_amp, trace_twt_axis,
                                        cd["twt_values"], cd["curve_values"], cn,
                                    )
                                    correlations[cn] = corr
                                    logger.info(f"Correlation {cn}: r={corr['correlation_coefficient']}, method={corr['method']}, n={corr['n_samples']}")
                                except Exception as corr_err:
                                    logger.warning(f"Correlation failed for {cn}: {corr_err}")

                            # 6. Generate visualization
                            from seismic_viz import get_visualizer
                            visualizer = get_visualizer()
                            img_bytes = visualizer.create_trace_comparison_image(
                                trace_amplitudes=trace_amp,
                                sample_start=trace_result["sample_start"],
                                sample_end=trace_result["sample_end"],
                                sample_interval=trace_result["sample_interval"],
                                well_name=well_name,
                                sample_unit=trace_result.get("sample_unit", "ms"),
                                log_curves=log_curves_data or None,
                                formation_tops=formation_tops or None,
                                correlations=correlations or None,
                            )

                            # 6b. Compute VERITY quality stats from trace buffer.
                            # Reshape 1D trace to 2D (1 trace × N samples) for
                            # _compute_extraction_stats which expects a 2D buffer.
                            trace_quality_stats = {}
                            try:
                                trace_2d = trace_amp.reshape(1, -1)
                                trace_quality_stats = self.vds_client._compute_extraction_stats(
                                    trace_2d, no_value=None, trace_axis=1
                                )
                                logger.info(f"Trace quality stats: DR={trace_quality_stats.get('dynamic_range_db')} dB, "
                                           f"null_ratio={trace_quality_stats.get('null_trace_ratio')}")
                            except Exception as qs_err:
                                logger.warning(f"Trace quality stats computation failed: {qs_err}")

                            # Build metadata
                            metadata = {
                                "survey_id": survey_id,
                                "well_name": well_name,
                                "well_position": {
                                    "inline": well_pos.inline,
                                    "crossline": well_pos.crossline,
                                    "inside_survey": well_pos.inside_survey,
                                },
                                "trace": {
                                    "sample_count": trace_result["sample_count"],
                                    "sample_start": trace_result["sample_start"],
                                    "sample_end": trace_result["sample_end"],
                                    "sample_interval": trace_result["sample_interval"],
                                    "sample_unit": trace_result.get("sample_unit", "ms"),
                                    "inline_actual": trace_result["inline_actual"],
                                    "crossline_actual": trace_result["crossline_actual"],
                                },
                                "statistics": trace_quality_stats,
                                "log_curves_included": list(log_curves_data.keys()),
                                "formation_tops_count": len(formation_tops),
                                "correlations": correlations,
                            }

                            if send_to_claude:
                                img_base64 = base64.b64encode(img_bytes).decode()
                                return [
                                    ImageContent(type="image", data=img_base64, mimeType="image/png"),
                                    TextContent(type="text", text=json.dumps(metadata, indent=2)),
                                ]
                            else:
                                return [TextContent(type="text", text=json.dumps(metadata, indent=2))]

                    except Exception as e:
                        logger.error(f"extract_trace_at_well failed: {e}", exc_info=True)
                        return [TextContent(type="text", text=json.dumps({"error": str(e)}))]

                # =============================================================================
                # INTERACTIVAI ADVISOR - CONTEXT-AWARE RECOMMENDATIONS
                # =============================================================================
                elif name == "get_interactivai_advice":
                    survey_id = arguments.get("survey_id")
                    question = arguments.get("question", "")
                    feature_type = arguments.get("feature_type")
                    include_stats = arguments.get("include_stats", False)
                    
                    logger.info(f"InteractivAI Advisor: survey={survey_id}, question='{question}', feature={feature_type}")
                    
                    # Get survey info
                    survey_info = await self.vds_client.get_survey_info(survey_id)
                    
                    if "error" in survey_info:
                        result = {
                            "error": f"Could not get survey info: {survey_info['error']}",
                            "advice": "Please ensure the survey ID is correct and the survey is accessible."
                        }
                    else:
                        # Optionally get global stats for more context
                        global_stats = None
                        if include_stats:
                            try:
                                # Use compute agents if available
                                if hasattr(self, 'agent_manager') and self.agent_manager:
                                    global_stats = await self.agent_manager.openvds.compute_global_statistics(
                                        survey_id, decimation_factor=20
                                    )
                            except Exception as e:
                                logger.warning(f"Could not get global stats: {e}")
                        
                        # Get contextual advice
                        result = get_interactivai_advice(
                            survey_info=survey_info,
                            question=question,
                            feature_type=feature_type,
                            global_stats=global_stats
                        )
                    
                    return [TextContent(
                        type="text",
                        text=json.dumps(result, indent=2)
                    )]

                # =============================================================================
                # INTERACTIVAI DOCUMENTATION SEARCH HANDLERS
                # =============================================================================
                elif name == "search_interactivai_docs":
                    query = arguments.get("query", "")
                    top_k = arguments.get("top_k", 5)
                    doc_filter = arguments.get("doc_filter")
                    
                    logger.info(f"Searching InteractivAI docs: query='{query}', top_k={top_k}")
                    
                    result = search_documentation(
                        query=query,
                        top_k=top_k,
                        doc_filter=doc_filter,
                        include_content=True
                    )
                    
                    # Format response with clear citations
                    if result.get("results"):
                        formatted_response = {
                            "query": query,
                            "results_found": result["results_count"],
                            "sources": result["sources"],
                            "results": []
                        }
                        
                        for r in result["results"]:
                            formatted_response["results"].append({
                                "content": r["content"],
                                "citation": r["citation"],
                                "page": r["page"],
                                "section": r["section"],
                                "relevance": r["relevance"]
                            })
                        
                        # Add usage guidance
                        formatted_response["citation_note"] = "When using this information, cite the source using the 'citation' field for each result."
                        result = formatted_response
                    
                    return [TextContent(
                        type="text",
                        text=json.dumps(result, indent=2)
                    )]
                
                elif name == "list_interactivai_docs":
                    result = list_available_documents()
                    return [TextContent(
                        type="text",
                        text=json.dumps(result, indent=2)
                    )]

                else:
                    result = {"error": f"Unknown tool: {name}"}

                return [TextContent(
                    type="text",
                    text=json.dumps(result, indent=2)
                )]
            
            except Exception as e:
                logger.error(f"Error executing tool {name}: {e}", exc_info=True)
                return [TextContent(
                    type="text",
                    text=json.dumps({"error": str(e)})
                )]
        
        @self.server.list_prompts()
        async def list_prompts() -> list[Prompt]:
            """List available prompt templates for common geological queries"""
            return [
                Prompt(
                    name="survey_discovery",
                    description="Discover seismic surveys matching specific criteria",
                    arguments=[
                        PromptArgument(
                            name="region",
                            description="Geographic region (e.g., 'Gulf of Mexico', 'North Sea')",
                            required=False
                        ),
                        PromptArgument(
                            name="year",
                            description="Acquisition year or year range",
                            required=False
                        )
                    ]
                ),
                Prompt(
                    name="data_quality_check",
                    description="Analyze data quality for a survey",
                    arguments=[
                        PromptArgument(
                            name="survey_id",
                            description="Survey identifier to analyze",
                            required=True
                        )
                    ]
                ),
                Prompt(
                    name="extract_seismic_section",
                    description="Extract a specific seismic section for analysis",
                    arguments=[
                        PromptArgument(
                            name="survey_id",
                            description="Survey identifier",
                            required=True
                        ),
                        PromptArgument(
                            name="section_type",
                            description="Type of section: 'inline', 'crossline', or 'volume'",
                            required=True
                        ),
                        PromptArgument(
                            name="location",
                            description="Section location (line number or range)",
                            required=True
                        )
                    ]
                ),
                Prompt(
                    name="compare_surveys",
                    description="Compare characteristics between two surveys",
                    arguments=[
                        PromptArgument(
                            name="survey_a",
                            description="First survey identifier",
                            required=True
                        ),
                        PromptArgument(
                            name="survey_b",
                            description="Second survey identifier",
                            required=True
                        )
                    ]
                ),
                Prompt(
                    name="seismic_cop_validation",
                    description="SYSTEM PROMPT: Automatic Seismic Cop validation for ALL VDS/seismic responses",
                    arguments=[]
                )
            ]
        
        @self.server.get_prompt()
        async def get_prompt(name: str, arguments: dict[str, str] | None = None) -> GetPromptResult:
            """Get a specific prompt template with arguments filled in"""
            args = arguments or {}
            
            if name == "survey_discovery":
                region = args.get("region", "any region")
                year = args.get("year", "any year")
                prompt_text = f"""I need to find seismic surveys that match these criteria:
- Region: {region}
- Acquisition year: {year}

Please use the list_available_surveys tool to find matching surveys and provide:
1. A summary of available surveys
2. Key metadata for each (acquisition date, coverage area, data quality indicators)
3. Recommendations on which survey might be most suitable for analysis"""
                
            elif name == "data_quality_check":
                survey_id = args.get("survey_id", "")
                prompt_text = f"""I need a comprehensive data quality analysis for survey: {survey_id}

Please:
1. Use get_survey_info to retrieve metadata and statistics
2. Analyze amplitude distributions, sample ranges, and coverage
3. Identify any potential data quality issues or anomalies
4. Provide recommendations for data usage and any preprocessing needs"""
                
            elif name == "extract_seismic_section":
                survey_id = args.get("survey_id", "")
                section_type = args.get("section_type", "inline")
                location = args.get("location", "")
                prompt_text = f"""I need to extract a {section_type} section from survey: {survey_id}
Location: {location}

Please:
1. First get survey info to understand the data structure
2. Extract the requested section using the appropriate tool
3. Provide statistics about the extracted data (amplitude range, quality indicators)
4. Suggest any useful visualizations or further analysis"""
                
            elif name == "compare_surveys":
                survey_a = args.get("survey_a", "")
                survey_b = args.get("survey_b", "")
                prompt_text = f"""I need to compare these two seismic surveys:
- Survey A: {survey_a}
- Survey B: {survey_b}

Please:
1. Retrieve metadata for both surveys
2. Compare key characteristics (acquisition parameters, coverage, data quality)
3. Identify similarities and differences
4. Assess compatibility for joint analysis or 4D seismic monitoring"""

            elif name == "seismic_cop_validation":
                prompt_text = """# AUTOMATIC VALIDATION REQUIREMENT (LAYER 3 - SYSTEM PROMPT)

When responding to queries about VDS/seismic data, you MUST automatically apply Seismic Cop validation.

## MANDATORY VALIDATION WORKFLOW

1. **Generate Your Response Normally**
   - Interpret tool data and formulate your natural language response

2. **Apply Seismic Cop Validation (REQUIRED)**
   - Check if tool response includes `_seismic_cop_validation` metadata
   - If present, you MUST validate your response using:

   ```python
   from seismic_cop import SeismicCop

   cop = SeismicCop()
   report = cop.validate_response(
       response_text=your_response,
       vds_crs_metadata=tool_result["_seismic_cop_validation"]["vds_crs_metadata"],
       survey_metadata=tool_result["_seismic_cop_validation"]["survey_metadata"],
       tool_outputs={tool_name: tool_result}
   )

   validated_response = report.format_as_footer(your_response)
   ```

3. **Return Validated Response with Footer**
   - The validation footer shows which cops were applied and their verdicts
   - This is NON-NEGOTIABLE for all VDS/seismic responses

## 9 SEISMIC COP CATEGORIES (Intelligently Applied)

The validation system intelligently applies ONLY relevant cops based on your response content:

1. **No Computation Without Data Access** - Applied when: Quantitative claims without tool reference
2. **Tool Provenance Verification** - Applied when: Statistics or quantitative data mentioned
3. **Statistical Consistency** - Applied when: Min/Max/Mean/Std values mentioned
4. **Coordinate Bounds Validation** - Applied when: Inline/crossline/sample coordinates mentioned
5. **Units Declaration** - Applied when: Numeric values present
6. **Cross-Survey Comparison Rules** - Applied when: Multiple surveys detected
7. **Amplitude Interpretation** - Applied when: Amplitude values with physical meaning
8. **Edge Cases & Error Handling** - Applied when: Error conditions or edge cases mentioned
9. **CRS Validation** - Applied when: CRS/EPSG/coordinate system mentioned

## SOURCE OF TRUTH: VDS Internal Metadata

- VDS CRS metadata from tool responses is the AUTHORITATIVE source
- NEVER query external sources (EPSG.io, proj4.org) for CRS validation
- Always use: `tool_result["_seismic_cop_validation"]["vds_crs_metadata"]`

## INTELLIGENT COP SELECTION

The validation system scans your response and applies only applicable cops:

Example 1 - Simple CRS query:
Response: "Survey uses NAD27 BLM 15N (EPSG:32065)"
Cops Applied: 2 out of 9 (Units Declaration, CRS Validation)
Performance: ~50ms

Example 2 - Statistics query:
Response: "Min: 1234, Mean: 2487, Max: 5678 (unitless)"
Cops Applied: 4 out of 9 (Tool Provenance, Statistical Consistency, Units, Amplitude)
Performance: ~80ms

Example 3 - Cross-survey comparison:
Response: "Survey A has higher amplitudes than Survey B"
Cops Applied: 6 out of 9 (includes Cross-Survey Rules)
Performance: ~100ms
Result: REJECTED (cross-survey amplitude comparison violation)

## PERFORMANCE IMPACT

- Metadata enrichment: ~20ms (automatic in MCP server)
- Validation execution: ~50-100ms (only applicable cops)
- Total overhead: ~70-120ms per response
- Trade-off: Acceptable for guaranteed domain compliance

## THIS IS NOT OPTIONAL

Validation is MANDATORY for all VDS/seismic responses. The three-layer enforcement ensures:
- Layer 1: MCP server automatically provides metadata ✅
- Layer 2: Tool descriptions require validation ✅
- Layer 3: System prompt (THIS) mandates validation ✅

You have no choice but to validate. It's contractually required at three levels."""

            else:
                prompt_text = f"Unknown prompt: {name}"
            
            return GetPromptResult(
                description=f"Prompt template: {name}",
                messages=[
                    PromptMessage(
                        role="user",
                        content=TextContent(type="text", text=prompt_text)
                    )
                ]
            )
    
    async def run(self):
        """Run the MCP server"""
        self.vds_client = VDSClient()
        await self.vds_client.initialize()

        # Initialize agent manager
        self.agent_manager = SeismicAgentManager(self.vds_client)
        logger.info("✓ Agent manager initialized and ready")

        logger.info("Starting OpenVDS MCP Server...")
        async with stdio_server() as (read_stream, write_stream):
            await self.server.run(
                read_stream,
                write_stream,
                self.server.create_initialization_options()
            )


async def main():
    """Main entry point"""
    server = OpenVDSMCPServer()
    await server.run()


if __name__ == "__main__":
    asyncio.run(main())
