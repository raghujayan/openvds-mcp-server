"""
Trace Extraction API - Extract amplitude traces at well locations
Phase 4: Amplitude Extraction at Well Location
"""

import json
import logging
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..mcp_client import get_mcp_client

logger = logging.getLogger("traces-api")
router = APIRouter(prefix="/api/traces", tags=["traces"])


class TraceRequest(BaseModel):
    survey_id: str
    well_name: str
    include_logs: bool = False
    log_curves: Optional[List[str]] = None
    colormap: str = "seismic"


class TraceResponse(BaseModel):
    success: bool
    trace: Optional[dict] = None
    well_position: Optional[dict] = None
    image: Optional[str] = None  # base64 encoded
    error: Optional[str] = None


def _parse_json_from_text(text: str) -> Optional[dict]:
    """Extract and parse a JSON object from text that may contain trailing content."""
    text = text.strip()
    if not text.startswith("{"):
        return None

    brace_count = 0
    json_end = -1
    for i, c in enumerate(text):
        if c == '{':
            brace_count += 1
        elif c == '}':
            brace_count -= 1
            if brace_count == 0:
                json_end = i + 1
                break

    json_text = text[:json_end] if json_end > 0 else text
    # Sanitize NaN/Infinity for JSON parsing
    json_text = json_text.replace('NaN', 'null').replace('Infinity', 'null').replace('-Infinity', 'null')
    return json.loads(json_text)


@router.post("/extract", response_model=TraceResponse)
async def extract_trace(request: TraceRequest):
    """
    Extract an amplitude trace at a well location from VDS data.

    Calls the MCP tool `extract_trace_at_well` which resolves the well's
    inline/crossline position from the survey geometry — no hardcoded
    coordinates are sent from the client.
    """
    mcp_client = await get_mcp_client()
    if not mcp_client or not mcp_client.is_connected:
        raise HTTPException(status_code=503, detail="MCP client not connected")

    logger.info(
        f"Trace extraction: well={request.well_name} survey={request.survey_id} "
        f"include_logs={request.include_logs} colormap={request.colormap}"
    )

    try:
        # Build tool arguments — all spatial resolution happens server-side
        args = {
            "survey_id": request.survey_id,
            "well_name": request.well_name,
            "colormap": request.colormap,
            "include_logs": request.include_logs,
            "send_to_claude": True,
        }
        if request.log_curves is not None:
            args["log_curves"] = request.log_curves

        # Call MCP tool
        result = await mcp_client.call_tool("extract_trace_at_well", args)

        logger.info(f"MCP tool result type: {type(result)}")
        if isinstance(result, list):
            logger.info(f"Result has {len(result)} items")
            for idx, item in enumerate(result):
                if isinstance(item, dict):
                    item_preview = {}
                    for k, v in item.items():
                        if k == 'data' and isinstance(v, str) and len(v) > 100:
                            item_preview[k] = f"<{len(v)} chars>"
                        elif k == 'text' and isinstance(v, str) and len(v) > 200:
                            item_preview[k] = v[:200] + "..."
                        else:
                            item_preview[k] = v
                    logger.info(f"  Item {idx}: {item_preview}")

        if not result:
            return TraceResponse(
                success=False,
                error="No result from trace extraction"
            )

        # Parse result — expecting list with image and text content blocks
        image_data = None
        trace_metadata = None

        if isinstance(result, list):
            for item in result:
                if not isinstance(item, dict):
                    continue

                item_type = item.get("type")

                if item_type == "image":
                    # MCP ImageContent: 'data' and 'mimeType' on the item
                    image_data = item.get("data")
                    # Fallback: Claude API format with nested 'source'
                    if not image_data:
                        source = item.get("source", {})
                        image_data = source.get("data")

                elif item_type == "text":
                    text = item.get("text", "")
                    try:
                        parsed = _parse_json_from_text(text)
                        if parsed is not None:
                            trace_metadata = parsed
                    except json.JSONDecodeError:
                        logger.debug(f"Non-JSON text block ignored: {text[:120]}")

        # Build response fields from metadata
        trace_info = None
        well_position = None

        if isinstance(trace_metadata, dict):
            # Extract well_position if the MCP tool provides it
            well_position = trace_metadata.pop("well_position", None)
            # Extract trace data if nested, otherwise use the whole metadata dict
            trace_info = trace_metadata.pop("trace", None) or trace_metadata

        return TraceResponse(
            success=True,
            trace=trace_info,
            well_position=well_position,
            image=image_data,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Trace extraction failed: {e}", exc_info=True)
        return TraceResponse(
            success=False,
            error=str(e)
        )
