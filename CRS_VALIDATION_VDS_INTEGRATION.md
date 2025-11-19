# CRS Validation - VDS Internal Metadata Integration

## Overview

Enhanced CRS (Coordinate Reference System) validation to use **VDS internal metadata as the SOURCE OF TRUTH** instead of relying solely on external metadata sources.

## Problem

You correctly identified that the warning "⚠️ CRS METADATA - CANNOT VALIDATE FROM VDS" was misleading. VDS files **DO** contain CRS metadata internally, and this should be the primary source for validation.

## Solution

### 1. VDS Client Enhancement (src/vds_client.py:2177)

Added `extract_crs_from_vds()` method that extracts CRS metadata from VDS file internal structure:

```python
def extract_crs_from_vds(self, vds_handle) -> Optional[Dict[str, Any]]:
    """
    Extract CRS metadata from VDS file internal structure

    Returns:
        {
            'crs_wkt': str,           # Well-Known Text representation
            'crs_id': int,            # Shell CRS ID
            'crs_units': str,         # Map units (e.g., 'ft', 'm')
            'origin': tuple,          # Survey origin (x, y)
            'inline_spacing': tuple,  # Inline vector
            'crossline_spacing': tuple # Crossline vector
        }
    """
```

**VDS Internal Metadata Keys**:
- `SurveyCoordinateSystem/CRSWkt` - Full WKT string
- `ShellCRS/CRSID` - Shell CRS ID (numeric)
- `ShellCRS/CRSMapUnits` - Units (ft, m, etc.)
- `SurveyCoordinateSystem/Origin` - Survey origin
- `SurveyCoordinateSystem/InlineSpacing` - Grid inline vector
- `SurveyCoordinateSystem/CrosslineSpacing` - Grid crossline vector

### 2. Enhanced Validator Update (src/enhanced_validators.py:85)

Updated `validate_crs_reference()` with 3-tier validation priority:

**PRIORITY 1: VDS Internal Metadata (SOURCE OF TRUTH)**
- Extract EPSG from VDS CRS ID
- Extract EPSG from WKT AUTHORITY tag
- Parse CRS name from WKT
- Validate claimed CRS matches VDS internal CRS
- Return validation with source='vds_internal'

**PRIORITY 2: EPSG Database**
- Validate against known seismic EPSG codes (60+ codes)
- Regions: North Sea, GoM, Brazil, etc.
- Warning: "VDS metadata not available"

**PRIORITY 3: External Survey Metadata**
- Cross-reference with legacy external metadata
- Lowest priority (least reliable)

### 3. Seismic Cop Integration (src/seismic_cop.py:281)

Updated validation signature and Stage 9A:

```python
def validate_response(
    self,
    response_text: str,
    tool_outputs: Optional[Dict[str, Any]] = None,
    survey_metadata: Optional[Dict[str, Any]] = None,
    context: Optional[str] = None,
    vds_crs_metadata: Optional[Dict[str, Any]] = None  # NEW
) -> SeismicCopReport:
```

Stage 9A now:
- Accepts vds_crs_metadata parameter
- Passes it to validate_crs_reference()
- Logs "✅ CRS validated against VDS internal metadata" on success
- Includes source in validation report

## Example Validation Flow

### Before (External Metadata Only):
```
Response: "Survey is in EPSG:32631"
Validation: EPSG:32631 in database? YES ✓
Source: External EPSG database
Warning: Cannot verify from VDS
```

### After (VDS Internal Metadata):
```
Response: "Survey is in EPSG:32631"

1. Extract VDS CRS metadata:
   - CRSWkt: "PROJCS["NAD27_BLM_15N_ftUS"...]"
   - CRSID: 32065
   - Units: ft

2. Validate:
   - Claimed EPSG:32631
   - VDS internal CRSID: 32065
   - Match? NO ❌

Result: REJECTED
Issue: "Claimed EPSG:32631 does NOT match VDS internal CRS ID 32065"
Source: VDS file metadata (CRSWkt)
```

## Integration with MCP Server

**Current State**: Seismic Cop is ready to accept vds_crs_metadata

**Pending**: MCP server needs to:
1. Call `vds_client.extract_crs_from_vds(vds_handle)` for active survey
2. Pass vds_crs_metadata to Seismic Cop validation
3. Run Seismic Cop validation AUTOMATICALLY on all responses
4. Append validation report footer showing which cops were used

## Testing

Test CRS validation with VDS metadata:

```python
# Extract VDS CRS metadata
vds_handle = openvds.open(vds_path)
vds_crs = vds_client.extract_crs_from_vds(vds_handle)

# Validate response
from seismic_cop import SeismicCop
cop = SeismicCop()

report = cop.validate_response(
    response_text="Survey uses EPSG:32631",
    vds_crs_metadata=vds_crs  # Pass VDS internal metadata
)

print(f"CRS Validation: {report.crs_validation}")
# Output: {'source': 'vds_internal', 'is_valid': True/False, ...}
```

## Files Modified

1. **src/vds_client.py**
   - Added `extract_crs_from_vds()` method (lines 2177-2261)

2. **src/enhanced_validators.py**
   - Enhanced `validate_crs_reference()` with vds_crs_metadata parameter
   - 3-tier validation priority (VDS > EPSG DB > External)
   - WKT parsing for EPSG extraction

3. **src/seismic_cop.py**
   - Added vds_crs_metadata parameter to `validate_response()`
   - Updated Stage 9A to use VDS metadata
   - Added success logging for VDS validation

4. **CRS_VALIDATION_VDS_INTEGRATION.md** (this file)
   - Documentation

## Summary

✅ **COMPLETED**: CRS validation now uses VDS internal metadata as SOURCE OF TRUTH

❌ **PENDING**:
- Automatic Seismic Cop validation on all MCP responses
- Validation report footer showing which cops were applied
- MCP server integration to extract and pass VDS CRS metadata

The foundation is complete - now we need to integrate it into the MCP server workflow.
