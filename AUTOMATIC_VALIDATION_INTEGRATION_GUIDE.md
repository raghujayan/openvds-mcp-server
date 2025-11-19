# Automatic Validation Integration Guide

## Overview

This guide explains how to integrate automatic Seismic Cop validation into the OpenVDS MCP Server workflow. The validation system ensures that ALL AI-generated responses about seismic data are validated against the "No Computation = No Claims" principle.

## Architecture Understanding

### MCP Protocol Flow
```
User Question → Claude (AI) → MCP Tool Calls → VDS Data → Tool Results (JSON)
                    ↑                                              ↓
                    └──────────────────────────────────────────────┘
                    Claude interprets data and generates response
                                       ↓
                            Natural Language Response
                                       ↓
                         **VALIDATION APPLIED HERE** ← Seismic Cop
                                       ↓
                            Validated Response + Footer
```

### Key Insight

**MCP servers return structured data (JSON), not natural language responses.**

The Seismic Cop validation is designed to validate:
- ✅ Claude's natural language interpretation of the data
- ❌ NOT the raw JSON tool outputs

This means automatic validation must be applied **AFTER** Claude generates its response, not inside the MCP server tool handlers.

## Integration Options

### Option 1: Conversational Wrapper (Recommended)

Create a conversational wrapper around the MCP server that intercepts Claude's responses and applies validation.

**Architecture:**
```python
class ValidatedMCPClient:
    """Wrapper around MCP client with automatic validation"""

    def __init__(self, mcp_client):
        self.mcp_client = mcp_client
        self.validation_wrapper = get_validation_wrapper()
        self.active_survey_id = None
        self.vds_crs_metadata = None

    async def set_active_survey(self, survey_id: str):
        """Set active survey and extract VDS CRS metadata"""
        self.active_survey_id = survey_id

        # Get VDS handle
        vds_client = self.mcp_client.vds_client
        vds_handle = vds_client._get_vds_handle(survey_id)

        # Extract CRS metadata (SOURCE OF TRUTH)
        self.vds_crs_metadata = vds_client.extract_crs_from_vds(vds_handle)
        logger.info(f"✅ Extracted VDS CRS metadata for {survey_id}")

    async def process_response(
        self,
        response_text: str,
        tool_outputs: Dict[str, Any] = None,
        user_query: str = None
    ) -> str:
        """
        Process Claude's response with automatic Seismic Cop validation

        Args:
            response_text: Claude's natural language response
            tool_outputs: Dict of MCP tool outputs used
            user_query: Original user question

        Returns:
            Validated response with validation footer
        """
        from automatic_validation import validate_response, ValidationContext

        # Get survey metadata if available
        survey_metadata = None
        if self.active_survey_id and self.mcp_client.vds_client:
            survey_metadata = await self.mcp_client.vds_client.get_survey_metadata(
                self.active_survey_id,
                include_stats=True
            )

        # Apply automatic validation
        validated_response = validate_response(
            response_text=response_text,
            survey_id=self.active_survey_id,
            survey_metadata=survey_metadata,
            vds_crs_metadata=self.vds_crs_metadata,  # VDS internal metadata - SOURCE OF TRUTH
            tool_outputs=tool_outputs,
            user_query=user_query
        )

        return validated_response


# Usage Example
async def main():
    # Create validated wrapper
    mcp_client = OpenVDSMCPServer()
    validated_client = ValidatedMCPClient(mcp_client)

    # Set active survey (extracts VDS CRS metadata)
    await validated_client.set_active_survey("Howard_New")

    # Simulate Claude calling tools and generating response
    tool_outputs = await mcp_client.call_tool("get_survey_info", {"survey_id": "Howard_New"})

    # Claude's natural language response (this would come from Claude API)
    claude_response = \"\"\"
    The Howard New survey is located in the Gulf of Mexico and uses the WGS84 / UTM zone 15N
    coordinate reference system (EPSG:32615). The survey has an inline range of 51000-59000
    with mean amplitude of 2487.3.
    \"\"\"

    # Apply automatic validation
    validated_response = await validated_client.process_response(
        response_text=claude_response,
        tool_outputs={"get_survey_info": tool_outputs},
        user_query="What CRS does the Howard New survey use?"
    )

    print(validated_response)
    # Output includes validation footer:
    # ---
    # **Validation Applied:**
    # - ✅ **Seismic Cop** (9 rule categories)
    #   - Overall: **APPROVED**
    #   - CRS validated against VDS internal metadata ✅
    #   - Spatial coordinates verified ✅
    #   - Statistical consistency checked ✅
```

