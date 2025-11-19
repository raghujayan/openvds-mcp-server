# Seismic Cop Agent - Implementation Plan
## "No Computation = No Claims" - Anti-Hallucination Architecture

**Created**: 2025-11-14
**Principle**: Every numerical claim must be backed by actual computation
**Goal**: Eliminate hallucinations in seismic interpretation through rule-based validation

---

## Overview

The Seismic Cop is a **meta-agent** that enforces domain-specific G&G (Geology & Geophysics) rules from `SEISMIC_COP.md` by ensuring all claims are backed by computational agents. It acts as a gatekeeper between the LLM and user responses.

```
┌─────────────────────────────────────────────────────────────────┐
│                     USER QUESTION                                │
│  "What's the quality of inline 55000 in the Volve survey?"      │
└─────────────────────────────────────────────────────────────────┘
                            ▼
                ┌───────────────────────┐
                │ LLM (Claude)          │
                │ Generates response    │
                └───────────────────────┘
                            ▼
         ┌──────────────────────────────────────┐
         │ SEISMIC COP AGENT                    │
         │ "The Truth Enforcer"                 │
         │                                      │
         │ • Scans response for claims          │
         │ • Validates against rules            │
         │ • Blocks hallucinations              │
         │ • Requires computations for claims   │
         └──────────────────────────────────────┘
                            │
              ┌─────────────┴─────────────┐
              ▼                           ▼
         PASS (validated)            FAIL (blocked)
              │                           │
              ▼                           ▼
    ┌────────────────┐         ┌──────────────────┐
    │ Return to user │         │ Force computation │
    │ with provenance│         │ or reject claim   │
    └────────────────┘         └──────────────────┘
```

---

## Architecture

### 3-Layer System

#### Layer 1: Seismic Cop (Validation Engine)
**File**: `src/seismic_cop.py`
**Purpose**: Rule-based claim validator and enforcement
**Pattern**: Pre-flight validation before response delivery

```python
class SeismicCop:
    """
    Meta-agent that validates all seismic interpretation claims
    before they reach the user.

    Enforces: "No Computation = No Claims"
    """

    def validate_response(self, llm_response: str, tool_history: list) -> ValidationResult:
        """
        Validate LLM response against G&G domain rules.

        Returns:
            - PASS: Response is validated, safe to deliver
            - SOFT_FAIL: Response needs hedging language
            - HARD_FAIL: Response contains hallucinations, must recompute
        """
        pass
```

**Validation Categories** (from `SEISMIC_COP.md`):
1. Visual observations (ALLOWED)
2. Geological interpretations (REQUIRE PROVENANCE)
3. Quantitative claims (REQUIRE COMPUTATION)
4. Data quality assessments (REQUIRE COMPUTATION)
5. Spatial coordinates (REQUIRE VALIDATION)
6. Comparative statements (REQUIRE EVIDENCE)
7. Statistical consistency (AUTOMATIC CHECKS)
8. Uncertainty language requirements
9. Reservoir/prospect claims (HIGH SCRUTINY)

#### Layer 2: Computational Agents (Truth Generators)
**Purpose**: Perform actual computations on VDS data
**Pattern**: Implement algorithms from HeadwavePlatform in Python

**Required Agents** (from `SEISMIC_QC_AGENT_DESIGN.md`):

1. **Data Integrity Agent** (`src/data_integrity_agent.py`)
   - `validate_extracted_statistics()` - Verify claimed statistics
   - `verify_spatial_coordinates()` - Validate coordinates
   - `check_statistical_consistency()` - Ensure math is correct

2. **Quality Assessment Agent** (`src/quality_assessment_agent.py`)
   - `compute_snr()` - Signal-to-noise ratio
   - `analyze_frequency_content()` - FFT-based frequency analysis
   - `analyze_amplitude_consistency()` - Detect amplitude jumps
   - `analyze_reflector_continuity()` - Semblance/coherence analysis
   - `detect_acquisition_footprint()` - 2D FFT pattern detection
   - `detect_data_gaps()` - Missing data detection
   - `comprehensive_qc_analysis()` - Full QC suite

3. **Amplitude Statistics Agent** (`src/amplitude_stats_agent.py`)
   - `compute_amplitude_statistics()` - Min/max/mean/RMS/percentiles
   - Pattern: HeadwavePlatform's `rmsamplitudevolume` filter

