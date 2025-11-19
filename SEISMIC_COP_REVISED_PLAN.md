# Seismic Cop - REVISED Implementation Plan (Leverage + Enhance)
## "No Computation = No Claims" - Building on Existing Foundation

**Created**: 2025-11-14
**Revision**: Based on existing agent inventory analysis
**Strategy**: Leverage existing agents, enhance what's partial, add what's missing

---

## Executive Summary

After analyzing the existing codebase, we found **you already have substantial infrastructure**:
- 17 MCP tools operational
- SeismicAgentManager (autonomous extraction agent)
- DataIntegrityAgent (partial validation)
- Bulk Operation Router
- Domain Warning System (primitive validation)

**Revised Strategy**: Instead of building from scratch (8 weeks), we **leverage and enhance** existing code (4 weeks).

---

## Current Agent Inventory

### Existing Agents (KEEP)

#### 1. SeismicAgentManager (`src/agent_manager.py`)
**Status**: ✅ Production-ready, keep as-is
**Purpose**: Autonomous bulk extraction agent
**Capabilities**:
- Natural language instruction parsing
- Multi-task extraction planning
- Autonomous session management
- Pattern handling ("every 100th inline", "crosslines skipping 5")
**LOC**: ~600 lines

**Integration**: Use for bulk operations, don't duplicate functionality

#### 2. DataIntegrityAgent (`src/data_integrity.py`)
**Status**: 🔧 ~70% complete, needs enhancement
**Purpose**: Truth Guardian - validates numerical claims
**Existing Methods**:
- ✅ `validate_statistics()` - Compare claimed vs actual stats
- ✅ `_compute_statistics()` - Min/max/mean/median/std/RMS/percentiles
- ✅ `_validate_value()` - Tolerance-based validation

**Missing Methods** (to add):
- ❌ `verify_spatial_coordinates()` - Bounds checking
- ❌ `check_statistical_consistency()` - Mathematical relationship validation

**LOC**: ~300 lines (will add ~150 more)

#### 3. Bulk Operation Router (`src/bulk_operation_router.py`)
**Status**: ✅ Production-ready, keep as-is
**Purpose**: Automatically route bulk operations to agent
**Integration**: Already works with SeismicAgentManager

#### 4. Domain Warning System (`src/domain_warnings.py`)
**Status**: 🔧 Primitive, upgrade to full Seismic Cop
**Purpose**: Scan responses for G&G domain issues
**Current**: Basic warning detection
**Upgrade To**: Full Seismic Cop validation engine with 9 rule categories

---

## What We're Building

### Phase 1: Enhance Existing (Week 1)

#### 1.1 Enhance DataIntegrityAgent
**File**: `src/data_integrity.py`
**Add these methods**:

