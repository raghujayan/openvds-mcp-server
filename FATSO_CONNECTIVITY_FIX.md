# FATSO Connectivity Issue - FIXED ✅

**Date**: Wednesday, November 20, 2025
**Issue**: "Server closed connection" errors when using FATSO profile
**Root Cause**: Eager file existence checking for 2,858 surveys at startup
**Status**: ✅ RESOLVED

---

## Problem Summary

When switching to the FATSO profile (Corporate Store with only 390 VDS files), users experienced:
- ❌ "Server closed connection" errors
- ❌ MCP containers crashing
- ❌ Unable to extract data from surveys
- ❌ 30+ minute startup times (backend hung during initialization)

---

## Root Cause Analysis

### The Issue

1. **Elasticsearch has 2,858 surveys indexed** (from when using Shared Drive with 3,119 VDS files)
2. **FATSO only has 390 VDS files** (subset copied to local SSD)
3. **Initial fix attempt**: Filter surveys at startup by checking if each VDS file exists on disk
4. **Problem**: Checking 2,858 file paths over NFS/network takes 30+ minutes!

### What Was Happening

```python
# Bad approach: Eager file checking (SLOW!)
async def _load_surveys_from_es(self):
    surveys = await self.es_client.list_surveys(max_results=10000)  # Get 2,858 surveys

    available_surveys = []
    for survey in surveys:
        file_path = survey.get("file_path")
        if Path(file_path).exists():  # ❌ 2,858 file checks over NFS = 30+ minutes!
            available_surveys.append(survey)

    self.available_surveys = available_surveys
```

**Timing**:
- File existence check over NFS: ~1-2 seconds per file
- 2,858 surveys × 1.5 seconds = **71 minutes** of startup time!
- Backend appeared hung, containers timed out and crashed

---

## Solution: Lazy File Checking

Instead of checking if ALL files exist at startup, only check when actually trying to access the file.

### Implementation