4. **Frequency Spectrum Agent** (`src/frequency_spectrum_agent.py`)
   - `compute_frequency_spectrum()` - FFT-based spectral analysis
   - `compute_dominant_frequency()` - Peak frequency
   - `compute_bandwidth()` - Frequency range
   - Pattern: HeadwavePlatform's `AmplitudePhaseSpectrum` filter

5. **Coherence/Semblance Agent** (`src/coherence_agent.py`)
   - `compute_coherence()` - Multi-trace coherence
   - `compute_semblance()` - Reflector continuity
   - Pattern: HeadwavePlatform's `coherence` and `semblance` filters

6. **Resolution Calculator Agent** (`src/resolution_agent.py`)
   - `estimate_vertical_resolution()` - λ/4 calculation
   - `estimate_horizontal_resolution()` - Fresnel zone

#### Layer 3: Rule Enforcement (Domain Knowledge)
**File**: `src/validation_rules.py`
**Purpose**: Codify G&G domain rules from `SEISMIC_COP.md`

```python
HARD_BLOCKS = {
    'formation_names_without_wells': {
        'rule': 'RULE_CATEGORY_2',
        'keywords': ['formation', 'group', 'member'],
        'required_tools': ['well_tie_agent', 'formation_tops_database'],
        'action': 'REJECT',
        'message': 'Formation names require well tie data'
    },
    'amplitude_values_without_computation': {
        'rule': 'RULE_CATEGORY_3',
        'pattern': r'\d+\.?\d*\s*(unitless|amplitude)',
        'required_tools': ['amplitude_stats_agent'],
        'action': 'REJECT',
        'message': 'Amplitude values must be computed, not estimated'
    },
    'snr_claims_without_calculation': {
        'rule': 'RULE_CATEGORY_3',
        'keywords': ['snr', 'signal-to-noise', 'noise level'],
        'required_tools': ['quality_assessment_agent.compute_snr'],
        'action': 'REJECT',
        'message': 'SNR claims require actual computation'
    },
    # ... all rules from SEISMIC_COP.md
}

SOFT_WARNINGS = {
    'geological_interpretation_without_hedging': {
        'rule': 'RULE_CATEGORY_8',
        'keywords': ['depositional', 'environment', 'facies'],
        'required_phrases': ['may indicate', 'suggests', 'consistent with'],
        'action': 'WARN',
        'message': 'Geological interpretations require hedging language'
    },
    # ... all soft rules
}
```

---

## Implementation Roadmap

### Phase 1: Core Seismic Cop Engine (Week 1-2)

#### Week 1: Foundation
**Goal**: Build the validation engine that can scan and categorize claims

**Tasks**:
- [ ] Create `src/seismic_cop.py` with claim extraction
- [ ] Implement rule parser for `SEISMIC_COP.md`
- [ ] Build claim categorization (visual vs quantitative vs geological)
- [ ] Create validation workflow (scan → categorize → validate → enforce)
- [ ] Add provenance tracking (which tool produced which claim)

**Deliverable**: Seismic Cop can scan responses and identify violations

**Test Cases**:
```python
# Test 1: Amplitude claim without tool
response = "The maximum amplitude is 2500"
tool_history = []  # No tools called
result = cop.validate(response, tool_history)
assert result.status == "HARD_FAIL"
assert "amplitude_stats_agent required" in result.message

# Test 2: Amplitude claim with tool
response = "The maximum amplitude is 2487.3 (unitless)"
tool_history = [{"tool": "amplitude_stats_agent", "result": {"max": 2487.3}}]
result = cop.validate(response, tool_history)
assert result.status == "PASS"

# Test 3: Geological interpretation without hedging
response = "This is a turbidite channel"
tool_history = []
result = cop.validate(response, tool_history)
assert result.status == "SOFT_FAIL"
assert "requires hedging" in result.message
```

#### Week 2: Rule Implementation
**Goal**: Implement all 9 rule categories from `SEISMIC_COP.md`

**Tasks**:
- [ ] Implement hard block rules (Categories 1-3)
- [ ] Implement soft warning rules (Categories 4-6)
- [ ] Implement statistical consistency checks (Category 7)
- [ ] Implement uncertainty language requirements (Category 8)
- [ ] Implement high-scrutiny reservoir rules (Category 9)
- [ ] Add unit enforcement (all numbers must have units)