```python
def verify_spatial_coordinates(
    self,
    survey_metadata: Dict,
    claimed_location: Dict[str, int]
) -> Dict[str, Any]:
    """
    Verify spatial coordinates are within survey bounds.

    Args:
        survey_metadata: Survey bounds from VDS metadata
        claimed_location: {"inline": 55000, "crossline": 8250, "sample": 6200}

    Returns:
        Validation with bounds and validity
    """
    validations = {}

    for coord_type in ['inline', 'crossline', 'sample']:
        if coord_type in claimed_location:
            claimed = claimed_location[coord_type]
            range_key = f"{coord_type}_range"

            if range_key in survey_metadata:
                min_val, max_val = survey_metadata[range_key]
                valid = min_val <= claimed <= max_val

                validations[coord_type] = {
                    "claimed": claimed,
                    "survey_range": [min_val, max_val],
                    "valid": valid,
                    "issue": None if valid else f"Out of bounds [{min_val}, {max_val}]"
                }

    all_valid = all(v['valid'] for v in validations.values())

    return {
        "validations": validations,
        "verdict": "VALID" if all_valid else "OUT_OF_BOUNDS",
        "recommendation": None if all_valid else "Verify coordinates or check for transcription error"
    }


def check_statistical_consistency(
    self,
    statistics: Dict[str, float]
) -> Dict[str, Any]:
    """
    Check if reported statistics are internally consistent.

    Validates mathematical relationships:
    - min ≤ mean ≤ max
    - p25 ≤ p50 ≤ p75
    - percentiles monotonically increasing
    - RMS ≈ sqrt(mean² + std²)

    Args:
        statistics: Dict of statistical values

    Returns:
        Consistency check results with pass/fail for each rule
    """
    checks = []

    # Rule 1: min ≤ mean ≤ max
    if all(k in statistics for k in ['min', 'mean', 'max']):
        if not (statistics['min'] <= statistics['mean'] <= statistics['max']):
            checks.append({
                "rule": "min ≤ mean ≤ max",
                "passed": False,
                "issue": f"Mean {statistics['mean']} outside bounds [{statistics['min']}, {statistics['max']}]"
            })
        else:
            checks.append({"rule": "min ≤ mean ≤ max", "passed": True})

    # Rule 2: Percentiles monotonically increasing
    percentile_keys = ['p10', 'p25', 'p50', 'p75', 'p90']
    if all(k in statistics for k in percentile_keys):
        percentile_values = [statistics[k] for k in percentile_keys]
        if percentile_values != sorted(percentile_values):
            checks.append({
                "rule": "Percentiles monotonically increasing",
                "passed": False,
                "issue": "Percentile order violation"
            })
        else:
            checks.append({"rule": "Percentiles monotonically increasing", "passed": True})

    # Rule 3: Median between p25 and p75
    if all(k in statistics for k in ['p25', 'median', 'p75']):
        if not (statistics['p25'] <= statistics['median'] <= statistics['p75']):
            checks.append({
                "rule": "p25 ≤ median ≤ p75",
                "passed": False,
                "issue": "Median outside interquartile range"
            })
        else:
            checks.append({"rule": "p25 ≤ median ≤ p75", "passed": True})

    # Rule 4: RMS relationship (for seismic data)
    if all(k in statistics for k in ['mean', 'std', 'rms']):
        expected_rms = np.sqrt(statistics['mean']**2 + statistics['std']**2)
        error = abs(statistics['rms'] - expected_rms) / expected_rms
        if error > 0.1:  # 10% tolerance
            checks.append({
                "rule": "RMS ≈ sqrt(mean² + std²)",
                "passed": False,
                "issue": f"RMS inconsistent (expected {expected_rms:.2f}, got {statistics['rms']:.2f})"
            })
        else:
            checks.append({"rule": "RMS ≈ sqrt(mean² + std²)", "passed": True})

    all_consistent = all(c['passed'] for c in checks)

    return {
        "all_consistent": all_consistent,
        "checks": checks,
        "verdict": "CONSISTENT" if all_consistent else "INCONSISTENT"
    }
```

**Effort**: 2-3 days
**Testing**: Unit tests for both methods with synthetic data

#### 1.2 Upgrade Domain Warnings to Seismic Cop
**File**: Rename `src/domain_warnings.py` → `src/seismic_cop.py`
**Purpose**: Full validation engine with 9 rule categories from `SEISMIC_COP.md`

