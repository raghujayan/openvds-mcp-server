"""
Direct Slice Extraction API - Bypasses LLM for interactive slice navigation
"""

import logging
import base64
import sys
from pathlib import Path
from typing import Optional, Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..mcp_client import get_mcp_client

# Add src to path for slice_cache import
src_path = Path(__file__).parent.parent.parent.parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

from slice_cache import get_slice_cache

logger = logging.getLogger("slices-api")
router = APIRouter(prefix="/api/slices", tags=["slices"])


def set_mcp_client(client):
    """Legacy function - no longer needed as we use get_mcp_client() directly"""
    pass  # Keep for backward compatibility with main.py


class SliceRequest(BaseModel):
    survey_id: str
    slice_type: Literal["inline", "crossline", "time"]
    value: int
    colormap: str = "seismic"
    well_name: Optional[str] = None  # Overlay formation tops from this well
    log_curve_name: Optional[str] = None  # Log curve to display (e.g., GR, RHOB)
    show_formation_tops: bool = True  # Whether to render formation tops (requires well_name)


class SliceResponse(BaseModel):
    success: bool
    image: Optional[str] = None  # base64 encoded
    media_type: str = "image/png"
    metadata: Optional[dict] = None
    error: Optional[str] = None
    cached: bool = False  # True if served from cache


class SurveyBoundsResponse(BaseModel):
    survey_id: str
    inline_min: int
    inline_max: int
    crossline_min: int
    crossline_max: int
    time_min: int
    time_max: int
    time_unit: str  # "ms" or "m"
    sample_interval: float


