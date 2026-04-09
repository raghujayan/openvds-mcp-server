"""
Chat API endpoints for VDS Explorer

Handles chat conversations with Claude, including:
- Streaming responses
- Tool calling (MCP tools)
- Conversation management
"""

import json
import uuid
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from sse_starlette.sse import EventSourceResponse

from ..claude_client import get_claude_client
from ..mcp_client import get_mcp_client
from ..validation_wrapper import get_validation_wrapper

# ---------------------------------------------------------------------------
# LLM status tracking — updated on every Claude API call
# green  = last call succeeded
# amber  = last call returned a recoverable error (4xx, billing, rate limit)
# red    = last call failed with connection error or service unavailable
# unknown = no calls made yet
# ---------------------------------------------------------------------------
_llm_status: Dict[str, Any] = {
    "color": "unknown",
    "message": "No API calls yet",
    "last_checked": None,
}


def _update_llm_status(color: str, message: str) -> None:
    _llm_status["color"] = color
    _llm_status["message"] = message
    _llm_status["last_checked"] = datetime.utcnow().isoformat()


def get_llm_status() -> Dict[str, Any]:
    return dict(_llm_status)
from .scaleout_tools import (
    get_scaleout_tool_definitions,
    list_plugins, list_workflows, get_workflow, suggest_workflow,
    create_workflow, add_plugin, configure_vds_input, get_job_status, list_templates,
    list_available_vds,
    ListPluginsRequest, ListWorkflowsRequest, GetWorkflowRequest,
    SuggestWorkflowRequest, CreateWorkflowRequest, AddPluginRequest,
    ConfigureVDSInputRequest
)
from .datahub_tools import (
    get_datahub_tool_definitions,
    execute_datahub_tool,
)
from .osdu_tools import (
    get_osdu_tool_definitions,
    osdu_search_surveys, osdu_search_records, osdu_get_record,
    osdu_list_subprojects, osdu_list_datasets,
    osdu_log_activity, osdu_get_lineage, osdu_migrate_sdms,
    osdu_list_wells, osdu_get_well_info, osdu_get_well_logs, osdu_find_wells_near_survey,
    SearchSurveyRequest, SearchRecordsRequest, GetRecordRequest,
    ListSDMSSubprojectsRequest, ListSDMSDatasetsRequest,
    LogActivityRequest, GetLineageRequest, MigrateSDMSRequest,
    ListWellsRequest, GetWellInfoRequest, GetWellLogsRequest, FindWellsNearSurveyRequest,
)

from ..data_source_mode import (
    get_data_source_mode, set_data_source_mode,
    is_tool_allowed, get_mode_system_prompt,
)

from .conversations import _get_conversation_store

logger = logging.getLogger("chat-api")


def _persist_user_message(conversation_id: str, messages: list) -> str:
    """Persist the latest user message and auto-create conversation if needed.

    Returns the conversation_id (may be newly generated).
    """
    try:
        from verity.persistence.conversation_store import MessageRecord
        store = _get_conversation_store()

        # Auto-create conversation if it doesn't exist
        if not store.get_conversation(conversation_id):
            # Auto-title from first user message
            title = "New Interpretation"
            if messages:
                last_msg = messages[-1]
                if isinstance(last_msg, dict):
                    content = last_msg.get("content", "")
                elif hasattr(last_msg, "content"):
                    content = last_msg.content
                else:
                    content = str(last_msg)
                if isinstance(content, str) and content.strip():
                    title = content.strip()[:60]
                elif isinstance(content, list):
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "text":
                            title = block["text"].strip()[:60]
                            break
                        elif hasattr(block, "text"):
                            title = block.text.strip()[:60]
                            break
            store.create_conversation(conversation_id, title)
            logger.info(f"Auto-created conversation '{conversation_id}': {title}")

        # Save the latest user message
        if messages:
            last_msg = messages[-1]
            if isinstance(last_msg, dict):
                role = last_msg.get("role", "user")
                content = last_msg.get("content", "")
            elif hasattr(last_msg, "role"):
                role = last_msg.role
                content = last_msg.content
            else:
                role = "user"
                content = str(last_msg)

            if role == "user":
                # Serialize content to JSON
                if isinstance(content, str):
                    content_json = json.dumps([{"type": "text", "text": content}])
                elif isinstance(content, list):
                    content_json = json.dumps([
                        b if isinstance(b, dict) else b.model_dump() if hasattr(b, "model_dump") else {"type": "text", "text": str(b)}
                        for b in content
                    ])
                else:
                    content_json = json.dumps([{"type": "text", "text": str(content)}])

                store.save_message(MessageRecord(
                    id=str(uuid.uuid4()),
                    conversation_id=conversation_id,
                    role="user",
                    content_json=content_json,
                ))
    except Exception as e:
        logger.warning(f"Failed to persist user message (non-fatal): {e}")
    return conversation_id