**New Architecture**:
```python
class SeismicCop:
    """
    Meta-agent that validates all seismic interpretation claims
    before they reach the user.

    Enforces: "No Computation = No Claims"
    """

    def __init__(self):
        self.rules = load_validation_rules()  # From SEISMIC_COP.md
        self.integrity_agent = get_integrity_agent()
        logger.info("Seismic Cop initialized with validation rules")

    def validate_response(
        self,
        llm_response: str,
        tool_history: List[Dict]
    ) -> ValidationResult:
        """
        Validate LLM response against G&G domain rules.

        Returns:
            - PASS: Response is validated, safe to deliver
            - SOFT_FAIL: Response needs hedging language
            - HARD_FAIL: Response contains hallucinations, must recompute
        """
        # Stage 1: Extract all claims from response
        claims = self._extract_claims(llm_response)

        # Stage 2: Categorize claims
        visual_obs = self._filter_visual_observations(claims)
        quantitative = self._filter_quantitative_claims(claims)
        geological = self._filter_geological_interpretations(claims)

        # Stage 3: Validate each category
        violations = []

        # Check quantitative claims have tool provenance
        for claim in quantitative:
            if not self._has_tool_provenance(claim, tool_history):
                violations.append({
                    "claim": claim,
                    "rule": "RULE_CATEGORY_3",
                    "severity": "HARD",
                    "message": "Quantitative claim without computation",
                    "required_tools": self._get_required_tools(claim)
                })

        # Check geological interpretations have hedging
        for claim in geological:
            if not self._has_geological_data(claim, tool_history):
                if not self._has_hedging_language(claim):
                    violations.append({
                        "claim": claim,
                        "rule": "RULE_CATEGORY_8",
                        "severity": "SOFT",
                        "message": "Geological interpretation without hedging",
                        "suggested_phrases": ["may indicate", "suggests", "consistent with"]
                    })

        # Stage 4: Verify spatial coordinates
        coords = self._extract_coordinates(llm_response)
        for coord in coords:
            # Call DataIntegrityAgent.verify_spatial_coordinates()
            pass

        # Stage 5: Check statistical consistency
        stats = self._extract_statistics(llm_response)
        if stats:
            # Call DataIntegrityAgent.check_statistical_consistency()
            pass

        # Stage 6: Unit enforcement
        for value in self._extract_numerical_values(llm_response):
            if not self._has_units(value):
                violations.append({
                    "value": value,
                    "rule": "UNITS_REQUIREMENT",
                    "severity": "HARD",
                    "message": "Numerical value without units"
                })

        # Return validation result
        if any(v['severity'] == 'HARD' for v in violations):
            return ValidationResult(status="HARD_FAIL", violations=violations)
        elif violations:
            return ValidationResult(status="SOFT_FAIL", violations=violations)
        else:
            return ValidationResult(status="PASS", violations=[])
```

**Effort**: 5-7 days
**Key Methods**:
- `_extract_claims()` - NLP to extract all claims
- `_has_tool_provenance()` - Check if claim backed by tool
- `_has_hedging_language()` - Check for uncertainty phrases
- `_get_required_tools()` - Determine which tool needed
- Integration with DataIntegrityAgent

---

### Phase 2: Add Computational Agents (Week 2)

#### 2.1 Quality Assessment Agent
**File**: `src/quality_assessment_agent.py` (NEW)
**Purpose**: Comprehensive QC analysis