**Deliverable**: Complete rule enforcement for all categories

---

### Phase 2: Data Integrity Agent (Week 3)

**Goal**: Build the "Truth Guardian" that validates extracted values

**Tasks**:
- [ ] Implement `validate_extracted_statistics()`
  - Extract data from VDS
  - Compute actual statistics (numpy)
  - Compare claimed vs actual
  - Return pass/fail with corrections

- [ ] Implement `verify_spatial_coordinates()`
  - Get survey metadata
  - Check inline/crossline/sample bounds
  - Return validity status

- [ ] Implement `check_statistical_consistency()`
  - Validate min ≤ mean ≤ max
  - Validate percentile ordering
  - Validate RMS calculation
  - Catch impossible values

**Deliverable**: Data Integrity Agent prevents all numerical hallucinations

**Integration**: Add to MCP server as tools

**Reference**: `SEISMIC_QC_AGENT_DESIGN.md` lines 32-359

---

### Phase 3: Amplitude Statistics Agent (Week 4)

**Goal**: Compute amplitude statistics for any VDS section

**Tasks**:
- [ ] Create `src/amplitude_stats_agent.py`
- [ ] Implement `compute_amplitude_statistics(survey_id, section_type, section_number, sample_range)`
  - Extract data using existing `vds_client.py`
  - Compute: min, max, mean, median, std, RMS
  - Compute percentiles: P10, P25, P50, P75, P90
  - Return with units: "(unitless)"

- [ ] Add provenance tracking
  - Record extraction time
  - Record data hash for reproducibility
  - Record computation method

**Pattern**: Based on HeadwavePlatform's `rmsamplitudevolume` filter

**Reference**: `/Users/raghu/code/headwaveplatform/source/plugins/filter/rmsamplitudevolume`

**Deliverable**: Agent that computes amplitude statistics with full provenance

---

### Phase 4: Frequency Spectrum Agent (Week 5)

**Goal**: Analyze frequency content using FFT

**Tasks**:
- [ ] Create `src/frequency_spectrum_agent.py`
- [ ] Implement `compute_frequency_spectrum(survey_id, section_type, section_number)`
  - Extract data
  - Compute FFT using `np.fft.rfft`
  - Compute power spectrum
  - Identify dominant frequency
  - Compute bandwidth (90% energy range)
  - Return with units: "Hz"

- [ ] Implement `estimate_vertical_resolution(dominant_freq, velocity)`
  - Resolution = (velocity / frequency) / 4
  - Return with units: "m" or "ft"

**Pattern**: Based on HeadwavePlatform's `AmplitudePhaseSpectrum` filter

**Reference**: `/Users/raghu/code/headwaveplatform/source/plugins/filter/AmplitudePhaseSpectrum`

**Deliverable**: FFT-based frequency analysis agent

---

### Phase 5: Quality Assessment Agent (Week 6-7)

**Goal**: Comprehensive QC analysis suite

#### Week 6: Signal Quality Metrics

**Tasks**:
- [ ] Implement `compute_snr(data)`
  - RMS-based SNR calculation
  - Noise estimation from trace differences
  - Return in dB with quality grade

- [ ] Implement `analyze_amplitude_consistency(data)`
  - Compute per-trace RMS
  - Detect amplitude jumps (>3σ)
  - Detect dead traces (<10% median)
  - Detect hot traces (>mean + 3σ)
  - Return with quality grade

- [ ] Integrate frequency analysis from Phase 4

#### Week 7: Spatial & Artifact Analysis

**Tasks**:
- [ ] Implement `analyze_reflector_continuity(data)` - semblance analysis
  - Multi-trace coherence
  - Continuity score (0-100)
  - Discontinuity detection
  - Pattern: HeadwavePlatform's `semblance` filter

- [ ] Implement `detect_acquisition_footprint(data)` - 2D FFT
  - Detect regular patterns
  - Wavenumber domain analysis
  - Footprint severity rating

- [ ] Implement `detect_data_gaps(data)`
  - NaN/inf detection
  - Dead trace identification
  - Completeness percentage

- [ ] Implement `comprehensive_qc_analysis()` - orchestrator
  - Runs all QC metrics
  - Computes overall quality score (0-100)
  - Generates recommendations
  - Returns full QC report