def _persist_assistant_message(
    conversation_id: str, content_blocks: list,
    model: str = None, input_tokens: int = None, output_tokens: int = None,
) -> None:
    """Persist the assistant response message."""
    try:
        from verity.persistence.conversation_store import MessageRecord
        store = _get_conversation_store()

        # Serialize content blocks to JSON
        serialized = []
        for block in content_blocks:
            if isinstance(block, dict):
                # Only persist text blocks (skip tool_use/tool_result for readability)
                if block.get("type") == "text":
                    serialized.append(block)
            elif hasattr(block, "model_dump"):
                d = block.model_dump()
                if d.get("type") == "text":
                    serialized.append(d)

        if not serialized:
            return  # Nothing to persist

        store.save_message(MessageRecord(
            id=str(uuid.uuid4()),
            conversation_id=conversation_id,
            role="assistant",
            content_json=json.dumps(serialized),
            model=model,
            token_input=input_tokens,
            token_output=output_tokens,
        ))

        # Update conversation's updated_at
        store.update_conversation(conversation_id)
    except Exception as e:
        logger.warning(f"Failed to persist assistant message (non-fatal): {e}")
from ..models.chat import (
    ChatRequest,
    ChatResponse,
    ChatMessage,
    Message,
    TextContent,
    ToolUseContent,
    ToolResultContent,
)


router = APIRouter(prefix="/api/chat", tags=["chat"])


def _summarize_large_result(result_text: str, tool_name: str) -> str:
    """Summarize a large tool result for Claude's context window.

    Preserves all fields needed for accurate interpretation:
    - Summary statistics (min, max, mean, null ratio per curve)
    - Depth/time ranges
    - Formation tops and checkshot pairs
    - First/last few data rows as samples

    Does NOT blindly truncate — extracts a structured summary.
    Full data remains in all_tool_outputs for the frontend.
    """
    try:
        data = json.loads(result_text)
    except (json.JSONDecodeError, ValueError):
        # Not JSON — fall back to head/tail truncation with context
        if len(result_text) > 30000:
            return result_text[:15000] + "\n\n[... middle omitted ...]\n\n" + result_text[-10000:]
        return result_text

    if not isinstance(data, dict):
        return result_text

    # Well log data: summarize curves instead of sending all rows
    if "curves" in data and isinstance(data["curves"], dict):
        curves = data["curves"]
        summary_curves = {}

        for curve_name, values in curves.items():
            if not isinstance(values, list):
                summary_curves[curve_name] = values
                continue

            numeric = [v for v in values if isinstance(v, (int, float)) and v is not None]
            summary_curves[curve_name] = {
                "sample_count": len(values),
                "null_count": len(values) - len(numeric),
                "null_ratio": round((len(values) - len(numeric)) / max(len(values), 1), 4),
                "first_5": values[:5],
                "last_5": values[-5:],
            }
            if numeric:
                summary_curves[curve_name].update({
                    "min": round(min(numeric), 4),
                    "max": round(max(numeric), 4),
                    "mean": round(sum(numeric) / len(numeric), 4),
                })

        data["curves"] = summary_curves
        data["_note"] = "Curve data summarized (statistics + first/last 5 values). Full data available in tool output."

    # Trace data: summarize arrays
    for key in ("trace", "seismic_trace", "synthetic_trace", "twt", "amplitudes"):
        if key in data and isinstance(data[key], list) and len(data[key]) > 20:
            arr = data[key]
            numeric = [v for v in arr if isinstance(v, (int, float)) and v is not None]
            data[key] = {
                "sample_count": len(arr),
                "first_5": arr[:5],
                "last_5": arr[-5:],
            }
            if numeric:
                data[key].update({
                    "min": round(min(numeric), 4),
                    "max": round(max(numeric), 4),
                    "mean": round(sum(numeric) / len(numeric), 4),
                })

    result = json.dumps(data, indent=2)

    # Final safety check
    if len(result) > 30000:
        return result[:15000] + "\n\n[... middle omitted ...]\n\n" + result[-10000:]

    return result


@router.get("/data-source-mode")
async def get_mode():
    """Get current data source mode."""
    return {"mode": get_data_source_mode()}


@router.put("/data-source-mode")
async def set_mode(request: dict):
    """Set data source mode. Forces new conversation on frontend."""
    mode = request.get("mode", "osdu")
    set_data_source_mode(mode)
    return {"mode": mode, "message": f"Data source mode set to {mode}. Start a new conversation."}


def convert_to_anthropic_messages(messages: List[ChatMessage]) -> List[Dict[str, Any]]:
    """
    Convert our ChatMessage format to Anthropic's message format

    Args:
        messages: List of ChatMessage objects

    Returns:
        List of message dicts in Anthropic format
    """
    anthropic_messages = []

    for msg in messages:
        # Convert content to Anthropic format
        if isinstance(msg.content, str):
            # Simple string content
            content = msg.content
        elif isinstance(msg.content, list):
            # List of content blocks
            content = []
            for block in msg.content:
                if isinstance(block, dict):
                    content.append(block)
                else:
                    # Pydantic model - convert to dict
                    content.append(block.model_dump(exclude_none=True))
        else:
            content = str(msg.content)

        anthropic_messages.append({
            "role": msg.role,
            "content": content
        })

    return anthropic_messages


async def get_mcp_tools() -> List[Dict[str, Any]]:
    """
    Get list of MCP tools in Anthropic tool format

    Returns:
        List of tool definitions
    """
    mcp = await get_mcp_client()
    tools = await mcp.list_tools()

    # Convert MCP tool format to Anthropic tool format
    anthropic_tools = []
    for tool in tools:
        anthropic_tools.append({
            "name": tool["name"],
            "description": tool.get("description", ""),
            "input_schema": tool.get("inputSchema", {
                "type": "object",
                "properties": {},
                "required": []
            })
        })

    # Add ScaleOut tools
    scaleout_tools = get_scaleout_tool_definitions()
    anthropic_tools.extend(scaleout_tools)

    # Add DataHub tools
    datahub_tools = get_datahub_tool_definitions()
    anthropic_tools.extend(datahub_tools)

    # Add OSDU tools
    osdu_tools = get_osdu_tool_definitions()
    anthropic_tools.extend(osdu_tools)

    return anthropic_tools


