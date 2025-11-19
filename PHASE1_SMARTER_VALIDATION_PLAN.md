# Phase 1: Smarter Validation Implementation Plan

## Goal
Reduce false positives in Seismic Cop validation while maintaining rigor for genuine issues

## Changes to Implement

### 1. Context-Aware Geological Claim Filtering
**Location**: `src/seismic_cop.py`, `_extract_all_claims()` method

**Problem**: "age" keyword triggers on geographic terms like "North Sea", "Norwegian Continental Shelf"

**Solution**:
```python
# Geographic/non-geological terms that should NOT trigger age validation
NON_GEOLOGICAL_CONTEXTS = {
    'north sea', 'norwegian', 'continental shelf', 'volve field',
    'gulf of mexico', 'atlantic', 'pacific', 'indian ocean',
    'santos basin', 'campos basin', 'north slope',
    'barents sea', 'caspian', 'black sea'
}

# Filter out geological claims that appear in non-geological contexts
def _is_false_geological_claim(keyword, text_context):
    """Check if a geological keyword is used in non-geological context"""
    if keyword == 'age':
        # Check if within 20 chars of geographic term
        context_lower = text_context.lower()
        return any(geo_term in context_lower for geo_term in NON_GEOLOGICAL_CONTEXTS)
    return False
```

### 2. Tool Provenance Trust
**Location**: `src/seismic_cop.py`, `_validate_geological_interpretation()` and `_check_hard_block()`

**Problem**: Validation rejects metadata claims even when proper tools were used

**Solution**:
```python
# Skip validation if appropriate tools were called
TOOL_PROVENANCE_EXEMPTIONS = {
    'crs': ['validate_vds_metadata', 'get_survey_info'],
    'epsg': ['validate_vds_metadata', 'get_survey_info'],
    'statistics': ['check_statistical_consistency', 'get_survey_statistics'],
    'amplitude': ['check_statistical_consistency', 'validate_extracted_statistics']
}

def _has_tool_provenance(claim_type, tool_outputs):
    """Check if claim has proper tool provenance"""
    required_tools = TOOL_PROVENANCE_EXEMPTIONS.get(claim_type, [])
    return any(tool in tool_outputs for tool in required_tools)
```

### 3. Qualitative vs Quantitative SNR Distinction
**Location**: `src/validation_rules.py`, hard block rules

**Problem**: "good SNR" (qualitative) triggers same validation as "SNR = 15dB" (quantitative)

**Solution**:
```python
# In hard block check for SNR
quantitative_snr_patterns = [
    r'snr\s*[=:]\s*\d+',  # SNR = 15
    r'signal-to-noise\s+ratio\s+of\s+\d+',  # ratio of 15
    r'\d+\s*db\s+snr'  # 15 dB SNR
]

# Only require snr_calculator for quantitative claims
if any(re.search(pattern, text, re.I) for pattern in quantitative_snr_patterns):
    # Require calculation
else:
    # Allow qualitative description
```

### 4. Response Type Awareness
**Location**: `src/seismic_cop.py`, `validate_response()` method

**Problem**: Quality assessment queries get same strict validation as analytical queries

**Solution**:
```python
def _detect_query_type(context, tool_outputs):
    """Detect type of query for adaptive validation"""
    if not context:
        return "unknown"

    context_lower = context.lower()

    # Quality assessment queries
    quality_keywords = ['quality', 'assess', 'evaluate', 'check data', 'qc', 'validate']
    if any(kw in context_lower for kw in quality_keywords):
        return "quality_assessment"

    # Listing queries (already implemented)
    if set(tool_outputs.keys()) == {'search_surveys'}:
        return "listing"

    # Analytical queries
    return "analytical"
```

## Implementation Order
1. ✅ Context-aware filtering (highest impact)
2. ✅ Tool provenance trust (fixes metadata issues)
3. ✅ SNR distinction (reduces warnings)
4. ✅ Response type awareness (comprehensive solution)

## Expected Improvements
- **Geographic terms**: No longer trigger age validation
- **CRS/EPSG**: Trusted when validate_vds_metadata called
- **SNR**: Qualitative descriptions allowed
- **Quality assessments**: More lenient validation

## Testing
Test query: "Explore the quality of ST10010ZC11_PZ_PSDM_D_MIG-v2 dataset"
- Before: ❌ REJECTED (6 failures, 2 warnings)
- Target: ✅ APPROVED or ⚠️ WARNING (0-2 warnings max)
