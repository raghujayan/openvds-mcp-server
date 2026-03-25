# Session Data Source Mode — SDD

## Problem

GeoAgent mixes data from local disk (FATSO via Elasticsearch) and cloud (OSDU SDMS/Core Services/Well DDMS) within a single conversation. This is confusing and can produce misleading results (e.g., showing FATSO survey list alongside OSDU well data).

## Solution

A persistent, session-level data source mode that constrains all tool calls to the selected source(s). Changing mode forces a new conversation to prevent stale context.

## Modes

| Mode | Sources | Tools Available |
|---|---|---|
| **OSDU** (default) | OSDU SDMS, Core Services, Well DDMS | osdu_*, sd:// extraction, well tools |
| **Local** | FATSO/Hue via ES, MCP local file access | search_surveys (ES), extract_* (local paths), agents |
| **Mixed** | All sources | Everything, results labeled with source |

## Behavior Rules

### OSDU Mode (default)
- `search_surveys` → OSDU Search + SDMS datasets only
- `extract_inline_image` → only `sd://` URLs accepted
- Well tools → available (data in OSDU)
- Migration tools → available
- ES surveys → not shown
- Local file paths → rejected with error
- System prompt: "All data comes from OSDU platform. Do not use local file paths."

### Local Mode
- `search_surveys` → ES only (no OSDU)
- `extract_inline_image` → local file paths only
- Well tools → disabled (return error: "Well data requires OSDU mode")
- `sd://` URLs → rejected
- System prompt: "All data comes from local VDS files. OSDU tools are not available."

### Mixed Mode
- Everything available
- Each result tagged with `source: "osdu"` or `source: "local"`
- System prompt: "Multiple data sources active. Always identify which source you're using."

## UX

### Mode Selector
- Located in header, before/alongside the chat input
- Shows current mode as badge: `[OSDU]` / `[Local]` / `[Mixed]`
- Click opens dropdown with three options
- Default: OSDU
- If OSDU not connected: show warning "OSDU not available — configure in Settings", still allow selection but warn

### Mode Change
- Changing mode forces new conversation (clears chat history)
- Confirmation dialog: "Changing data source will start a new conversation. Continue?"
- No mid-conversation mode switching

### Persistence
- Mode stored in `localStorage` (survives page reload)
- Also stored in backend settings for API consumers
- On page load, restore last mode
- Default: OSDU if never set

### Startup Warning
- If default is OSDU but OSDU is not connected/authenticated:
  - Show banner: "⚠ OSDU not available. Configure in Settings > OSDU tab, or switch to Local mode."
  - Allow proceeding (tools will return errors explaining the issue)

## Implementation

### Backend

**`SessionConfig` in chat request:**
```python
class ChatRequest(BaseModel):
    messages: List[ChatMessage]
    data_source_mode: str = "osdu"  # "osdu" | "local" | "mixed"
    ...
```

**System prompt injection (chat.py):**
```python
if data_source_mode == "osdu":
    system_prompt += "\n\nDATA SOURCE: OSDU only. All seismic from sd:// URLs, wells from OSDU Well DDMS."
elif data_source_mode == "local":
    system_prompt += "\n\nDATA SOURCE: Local only. Seismic from mounted VDS files via Elasticsearch."
```

**Tool gating (chat.py tool dispatch):**
```python
if data_source_mode == "osdu" and tool_name.startswith("search_surveys"):
    # Use OSDU search only
if data_source_mode == "local" and tool_name.startswith("osdu_"):
    return {"error": "OSDU tools not available in Local mode. Switch to OSDU or Mixed mode."}
```

**API endpoint for mode:**
```
GET  /api/session/mode       → current mode
PUT  /api/session/mode       → set mode (returns new mode)
```

### Frontend

**Header component (DataSourceBadge):**
- Shows `[OSDU]` / `[Local]` / `[Mixed]` as colored badge
- Click → dropdown with mode options
- On change → confirmation dialog → clear conversation → set new mode

**ChatPage.tsx:**
- Read mode from localStorage on mount
- Pass `data_source_mode` in every chat request
- On mode change, call `setMessages([])` to clear conversation

**Persistence:**
- `localStorage.setItem("geoagent_data_source_mode", mode)`
- Read on page load: `localStorage.getItem("geoagent_data_source_mode") || "osdu"`
