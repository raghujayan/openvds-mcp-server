"""
Session Data Source Mode — Controls which data sources are active.

Modes:
- osdu: OSDU SDMS + Core Services + Well DDMS only
- local: FATSO/Hue via Elasticsearch + local MCP file access only
- mixed: All sources available, results tagged with source

Default: osdu. Persisted in settings store.
"""

import logging
from typing import Optional, Literal
from pydantic import BaseModel

logger = logging.getLogger("data-source-mode")

# Singleton state
_current_mode: str = "osdu"

# MCP tools that access local data (Elasticsearch, local file paths)
_LOCAL_TOOLS = {
    "search_surveys",
    "get_survey_info",
    "get_survey_facets",
    "extract_inline",
    "extract_crossline",
    "extract_timeslice",
    "extract_inline_image",
    "extract_crossline_image",
    "extract_timeslice_image",
    "extract_volume_subset",
    "get_cache_stats",
    "agent_start_extraction",
    "agent_get_status",
    "agent_get_results",
    "agent_pause",
    "agent_resume",
    "validate_statistics",
    "validate_coordinates",
    "validate_consistency",
}

# OSDU tools
_OSDU_TOOLS = {
    "osdu_search_surveys",
    "osdu_search_records",
    "osdu_get_record",
    "osdu_list_subprojects",
    "osdu_list_datasets",
    "osdu_log_activity",
    "osdu_get_lineage",
    "osdu_migrate_sdms",
    "osdu_list_wells",
    "osdu_get_well_info",
    "osdu_get_well_logs",
    "osdu_find_wells_near_survey",
    "osdu_get_well_checkshots",
}

# Source-of-truth tools: resolve formations from the raw marker/checkshot files, which are
# authoritative regardless of session mode (OSDU is a lossy derivative — see project
# CLAUDE.md, RULE #1). Available in every mode.
_FORMATION_TOOLS = {
    "formation_resolve_name",
    "formation_get_interval",
}


class DataSourceMode(BaseModel):
    """Session data source mode."""
    mode: Literal["osdu", "local", "mixed"] = "osdu"


def get_data_source_mode() -> str:
    """Get current data source mode."""
    return _current_mode


def set_data_source_mode(mode: str) -> None:
    """Set data source mode."""
    global _current_mode
    if mode not in ("osdu", "local", "mixed"):
        raise ValueError(f"Invalid mode: {mode}. Must be osdu, local, or mixed.")
    _current_mode = mode
    logger.info(f"Data source mode set to: {mode}")


def is_tool_allowed(
    tool_name: str,
    mode: str,
    survey_id: Optional[str] = None,
) -> bool:
    """Check if a tool call is allowed under the current data source mode.

    Args:
        tool_name: MCP or OSDU tool name
        mode: Current session mode
        survey_id: Optional survey_id for extraction tools (to check sd:// vs local path)

    Returns:
        True if the tool is allowed in this mode
    """
    if mode == "mixed":
        return True

    # Source-of-truth formation tools are always available (raw files, not OSDU).
    if tool_name in _FORMATION_TOOLS:
        return True

    if mode == "osdu":
        # OSDU mode: allow OSDU tools and sd:// extraction
        if tool_name in _OSDU_TOOLS:
            return True
        # Extraction tools allowed only with sd:// URLs
        if tool_name in _LOCAL_TOOLS:
            if survey_id and survey_id.startswith("sd://"):
                return True
            if survey_id and (survey_id.startswith("/") or survey_id.startswith("s3://") or survey_id.startswith("azure://")):
                return False
            # No survey_id — block local tools in OSDU mode
            return False
        # configure_cloud_access and other infra tools always allowed
        return True

    if mode == "local":
        # Local mode: allow local tools, block OSDU
        if tool_name in _OSDU_TOOLS:
            return False
        if tool_name in _LOCAL_TOOLS:
            if survey_id and survey_id.startswith("sd://"):
                return False
            return True
        return True

    return True


def get_mode_system_prompt(mode: str) -> str:
    """Get system prompt addition for the current data source mode."""
    if mode == "osdu":
        return (
            "\n\n=== DATA SOURCE MODE: OSDU ===\n"
            "All data comes from OSDU platform (SDMS seismic, Well DDMS, Core Services).\n"
            "Use sd:// URLs for seismic data. Use osdu_* tools for search and wells.\n"
            "Do NOT use local file paths or Elasticsearch survey search.\n"
            "Do NOT reference /mnt/fatso, /vds-data, or any local mount paths."
        )
    elif mode == "local":
        return (
            "\n\n=== DATA SOURCE MODE: Local ===\n"
            "All data comes from locally mounted VDS files via Elasticsearch.\n"
            "Use search_surveys to find surveys, extract_inline_image for sections.\n"
            "OSDU tools are not available in this mode.\n"
            "Do NOT use sd:// URLs or osdu_* tools."
        )
    else:  # mixed
        return (
            "\n\n=== DATA SOURCE MODE: Mixed ===\n"
            "Multiple data sources active: OSDU and local VDS files.\n"
            "Always identify which source you are using in your response.\n"
            "Tag results with their source (OSDU or Local)."
        )