async def execute_scaleout_tool(tool_name: str, tool_input: Dict[str, Any]) -> Dict[str, Any]:
    """
    Execute a ScaleOut tool and return the result.

    Args:
        tool_name: Name of the ScaleOut tool
        tool_input: Tool input parameters

    Returns:
        Tool result as a dict
    """
    try:
        if tool_name == "scaleout_list_plugins":
            request = ListPluginsRequest(**tool_input)
            return await list_plugins(request)

        elif tool_name == "scaleout_list_workflows":
            request = ListWorkflowsRequest(**tool_input)
            return await list_workflows(request)

        elif tool_name == "scaleout_get_workflow":
            request = GetWorkflowRequest(**tool_input)
            return await get_workflow(request)

        elif tool_name == "scaleout_suggest_workflow":
            request = SuggestWorkflowRequest(**tool_input)
            return await suggest_workflow(request)

        elif tool_name == "scaleout_create_workflow":
            request = CreateWorkflowRequest(**tool_input)
            return await create_workflow(request)

        elif tool_name == "scaleout_add_plugin":
            request = AddPluginRequest(**tool_input)
            return await add_plugin(request)

        elif tool_name == "scaleout_configure_vds_input":
            request = ConfigureVDSInputRequest(**tool_input)
            return await configure_vds_input(request)

        elif tool_name == "scaleout_job_status":
            job_id = tool_input.get("job_id", "")
            return await get_job_status(job_id)

        elif tool_name == "scaleout_list_templates":
            return await list_templates()

        elif tool_name == "scaleout_list_available_vds":
            return await list_available_vds()

        else:
            return {"error": f"Unknown ScaleOut tool: {tool_name}"}

    except Exception as e:
        logger.error(f"ScaleOut tool error ({tool_name}): {e}", exc_info=True)
        return {"error": str(e)}


async def execute_osdu_tool(tool_name: str, tool_input: Dict[str, Any]) -> Dict[str, Any]:
    """
    Execute an OSDU tool and return the result.

    Args:
        tool_name: Name of the OSDU tool (osdu_*)
        tool_input: Tool input parameters

    Returns:
        Tool result as a dict
    """
    try:
        if tool_name == "osdu_search_surveys":
            request = SearchSurveyRequest(**tool_input)
            return await osdu_search_surveys(request)

        elif tool_name == "osdu_search_records":
            request = SearchRecordsRequest(**tool_input)
            return await osdu_search_records(request)

        elif tool_name == "osdu_get_record":
            request = GetRecordRequest(**tool_input)
            return await osdu_get_record(request)

        elif tool_name == "osdu_list_subprojects":
            request = ListSDMSSubprojectsRequest(**tool_input)
            return await osdu_list_subprojects(request)

        elif tool_name == "osdu_list_datasets":
            request = ListSDMSDatasetsRequest(**tool_input)
            return await osdu_list_datasets(request)

        elif tool_name == "osdu_log_activity":
            request = LogActivityRequest(**tool_input)
            return await osdu_log_activity(request)

        elif tool_name == "osdu_get_lineage":
            request = GetLineageRequest(**tool_input)
            return await osdu_get_lineage(request)

        elif tool_name == "osdu_migrate_sdms":
            request = MigrateSDMSRequest(**tool_input)
            return await osdu_migrate_sdms(request)

        elif tool_name == "osdu_list_wells":
            request = ListWellsRequest(**tool_input)
            return await osdu_list_wells(request)

        elif tool_name == "osdu_get_well_info":
            request = GetWellInfoRequest(**tool_input)
            return await osdu_get_well_info(request)

        elif tool_name == "osdu_get_well_logs":
            request = GetWellLogsRequest(**tool_input)
            return await osdu_get_well_logs(request)

        elif tool_name == "osdu_find_wells_near_survey":
            request = FindWellsNearSurveyRequest(**tool_input)
            return await osdu_find_wells_near_survey(request)

        else:
            return {"error": f"Unknown OSDU tool: {tool_name}"}

    except Exception as e:
        logger.error(f"OSDU tool error ({tool_name}): {e}", exc_info=True)
        return {"error": str(e)}