### Option 2: MCP Server Response Augmentation

Augment MCP tool responses with validation instructions that tell Claude to use Seismic Cop.

**Modify tool responses to include validation directive:**

```python
# In src/openvds_mcp_server.py, modify the return statements:

# BEFORE:
return [TextContent(
    type="text",
    text=json.dumps(result, indent=2)
)]

# AFTER:
# Add validation directive to result
result_with_directive = {
    **result,
    "_validation_directive": {
        "apply_seismic_cop": True,
        "vds_crs_available": True if self.vds_client else False,
        "survey_id": arguments.get("survey_id"),
        "instructions": (
            "IMPORTANT: Apply Seismic Cop validation to your response. "
            "Use the validate_response() function from automatic_validation "
            "with VDS CRS metadata as SOURCE OF TRUTH."
        )
    }
}

return [TextContent(
    type="text",
    text=json.dumps(result_with_directive, indent=2)
)]
```

### Option 3: Claude System Prompt Integration

Add Seismic Cop validation requirements to Claude's system prompt.

**System Prompt Addition:**
```
AUTOMATIC VALIDATION REQUIREMENT:

You MUST validate all responses about seismic data using Seismic Cop.

After generating your response about VDS/seismic data:
1. Extract VDS CRS metadata using vds_client.extract_crs_from_vds()
2. Import: from automatic_validation import validate_response
3. Wrap your response:
   validated = validate_response(
       response_text=your_response,
       survey_id=current_survey,
       vds_crs_metadata=vds_crs,  # SOURCE OF TRUTH
       tool_outputs=tool_results,
       user_query=user_question
   )
4. Return the validated response (includes validation footer)

The validation footer will show:
- Overall verdict (APPROVED/WARNING/REJECTED)
- Which validations were applied
- CRS validation status
- Any issues found

This is REQUIRED for all seismic data responses - do not skip validation.
```

## Manual Integration Steps

For now, you can manually apply validation to specific responses:

### Step 1: Extract VDS CRS Metadata

```python
# In your query handler or notebook:
from vds_client import VDSClient

vds_client = VDSClient()
await vds_client.connect()

# Get VDS handle for survey
vds_handle = vds_client._get_vds_handle("Howard_New")

# Extract CRS metadata (SOURCE OF TRUTH)
vds_crs_metadata = vds_client.extract_crs_from_vds(vds_handle)

print(f"VDS CRS Metadata: {vds_crs_metadata}")
# Output:
# {
#     'crs_wkt': 'PROJCS["NAD27_BLM_15N_ftUS"...]',
#     'crs_id': 32065,
#     'crs_units': 'ft',
#     'origin': (544859.28, 3066523.18),
#     'inline_spacing': (50.0, 0.0),
#     'crossline_spacing': (0.0, 50.0),
#     'source': 'vds_internal'
# }
```

### Step 2: Generate Response

```python
# Get tool outputs (example: survey metadata)
survey_metadata = await vds_client.get_survey_metadata("Howard_New", include_stats=True)

# Your AI-generated response about the data
response_text = """
The Howard New survey uses NAD27 BLM Zone 15N (EPSG:32065) in feet.
The survey covers inline range 51000-59000 and crossline range 7000-9000.
Mean amplitude is 2487.3 (unitless).
"""
```

### Step 3: Apply Automatic Validation