**Deliverable**: Full QC suite matching expert-level assessment

**Reference**: `SEISMIC_QC_AGENT_DESIGN.md` lines 363-963

---

### Phase 6: Integration & MCP Tools (Week 8)

**Goal**: Expose all agents as MCP tools and integrate with Seismic Cop

**Tasks**:
- [ ] Add all agent tools to `src/openvds_mcp_server.py`
  - Data Integrity tools (3 tools)
  - Amplitude Statistics tool
  - Frequency Spectrum tools (2 tools)
  - Quality Assessment tools (7 tools)
  - Total: ~13 new MCP tools

- [ ] Integrate Seismic Cop as response interceptor
  - Hook into agent response pipeline
  - Scan all responses before delivery
  - Block or warn on violations
  - Force tool calls for missing computations

- [ ] Add provenance to all tool responses
  ```python
  {
      "value": 2487.3,
      "unit": "unitless",
      "provenance": {
          "tool": "amplitude_stats_agent",
          "survey_id": "0282_BM_S_FASE2_3D_Sepia_Crop_IAI_FS_tol1",
          "section": "inline 55000",
          "timestamp": "2025-11-14T10:30:00Z",
          "data_hash": "sha256:abc123...",
          "computation": "numpy.max(data)",
          "reproducible": True
      }
  }
  ```

**Deliverable**: Complete MCP integration with Seismic Cop enforcement

---

## Computational Patterns from HeadwavePlatform

### Pattern 1: RMS Amplitude Calculation
**Reference**: `HorizonRMS.cpp`

```cpp
// HeadwavePlatform pattern (C++)
for(int iTrace = 0; iTrace < nTraces; iTrace++)
{
    float sumSquares = 0.0f;
    int count = 0;

    for(int iSample = startSample; iSample < endSample; iSample++)
    {
        float value = data[iSample];
        sumSquares += value * value;
        count++;
    }

    float rms = sqrt(sumSquares / count);
    output[iTrace] = rms;
}
```

**Python Implementation**:
```python
# Our implementation
def compute_rms(data: np.ndarray, axis: int = 0) -> float:
    """
    Compute RMS amplitude
    Pattern from HeadwavePlatform/HorizonRMS.cpp
    """
    return float(np.sqrt(np.mean(data**2, axis=axis)))
```

### Pattern 2: Semblance Calculation
**Reference**: HeadwavePlatform's `semblance` filter

```python
def compute_semblance(data: np.ndarray, window_size: int = 5) -> np.ndarray:
    """
    Multi-trace coherence using semblance
    Pattern from HeadwavePlatform/semblance filter

    Semblance = (stack energy) / (sum of trace energies)
    """
    n_samples, n_traces = data.shape
    semblance_map = np.zeros(n_traces - window_size + 1)

    for i in range(window_size//2, n_traces - window_size//2):
        window = data[:, i-window_size//2:i+window_size//2+1]

        # Stack energy
        stack = np.sum(window, axis=1)
        stack_energy = np.sum(stack**2)

        # Sum of trace energies
        trace_energies = np.sum(np.sum(window**2, axis=0))

        # Semblance
        semblance = stack_energy / (window_size * trace_energies) if trace_energies > 0 else 0
        semblance_map[i] = semblance

    return semblance_map
```

### Pattern 3: FFT Spectrum Analysis
**Reference**: HeadwavePlatform's `AmplitudePhaseSpectrum` filter

```python
def compute_power_spectrum(data: np.ndarray, sample_rate: float) -> dict:
    """
    Frequency analysis using FFT
    Pattern from HeadwavePlatform/AmplitudePhaseSpectrum
    """
    # Compute FFT
    fft = np.fft.rfft(data, axis=0)
    power_spectrum = np.abs(fft)**2

    # Average across traces
    avg_power = np.mean(power_spectrum, axis=1)

    # Frequency axis
    freqs = np.fft.rfftfreq(data.shape[0], 1/sample_rate)

    # Dominant frequency
    dominant_idx = np.argmax(avg_power)
    dominant_freq = freqs[dominant_idx]

    return {
        "frequencies_hz": freqs,
        "power_spectrum": avg_power,
        "dominant_frequency_hz": float(dominant_freq)
    }
```

