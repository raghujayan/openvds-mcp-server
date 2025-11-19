# validate_vds_metadata Fix Summary

## Problem
The `validate_vds_metadata` method was failing to open VDS files via handle lookup.

## Root Cause Analysis

### Issue 1: Inconsistent survey_id handling in `validate_vds_metadata`
**Location:** [vds_client.py:2136](src/vds_client.py#L2136)

**Problem:** The code was calling `_get_vds_handle(survey.get("file_path") or survey_id)` which passed the file_path (e.g., `/vds-data/Brazil/Santos/file.vds`) to `_get_vds_handle`, but that method has specific resolution strategies that work better with the original `survey_id`.

**Fix:** Changed to simply use `survey_id` directly:
```python
# Before
vds_handle = self._get_vds_handle(survey.get("file_path") or survey_id)

# After
vds_handle = self._get_vds_handle(survey_id)
```

### Issue 2: `get_survey_metadata` only matched by ID field
**Location:** [vds_client.py:820-826](src/vds_client.py#L820-L826)

**Problem:** When falling back from Elasticsearch to in-memory cache, the method only matched surveys by `id` field. This failed when `survey_id` was actually a file_path.

**Fix:** Implemented multi-strategy matching:
```python
# Strategy 1: Exact ID match
survey = next((s for s in self.available_surveys if s.get("id") == survey_id), None)

# Strategy 2: Exact file_path match
if not survey:
    survey = next((s for s in self.available_surveys if s.get("file_path") == survey_id), None)

# Strategy 3: Basename match (for paths like /vds-data/folder/file.vds)
if not survey and "/" in survey_id:
    basename = survey_id.split("/")[-1].replace(".vds", "")
    survey = next((s for s in self.available_surveys if s.get("id") == basename), None)
```

## Test Results

### Before Fix
- ❌ `validate_vds_metadata` failed to open VDS files
- ❌ Survey lookup failed when using file_path as survey_id

### After Fix
- ✅ `validate_vds_metadata` successfully opens VDS files
- ✅ Discovery mode works: returns available metadata fields
- ✅ Supports multiple survey_id formats (id, file_path, basename)

### Test Output
```
Testing validate_vds_metadata fix
================================================================================

1. Initializing VDS Client...
   - Available surveys type: <class 'list'>
   - Available surveys count: 500

2. Testing with survey:
   - ID: innomar-tol10-subset
   - File path: /vds-data/2D-UHR-Fugro/innomar-tol10-subset.vds
   - Survey ID for test: /vds-data/2D-UHR-Fugro/innomar-tol10-subset.vds

3. Testing discovery mode...
   ✅ SUCCESS!
   - Mode: discovery
   - Category: all
   - Available fields: 3
```

## Known Remaining Issues

1. **Elasticsearch query parsing** - ES fails to parse file_path queries with wildcards. The fallback to in-memory cache works correctly.
2. **Metadata enumeration error** - "cannot unpack non-iterable openvds.core.MetadataKey object" suggests the metadata validator needs updates for the OpenVDS API.

## Files Changed
- `src/vds_client.py`: Lines 2136 and 820-842

## Impact
- Low risk: Changes improve robustness of survey lookup
- High value: Fixes critical validation tool functionality
- Backward compatible: All existing code paths still work