@router.post("/extract", response_model=SliceResponse)
async def extract_slice(request: SliceRequest):
    """
    Extract a single slice directly from VDS - no LLM involved.
    Used for interactive slice navigation.
    
    Uses slice cache to avoid redundant extractions when navigating
    through adjacent slices.
    """
    mcp_client = await get_mcp_client()
    if not mcp_client or not mcp_client.is_connected:
        raise HTTPException(status_code=503, detail="MCP client not connected")
    
    logger.info(f"Direct slice extraction: {request.slice_type} {request.value} from {request.survey_id}")
    
    # Skip cache when well overlays are active — overlay params change the rendered image
    has_overlays = bool(request.well_name)
    cache = get_slice_cache()

    if not has_overlays:
        cached = cache.get(
            request.survey_id,
            request.slice_type,
            request.value,
            request.colormap
        )
        if cached:
            logger.info(f"Returning cached slice (age: {cached.get('cache_age_seconds', 0):.1f}s)")
            return SliceResponse(
                success=True,
                image=cached['image'],
                media_type=cached.get('media_type', 'image/png'),
                metadata=cached.get('metadata'),
                cached=True
            )
    
    try:
        # Map slice type to MCP tool
        tool_map = {
            "inline": "extract_inline_image",
            "crossline": "extract_crossline_image",
            "time": "extract_timeslice_image"
        }
        
        tool_name = tool_map[request.slice_type]
        
        # Build tool arguments
        # IMPORTANT: send_to_claude=True is required to get image data back!
        if request.slice_type == "inline":
            args = {
                "survey_id": request.survey_id,
                "inline_number": request.value,
                "colormap": request.colormap,
                "send_to_claude": True,
            }
        elif request.slice_type == "crossline":
            args = {
                "survey_id": request.survey_id,
                "crossline_number": request.value,
                "colormap": request.colormap,
                "send_to_claude": True,
            }
        else:  # time
            args = {
                "survey_id": request.survey_id,
                "time_value": request.value,
                "colormap": request.colormap,
                "send_to_claude": True,
            }

        # Add well_name for formation top overlay
        if request.well_name:
            args["well_name"] = request.well_name
            if not request.show_formation_tops:
                args["_skip_formation_tops"] = True
            logger.info(f"Well overlay: well_name={request.well_name}, show_tops={request.show_formation_tops}, skip_flag={args.get('_skip_formation_tops', 'NOT SET')}")
        if request.log_curve_name:
            args["log_curve_name"] = request.log_curve_name
        
        # Call MCP tool directly
        result = await mcp_client.call_tool(tool_name, args)
        
        logger.info(f"MCP tool result type: {type(result)}")
        if isinstance(result, list):
            logger.info(f"Result has {len(result)} items")
            for idx, item in enumerate(result):
                if isinstance(item, dict):
                    # Log full item structure (truncate data fields)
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
            return SliceResponse(
                success=False,
                error="No result from extraction"
            )
        
        # Parse result - expecting list with image and metadata
        image_data = None
        metadata = None
        media_type = "image/png"
        
        if isinstance(result, list):
            for item in result:
                if isinstance(item, dict):
                    item_type = item.get("type")
                    if item_type == "image":
                        # MCP ImageContent has 'data' and 'mimeType' directly on the item
                        # (not nested under 'source' like Claude API format)
                        image_data = item.get("data")
                        media_type = item.get("mimeType", "image/png")
                        
                        # Fallback: also check 'source' structure (Claude API format)
                        if not image_data:
                            source = item.get("source", {})
                            image_data = source.get("data")
                            media_type = source.get("media_type", "image/png")
                        
                        logger.info(f"Found image: data_len={len(image_data) if image_data else 0}, media_type={media_type}")
                    elif item.get("type") == "text":
                        # Try to parse as metadata JSON
                        import json
                        try:
                            text = item.get("text", "")
                            if text.strip().startswith("{"):
                                # Extract just the JSON part (handle trailing content)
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
                                # Sanitize NaN/Infinity
                                json_text = json_text.replace('NaN', 'null').replace('Infinity', 'null')
                                metadata = json.loads(json_text)
                        except json.JSONDecodeError:
                            pass
        
        if not image_data:
            return SliceResponse(
                success=False,
                error="No image data in extraction result"
            )
        
        # Cache the result (skip when overlays active — overlaid images shouldn't pollute cache)
        if not has_overlays:
            cache.put(
                request.survey_id,
                request.slice_type,
                request.value,
                image_data,
                metadata=metadata,
                colormap=request.colormap,
                media_type=media_type
            )
        
        # Prefetch adjacent slices in the background (non-blocking)
        # This leverages VDS brick caching - fetching one slice loads bricks
        # that contain data for adjacent slices
        try:
            prefetch_tasks = []
            prefetch_values = []
            
            # Determine prefetch values based on slice type
            if request.slice_type == "inline":
                prefetch_values = [request.value - 1, request.value + 1]
            elif request.slice_type == "crossline":
                prefetch_values = [request.value - 1, request.value + 1]
            else:  # time
                step = 4  # Typical sample interval
                prefetch_values = [request.value - step, request.value + step]
            
            # Prefetch up to 2 adjacent slices
            for prefetch_value in prefetch_values[:2]:
                # Check if already cached
                if not cache.get(request.survey_id, request.slice_type, prefetch_value, request.colormap):
                    # Create background prefetch task
                    async def prefetch_slice(slice_val: int):
                        try:
                            logger.info(f"Prefetching {request.slice_type} {slice_val} for {request.survey_id}")
                            # Build tool arguments
                            if request.slice_type == "inline":
                                args = {
                                    "survey_id": request.survey_id,
                                    "inline_number": slice_val,
                                    "colormap": request.colormap,
                                    "send_to_claude": True
                                }
                                tool_name = "extract_inline_image"
                            elif request.slice_type == "crossline":
                                args = {
                                    "survey_id": request.survey_id,
                                    "crossline_number": slice_val,
                                    "colormap": request.colormap,
                                    "send_to_claude": True
                                }
                                tool_name = "extract_crossline_image"
                            else:  # time
                                args = {
                                    "survey_id": request.survey_id,
                                    "time_value": slice_val,
                                    "colormap": request.colormap,
                                    "send_to_claude": True
                                }
                                tool_name = "extract_timeslice_image"
                            
                            # Extract and cache
                            result = await mcp_client.call_tool(tool_name, args)
                            
                            # Parse and cache the result
                            if isinstance(result, list):
                                prefetch_image = None
                                prefetch_metadata = None
                                prefetch_media_type = "image/png"
                                
                                for item in result:
                                    if isinstance(item, dict):
                                        if item.get("type") == "image":
                                            prefetch_image = item.get("data")
                                            prefetch_media_type = item.get("mimeType", "image/png")
                                        elif item.get("type") == "text":
                                            import json
                                            try:
                                                text = item.get("text", "")
                                                if text.strip().startswith("{"):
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
                                                    json_text = json_text.replace('NaN', 'null').replace('Infinity', 'null')
                                                    prefetch_metadata = json.loads(json_text)
                                            except json.JSONDecodeError:
                                                pass
                                
                                if prefetch_image:
                                    cache.put(
                                        request.survey_id,
                                        request.slice_type,
                                        slice_val,
                                        prefetch_image,
                                        metadata=prefetch_metadata,
                                        colormap=request.colormap,
                                        media_type=prefetch_media_type
                                    )
                                    logger.info(f"✓ Prefetched and cached {request.slice_type} {slice_val}")
                        except Exception as e:
                            logger.debug(f"Prefetch failed for {request.slice_type} {slice_val}: {e}")
                    
                    # Schedule prefetch (don't await - let it run in background)
                    prefetch_tasks.append(prefetch_slice(prefetch_value))
            
            # Start prefetch tasks (fire and forget)
            if prefetch_tasks:
                import asyncio
                # Create background task that doesn't block the response
                async def run_prefetches():
                    try:
                        await asyncio.gather(*prefetch_tasks, return_exceptions=True)
                    except Exception as e:
                        logger.debug(f"Prefetch task group failed: {e}")
                
                asyncio.create_task(run_prefetches())
                logger.info(f"Started {len(prefetch_tasks)} prefetch tasks for {request.slice_type}")
        except Exception as e:
            # Don't fail the main request if prefetching fails
            logger.debug(f"Prefetch setup failed (non-critical): {e}")
        
        return SliceResponse(
            success=True,
            image=image_data,
            media_type=media_type,
            metadata=metadata,
            cached=False
        )
        
    except Exception as e:
        logger.error(f"Slice extraction failed: {e}", exc_info=True)
        return SliceResponse(
            success=False,
            error=str(e)
        )


