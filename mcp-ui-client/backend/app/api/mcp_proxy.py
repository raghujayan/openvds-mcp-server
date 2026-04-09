"""
MCP Tool Proxy — Direct invocation of any MCP tool via REST.

Used by system tests and debugging. Bypasses the LLM chat flow.
"""

import json
import logging
from typing import Any, Dict

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..mcp_client import get_mcp_client

logger = logging.getLogger("mcp-proxy")
router = APIRouter(prefix="/api/tools/mcp", tags=["mcp-proxy"])


class MCPToolCallRequest(BaseModel):
    tool: str
    arguments: Dict[str, Any] = {}


@router.post("/call")
async def call_mcp_tool(request: MCPToolCallRequest):
    """Invoke any MCP tool by name and return its raw result."""
    try:
        mcp = await get_mcp_client()
        result = await mcp.call_tool(request.tool, request.arguments)

        # MCP returns list of content blocks — extract JSON from text blocks
        if isinstance(result, list):
            for block in result:
                if isinstance(block, dict) and block.get("type") == "text":
                    try:
                        return json.loads(block["text"])
                    except (json.JSONDecodeError, KeyError):
                        pass
            # If no JSON text block, return raw content list
            return {"content": result}

        return result
    except Exception as e:
        logger.error(f"MCP tool call failed: {request.tool} — {e}")
        raise HTTPException(status_code=500, detail=str(e))