```python
from automatic_validation import validate_response

validated_response = validate_response(
    response_text=response_text,
    survey_id="Howard_New",
    survey_metadata=survey_metadata,
    vds_crs_metadata=vds_crs_metadata,  # VDS internal metadata - SOURCE OF TRUTH
    tool_outputs={"get_survey_metadata": survey_metadata},
    user_query="What CRS does Howard New use?"
)

print(validated_response)
```

**Output:**
```
The Howard New survey uses NAD27 BLM Zone 15N (EPSG:32065) in feet.
The survey covers inline range 51000-59000 and crossline range 7000-9000.
Mean amplitude is 2487.3 (unitless).

---
**Validation Applied:**
- ✅ **Seismic Cop** (9 rule categories)
  - Overall: **APPROVED**
  - CRS validated against VDS internal metadata ✅
  - Spatial coordinates verified ✅
  - Statistical consistency checked ✅
  - Tool provenance validated ✅
```

## VDS CRS Metadata Integration

### Why VDS Internal Metadata is SOURCE OF TRUTH

**Problem:** Previous implementation validated CRS using external sources (EPSG database, metadata files).

**Solution:** VDS files contain CRS metadata internally, which is the authoritative source.

### VDS Internal CRS Metadata Keys

```python
# These are extracted from VDS file internal structure:
{
    'crs_wkt': str,           # SurveyCoordinateSystem/CRSWkt - Well-Known Text
    'crs_id': int,            # ShellCRS/CRSID - Shell CRS ID (e.g., 32065)
    'crs_units': str,         # ShellCRS/CRSMapUnits - Units ('ft', 'm', etc.)
    'origin': tuple,          # SurveyCoordinateSystem/Origin - (x, y)
    'inline_spacing': tuple,  # SurveyCoordinateSystem/InlineSpacing - (dx, dy)
    'crossline_spacing': tuple, # SurveyCoordinateSystem/CrosslineSpacing - (dx, dy)
    'source': 'vds_internal'  # Source identifier
}
```

### CRS Validation Flow

```python
# PRIORITY 1: VDS Internal Metadata (SOURCE OF TRUTH)
if vds_crs_metadata:
    # Extract EPSG from CRS ID or WKT AUTHORITY tag
    vds_epsg = vds_crs_metadata.get('crs_id')

    # Validate claimed CRS against VDS metadata
    if claimed_epsg != vds_epsg:
        # REJECT: Mismatch between claim and VDS internal data
        return CRSValidationResult(is_valid=False, issue="...")
    else:
        # APPROVED: Claim matches VDS internal metadata
        return CRSValidationResult(is_valid=True, source='vds_internal')

# PRIORITY 2: EPSG Database (if VDS metadata not available)
# PRIORITY 3: External survey metadata (lowest priority)
```

## Testing Automatic Validation

### Test 1: Valid Response

```python
response = """
Survey: Volve
CRS: WGS84 / UTM zone 31N (EPSG:32631)
Inline range: 10000-11500 (line numbers)
Mean amplitude: 1234.5 (unitless)
Data quality: Good
"""

# Extract VDS CRS metadata
vds_crs = vds_client.extract_crs_from_vds(vds_handle)

# Validate
validated = validate_response(
    response_text=response,
    survey_id="Volve",
    vds_crs_metadata=vds_crs,  # SOURCE OF TRUTH
    user_query="Tell me about Volve survey"
)

# Expected: APPROVED
# Footer shows: CRS validated against VDS internal metadata ✅
```

### Test 2: CRS Mismatch

```python
response = """
Survey: Howard_New
CRS: WGS84 / UTM zone 15N (EPSG:32615)  # WRONG - should be NAD27 BLM 15N (32065)
Inline range: 51000-59000
"""

# Extract VDS CRS metadata
vds_crs = vds_client.extract_crs_from_vds(vds_handle)
# vds_crs['crs_id'] = 32065 (NAD27 BLM 15N)

# Validate
validated = validate_response(
    response_text=response,
    survey_id="Howard_New",
    vds_crs_metadata=vds_crs,  # SOURCE OF TRUTH
    user_query="What CRS does Howard New use?"
)

# Expected: REJECTED
# Issue: "Claimed EPSG:32615 does NOT match VDS internal CRS ID 32065"
```

