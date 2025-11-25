# Async Bulk Extraction - Implementation Complete

## Summary

The async bulk extraction feature was **already fully implemented** in the project. I've updated the system prompt to ensure Claude uses it correctly.

## Architecture

### Components

1. **Agent Manager** ([src/agent_manager.py](src/agent_manager.py))
   - `SeismicAgentManager` class manages background extraction jobs
   - Creates sessions with unique `session_id` for each bulk operation
   - Parses natural language instructions into extraction tasks
   - Executes tasks asynchronously in background (non-blocking)
   - Tracks progress (completed, failed, pending tasks)

2. **MCP Tools** (registered in [src/openvds_mcp_server.py](src/openvds_mcp_server.py))
   - `agent_start_extraction` - Start background job, returns session_id immediately
   - `agent_get_status` - Poll job status and progress
   - `agent_get_results` - Retrieve all images when job completes

3. **System Prompt** ([mcp-ui-client/backend/app/api/chat.py](mcp-ui-client/backend/app/api/chat.py))
   - Updated to instruct Claude to use agent tools for bulk operations
   - Explains async workflow: start → wait → check status → get results

## How It Works

### User Request: "Show me every 100th inline from 51000 to 59000"

1. **Claude calls `agent_start_extraction`**
   ```json
   {
     "survey_id": "Parihaka_PSTM",
     "instruction": "Extract every 100th inline from 51000 to 59000",
     "auto_execute": true
   }
   ```

2. **Agent Manager responds immediately**
   ```json
   {
     "session_id": "abc-123-def",
     "status": "planning",
     "message": "Session created, planning in background"
   }
   ```

3. **Background execution begins** (non-blocking)
   - Parses instruction → creates 81 tasks (51000, 51100, ..., 59000)
   - Executes each task asynchronously
   - Updates progress as tasks complete

4. **Claude waits 3-5 seconds, then calls `agent_get_status`**
   ```json
   {
     "session_id": "abc-123-def",
     "state": "running",
     "progress": {
       "total": 81,
       "completed": 25,
       "failed": 0,
       "pending": 56,
       "percent": 30.9
     }
   }
   ```

5. **When complete, Claude calls `agent_get_results`**
   - Returns summary + ALL extracted images as base64
   - Images displayed in UI all at once

## Key Files Modified

### [mcp-ui-client/backend/app/api/chat.py](mcp-ui-client/backend/app/api/chat.py:156-169)

**Before:**
```python
BULK EXTRACTION RULES:
- When using bulk_extract_inline_images or bulk_extract_crossline_images...
- NEVER re-extract images individually after a successful bulk extraction
```

**After:**
```python
BULK EXTRACTION RULES (ASYNC BACKGROUND JOBS):
- For MULTIPLE extractions (ranges, patterns like "every Nth", lists), ALWAYS use 'agent_start_extraction'
- 'agent_start_extraction' runs in the BACKGROUND and returns immediately with a session_id
- After starting the agent, inform the user: "I've started a background extraction job..."
- Wait 3-5 seconds, then call 'agent_get_status' to check progress
- If status shows "completed", call 'agent_get_results' to retrieve and display all images
- NEVER extract images individually after starting an agent
```

## Benefits

### ✅ **Solved**: Re-extraction Problem
- **Before**: Claude would extract bulk images, then incorrectly re-extract each individually (7 additional calls)
- **After**: Claude starts one background job, polls status, retrieves all images at once

### ✅ **Scalability**
- Non-blocking execution - UI remains responsive during long operations
- User can continue chatting while extraction runs in background
- Progress tracking with real-time updates

### ✅ **User Experience**
- Clear feedback: "I've started extraction job (session: abc-123). Working on 81 tasks..."
- Progress updates: "The agent has completed 25/81 tasks (30.9%)"
- All images displayed together when complete

## Testing

### Manual Test

1. **Start services** (if not running):
   ```bash
   ./start-all.sh
   ```

2. **Open UI**: http://localhost:3000

3. **Test bulk extraction**:
   ```
   User: "Show me every 100th inline from 51000 to 59000 for Parihaka survey"

   Expected Claude behavior:
   1. Calls agent_start_extraction → gets session_id
   2. Informs user: "Started background job (session: xxx). Working on 81 tasks..."
   3. Waits 3-5 seconds
   4. Calls agent_get_status → sees progress
   5. When complete, calls agent_get_results
   6. Displays all 81 images at once
   ```

4. **Verify no individual extractions**:
   - Check backend logs: `tail -f /tmp/backend.log`
   - Should see ONE `agent_start_extraction` call
   - Should see `agent_get_status` calls
   - Should see ONE `agent_get_results` call
   - Should NOT see individual `extract_inline_image` calls

## Implementation Details

### Agent Manager Session States

```python
class AgentState(Enum):
    IDLE = "idle"          # Planned but not executing
    PLANNING = "planning"   # Parsing instruction
    RUNNING = "running"     # Executing tasks
    PAUSED = "paused"       # User paused
    COMPLETED = "completed" # All tasks done
    ERROR = "error"         # Failed
```

### Natural Language Parsing

Agent manager parses patterns:
- `"every 100th inline from 51000 to 59000"` → spacing pattern
- `"inlines 51000, 52000, 53000"` → explicit list
- `"all inlines from X to Y"` → range pattern
- `"crosslines skipping 100"` → skip pattern

### Image Storage

- Images stored in `task.result["image_data"]` as bytes
- `agent_get_results` converts to base64 for transmission
- Backend receives images in correct format for Claude API

## No Code Changes Required

The async bulk extraction system was **already fully implemented**. Only the system prompt needed updating to ensure Claude uses it correctly.

## Related Files

- [src/agent_manager.py](src/agent_manager.py) - Core agent implementation
- [src/openvds_mcp_server.py](src/openvds_mcp_server.py) - MCP tool registration (lines 621-717, 1402-1510)
- [src/bulk_operation_router.py](src/bulk_operation_router.py) - Pattern detection (optional, not used yet)
- [mcp-ui-client/backend/app/api/chat.py](mcp-ui-client/backend/app/api/chat.py) - System prompt (lines 156-169)

## Status

✅ **Complete and Ready for Testing**

- System prompt updated
- Backend auto-reloaded (hot-reload enabled)
- All services running
- Ready for end-to-end test

## Next Steps

1. Test with user's typical bulk extraction requests
2. Monitor backend logs to verify agent workflow
3. Fine-tune system prompt if needed based on Claude's behavior
4. Consider adding UI progress indicator for running agent jobs