---

## Testing Strategy

### Unit Tests (Per Agent)
```python
# tests/test_amplitude_stats_agent.py
def test_amplitude_statistics_synthetic_data():
    """Test on synthetic data with known statistics"""
    # Create synthetic data with known stats
    data = np.random.normal(loc=100, scale=20, size=(1000, 100))

    result = compute_amplitude_statistics(data)

    # Known statistics (approximate)
    assert 95 <= result['mean'] <= 105  # μ = 100
    assert 18 <= result['std'] <= 22     # σ = 20
    assert result['min'] < result['mean'] < result['max']

def test_amplitude_statistics_provenance():
    """Test provenance tracking"""
    result = compute_amplitude_statistics_from_vds(
        survey_id="test_survey",
        section_type="inline",
        section_number=1000
    )

    assert 'provenance' in result
    assert result['provenance']['tool'] == 'amplitude_stats_agent'
    assert result['provenance']['reproducible'] == True
```

### Integration Tests (With Seismic Cop)
```python
# tests/test_seismic_cop_integration.py
def test_cop_blocks_amplitude_without_computation():
    """Seismic Cop blocks amplitude claims without tools"""
    response = "The maximum amplitude is 2500"
    tool_history = []

    cop = SeismicCop()
    result = cop.validate(response, tool_history)

    assert result.status == "HARD_FAIL"
    assert "amplitude_stats_agent" in result.required_tools
    assert result.violation_category == "RULE_CATEGORY_3"

def test_cop_allows_amplitude_with_computation():
    """Seismic Cop allows amplitude with tool provenance"""
    response = "The maximum amplitude is 2487.3 (unitless)"
    tool_history = [{
        "tool": "amplitude_stats_agent",
        "result": {"max": 2487.3, "unit": "unitless"}
    }]

    cop = SeismicCop()
    result = cop.validate(response, tool_history)

    assert result.status == "PASS"
```

### End-to-End Tests (Full Workflow)
```python
# tests/test_e2e_seismic_cop.py
def test_full_workflow_with_cop():
    """Test complete workflow: query → agent → cop → response"""
    user_query = "What's the quality of inline 55000?"

    # 1. Agent generates response (with tools)
    agent = SeismicAgent()
    response, tool_history = agent.answer(user_query)

    # 2. Seismic Cop validates
    cop = SeismicCop()
    validation = cop.validate(response, tool_history)

    # 3. Verify validation passed
    assert validation.status == "PASS"

    # 4. Verify response has provenance
    assert "Based on QC analysis" in response
    assert "SNR:" in response or "quality_assessment_agent" in tool_history
```

---

## Success Metrics

### Data Integrity Agent
- [ ] 100% of numerical claims validated against actual data
- [ ] 0% hallucinated statistics
- [ ] All extractions have provenance
- [ ] Statistical consistency checks pass on all valid data

### Quality Assessment Agent
- [ ] QC metrics match expert assessment >90% correlation
- [ ] Quality grades align with expert grades (r > 0.8)
- [ ] Recommendations are actionable (user survey >4/5)
- [ ] False positive rate <5%

### Seismic Cop Enforcement
- [ ] Blocks 100% of quantitative claims without computation
- [ ] Detects 95%+ of geological interpretations without hedging
- [ ] Enforces unit requirements on all numerical values
- [ ] Zero false negatives (never blocks valid claims)

---

## File Structure

```
openvds-mcp-server/
├── src/
│   ├── seismic_cop.py                 # Main validation engine
│   ├── validation_rules.py            # Rule definitions from SEISMIC_COP.md
│   ├── data_integrity_agent.py        # Truth Guardian
│   ├── quality_assessment_agent.py    # QC Analyst
│   ├── amplitude_stats_agent.py       # Amplitude computations
│   ├── frequency_spectrum_agent.py    # FFT analysis
│   ├── coherence_agent.py             # Coherence/semblance
│   ├── resolution_agent.py            # Resolution calculations
│   └── openvds_mcp_server.py          # MCP integration (updated)
├── tests/
│   ├── test_seismic_cop.py
│   ├── test_data_integrity.py
│   ├── test_quality_assessment.py
│   ├── test_amplitude_stats.py
│   ├── test_frequency_spectrum.py
│   └── test_integration.py
├── docs/
│   ├── SEISMIC_COP.md                 # Rules (existing)
│   ├── SEISMIC_QC_AGENT_DESIGN.md     # QC design (existing)
│   └── SEISMIC_COP_IMPLEMENTATION_PLAN.md  # This document
└── examples/
    ├── validated_response_example.json
    ├── blocked_response_example.json
    └── soft_warning_example.json
```

