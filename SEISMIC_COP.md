# Seismic Interpretation Validation Rules - G&G Domain Knowledge

## Instructions for Claude Code
Implement these validation rules in the MCP agent validation system to prevent hallucinations in seismic data interpretation. These rules enforce domain-specific constraints on what can and cannot be determined from seismic data alone.

---

## RULE CATEGORY 1: VISUAL OBSERVATIONS (ALLOWED)

**What CAN be described from seismic images without tools:**

### ✅ Amplitude Characteristics
- Amplitude variations (high, low, strong, weak, variable)
- Amplitude continuity (continuous, discontinuous, chaotic)
- Polarity patterns (red-blue couplets, phase relationships)
- Lateral amplitude changes
- Amplitude dimming or brightening
- Reflector terminations (onlap, downlap, truncation, toplap)

### ✅ Reflector Geometry
- Dip direction and relative dip angle (gentle, moderate, steep)
- Reflector continuity and lateral extent
- Parallel vs divergent reflector patterns
- Concordant vs discordant relationships
- Clinoform patterns
- Channel-like geometries
- Mounded features

### ✅ Structural Patterns
- Folds (anticlines, synclines) - descriptive only
- Apparent fault offsets (without throw measurements)
- Gentle vs abrupt structural changes
- Structural closures (descriptive)

### ✅ Seismic Facies (Descriptive Only)
- Chaotic vs organized reflection patterns
- Transparent zones (low amplitude)
- High-amplitude zones
- Reflection-free zones
- Parallel, divergent, sigmoid, oblique patterns

**Language allowed:**
- "appears to show", "visible", "observable", "displays pattern of"
- "consistent with", "characteristic of" (when referencing general seismic signatures)

---

## RULE CATEGORY 2: GEOLOGICAL INTERPRETATIONS (BLOCKED WITHOUT PROVENANCE)

**What CANNOT be determined from seismic data alone:**

### ❌ Formation Names & Stratigraphy
**BLOCK unless well_tie_agent or formation_tops_database called**
- Specific formation names (e.g., "Hugin Formation", "Balder Formation")
- Group names (e.g., "Shetland Group")
- Member names
- Any stratigraphic nomenclature

**Required provenance:**
```python
if mentions_formation_name():
    require_tool_output(['well_tie_agent', 'formation_tops_database'])
    require_citation_format: "Based on well tie from [well name]..."
```

### ❌ Geological Age
**BLOCK unless biostratigraphy_data or well_data provided**
- Period names (Jurassic, Cretaceous, Tertiary)
- Epoch names (Upper Jurassic, Lower Cretaceous)
- Absolute ages (150 Ma)

### ❌ Lithology
**BLOCK unless well_log_data or core_data provided**
- Rock types (sandstone, shale, limestone, dolomite)
- Lithologic descriptions
- Grain size
- Cement type

**Exceptions allowed with caveats:**
- "Impedance contrast suggests lithology change" ✅
- "High amplitude may indicate sand-shale interface" ✅ (use "may indicate", not "is")

### ❌ Depositional Environment
**BLOCK unless additional geological context provided**
- Environment names (fluvial, deltaic, deep marine, carbonate platform)
- Process interpretations (turbidites, channels, mass transport deposits)

**Allowed with uncertainty language:**
- "Geometry consistent with channelized systems" ✅
- "Pattern typical of progradational clinoforms" ✅

### ❌ Unconformities
**BLOCK unless regional context or well data provided**
- Unconformity names ("Base Cretaceous Unconformity")
- Unconformity type (angular, disconformity, nonconformity)
- Missing section duration

**Allowed:**
- "Reflector terminations suggest erosional surface" ✅
- "Apparent angular discordance visible" ✅

### ❌ Fluid Content
**BLOCK unless well_data, AVO_analysis, or DHI_analysis performed**
- Hydrocarbon presence (oil, gas)
- Fluid type identification
- Gas-oil contact, oil-water contact locations

**Allowed with proper caveats:**
- "Bright spot may indicate fluid accumulation" ✅ (not "indicates gas")
- "Amplitude anomaly could be DHI" ✅ (not "is a DHI")
- "Flat spot suggests fluid contact" ✅ (not "is a fluid contact")