@router.get("/bounds/{survey_id:path}", response_model=SurveyBoundsResponse)
async def get_survey_bounds(survey_id: str):
    """
    Get the bounds of a survey for slider configuration.
    """
    logger.info(f"=== GET /api/slices/bounds/{survey_id} ===")
    
    mcp_client = await get_mcp_client()
    if not mcp_client or not mcp_client.is_connected:
        logger.error("MCP client not connected")
        raise HTTPException(status_code=503, detail="MCP client not connected")
    
    logger.info(f"MCP client connected, calling get_survey_info for: {survey_id}")
    logger.info(f"MCP client state: connected={mcp_client.is_connected if mcp_client else False}")
    
    try:
        # Call get_survey_info tool
        logger.info(f"About to call MCP tool get_survey_info with args: {{'survey_id': '{survey_id}'}}")
        result = await mcp_client.call_tool("get_survey_info", {"survey_id": survey_id})
        logger.info(f"MCP tool call completed, result received")
        
        logger.info(f"get_survey_info returned - type: {type(result)}, is_list: {isinstance(result, list)}, is_dict: {isinstance(result, dict)}, is_str: {isinstance(result, str)}")
        if isinstance(result, list):
            logger.info(f"  List length: {len(result)}")
            for i, item in enumerate(result):
                logger.info(f"  Item {i}: type={type(item)}, dict_keys={list(item.keys()) if isinstance(item, dict) else 'N/A'}")
        elif isinstance(result, dict):
            logger.info(f"  Dict keys: {list(result.keys())}")
            if "error" in result:
                logger.error(f"  ERROR in result: {result['error']}")
        elif isinstance(result, str):
            logger.info(f"  String length: {len(result)}, preview: {result[:200]}")
        
        if not result:
            logger.warning(f"get_survey_info returned empty result for survey: {survey_id}")
            raise HTTPException(status_code=404, detail=f"Survey not found: {survey_id}")
        
        # Parse result
        info = None
        if isinstance(result, list):
            logger.info(f"Result is list with {len(result)} items")
            for idx, item in enumerate(result):
                logger.info(f"  Item {idx}: type={type(item)}, keys={item.keys() if isinstance(item, dict) else 'N/A'}")
                if isinstance(item, dict) and item.get("type") == "text":
                    import json
                    try:
                        text = item.get("text", "")
                        logger.info(f"  Text content length: {len(text)}, starts with JSON: {text.strip().startswith('{')}")
                        if text.strip().startswith("{"):
                            # Extract just the JSON object from the text (handle trailing content)
                            first_brace = text.find('{')
                            if first_brace != -1:
                                brace_count = 0
                                json_end = -1
                                for i in range(first_brace, len(text)):
                                    if text[i] == '{':
                                        brace_count += 1
                                    elif text[i] == '}':
                                        brace_count -= 1
                                        if brace_count == 0:
                                            json_end = i + 1
                                            break
                                json_text = text[first_brace:json_end] if json_end > 0 else text[first_brace:]
                                # Sanitize NaN/Infinity for JSON parsing
                                json_text = json_text.replace('NaN', 'null').replace('Infinity', 'null').replace('-Infinity', 'null')
                                logger.info(f"  Extracted JSON (len={len(json_text)} from {len(text)})")
                                info = json.loads(json_text)
                                logger.info(f"Successfully parsed survey info: {list(info.keys()) if isinstance(info, dict) else 'not a dict'}")
                                
                                # Check for error in parsed result
                                if isinstance(info, dict) and "error" in info:
                                    error_msg = info.get("error", "Unknown error")
                                    logger.error(f"get_survey_info returned error: {error_msg}")
                                    raise HTTPException(status_code=404, detail=error_msg)
                                
                                break
                    except json.JSONDecodeError as e:
                        logger.error(f"JSON parse error for item {idx}: {e}")
                        logger.error(f"  Text content (first 1000 chars): {text[:1000]}")
                        logger.error(f"  Text content (last 500 chars): {text[-500:] if len(text) > 500 else ''}")
                        # Try to extract JSON substring manually
                        try:
                            first_brace = text.find('{')
                            last_brace = text.rfind('}')
                            if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
                                json_substr = text[first_brace:last_brace+1]
                                logger.info(f"  Attempting to parse extracted substring (len={len(json_substr)})")
                                json_substr = json_substr.replace('NaN', 'null').replace('Infinity', 'null').replace('-Infinity', 'null')
                                info = json.loads(json_substr)
                                logger.info(f"  Successfully parsed extracted JSON substring")
                                if isinstance(info, dict) and "error" in info:
                                    error_msg = info.get("error", "Unknown error")
                                    logger.error(f"get_survey_info returned error: {error_msg}")
                                    raise HTTPException(status_code=404, detail=error_msg)
                                break
                        except Exception as e2:
                            logger.error(f"  Fallback JSON extraction also failed: {e2}")
                        pass
        elif isinstance(result, dict):
            # Result might be a dict directly
            logger.info("Result is dict directly")
            info = result
            
            # Check for error
            if "error" in info:
                error_msg = info.get("error", "Unknown error")
                logger.error(f"get_survey_info returned error: {error_msg}")
                raise HTTPException(status_code=404, detail=error_msg)
        elif isinstance(result, str):
            # Result might be JSON string
            logger.info("Result is string, attempting JSON parse")
            import json
            try:
                info = json.loads(result)
                if isinstance(info, dict) and "error" in info:
                    error_msg = info.get("error", "Unknown error")
                    logger.error(f"get_survey_info returned error: {error_msg}")
                    raise HTTPException(status_code=404, detail=error_msg)
            except json.JSONDecodeError:
                pass
        
        if not info:
            logger.error(f"Could not parse survey info from result. Result type: {type(result)}")
            logger.error(f"  Result content: {str(result)[:500]}")
            
            # Fallback: Try to get bounds from cached slice metadata
            logger.info(f"Attempting fallback: checking slice cache for survey: {survey_id}")
            cache = get_slice_cache()
            cached_slices = cache.get_cached_slices(survey_id)
            
            if cached_slices:
                logger.info(f"Found {len(cached_slices)} cached slices for survey")
                # Get metadata from most recent cached slice
                for slice_info in reversed(cached_slices):  # Most recent first
                    # Try to get the actual cached entry
                    cached = cache.get(
                        survey_id,
                        slice_info['type'],
                        slice_info['value'],
                        "seismic"
                    )
                    if cached and cached.get('metadata'):
                        metadata = cached['metadata']
                        if metadata.get('inline_range') or metadata.get('crossline_range'):
                            logger.info(f"Using bounds from cached slice metadata")
                            info = metadata
                            break
            
            if not info:
                raise HTTPException(status_code=500, detail=f"Could not parse survey info for {survey_id}. Result type: {type(result)}")
        
        # Extract bounds - handle both formats
        inline_range = info.get("inline_range")
        crossline_range = info.get("crossline_range")
        time_range = info.get("time_range") or info.get("depth_range") or info.get("sample_range")
        
        # If ranges are in dimensions format, convert
        if not inline_range and info.get("dimensions"):
            dims = info["dimensions"]
            inline_range = [dims.get("inline_min", 0), dims.get("inline_max", 100)]
            crossline_range = [dims.get("crossline_min", 0), dims.get("crossline_max", 100)]
            time_range = [dims.get("sample_min", 0), dims.get("sample_max", 1000)]
        
        # Defaults if still not found
        inline_range = inline_range or [0, 100]
        crossline_range = crossline_range or [0, 100]
        time_range = time_range or [0, 1000]
        sample_interval = info.get("sample_interval") or info.get("sample_interval_ms") or 4
        
        # Determine if time or depth
        is_depth = info.get("vertical_domain", "").lower() == "depth"
        
        return SurveyBoundsResponse(
            survey_id=survey_id,
            inline_min=int(inline_range[0]),
            inline_max=int(inline_range[1]),
            crossline_min=int(crossline_range[0]),
            crossline_max=int(crossline_range[1]),
            time_min=int(time_range[0]),
            time_max=int(time_range[1]),
            time_unit="m" if is_depth else "ms",
            sample_interval=float(sample_interval)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get survey bounds: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/cache/stats")
async def get_cache_stats():
    """Get slice cache statistics"""
    cache = get_slice_cache()
    return cache.get_stats()


@router.get("/cache/slices/{survey_id}")
async def get_cached_slices(survey_id: str):
    """Get list of cached slices for a survey"""
    cache = get_slice_cache()
    return {
        "survey_id": survey_id,
        "cached_slices": cache.get_cached_slices(survey_id)
    }


@router.delete("/cache")
async def clear_cache():
    """Clear the entire slice cache"""
    cache = get_slice_cache()
    cache.clear()
    return {"status": "cleared"}