```python
class QualityAssessmentAgent:
    """
    Quality Assessment Agent - objective seismic QC

    All assessments based on deterministic algorithms.
    """

    def compute_snr(self, data: np.ndarray) -> Dict[str, Any]:
        """
        Compute signal-to-noise ratio

        Returns:
            {
                "snr_db": float,
                "noise_level": float,
                "signal_level": float,
                "quality_grade": str  # Excellent/Good/Fair/Poor
            }
        """
        # RMS-based SNR
        signal_rms = np.sqrt(np.mean(data**2))

        # Noise estimate from trace differences
        noise_estimate = np.std(np.diff(data, axis=1))

        snr_db = 20 * np.log10(signal_rms / noise_estimate) if noise_estimate > 0 else float('inf')

        return {
            "snr_db": float(snr_db),
            "noise_level": float(noise_estimate),
            "signal_level": float(signal_rms),
            "quality_grade": self._grade_snr(snr_db),
            "unit": "dB"
        }

    def analyze_amplitude_consistency(self, data: np.ndarray) -> Dict[str, Any]:
        """Detect amplitude jumps, dead traces, hot traces"""
        trace_rms = np.sqrt(np.mean(data**2, axis=0))
        mean_rms = np.mean(trace_rms)
        std_rms = np.std(trace_rms)

        # Detect jumps
        diff_rms = np.abs(np.diff(trace_rms))
        threshold = 3 * std_rms
        jumps = np.where(diff_rms > threshold)[0]

        # Detect dead traces
        weak_threshold = 0.1 * mean_rms
        weak_traces = np.where(trace_rms < weak_threshold)[0]

        # Detect hot traces
        hot_threshold = mean_rms + 3 * std_rms
        hot_traces = np.where(trace_rms > hot_threshold)[0]

        return {
            "amplitude_jumps": {
                "count": len(jumps),
                "locations": jumps.tolist()[:50],
                "severity": "high" if len(jumps) > 10 else "low"
            },
            "weak_traces": {
                "count": len(weak_traces),
                "locations": weak_traces.tolist()[:20]
            },
            "hot_traces": {
                "count": len(hot_traces),
                "locations": hot_traces.tolist()[:20]
            },
            "quality_grade": self._grade_consistency(len(jumps), len(weak_traces))
        }

    def comprehensive_qc_analysis(
        self,
        survey_id: str,
        section_type: str,
        section_number: int
    ) -> Dict[str, Any]:
        """
        Full QC suite - runs all analyses

        Returns complete QC report with:
        - Signal quality (SNR, amplitude)
        - Spatial continuity
        - Artifacts
        - Completeness
        - Overall quality score (0-100)
        - Recommendations
        """
        # Extract data
        data = self.vds_client.extract_section(survey_id, section_type, section_number)

        # Run all QC checks
        qc_report = {
            "survey_id": survey_id,
            "section": f"{section_type} {section_number}",
            "signal_quality": {
                "snr": self.compute_snr(data),
                "amplitude_consistency": self.analyze_amplitude_consistency(data)
            },
            # ... more analyses
        }

        # Compute overall quality score
        qc_report["overall_quality"] = self._compute_overall_score(qc_report)
        qc_report["recommendations"] = self._generate_recommendations(qc_report)

        return qc_report
```

**Effort**: 5 days
**Algorithms**: SNR, amplitude consistency, continuity (semblance), gaps

---

### Phase 3: Frequency & Coherence Agents (Week 3)

#### 3.1 Frequency Spectrum Agent
**File**: `src/frequency_spectrum_agent.py` (NEW)
**Purpose**: FFT-based spectral analysis

```python
class FrequencySpectrumAgent:
    """FFT-based frequency analysis"""

    def compute_frequency_spectrum(
        self,
        data: np.ndarray,
        sample_rate: float
    ) -> Dict[str, Any]:
        """
        Compute power spectrum and frequency content

        Pattern from HeadwavePlatform/AmplitudePhaseSpectrum filter
        """
        # FFT
        fft = np.fft.rfft(data, axis=0)
        power_spectrum = np.abs(fft)**2
        avg_power = np.mean(power_spectrum, axis=1)

        # Frequency axis
        freqs = np.fft.rfftfreq(data.shape[0], 1/sample_rate)

        # Dominant frequency
        dominant_idx = np.argmax(avg_power)
        dominant_freq = freqs[dominant_idx]

        # Bandwidth (90% energy)
        cumulative = np.cumsum(avg_power)
        total = cumulative[-1]
        low_idx = np.where(cumulative >= 0.05 * total)[0][0]
        high_idx = np.where(cumulative >= 0.95 * total)[0][0]
        bandwidth = freqs[high_idx] - freqs[low_idx]

        return {
            "dominant_frequency_hz": float(dominant_freq),
            "bandwidth_hz": float(bandwidth),
            "low_frequency_hz": float(freqs[low_idx]),
            "high_frequency_hz": float(freqs[high_idx]),
            "quality_grade": self._grade_bandwidth(bandwidth)
        }
```

**Effort**: 3 days

#### 3.2 Coherence Agent
**File**: `src/coherence_agent.py` (NEW)
**Purpose**: Semblance and coherence analysis