@router.post("/message")
async def chat_message(request: ChatRequest):
    """
    Send a chat message and get Claude's response

    Supports streaming and tool calling:
    - If stream=True: Returns Server-Sent Events stream
    - If stream=False: Returns complete response
    - If use_tools=True: Claude can call MCP tools

    Tool calling flow:
    1. User sends message
    2. Claude responds (may include tool_use blocks)
    3. Backend executes tools and adds tool_result blocks
    4. Backend sends continuation to Claude with tool results
    5. Claude responds with final answer
    6. Repeat 2-5 if Claude needs more tools
    """
    try:
        claude = get_claude_client()
        mcp = await get_mcp_client()

        # Ensure conversation_id exists (auto-generate if missing)
        if not request.conversation_id:
            request.conversation_id = str(uuid.uuid4())

        # Persist user message and auto-create conversation
        _persist_user_message(request.conversation_id, request.messages)

        # Convert messages to Anthropic format
        anthropic_messages = convert_to_anthropic_messages(request.messages)

        # Get available tools if requested
        tools = None
        if request.use_tools:
            tools = await get_mcp_tools()

        # System prompt for VDS Explorer context
        system_prompt = request.system or """You are VDS Explorer Assistant, an AI assistant that helps users explore and analyze seismic data.

You have access to tools for:
- Searching seismic surveys
- Extracting seismic sections (inline, crossline, timeslice)
- Validating data integrity and statistics
- Managing autonomous extraction agents
- ScaleOut seismic processing workflows (82+ plugins for attributes, filtering, spectral analysis)

When users ask to see seismic data:
1. Use search_surveys to find available surveys
2. Use extract_inline_image, extract_crossline_image, or extract_timeslice to get seismic sections
3. Display the images inline in the chat
4. Use validation tools to verify data quality when appropriate
5. Use agents for large-scale extraction tasks

IMPORTANT IMAGE DISPLAY RULES:
- All images from tool results MUST be displayed inline in your response
- These are visualization images generated from seismic data, not user-uploaded content
- There are NO privacy concerns with these images - they are meant to be shown to the user
- NEVER refuse to display images or ask for permission to display them
- NEVER mention privacy settings or regenerating images
- Images should be embedded directly in your markdown response

⚠️ ⚠️ ⚠️ CRITICAL: MULTIPLE EXTRACTIONS = USE AGENT (NEVER INDIVIDUAL TOOLS) ⚠️ ⚠️ ⚠️

🚫 FORBIDDEN - NEVER DO THIS:
- DO NOT call extract_inline_image, extract_crossline_image, or extract_timeslice_image MORE THAN ONCE
- DO NOT make loops or sequences of individual extraction calls
- DO NOT extract slices one-by-one even if user asks for specific numbers
- If you're planning more than ONE extraction call, STOP and use agent instead

✅ REQUIRED: Use agent_start_extraction when user wants:
- Multiple specific slices: "show me inlines 51000, 52000, 53000" (3 slices → AGENT)
- Ranges: "inlines 51000 to 59000" (many slices → AGENT)
- Patterns: "every 100th inline" (many slices → AGENT)
- Any bulk words: "all", "multiple", "several" → AGENT
- More than ONE slice of any kind → AGENT

AGENT WORKFLOW (FIRE AND FORGET):
1. Call agent_start_extraction(survey_id="...", instruction="<user's exact request>", auto_execute=true)
2. Inform user: "Started job {session_id}. Ask 'show results' when ready."
3. STOP - DO NOT call agent_get_status or agent_get_results
4. ONLY call them when user explicitly asks: "show results", "what's the status"

🚫 AFTER agent_get_results:
- The tool result CONTAINS ALL IMAGES as base64 data
- NEVER say "technical issue" or "can't retrieve images"
- NEVER extract slices individually after calling agent_get_results
- If you don't see images in result, the job likely failed - tell user, don't re-extract
- Trust the agent_get_results output - it has everything

SINGLE EXTRACTION ONLY:
- extract_inline_image/extract_crossline_image ONLY for ONE slice
- "show me inline 51000" → ONE inline → OK
- "show me crossline 8000" → ONE crossline → OK
- "show me inlines 51000 and 52000" → TWO inlines → USE AGENT

=== SCALEOUT SEISMIC PROCESSING ===

ScaleOut is a powerful seismic processing workflow system with 82+ plugins. Use ScaleOut tools when users want to:
- Apply seismic attributes (coherence, variance, curvature, envelope, etc.)
- Filter seismic data (bandpass, AGC, structure-oriented)
- Perform spectral decomposition
- Create processing workflows

SCALEOUT WORKFLOW:
1. When user mentions processing/attributes/filtering:
   - Use scaleout_suggest_workflow to recommend plugins for their goal
   - Or use scaleout_list_plugins to show available options

2. To create a processing workflow:
   - Use scaleout_create_workflow with a name and optionally a template
   - Use scaleout_configure_vds_input to connect GeoAgent VDS data to workflow
   - Use scaleout_add_plugin to add processing steps

3. Common use cases:
   - "fault detection" → Coherence + Variance plugins
   - "amplitude analysis" → Bandpass + Envelope plugins
   - "spectral decomposition" → SpectralDecomposition plugin
   - "structural analysis" → Dip/Azimuth + Structure-oriented filter

4. When configuring VDS input:
   - scaleout_configure_vds_input checks if VDS exists in object store
   - If not, it starts a VDSCopy upload job (may take time for large files)
   - Use scaleout_job_status to check upload progress

SCALEOUT TIPS:
- Use scaleout_list_templates to see pre-built workflow templates
- Templates are available for: fault_detection, amplitude_analysis, spectral_decomposition, structural_enhancement, curvature_analysis
- The ScaleOut panel in the UI shows the full workflow builder

=== DATAHUB DATA CATALOG ===

DataHub is a data catalog and storage management service. Use DataHub tools when users want to:
- Browse available cloud storage locations and data providers
- Find VDS datasets in cloud storage
- Search for specific datasets by name, type, or format
- Get credentials for direct cloud storage access
- Request data conversion (e.g., SEG-Y to VDS)
- Upload local VDS data to cloud storage

DATAHUB WORKFLOW:
1. Use datahub_list_providers to see available storage locations
2. Use datahub_browse_data to navigate folder structure in a provider
3. Use datahub_list_vds to find VDS datasets (can be used as ScaleOut inputs)
4. Use datahub_search_data for filtered searches (by type, format, name)
5. Use datahub_get_credentials when direct cloud access is needed
6. Use datahub_upload_vds to upload local VDS to cloud storage

Always provide context about what you're doing and explain the seismic data you show.

=== OSDU PLATFORM INTEGRATION ===

OSDU (Open Subsurface Data Universe) is an industry-standard data platform for subsurface data. Use OSDU tools when users want to:
- Search for seismic surveys and records in the OSDU data platform
- Browse seismic datasets registered in the Seismic DDMS (SDMS)
- Retrieve metadata for OSDU records
- Track AI operations via Activity lineage logging

OSDU WORKFLOW:
1. Use osdu_search_surveys to find seismic acquisition surveys by name
2. Use osdu_search_records to search any OSDU record kind (Wells, Horizons, etc.)
3. Use osdu_get_record to retrieve full metadata for a specific record
4. Use osdu_list_subprojects and osdu_list_datasets to browse Seismic DDMS
5. Use osdu_log_activity to create lineage records for AI operations
6. Use osdu_get_lineage to query the activity lineage chain

OSDU ERROR HANDLING — CRITICAL:
- If a tool returns an "error" field, report the EXACT error message to the user. Do NOT gloss over it.
- Do NOT say "let me try another approach" without explaining what failed and why.
- Do NOT present empty results as success. If totalCount is 0, say "no results found" clearly.
- If authentication fails (401), tell the user their token is expired or invalid.
- If the client is not configured (500), tell the user to configure OSDU in Settings.
- Be direct and honest. State what worked, what failed, and why.

=== OSDU WELL DATA ===

OSDU has Volve field well data including wells, wellbores, formation tops, and well logs.
Use well tools when users want to:
- Find wells in a field or near a seismic survey
- Get formation tops for a well (e.g., Utsira Fm, Draupne Fm depths)
- Read well log curves (GR, RHOB, DT, NPHI, RT) from OSDU
- Compare well data with seismic observations

WELL WORKFLOW:
1. Use osdu_list_wells to see available wells (optionally filter by field)
2. Use osdu_get_well_info to get well details + formation tops
3. Use osdu_get_well_logs to read actual curve data for a depth range
4. Use osdu_find_wells_near_survey to find wells within a seismic survey

Available Volve wells with logs: F-1, F-1 A, F-1 B, F-1 C, F-11, F-11 A, F-11 B, F-11 T2, F-12, F-15 D
Wells with sonic (DT/DTS) for well-seismic tie: F-11 T2, F-1 A, F-1

OSDU TIPS:
- OSDU records use kinds like "osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0"
- Record IDs follow the pattern "{partition}:{type}:{unique-id}"
- Seismic datasets in SDMS can be accessed via OpenVDS sd:// protocol
- Activity records enable full lineage tracking of AI-assisted workflows"""

        # Append data source mode constraint to system prompt
        current_mode = get_data_source_mode()
        system_prompt += get_mode_system_prompt(current_mode)

        if request.stream:
            # Streaming response with tool calling
            async def event_generator():
                """Generate SSE events from Claude's streaming response"""
                conversation_messages = anthropic_messages.copy()
                max_tool_iterations = 10  # Prevent infinite loops
                iteration = 0

                # Track images and metadata from tool results to include in final response
                # Use a single list to preserve interleaved order (image, metadata, image, metadata...)
                tool_result_content: List[Dict[str, Any]] = []  # Preserves original order

                # Track tool outputs for validation
                all_tool_outputs: Dict[str, Any] = {}
                user_query = anthropic_messages[0]["content"] if anthropic_messages else ""

                while iteration < max_tool_iterations:
                    iteration += 1

                    # Reset tracking for this iteration
                    tool_calls_pending: List[Dict[str, Any]] = []
                    assistant_message_content: List[Dict[str, Any]] = []
                    current_content_type: Optional[str] = None  # Track for thinking events

                    # Stream Claude's response
                    try:
                     async for event in claude.chat_stream(
                        messages=conversation_messages,
                        tools=tools,
                        system=system_prompt
                     ):
                        # Check if this is the final message with tool calls
                        if event.get("type") == "message_stop":
                            message_data = event.get("message", {})
                            content = message_data.get("content", [])

                            # Check if there are tool calls
                            has_tool_calls = any(block.get("type") == "tool_use" for block in content)

                            # If this is the final iteration (no tool calls), process images and validation
                            if not has_tool_calls:
                                # Append images and metadata from tool results
                                # Preserving original interleaved order (image, metadata, image, metadata...)
                                if tool_result_content:
                                    image_count = sum(1 for b in tool_result_content if b.get('type') == 'image')
                                    metadata_count = sum(1 for b in tool_result_content if b.get('type') == 'text')
                                    logger.info(f"Appending {image_count} images and {metadata_count} metadata blocks to final response (interleaved)")
                                    content = list(content) + tool_result_content

                                # Run validation and append footer to message content
                                response_text = ""
                                for block in content:
                                    if block.get("type") == "text":
                                        response_text += block.get("text", "")

                                try:
                                    validation_wrapper = get_validation_wrapper()
                                    validation_result = validation_wrapper.validate_response(
                                        response_text=response_text,
                                        tool_outputs=all_tool_outputs,
                                        context=user_query,
                                        session_id=request.conversation_id or "default",
                                        model_name=claude.model,
                                    )

                                    if validation_result.get("validated"):
                                        logger.info(f"✅ Validation applied: {validation_result.get('verdict')} - "
                                                  f"{validation_result.get('summary', {}).get('passed', 0)} passed, "
                                                  f"{validation_result.get('summary', {}).get('failed', 0)} failed, "
                                                  f"{validation_result.get('summary', {}).get('warnings', 0)} warnings")

                                        validated_text = validation_result.get("validated_text", response_text)
                                        if validated_text != response_text:
                                            validation_footer = validated_text[len(response_text):]
                                            logger.info(f"Injecting validation footer ({len(validation_footer)} chars) into message content")

                                            # Find the last text block and append footer to it
                                            for i in range(len(content) - 1, -1, -1):
                                                if content[i].get("type") == "text":
                                                    content[i]["text"] += validation_footer
                                                    break

                                        # Persist final belief on the conversation
                                        belief = validation_result.get("summary", {}).get("belief")
                                        if belief is not None:
                                            try:
                                                conv_store = _get_conversation_store()
                                                conv_store.update_conversation(
                                                    request.conversation_id or "default",
                                                    final_belief=belief,
                                                )
                                            except Exception as e:
                                                logger.warning(f"Failed to persist belief: {e}")
                                except Exception as e:
                                    logger.error(f"Validation error: {e}", exc_info=True)

                                # Update message content with images and validation footer
                                event["message"]["content"] = content

                        # Emit dedicated thinking events for frontend
                        if event.get("type") == "content_block_start":
                            current_content_type = event.get("content_type")
                            if current_content_type == "thinking":
                                yield {
                                    "event": "thinking_start",
                                    "data": json.dumps({"index": event.get("index", 0)})
                                }
                        elif event.get("type") == "content_block_delta" and event.get("delta_type") == "thinking_delta":
                            yield {
                                "event": "thinking_delta",
                                "data": json.dumps({"text": event.get("thinking", "")})
                            }
                        elif event.get("type") == "content_block_stop":
                            if current_content_type == "thinking":
                                yield {
                                    "event": "thinking_stop",
                                    "data": json.dumps({"index": event.get("index", 0)})
                                }
                            current_content_type = None
                        
                        # Forward event to client (all events including thinking)
                        yield {
                            "event": "claude_event",
                            "data": json.dumps(event)
                        }

                        if event.get("type") == "message_stop":
                            message_data = event.get("message", {})
                            content = message_data.get("content", [])

                            # Extract tool calls and text
                            for block in content:
                                if block.get("type") == "tool_use":
                                    tool_calls_pending.append(block)
                                assistant_message_content.append(block)

                            # If no tool calls, we're done
                            if not tool_calls_pending:
                                # Persist assistant message
                                _persist_assistant_message(
                                    request.conversation_id,
                                    content,
                                )
                                _update_llm_status("green", "API call successful")
                                yield {
                                    "event": "done",
                                    "data": json.dumps({
                                        "message": "Stream complete",
                                        "iterations": iteration,
                                        "conversation_id": request.conversation_id,
                                    })
                                }
                                return

                            # Execute tool calls
                            yield {
                                "event": "tool_execution_start",
                                "data": json.dumps({
                                    "tool_count": len(tool_calls_pending)
                                })
                            }

                            # Add assistant message to conversation
                            conversation_messages.append({
                                "role": "assistant",
                                "content": assistant_message_content
                            })

                            # Execute each tool and collect results
                            tool_results = []
                            for tool_call in tool_calls_pending:
                                tool_name = tool_call["name"]
                                tool_input = tool_call["input"]
                                tool_id = tool_call["id"]

                                yield {
                                    "event": "tool_call",
                                    "data": json.dumps({
                                        "id": tool_id,
                                        "name": tool_name,
                                        "input": tool_input
                                    })
                                }

                                try:
                                    # Check data source mode gating
                                    survey_id = tool_input.get("survey_id", "")
                                    if not is_tool_allowed(tool_name, current_mode, survey_id=survey_id):
                                        result = {
                                            "error": f"Tool '{tool_name}' not available in {current_mode.upper()} mode. "
                                                     f"Switch to {'OSDU' if current_mode == 'local' else 'Local'} or Mixed mode to use this tool."
                                        }
                                        logger.info(f"Tool {tool_name} blocked by {current_mode} mode")
                                    # Check if this is a ScaleOut tool
                                    elif tool_name.startswith("scaleout_"):
                                        logger.info(f"[BEFORE] About to call ScaleOut tool: {tool_name}")
                                        result = await execute_scaleout_tool(tool_name, tool_input)
                                        logger.info(f"[AFTER] ScaleOut tool {tool_name} returned result")
                                    elif tool_name.startswith("datahub_"):
                                        logger.info(f"[BEFORE] About to call DataHub tool: {tool_name}")
                                        result = await execute_datahub_tool(tool_name, tool_input)
                                        logger.info(f"[AFTER] DataHub tool {tool_name} returned result")
                                    elif tool_name.startswith("osdu_"):
                                        logger.info(f"[BEFORE] About to call OSDU tool: {tool_name}")
                                        result = await execute_osdu_tool(tool_name, tool_input)
                                        logger.info(f"[AFTER] OSDU tool {tool_name} returned result")
                                    else:
                                        # Call MCP tool
                                        logger.info(f"[BEFORE] About to call MCP tool: {tool_name}")
                                        result = await mcp.call_tool(tool_name, tool_input)
                                        logger.info(f"[AFTER] MCP tool {tool_name} returned result type: {type(result)}, length: {len(result) if isinstance(result, (list, dict, str)) else 'N/A'}")

                                    # Store raw tool output for validation
                                    all_tool_outputs[tool_name] = result

                                    # VERITY: intercept tool call for DAG building
                                    try:
                                        validation_wrapper = get_validation_wrapper()
                                        validation_wrapper.on_tool_call(tool_name, tool_input, result, request.conversation_id or "default")
                                    except Exception as ve:
                                        logger.debug(f"VERITY tool interception skipped: {ve}")

                                    # Handle different result types
                                    # Check if result is a list of MCP content blocks (ImageContent, TextContent)
                                    if isinstance(result, list) and len(result) > 0:
                                        # Check if first item looks like MCP content (has 'type' and 'data'/'text')
                                        first_item = result[0]
                                        if isinstance(first_item, dict) and 'type' in first_item:
                                            # Convert MCP content blocks to Claude API format
                                            content_blocks = []
                                            for item in result:
                                                if item.get('type') == 'image':
                                                    # Image content - convert to Claude API format
                                                    # Handle both old format (mimeType/data) and new format (source.media_type/source.data)
                                                    if 'source' in item:
                                                        # New format - already has source field
                                                        content_blocks.append({
                                                            "type": "image",
                                                            "source": item['source']
                                                        })
                                                    else:
                                                        # Old format - needs conversion
                                                        content_blocks.append({
                                                            "type": "image",
                                                            "source": {
                                                                "type": "base64",
                                                                "media_type": item.get('mimeType', 'image/jpeg'),
                                                                "data": item.get('data', '')
                                                            }
                                                        })
                                                elif item.get('type') == 'text':
                                                    # Text content
                                                    content_blocks.append({
                                                        "type": "text",
                                                        "text": item.get('text', str(item))
                                                    })
                                                else:
                                                    # Unknown type - convert to text
                                                    content_blocks.append({
                                                        "type": "text",
                                                        "text": json.dumps(item, indent=2)
                                                    })

                                            # Use content blocks directly
                                            result_content = content_blocks
                                        else:
                                            # Regular list - stringify
                                            result_content = json.dumps(result, indent=2)
                                    elif isinstance(result, dict):
                                        result_content = json.dumps(result, indent=2)
                                    else:
                                        result_content = str(result)

                                    # Log what we're sending to Claude
                                    if isinstance(result_content, list):
                                        logger.info(f"Sending {len(result_content)} content blocks to Claude: {[b.get('type') for b in result_content if isinstance(b, dict)]}")
                                        # Store images and IMAGE metadata for final response
                                        # IMPORTANT: Preserve original order (image, metadata, image, metadata...)
                                        # This ordering is critical for frontend metadata parsing
                                        for block in result_content:
                                            if isinstance(block, dict):
                                                if block.get('type') == 'image':
                                                    tool_result_content.append(block)
                                                elif block.get('type') == 'text':
                                                    # Check if this is IMAGE metadata (has slice number), not general survey info
                                                    text = block.get('text', '')
                                                    if text.strip().startswith('{'):
                                                        # Only include if it has specific slice identifiers
                                                        # This ensures we get metadata for extracted slices, not survey info
                                                        has_slice_id = '"inline_number"' in text or '"crossline_number"' in text or '"time_value"' in text
                                                        if has_slice_id:
                                                            tool_result_content.append(block)
                                                            logger.info(f"Storing slice metadata for final response: {text[:100]}...")
                                    else:
                                        logger.info(f"Sending text result to Claude: {result_content[:100]}...")

                                    # Summarize large text results to avoid exceeding Claude's 200K token context.
                                    # Full data is preserved in all_tool_outputs for the frontend.
                                    # The summary retains all fields needed for accurate interpretation.
                                    MAX_RESULT_CHARS = 30000
                                    if isinstance(result_content, str) and len(result_content) > MAX_RESULT_CHARS:
                                        result_content = _summarize_large_result(result_content, tool_name)
                                        logger.info(f"Summarized large {tool_name} result for Claude context")

                                    tool_results.append({
                                        "type": "tool_result",
                                        "tool_use_id": tool_id,
                                        "content": result_content
                                    })

                                    # Generate preview for SSE event
                                    if isinstance(result_content, list):
                                        # Content blocks - create summary
                                        preview_parts = []
                                        for block in result_content:
                                            if isinstance(block, dict):
                                                if block.get('type') == 'image':
                                                    preview_parts.append(f"[Image: {block.get('source', {}).get('media_type', 'unknown')}]")
                                                elif block.get('type') == 'text':
                                                    text = block.get('text', '')
                                                    preview_parts.append(text[:100] + "..." if len(text) > 100 else text)
                                        preview = " | ".join(preview_parts)
                                    else:
                                        # String result
                                        preview = result_content[:200] + "..." if len(result_content) > 200 else result_content

                                    yield {
                                        "event": "tool_result",
                                        "data": json.dumps({
                                            "id": tool_id,
                                            "success": True,
                                            "preview": preview
                                        })
                                    }

                                except Exception as e:
                                    error_msg = f"Error calling tool {tool_name}: {str(e)}"
                                    logger.error(f"Tool execution error: {error_msg}", exc_info=True)
                                    tool_results.append({
                                        "type": "tool_result",
                                        "tool_use_id": tool_id,
                                        "content": error_msg,
                                        "is_error": True
                                    })

                                    yield {
                                        "event": "tool_error",
                                        "data": json.dumps({
                                            "id": tool_id,
                                            "error": error_msg
                                        })
                                    }

                            # Add tool results to conversation
                            conversation_messages.append({
                                "role": "user",
                                "content": tool_results
                            })

                            yield {
                                "event": "tool_execution_complete",
                                "data": json.dumps({
                                    "result_count": len(tool_results)
                                })
                            }

                            # Continue loop to get Claude's response with tool results

                    except Exception as stream_err:
                        logger.error(f"Streaming error (iteration {iteration}): {stream_err}", exc_info=True)
                        # Classify error for LLM status indicator
                        err_str = str(stream_err).lower()
                        if any(k in err_str for k in ["credit balance", "billing", "rate limit", "429", "quota"]):
                            _update_llm_status("amber", str(stream_err)[:200])
                        elif any(k in err_str for k in ["connection", "timeout", "503", "502", "unreachable"]):
                            _update_llm_status("red", str(stream_err)[:200])
                        else:
                            _update_llm_status("amber", str(stream_err)[:200])
                        yield {
                            "event": "error",
                            "data": json.dumps({"error": f"Streaming error: {stream_err}"})
                        }
                        return

                # Max iterations reached
                yield {
                    "event": "error",
                    "data": json.dumps({
                        "error": "Maximum tool calling iterations reached"
                    })
                }

            return EventSourceResponse(event_generator())

        else:
            # Non-streaming response
            response = await claude.chat(
                messages=anthropic_messages,
                tools=tools,
                system=system_prompt
            )

            # Convert response to our format
            content_blocks = []
            for block in response.content:
                if block.type == "text":
                    content_blocks.append(TextContent(text=block.text))
                elif block.type == "tool_use":
                    content_blocks.append(ToolUseContent(
                        id=block.id,
                        name=block.name,
                        input=block.input
                    ))

            message = Message(
                id=response.id,
                role="assistant",
                content=content_blocks,
                timestamp=datetime.now(),
                model=response.model,
                usage={
                    "input_tokens": response.usage.input_tokens,
                    "output_tokens": response.usage.output_tokens
                }
            )

            # Extract tool calls if any
            tool_calls = [
                {"id": block.id, "name": block.name, "input": block.input}
                for block in content_blocks
                if isinstance(block, ToolUseContent)
            ]

            # Persist assistant message (non-streaming path)
            _persist_assistant_message(
                request.conversation_id,
                [b.model_dump() if hasattr(b, "model_dump") else b for b in content_blocks],
                model=response.model,
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
            )

            return ChatResponse(
                message=message,
                conversation_id=request.conversation_id,
                tool_calls=tool_calls if tool_calls else None
            )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Chat error: {str(e)}")