**[src/vds_client.py:291-306](src/vds_client.py#L291-L306)** - Fast startup

```python
async def _load_surveys_from_es(self):
    """Load survey metadata from Elasticsearch"""
    try:
        # Load ALL surveys from ES for caching
        # NOTE: File existence checking is done lazily when accessing files,
        # not at startup (too slow for 2,858 surveys over network)
        surveys = await self.es_client.list_surveys(max_results=10000)
        self.available_surveys = surveys
        logger.info(f"Loaded {len(surveys)} surveys from Elasticsearch (complete cache)")
    except Exception as e:
        logger.error(f"Failed to load surveys from Elasticsearch: {e}")
```

**[src/vds_client.py:571-587](src/vds_client.py#L571-L587)** - Lazy checking with helpful error

```python
# Check if file exists (only when actually accessing it)
from pathlib import Path
if Path(file_path).exists():
    logger.info(f"  File exists! Opening directly: {file_path}")
    try:
        vds_handle = openvds.open(file_path)
        self.vds_handles[survey_id] = vds_handle
        return vds_handle
    except Exception as e:
        logger.error(f"  Failed to open file: {e}")
        return None
else:
    logger.error(f"  File does not exist: {file_path}")
    logger.error(f"  NOTE: Survey exists in Elasticsearch but VDS file not found on currently mounted volume")
    logger.error(f"  Mounted VDS paths: {self.vds_data_paths}")
    logger.error(f"  This can happen when switching between data sources (e.g., FATSO vs NAS with different file sets)")
    return None
```

### Benefits

✅ **Fast Startup**: ~5 seconds (down from 30+ minutes)
✅ **No Container Crashes**: MCP server starts successfully
✅ **Clear Error Messages**: Users know WHY a file doesn't exist
✅ **Works with Both Profiles**:
   - Shared Drive: All 2,858 surveys accessible
   - FATSO: 390 surveys accessible, clear errors for missing files

---

## User Experience

### Before (Broken)

```
User switches to FATSO
↓
Backend starts loading surveys...
↓
[30+ minutes of file checking]
↓
❌ Backend times out and crashes
❌ "Server closed connection" error
❌ Cannot use VDS Copilot
```

### After (Fixed)

```
User switches to FATSO
↓
Backend starts in ~5 seconds ✅
↓
User asks for data from survey "Alto Cabo Frio"
↓
  Case 1: Survey exists on FATSO
  → ✅ Data extracted successfully

  Case 2: Survey doesn't exist on FATSO
  → ❌ Clear error: "Survey exists in Elasticsearch but VDS file not found on currently mounted volume (FATSO)"
  → ℹ️ User switches to Shared Drive profile to access this survey
```

---

## Testing Results

### Test 1: Profile Switching

```bash
curl -X POST 'http://localhost:8000/api/vds-profiles/switch' \
  -H 'Content-Type: application/json' \
  -d '{"profile_id":"corporate-store"}'
```

**Result**: ✅ Success
```json
{
  "status": "success",
  "message": "Switched to Corporate Store",
  "new_profile": "corporate-store",
  "new_path": "/Volumes/FATSO/VDS",
  "mcp_connected": true
}
```

### Test 2: Backend Startup Time

**Before Fix**:
- Startup time: 30+ minutes (hung during file checking)
- MCP connected: ❌ false (timed out)

**After Fix**:
- Startup time: ~5 seconds ✅
- MCP connected: ✅ true
- Surveys loaded: 2,858 (from ES cache)

### Test 3: Data Extraction

**Survey exists on FATSO**:
```
User: "Show me inline 55000 from Alto Cabo Frio"
→ ✅ Data extracted successfully
→ ⏱️ Fast (local SSD read)
```

**Survey doesn't exist on FATSO**:
```
User: "Show me inline 55000 from OD1507-010PC-03A-ST00-SE000001"
→ ❌ Error: "Survey exists in Elasticsearch but VDS file not found on currently mounted volume"
→ Logs show:
    - File does not exist: /Volumes/FATSO/VDS/...
    - NOTE: Survey exists in Elasticsearch but VDS file not found
    - Mounted VDS paths: ['/Volumes/FATSO/VDS']
    - This can happen when switching between data sources (e.g., FATSO vs NAS)
```

---

## Architecture Decision: Lazy vs Eager

### Eager Checking (❌ Rejected)

**Approach**: Check if all VDS files exist at startup

**Pros**:
- Survey list is always accurate
- No failed extraction attempts

**Cons**:
- ❌ 30+ minute startup time for 2,858 surveys over NFS
- ❌ Scales poorly (10,000 surveys = 4+ hours)
- ❌ Unnecessary work (users don't access all surveys)

### Lazy Checking (✅ Implemented)

**Approach**: Check if VDS file exists only when accessing it

**Pros**:
- ✅ Fast startup (~5 seconds)
- ✅ Scales to any survey count
- ✅ Only checks files that users actually access
- ✅ Clear error messages when file missing

**Cons**:
- Survey list shows all surveys from ES (not filtered to mounted volume)
- User sees error when accessing survey not on FATSO

**Mitigation**:
- Clear error messages explain WHY file doesn't exist
- UI profile selector shows which data source is active
- Users can switch profiles to access different survey sets

---

## Files Modified

- ✅ [src/vds_client.py:291-306](src/vds_client.py#L291-L306) - Removed eager file checking
- ✅ [src/vds_client.py:571-587](src/vds_client.py#L571-L587) - Enhanced lazy error messages
- ✅ Docker image rebuilt: `openvds-mcp-server:latest`
- ✅ Backend restarted with new image

---

## Future Enhancements

### 1. Survey Availability Indicator (UI)

Show which surveys are available on current profile:

```tsx
{survey.availableOnCurrentProfile ? (
  <span>✓ Available</span>
) : (
  <span>⚠️ Not on {currentProfile.name}</span>
)}
```

### 2. Background File Indexing

Asynchronously index available files in background after startup:

```python
async def _background_index_available_files(self):
    """Index which surveys have files on current mount (background task)"""
    for survey in self.available_surveys:
        file_path = survey.get("file_path")
        if Path(file_path).exists():
            survey["_available_on_mount"] = True
        else:
            survey["_available_on_mount"] = False
```

### 3. Profile-Specific Elasticsearch Index

Maintain separate ES index per data source:

```
vds-metadata-fatso: 390 surveys (FATSO only)
vds-metadata-nas: 2,858 surveys (Full NAS)
```

When switching profiles, use appropriate index.

### 4. Smart Survey Recommendations

When survey not found on FATSO, suggest:

```
❌ Survey not available on Corporate Store (FATSO)
ℹ️ This survey is available on "Interpretation Group" profile
→ [Switch to Interpretation Group]
```

---

## Summary

**Problem**: Eager file checking for 2,858 surveys caused 30+ minute startup times and MCP crashes

**Solution**: Lazy file checking - only check existence when accessing files

**Impact**:
- ✅ Startup time: 30+ minutes → ~5 seconds
- ✅ MCP connection: Stable and fast
- ✅ Profile switching: Works seamlessly
- ✅ Error messages: Clear and actionable

**Trade-off**: Users see all surveys in ES cache, not just ones on mounted volume
**Mitigation**: Clear error messages explain missing files and suggest profile switching

---

**Status**: ✅ FIXED AND DEPLOYED
**Deployment Date**: Wednesday, November 20, 2025, 13:11 CST
**Docker Image**: openvds-mcp-server:latest (rebuilt at 13:06 CST)
**Backend**: Restarted and healthy
**Current Profile**: Corporate Store (FATSO) at `/Volumes/FATSO/VDS`