```python
class CoherenceAgent:
    """Multi-trace coherence analysis"""

    def compute_semblance(
        self,
        data: np.ndarray,
        window_size: int = 5
    ) -> Dict[str, Any]:
        """
        Semblance = (stack energy) / (sum of trace energies)

        Pattern from HeadwavePlatform/semblance filter
        """
        semblance_map = []

        for i in range(window_size//2, data.shape[1] - window_size//2):
            window = data[:, i-window_size//2:i+window_size//2+1]

            stack = np.sum(window, axis=1)
            stack_energy = np.sum(stack**2)
            trace_energies = np.sum(np.sum(window**2, axis=0))

            semblance = stack_energy / (window_size * trace_energies) if trace_energies > 0 else 0
            semblance_map.append(semblance)

        mean_semblance = np.mean(semblance_map)

        return {
            "mean_semblance": float(mean_semblance),
            "continuity_score": float(mean_semblance * 100),
            "quality_grade": self._grade_continuity(mean_semblance)
        }
```

**Effort**: 3 days

---

### Phase 4: Integration & MCP Tools (Week 4)

#### 4.1 Add New MCP Tools
**File**: `src/openvds_mcp_server.py` (UPDATE)

Add these tools to the existing 17:
1. `validate_statistics` - DataIntegrityAgent
2. `verify_coordinates` - DataIntegrityAgent
3. `check_consistency` - DataIntegrityAgent
4. `compute_snr` - QualityAssessmentAgent
5. `analyze_frequency` - FrequencySpectrumAgent
6. `compute_semblance` - CoherenceAgent
7. `comprehensive_qc` - QualityAssessmentAgent

**Total Tools**: 17 + 7 = **24 MCP tools**

#### 4.2 Integrate Seismic Cop
**File**: `src/openvds_mcp_server.py` (UPDATE)

Add response validation hook:
```python
@self.server.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    # Execute tool
    result = await self._execute_tool(name, arguments)

    # If result contains LLM-generated text, validate it
    if isinstance(result, str) and self._contains_interpretation(result):
        cop = SeismicCop()
        validation = cop.validate_response(result, tool_history=self._get_tool_history())

        if validation.status == "HARD_FAIL":
            # Block response, return error
            return [TextContent(
                type="text",
                text=f"⚠️ VALIDATION FAILED\\n{validation.get_error_message()}"
            )]
        elif validation.status == "SOFT_FAIL":
            # Append warnings
            result += f"\\n\\n⚠️ WARNINGS:\\n{validation.get_warnings()}"

    return [TextContent(type="text", text=result)]
```

**Effort**: 2-3 days

---

## Revised Timeline

### Week 1: Enhance Existing
- **Days 1-2**: Add methods to DataIntegrityAgent
- **Days 3-7**: Upgrade domain_warnings.py to seismic_cop.py
- **Deliverable**: Enhanced validation infrastructure

### Week 2: Quality Assessment
- **Days 1-3**: Implement SNR + amplitude consistency
- **Days 4-5**: Implement comprehensive_qc_analysis
- **Deliverable**: QualityAssessmentAgent operational

### Week 3: Frequency & Coherence
- **Days 1-3**: Implement FrequencySpectrumAgent
- **Days 4-5**: Implement CoherenceAgent
- **Deliverable**: All computational agents complete

### Week 4: Integration & Testing
- **Days 1-2**: Add 7 new MCP tools
- **Days 3-4**: Integrate Seismic Cop validation hook
- **Day 5**: End-to-end testing
- **Deliverable**: Production-ready system

**Total: 4 weeks** (vs 8 weeks in original plan)

---

## File Structure (After Implementation)

```
src/
├── agent_manager.py               # EXISTING - Keep as-is
├── data_integrity.py              # ENHANCED - Add 2 methods
├── bulk_operation_router.py       # EXISTING - Keep as-is
├── seismic_cop.py                 # UPGRADED from domain_warnings.py
├── validation_rules.py            # NEW - G&G domain rules
├── quality_assessment_agent.py    # NEW - QC computations
├── frequency_spectrum_agent.py    # NEW - FFT analysis
├── coherence_agent.py             # NEW - Semblance/coherence
├── vds_client.py                  # EXISTING - Keep as-is
├── openvds_mcp_server.py          # UPDATED - Add 7 tools + validation hook
└── es_metadata_client.py          # EXISTING - Keep as-is
```