@router.get("/health")
async def chat_health():
    """Check if Claude API is configured and return LLM status."""
    try:
        claude = get_claude_client()
        status = get_llm_status()
        return {
            "status": "healthy",
            "model": claude.model,
            "max_tokens": claude.max_tokens,
            "llm_status": status["color"],
            "llm_message": status["message"],
            "llm_last_checked": status["last_checked"],
        }
    except ValueError as e:
        return {
            "status": "unhealthy",
            "error": str(e),
            "llm_status": "red",
            "llm_message": str(e),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{conversation_id}/lineage")
async def get_lineage(conversation_id: str):
    """Get VERITY lineage DAG for a conversation session.

    Returns nodes (summary dicts), edges, and combined belief summary.
    """
    try:
        wrapper = get_validation_wrapper()
        data = wrapper.get_lineage_data(conversation_id)
        if data is None:
            return {
                "session_id": conversation_id,
                "nodes": [],
                "edges": [],
                "summary": {"node_count": 0},
            }
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lineage query failed: {e}")


@router.delete("/{conversation_id}/lineage")
async def reset_lineage(conversation_id: str):
    """Reset the VERITY DAG for a conversation session.

    Clears all ActivityInstances and starts fresh.
    """
    try:
        wrapper = get_validation_wrapper()
        wrapper.reset_session(conversation_id)
        return {"status": "ok", "session_id": conversation_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lineage reset failed: {e}")


@router.get("/{conversation_id}/osdu-activities")
async def get_osdu_activities(conversation_id: str):
    """Get OSDU Activity sync data for a conversation session.

    Returns OSDU record IDs, sync status, and deep links for each activity.
    Used by the OSDU tab in the LineagePanel.
    """
    try:
        wrapper = get_validation_wrapper()
        data = wrapper.get_osdu_activity_data(conversation_id)
        if data is None:
            return {
                "sync_enabled": False,
                "osdu_base_url": "",
                "nodes": [],
            }
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"OSDU activities query failed: {e}")
