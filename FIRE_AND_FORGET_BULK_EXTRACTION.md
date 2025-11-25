# Fire-and-Forget Bulk Extraction ✅

## What Changed

Fixed the async bulk extraction to be **TRUE fire-and-forget** as you requested:

### Before (WRONG ❌)
- Claude called `agent_start_extraction`
- Then automatically waited 3-5 seconds
- Then automatically called `agent_get_status` to poll
- Then automatically called `agent_get_results` when complete
- User had no control

### After (CORRECT ✅)
- Claude calls `agent_start_extraction` → gets session_id
- Tells user: "Started job {session_id}. Ask 'show results' when ready."
- **STOPS** - does NOT poll automatically
- **ONLY** calls `agent_get_status` or `agent_get_results` when user explicitly asks

## Two-Layer Protection

### Layer 1: System Prompt (Backend)
Updated [mcp-ui-client/backend/app/api/chat.py](mcp-ui-client/backend/app/api/chat.py:156-181):

```python
⚠️ ⚠️ ⚠️ CRITICAL: MULTIPLE EXTRACTIONS = USE AGENT (NEVER INDIVIDUAL TOOLS) ⚠️ ⚠️ ⚠️

🚫 FORBIDDEN - NEVER DO THIS:
- DO NOT call extract_inline_image, extract_crossline_image MORE THAN ONCE
- DO NOT make loops or sequences of individual extraction calls
- If you're planning more than ONE extraction call, STOP and use agent instead

✅ REQUIRED: Use agent_start_extraction when user wants:
- Multiple specific slices: "show me inlines 51000, 52000, 53000" → AGENT
- Ranges: "inlines 51000 to 59000" → AGENT
- Patterns: "every 100th inline" → AGENT
- More than ONE slice of any kind → AGENT

AGENT WORKFLOW (FIRE AND FORGET):
1. Call agent_start_extraction(survey_id, instruction, auto_execute=true)
2. Inform user: "Started job {session_id}. Ask 'show results' when ready."
3. STOP - DO NOT call agent_get_status or agent_get_results
4. ONLY call them when user explicitly asks

SINGLE EXTRACTION ONLY:
- extract_inline_image/extract_crossline_image ONLY for ONE slice
- "show me inlines 51000 and 52000" → TWO inlines → USE AGENT
```

**Key points:**
- Explicit forbidden list (DO NOT call extract_* more than once)
- Clear rule: MORE THAN ONE = USE AGENT
- Fire-and-forget workflow with STOP instruction
- Only poll when user asks

### Layer 2: Automatic Routing (MCP Server)
Already implemented in [src/openvds_mcp_server.py](src/openvds_mcp_server.py:1090-1132):

- **Bulk Detection**: Automatically detects patterns in tool calls
- **Auto-Routing**: If bulk pattern detected, blocks individual call and starts agent instead
- **Fire-and-Forget Message**: Returns message saying "I will NOT automatically poll status - you're in control"

## How It Works Now

### User Request: "Show me every 100th inline from 51000 to 59000"

#### Claude's Response:
1. ✅ Calls `agent_start_extraction(survey_id="Parihaka_PSTM", instruction="every 100th inline from 51000 to 59000")`
2. ✅ Gets: `{"session_id": "abc-123", "status": "planning"}`
3. ✅ Tells user: "I've started extraction job abc-123 for 81 inlines. Ask 'show results' when ready."
4. ✅ **STOPS** - conversation continues normally

#### User Controls When to Check:
- User: "what's the status?" → Claude calls `agent_get_status`
- User: "show me the results" → Claude calls `agent_get_results` → displays all images

#### What Claude Will NOT Do:
- ❌ Automatically wait and poll for status
- ❌ Automatically retrieve results when complete
- ❌ Extract individual inlines one-by-one (51000, 51100, 51200, ...)

## Why Individual Extractions Were Happening

**Problem**: Claude was calling individual tools repeatedly:
```
extract_inline_image(inline_number=51000)
extract_inline_image(inline_number=51100)
extract_inline_image(inline_number=51200)
... (81 individual calls!)
```

**Root Cause**: System prompt wasn't explicit enough that this is forbidden

**Fix**: Made prompt VERY explicit with forbidden list and clear rule: "MORE THAN ONE = USE AGENT"

## Backend Reload Status

✅ **Backend reloaded at 15:12:44** with new stricter prompt
- Process ID: 59834 (new process)
- MCP server reconnected
- New prompt active and ready to test

## Testing

### Test Case 1: Multiple Specific Inlines
```
User: "Show me inlines 51000, 52000, 53000"

Expected:
- Claude calls agent_start_extraction(instruction="inlines 51000, 52000, 53000")
- Returns session_id
- Tells user to ask for results when ready
- Does NOT extract individually
```

### Test Case 2: Range with Pattern
```
User: "Show me every 100th inline from 51000 to 59000"

Expected:
- Claude calls agent_start_extraction(instruction="every 100th inline from 51000 to 59000")
- Returns session_id
- Does NOT wait and poll automatically
- User later asks "show results" to retrieve images
```

### Test Case 3: Single Inline (Still Works)
```
User: "Show me inline 51000"

Expected:
- Claude calls extract_inline_image(inline_number=51000)
- Returns ONE image immediately
- This is OK - it's a single extraction
```

## What to Watch For

### ✅ Good Behavior:
- Claude calls `agent_start_extraction` for multiple slices
- Tells user job is running, ask for results later
- Does NOT automatically poll
- User controls when to retrieve results

### ❌ Bad Behavior (Report if you see this):
- Claude makes multiple individual `extract_inline_image` calls in a row
- Claude automatically polls status without user asking
- Claude automatically retrieves results without user asking

## Files Changed

1. [mcp-ui-client/backend/app/api/chat.py](mcp-ui-client/backend/app/api/chat.py:156-181) - System prompt (stricter rules)
2. [src/openvds_mcp_server.py](src/openvds_mcp_server.py:1090-1132) - Automatic routing (already existed)
3. [src/agent_manager.py](src/agent_manager.py) - Agent implementation (already existed)
4. [src/bulk_operation_router.py](src/bulk_operation_router.py) - Pattern detection (already existed)

## Status

✅ **READY FOR TESTING**

All services running:
- Frontend: http://localhost:3000
- Backend: http://localhost:8000 (reloaded with new prompt)
- MCP Server: Connected
- Elasticsearch: 2858 surveys available

The system is now configured for true fire-and-forget async bulk extraction.