---

## Testing Strategy

### Unit Tests (Per Agent)
```python
# tests/test_data_integrity_enhanced.py
def test_verify_spatial_coordinates_valid():
    agent = get_integrity_agent()
    result = agent.verify_spatial_coordinates(
        survey_metadata={"inline_range": [51000, 59000]},
        claimed_location={"inline": 55000}
    )
    assert result['verdict'] == "VALID"

def test_check_statistical_consistency_pass():
    agent = get_integrity_agent()
    result = agent.check_statistical_consistency({
        "min": 10,
        "mean": 50,
        "max": 100,
        "p25": 30,
        "p50": 50,
        "p75": 70
    })
    assert result['verdict'] == "CONSISTENT"
```

### Integration Tests
```python
# tests/test_seismic_cop_integration.py
def test_cop_blocks_amplitude_without_tool():
    cop = SeismicCop()
    result = cop.validate_response(
        llm_response="The maximum amplitude is 2500",
        tool_history=[]
    )
    assert result.status == "HARD_FAIL"
    assert "amplitude_stats_agent" in result.required_tools
```

### End-to-End Tests
```python
# tests/test_e2e_validation.py
def test_full_workflow_with_validation():
    # Simulate user query
    response = agent.answer("What's the SNR of inline 55000?")

    # Seismic Cop should validate
    assert "SNR:" in response
    assert "dB" in response  # Units enforced
    assert "compute_snr" in agent.tool_history
```

---

## Success Metrics

### Data Integrity Agent (Enhanced)
- [ ] 100% of coordinates validated against survey bounds
- [ ] 100% of statistics checked for consistency
- [ ] All validations have provenance
- [ ] Zero false positives on valid data

### Seismic Cop
- [ ] Blocks 100% of quantitative claims without tools
- [ ] Detects 95%+ geological interpretations without hedging
- [ ] Enforces units on all numerical values
- [ ] Zero false negatives (never blocks valid claims)

### Quality Assessment Agent
- [ ] QC metrics match expert assessment >90%
- [ ] Quality grades correlate with expert grades (r > 0.8)
- [ ] Recommendations actionable (user feedback >4/5)

---

## Key Advantages of This Approach

### 1. Faster Timeline
- **Original**: 8 weeks (build from scratch)
- **Revised**: 4 weeks (leverage existing)
- **Savings**: 50% reduction in development time

### 2. Less Risk
- Build on proven code (SeismicAgentManager works)
- Incremental enhancements vs. big-bang rewrite
- Existing tests + infrastructure

### 3. Better Integration
- New agents fit naturally alongside existing tools
- DataIntegrityAgent already integrated
- Domain warnings → Seismic Cop is natural evolution

### 4. Maintainability
- Don't duplicate functionality
- Consistent architecture throughout
- Clear separation of concerns

---

## Next Steps

**Immediate**:
1. Review this plan
2. Approve "leverage + enhance" strategy
3. Decide: Start with Week 1 (DataIntegrityAgent enhancement)?

**Week 1 Kickoff**:
1. Backup `src/data_integrity.py`
2. Add `verify_spatial_coordinates()` method
3. Add `check_statistical_consistency()` method
4. Unit tests for both methods
5. Rename `domain_warnings.py` → `seismic_cop.py`
6. Begin Seismic Cop upgrade

---

## References

- **Original Plan**: `SEISMIC_COP_IMPLEMENTATION_PLAN.md` (8-week from-scratch approach)
- **Agent Inventory**: `/tmp/current_agent_inventory.md` (existing code analysis)
- **Domain Rules**: `SEISMIC_COP.md` (G&G validation rules)
- **QC Design**: `SEISMIC_QC_AGENT_DESIGN.md` (algorithms and patterns)
- **HeadwavePlatform**: `/Users/raghu/code/headwaveplatform/source/plugins/filter/`

---

**Status**: Ready for implementation
**Approach**: Leverage + Enhance (not rewrite)
**Timeline**: 4 weeks
**Risk**: Low (building on proven foundation)