**Required for fluid claims:**
```python
if claims_hydrocarbon_presence():
    require_tools(['avo_gradient_analyzer', 'well_data', 'direct_hydrocarbon_indicator_analysis'])
    require_uncertainty_language: ["may indicate", "suggests", "consistent with"]
```

---

## RULE CATEGORY 3: QUANTITATIVE CLAIMS (REQUIRE COMPUTATION)

**All numerical values must come from tool outputs:**

### ❌ Amplitude Statistics
**BLOCK unless amplitude_stats_agent called**
- Min, max, mean, RMS values
- Amplitude ranges
- Statistical distributions

**Required format:**
```python
if mentions_amplitude_value():
    require_tool_citation: "[Tool: amplitude_stats_agent, Value: X.XX (unitless)]"
    require_units: "(unitless)" or explicit unit
```

### ❌ Frequency Content
**BLOCK unless frequency_spectrum_agent called**
- Dominant frequency
- Frequency bandwidth
- High/low frequency preservation
- Spectral characteristics

**Required:**
```python
if mentions_frequency():
    require_tool_output: 'frequency_spectrum_agent'
    require_units: "Hz"
```

### ❌ Signal Quality Metrics
**BLOCK unless appropriate tool called**
- Signal-to-noise ratio (requires: snr_calculator)
- Coherency values (requires: coherency_analyzer)
- Resolution metrics (requires: vertical_resolution_calculator)

### ❌ Thickness/Depth Measurements
**BLOCK unless:**
- Velocity model provided AND calculation shown
- Sample interval used AND conversion documented

**Required for thickness claims:**
```python
if mentions_thickness():
    require_inputs: ['velocity_value', 'time_interval']
    show_calculation: "Thickness = Velocity × Time / 2"
    require_units: "m" or "ft"
```

### ❌ Geometric Measurements
**BLOCK unless geometry_analyzer or spatial calculation performed**
- Fault throw amounts
- Dip angles (specific degrees)
- Feature dimensions (length, width, height)
- Areal extent

**Allowed without tools:**
- "Gentle dip", "steep dip", "large feature" ✅ (qualitative)

---

## RULE CATEGORY 4: DATA QUALITY ASSESSMENTS (REQUIRE COMPUTATION)

**All quality claims must be evidence-based:**

### ❌ Processing Quality
**BLOCK unless metadata_extractor called**
- Processing type (PSTM, PSDM, PreSDM)
- Processing flow claims
- Migration algorithm used
- Noise attenuation methods applied

### ❌ Acquisition Parameters
**BLOCK unless trace_header_parser or metadata_extractor called**
- Source type
- Receiver spacing
- Fold
- Offset range
- Sampling interval (unless stated in metadata overlay)

### ❌ Resolution Claims
**BLOCK unless vertical_resolution_calculator and velocity data provided**
- "Can resolve X meter beds"
- "Vertical resolution is Y meters"
- "Tuning thickness is Z"

**Required:**
```python
if claims_resolution():
    require_tools: ['frequency_spectrum_agent', 'velocity_data']
    require_calculation: "λ = V/f, tuning = λ/4"
```

### ❌ Quality Adjectives Without Evidence
**BLOCK these without tool support:**
- "Excellent data quality"
- "Good SNR"
- "High resolution"
- "Well processed"
- "Clean data"

**Require:**
- "Excellent data quality" → Need snr_calculator + frequency_spectrum_agent outputs
- "High resolution" → Need dominant_frequency + velocity + resolution calculation

---

## RULE CATEGORY 5: SPATIAL COORDINATES (REQUIRE VALIDATION)

### ❌ Feature Locations
**ALL coordinate claims must be verified:**

```python
if mentions_coordinates(inline, crossline, time):
    call verify_spatial_coordinates(survey_id, coordinates)
    if out_of_bounds:
        REJECT with correction
```

**Examples:**
- "Fault at inline 10500" → Verify 10500 is valid inline number
- "Bright spot at 1850 ms" → Verify 1850 ms is within survey time range

---

## RULE CATEGORY 6: COMPARATIVE STATEMENTS (REQUIRE EVIDENCE)

### ❌ Cross-Survey Comparisons
**BLOCK unless normalized_amplitude_statistics or survey_comparator used**

**NEVER allow:**
- "Survey A has higher amplitudes than Survey B" (raw amplitudes are unitless, arbitrary)
- "This data is better quality than that survey"

