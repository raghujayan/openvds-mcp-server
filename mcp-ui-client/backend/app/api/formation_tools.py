"""
Formation interval Claude tools — Phase 10, Step 5.

Exposes the source-grounded resolution layer to Claude:
  - formation_resolve_name  -> resolve_formation_name (Tool A)
  - formation_get_interval  -> get_formation_interval (Tool B)

These read the raw *_Marker.txt / Well_Checkshots files (the source of truth; OSDU is a
lossy derivative and is never consulted — see project CLAUDE.md / RULE #1). The markers
directory is resolved from the GEOAGENT_WELL_MARKERS_DIR environment variable so no path
is hardcoded; the tool returns a clear error when it is unconfigured.
"""

import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel

from ..formation_interval import resolve_formation_name, get_formation_interval

logger = logging.getLogger("formation-tools")

_MARKERS_DIR_ENV = "GEOAGENT_WELL_MARKERS_DIR"


class ResolveFormationNameRequest(BaseModel):
    term: str


class GetFormationIntervalRequest(BaseModel):
    formation: str
    wellbore: Optional[str] = None


def _get_markers_dir() -> Optional[Path]:
    """Resolve the raw markers directory from configuration (env var). None if unset/missing."""
    raw = os.environ.get(_MARKERS_DIR_ENV)
    if not raw:
        return None
    path = Path(raw)
    return path if path.exists() else None


def get_formation_tool_definitions() -> List[Dict[str, Any]]:
    """Anthropic tool definitions for the formation resolution layer."""
    return [
        {
            "name": "formation_resolve_name",
            "description": (
                "Resolve a free-text formation term (e.g. 'Hugin') to the canonical formation "
                "name(s) and the wellbores that penetrate it, from the raw Volve marker files. "
                "Evidence-based: returns an empty list when the term is not present in the source "
                "data — never a guess. Use this before formation_get_interval to confirm a "
                "formation exists and which wells have it."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "term": {
                        "type": "string",
                        "description": "Formation term to resolve, e.g. 'Hugin' or 'Hugin Fm. VOLVE'.",
                    },
                },
                "required": ["term"],
            },
        },
        {
            "name": "formation_get_interval",
            "description": (
                "Derive per-wellbore formation intervals (Top/Base bounds in MD, TVDSS, and TWT) "
                "from the raw Volve marker files and checkshots. Returns one interval per "
                "(wellbore, occurrence); faulted/horizontal wells yield multiple occurrences and "
                "geologically inverted pairs are flagged (is_inverted), not hidden. Base is null "
                "when the well bottoms in-unit or no explicit Base pick exists. Returns an empty "
                "list for non-penetrating wells or absent formations."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "formation": {
                        "type": "string",
                        "description": "Formation term, e.g. 'Hugin'.",
                    },
                    "wellbore": {
                        "type": "string",
                        "description": "Optional wellbore name (e.g. '15/9-17'). Omit for all penetrating wells.",
                    },
                },
                "required": ["formation"],
            },
        },
    ]


async def formation_resolve_name(request: ResolveFormationNameRequest) -> Dict[str, Any]:
    markers_dir = _get_markers_dir()
    if markers_dir is None:
        return {"error": f"Well markers directory not configured (set {_MARKERS_DIR_ENV})."}
    candidates = resolve_formation_name(request.term, markers_dir)
    return {"candidates": candidates}


async def formation_get_interval(request: GetFormationIntervalRequest) -> Dict[str, Any]:
    markers_dir = _get_markers_dir()
    if markers_dir is None:
        return {"error": f"Well markers directory not configured (set {_MARKERS_DIR_ENV})."}
    intervals = get_formation_interval(request.formation, request.wellbore, markers_dir)
    return {"intervals": [iv.to_dict() for iv in intervals]}


async def execute_formation_tool(tool_name: str, tool_input: Dict[str, Any]) -> Dict[str, Any]:
    """Dispatch a formation_* tool call to its handler."""
    try:
        if tool_name == "formation_resolve_name":
            return await formation_resolve_name(ResolveFormationNameRequest(**tool_input))
        elif tool_name == "formation_get_interval":
            return await formation_get_interval(GetFormationIntervalRequest(**tool_input))
        else:
            return {"error": f"Unknown formation tool: {tool_name}"}
    except Exception as e:
        logger.error(f"Formation tool error ({tool_name}): {e}", exc_info=True)
        return {"error": str(e)}