---

## Example: End-to-End Flow

### User Query
```
"What's the quality of inline 55000 in the Volve survey?"
```

### Agent Workflow

**Step 1**: LLM routes to QC tools
```python
# Agent calls comprehensive_qc_analysis
tool_result = comprehensive_qc_analysis(
    survey_id="ST0202R08_PS_PSDM_RAW_PP_TIME",
    section_type="inline",
    section_number=55000
)
```

**Step 2**: QC Agent computes metrics
```python
{
    "overall_quality": {"score": 72, "grade": "Good"},
    "signal_quality": {
        "snr": {"snr_db": 18.5, "quality_grade": "Fair"},
        "frequency_content": {"dominant_frequency_hz": 35, "bandwidth_hz": 45},
        "amplitude_consistency": {"quality_grade": "Good", "amplitude_jumps": {"count": 3}}
    },
    "spatial_continuity": {
        "reflector_continuity": {"mean_semblance": 0.72, "quality_grade": "Good"}
    },
    "completeness": {
        "data_completeness_percent": 99.2
    },
    "recommendations": [
        {"issue": "Moderate SNR", "recommendation": "Consider noise attenuation"}
    ],
    "provenance": {
        "tool": "comprehensive_qc_analysis",
        "timestamp": "2025-11-14T10:30:00Z",
        "survey_id": "ST0202R08_PS_PSDM_RAW_PP_TIME",
        "section": "inline 55000"
    }
}
```

**Step 3**: LLM generates response
```
"I've completed a comprehensive QC analysis of inline 55000 from the Volve survey.

**Overall Quality**: Good (score: 72/100)

**Signal Quality**:
- SNR: 18.5 dB (Fair quality)
- Dominant frequency: 35 Hz with 45 Hz bandwidth (Good)
- Amplitude consistency: Good with only 3 minor jumps detected

**Spatial Continuity**:
- Mean semblance: 0.72 (Good continuity)

**Data Completeness**: 99.2% complete

**Recommendation**: The main limitation is moderate signal-to-noise ratio.
Consider reprocessing with stronger noise attenuation if higher clarity is needed."
```

**Step 4**: Seismic Cop validates response
```python
cop = SeismicCop()
validation = cop.validate(response, tool_history=[tool_result])

# Validation checks:
✅ SNR value (18.5 dB) - has tool provenance from comprehensive_qc_analysis
✅ Frequency value (35 Hz) - has tool provenance
✅ Quality grades - computed by tool
✅ Recommendation - from tool output
✅ No formation names without wells
✅ No lithology claims without data
✅ All numbers have units (dB, Hz, %)
✅ Geological interpretation uses hedging ("if needed")

Result: PASS
```

**Step 5**: Response delivered to user
```
Response approved by Seismic Cop ✅
Provenance: comprehensive_qc_analysis
Computation verified: All metrics computed from actual VDS data
```

---

## Next Steps

1. **Review this plan** - Ensure alignment with your vision
2. **Approve Phase 1** - Start with Seismic Cop core engine
3. **Define priority** - Which computational agent is most critical?
4. **Set timeline** - Adjust weekly plan to your schedule

**Recommendation**: Start with Data Integrity Agent (simplest, highest impact on hallucination prevention)

---

## References

- `SEISMIC_COP.md` - Comprehensive G&G validation rules
- `SEISMIC_QC_AGENT_DESIGN.md` - QC agent algorithms and design
- HeadwavePlatform: `/Users/raghu/code/headwaveplatform/source/plugins/filter/`
  - `rmsamplitudevolume` - RMS computation pattern
  - `AmplitudePhaseSpectrum` - FFT analysis pattern
  - `semblance` - Continuity analysis pattern
  - `coherence` - Coherency pattern
  - `instantaneousquality` - Quality metrics pattern

---

**Status**: Ready for implementation
**Principle**: No Computation = No Claims
**Goal**: Zero hallucinations in seismic interpretation