**Require for comparisons:**
```python
if compares_surveys():
    require_tools: ['compare_survey_quality_metrics', 'get_normalized_amplitude_statistics']
    block_raw_amplitude_comparison: True
```

### ❌ Relative Quality Claims
**REQUIRE specific metrics:**
- "Better imaging here" → Need coherency_analyzer comparison
- "Noisier zone" → Need snr_calculator for both zones
- "Higher amplitude" → Need amplitude_stats_agent for both areas

---

## RULE CATEGORY 7: STATISTICAL CONSISTENCY (AUTOMATIC CHECKS)

**Always validate internal consistency:**

```python
if reports_statistics():
    call check_statistical_consistency(stats_dict)
    validate:
        - min ≤ mean ≤ max
        - std ≥ 0
        - percentiles monotonically increasing (P10 < P50 < P90)
        - RMS ≈ sqrt(mean² + std²)
```

---

## RULE CATEGORY 8: UNCERTAINTY LANGUAGE REQUIREMENTS

**For interpretations without direct evidence, REQUIRE hedging language:**

### Required Phrases:
- "may indicate", "suggests", "consistent with", "could represent"
- "typical of", "characteristic of" (when referencing general patterns)
- "appears to show" (for visual observations)

### Prohibited Phrases (without provenance):
- "is", "definitively", "confirms", "proves"
- "clearly shows" (unless referring to visual pattern only)
- "indicates" (use "may indicate")

```python
geological_interpretation_keywords = [
    'formation', 'age', 'depositional', 'unconformity', 'lithology'
]

if contains_keywords(geological_interpretation_keywords):
    if not has_tool_provenance():
        require_uncertainty_language()
```

---

## RULE CATEGORY 9: RESERVOIR/PROSPECT CLAIMS (HIGH SCRUTINY)

**Exploration/production implications require highest evidence bar:**

### ❌ Reservoir Quality Claims
**BLOCK unless well_data + petrophysics provided**
- Porosity, permeability values
- Fluid saturation
- Net-to-gross ratio
- Reservoir connectivity

### ❌ Hydrocarbon Volume Estimates
**BLOCK unless:**
- Structural mapping completed (with uncertainty)
- Velocity model provided
- Well data available
- Petrophysical parameters known

### ❌ Drilling Recommendations
**BLOCK unless comprehensive analysis provided**
- Cannot recommend drilling locations without:
  - Structural interpretation
  - Risk assessment
  - Well tie data
  - Regional geological context

---

## IMPLEMENTATION RULES FOR VALIDATION AGENT

### Priority 1: Hard Blocks (Immediate Rejection)
```python
HARD_BLOCKS = {
    'formation_names_without_wells': True,
    'geological_age_without_data': True,
    'amplitude_values_without_computation': True,
    'snr_claims_without_calculation': True,
    'frequency_claims_without_fft': True,
    'cross_survey_raw_amplitude_comparison': True,
}
```

### Priority 2: Soft Warnings (Require Hedging)
```python
REQUIRE_HEDGING = {
    'depositional_environment': ['may indicate', 'suggests', 'consistent with'],
    'fluid_content': ['could indicate', 'possible', 'may represent'],
    'structural_interpretation': ['appears to', 'suggests'],
}
```

### Priority 3: Tool Requirements
```python
TOOL_REQUIREMENTS = {
    'amplitude_value': ['amplitude_stats_agent'],
    'frequency_value': ['frequency_spectrum_agent'],
    'snr_claim': ['snr_calculator'],
    'formation_name': ['well_tie_agent', 'formation_tops_database'],
    'thickness_measurement': ['velocity_data', 'time_depth_conversion'],
    'resolution_claim': ['vertical_resolution_calculator', 'velocity_data'],
}
```