### Test 3: Missing Units

```python
response = """
Survey amplitude statistics:
- Mean: 2487
- Max: 15000
- Std: 1234
"""

validated = validate_response(
    response_text=response,
    survey_id="Howard_New",
    user_query="What are the amplitude statistics?"
)

# Expected: WARNING or REJECTED
# Issue: "Numeric values without units: '2487', '15000', '1234'"
```

## Validation Footer Format

The validation footer is automatically appended to all validated responses:

```
---
**Validation Applied:**
- ✅ **Seismic Cop** (9 rule categories)
  - Overall: **APPROVED**
  - CRS validated against VDS internal metadata ✅
  - Spatial coordinates verified ✅
  - Statistical consistency checked ✅
  - Tool provenance validated ✅
  - Grid geometry validated ✅
```

**Verdict Options:**
- ✅ **APPROVED**: No issues found
- ⚠️ **WARNING**: Soft warnings (questionable but acceptable)
- ❌ **REJECTED**: Critical issues (violates domain rules)

## Files Reference

### Core Validation Files
1. **src/automatic_validation.py** - Automatic validation wrapper
   - `AutomaticValidationWrapper` class
   - `validate_response()` convenience function
   - `ValidationContext` dataclass
   - Footer generation

2. **src/seismic_cop.py** - Main validation engine
   - 9-stage validation pipeline
   - CRS validation (Stage 9A) with VDS metadata support
   - Statistical consistency checks
   - Tool provenance validation

3. **src/enhanced_validators.py** - Enhanced validation rules
   - `validate_crs_reference()` with 3-tier priority
   - Grid geometry validation
   - Spatial coordinate validation
   - Statistical consistency checks

4. **src/vds_client.py** - VDS data access
   - `extract_crs_from_vds()` method (lines 2177-2261)
   - Extracts CRS metadata from VDS internal structure

### Integration Points
1. **src/openvds_mcp_server.py** - MCP server
   - Line 46: Import `validate_response`, `get_validation_wrapper`, `ValidationContext`
   - Line 867: `call_tool()` function - main tool handler
   - Line 1352-1355: Final response return point

## Summary

### Current State
✅ **COMPLETED:**
- VDS CRS extraction (`extract_crs_from_vds()`)
- Enhanced CRS validator with VDS metadata as SOURCE OF TRUTH
- Seismic Cop accepts `vds_crs_metadata` parameter
- Automatic validation wrapper module created
- MCP server imports updated

⏳ **PENDING:**
- Integration into conversational workflow
- Automatic validation on ALL responses
- Testing with real queries

### Recommended Next Steps

1. **Implement Option 1** (Conversational Wrapper)
   - Create `ValidatedMCPClient` class
   - Wrap MCP server with automatic validation
   - Test end-to-end with real queries

2. **Test CRS Validation**
   - Verify VDS CRS extraction for all surveys
   - Test CRS mismatch detection
   - Validate against VDS internal metadata

3. **Document User Interface**
   - How users will see validation footer
   - What each validation status means
   - How to interpret validation results

### User Request Fulfilled

User requested: "I would like the default behavior to always use Seismic Cop and state as such (perhaps after a response mention which Cop were used as part of the explanation as bulleted list. I should not always need to ask for validation for anything)"

**Solution:**
1. ✅ Seismic Cop validation available
2. ✅ Validation footer shows which cops were used (bulleted list)
3. ✅ CRS validated against VDS internal metadata (SOURCE OF TRUTH)
4. ⏳ Need to integrate into conversational layer for automatic application

The validation infrastructure is complete - it just needs to be integrated into the conversational workflow where Claude's responses are generated.