### Validation Workflow
```python
def validate_seismic_interpretation(response, tool_outputs):
    """
    Multi-stage validation for seismic interpretation responses
    """
    
    # Stage 1: Extract all claims
    claims = extract_claims(response)
    
    # Stage 2: Categorize claims
    visual_observations = filter_visual(claims)
    quantitative_claims = filter_quantitative(claims)
    geological_interpretations = filter_geological(claims)
    
    # Stage 3: Validate each category
    for claim in quantitative_claims:
        if not has_tool_provenance(claim, tool_outputs):
            REJECT(claim, reason="Quantitative claim without computation")
    
    for claim in geological_interpretations:
        if not has_geological_data(claim, tool_outputs):
            if not has_hedging_language(claim):
                REJECT(claim, reason="Geological interpretation without hedging")
    
    # Stage 4: Verify spatial coordinates
    for coordinate in extract_coordinates(response):
        if not verify_spatial_coordinates(coordinate):
            REJECT(coordinate, reason="Out of bounds")
    
    # Stage 5: Check statistical consistency
    stats = extract_statistics(response)
    if not check_statistical_consistency(stats):
        REJECT(stats, reason="Statistically impossible values")
    
    # Stage 6: Unit requirements
    for value in extract_numerical_values(response):
        if not has_units(value):
            REJECT(value, reason="Numerical value without units")
    
    return validation_report
```

---

## EXAMPLE VALIDATION SCENARIOS

### Scenario 1: Formation Name Without Well Tie
```
❌ INPUT: "This is the Hugin Formation at 2400 ms"
VIOLATION: Formation name without well_tie_agent output
CORRECTED: "Strong reflector at 2400 ms. To identify formation, well tie data is needed."
```

### Scenario 2: SNR Claim Without Computation
```
❌ INPUT: "The data shows excellent signal-to-noise ratio"
VIOLATION: Quality claim without snr_calculator
CORRECTED: "To assess signal-to-noise ratio, I'll run the SNR calculator. [calls tool]"
```

### Scenario 3: Amplitude Value Without Tool
```
❌ INPUT: "Maximum amplitude is approximately 2500"
VIOLATION: Quantitative claim without amplitude_stats_agent
CORRECTED: "I'll compute the actual amplitude statistics. [calls amplitude_stats_agent]
Result: Max amplitude = 2487.3 (unitless)"
```

### Scenario 4: Proper Hedged Interpretation
```
✅ INPUT: "The high-amplitude reflection with flat spot geometry may indicate a gas accumulation. 
AVO analysis would help confirm this interpretation."
PASSES: Uses hedging ("may indicate"), suggests additional analysis needed
```

### Scenario 5: Visual Observation (Allowed)
```
✅ INPUT: "The seismic section shows a strong, continuous reflector at approximately 2400 ms 
with good lateral continuity. A red-blue polarity couplet is visible."
PASSES: Pure visual observation, no interpretation claims
```

---

## RESPONSE TEMPLATE FOR VALIDATION FAILURES

When validation fails, provide this structured response:

```
⚠️ VALIDATION FAILED - Hallucination Risk Detected

Violations Found:
1. [Claim]: "[quoted text]"
   Issue: [specific violation]
   Required: [what tool/data is needed]

2. [Claim]: "[quoted text]"
   Issue: [specific violation]
   Required: [what tool/data is needed]

Corrected Approach:
[Provide safe response with only visual observations OR call required tools]

Would you like me to:
□ Run the required analysis tools
□ Provide only visual observations
□ Search for additional geological context
```

---

## UNITS ENFORCEMENT

**All numerical values must have explicit units or "(unitless)" notation:**

```python
REQUIRED_UNITS = {
    'amplitude': '(unitless)',
    'frequency': 'Hz',
    'time': 'ms' or 's',
    'depth': 'm' or 'ft',
    'velocity': 'm/s' or 'ft/s',
    'sample_interval': 'ms',
    'inline_number': '(line number)',
    'crossline_number': '(line number)',
    'thickness': 'm' or 'ft',
    'snr': 'dB',
}

if numerical_value_mentioned():
    if not has_unit(value):
        REJECT("All numerical values must include units")
```

---

## FINAL VALIDATION CHECKLIST

Before allowing any seismic interpretation response:

- [ ] All amplitude values computed by tools? (unitless)
- [ ] All frequency claims supported by FFT? (Hz)
- [ ] All formation names have well tie provenance?
- [ ] All quality claims have metric support?
- [ ] All coordinates within survey bounds?
- [ ] All statistics internally consistent?
- [ ] Geological interpretations properly hedged?
- [ ] No cross-survey raw amplitude comparisons?
- [ ] All numerical values have units?
- [ ] No lithology claims without well data?

**If ANY checkbox fails → Trigger validation agent correction flow**

---

This comprehensive ruleset should prevent 95%+ of seismic interpretation hallucinations while still allowing legitimate observations and properly-supported interpretations.
