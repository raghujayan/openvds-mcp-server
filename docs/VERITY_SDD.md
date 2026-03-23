# VERITY System Design Document (SDD)

## System and Method for Validated Subsurface Data Interpretation

**Version:** 0.1 — MVP Specification
**Date:** 2026-03-22
**Author:** Raghu Menon / GeoAgent Team
**Patent Reference:** Verity_patent.docx — "System and Method for Validated Subsurface Data Interpretation Using Multi-Tier AI Inference and Provenance Tracking"

---

## 1. Purpose

VERITY transforms GeoAgent from a tool that generates interpretations into a system that **validates, scores, and traces** every interpretation it produces. The core principle: every AI-generated geological claim is treated as a hypothesis that must be justified by evidence, scored for reliability, and linked to a traceable chain of operations.

This document specifies the MVP implementation — sufficient to demonstrate three end-to-end scenarios using real seismic data from OSDU SDMS.

---

## 2. Design Principles

### 2.1 OSDU-First, Platform-Agnostic

VERITY's core logic (DAG, DS engine, rule engine) has zero dependency on OSDU. OSDU is a first-class persistence adapter but not a requirement.

```
┌─────────────────────────────────────────────┐
│         VERITY Core (pure Python)           │
│                                             │
│  ActivityDAG  — graph structure + traversal │
│  DSEngine     — mass functions + combination│
│  RuleEngine   — deterministic validation    │
│  Templates    — operation type definitions  │
│                                             │
│  No imports from osdu_client, osdu_auth,    │
│  or any external service.                   │
├─────────────────────────────────────────────┤
│         Persistence Adapters                │
│                                             │
│  LocalAdapter   — SQLite (always available) │
│  OSDUAdapter    — maps to Activity WPC     │
│  ExportAdapter  — JSON / W3C PROV          │
└─────────────────────────────────────────────┘
```

### 2.2 No AI Self-Validation (ADR-004)

Claude does NOT grade its own output. All validation is:
- Deterministic rules (regex, pattern matching, threshold checks)
- Dempster-Shafer mathematics (pure computation)
- Ground truth cross-reference (OSDU Search, computed statistics)

Exception: Auto-remediation uses Claude to **regenerate** with new constraints. This is a new prompt with injected evidence, not self-grading.

### 2.3 Real Data Only

All mass functions are computed from real seismic statistics extracted from actual VDS data. No synthetic values, no hardcoded assumptions. See Section 5 for computation methods.

### 2.4 Activity Instances Are Computational, Not Audit

The DAG is the computational substrate for uncertainty propagation, staleness detection, and conflict feedback. It is not a passive log.

---

## 3. Data Model

### 3.1 ActivityInstance (DAG Node)

```python
class ActivityInstance:
    id: str                          # UUID
    template_id: str                 # operation type (see 3.5)
    name: str                        # human-readable label
    compute_tier: Literal["local", "cloud", "hpc"]
    parent_ids: List[str]            # DAG edges → enables DS combination
    input_refs: List[DataRef]        # what data was consumed
    output_refs: List[DataRef]       # what data was produced
    parameters: Dict[str, Any]       # operation-specific params
    validation: ValidationResult     # rules evaluated + outcomes
    mass: MassFunction               # m(H), m(¬H), m(Θ)
    belief: float                    # Bel(H) — computed from mass
    plausibility: float              # Pl(H) = 1 - Bel(¬H)
    conflict_k: float                # K from DS combination
    timestamp_start: datetime
    timestamp_end: datetime
    status: Literal["completed", "remediated", "superseded"]
    session_id: str                  # groups within conversation
```

### 3.2 MassFunction

```python
class MassFunction:
    m_h: float      # belief in claim (evidence supports)
    m_not_h: float  # belief against claim (evidence contradicts)
    m_theta: float  # ignorance (evidence is silent)
    # Invariant: m_h + m_not_h + m_theta = 1.0
```

### 3.3 ValidationResult

```python
class ValidationResult:
    rules_evaluated: List[RuleOutcome]  # per-rule results
    overall_tier: Literal["PASS", "WARNING", "CRITICAL"]
    remediation_attempted: bool
    remediation_succeeded: bool
```

### 3.4 ValidationRule

```python
class ValidationRule:
    rule_id: str                    # e.g., "VR-CRIT-001"
    category: str                   # Provenance, Units, Interpretation Logic, etc.
    trigger_condition: str          # pattern or condition description
    enforcement_tier: Literal["CRITICAL", "WARNING", "PASS"]
    remediation_action: str         # tool call or compute job to resolve
    ds_mass_impact: str             # how this rule affects mass function
```

### 3.5 Activity Templates

Each operation type has a template defining expected inputs, outputs, and mass function derivation:

| Template ID | Name | Compute Tier | Mass Derivation |
|---|---|---|---|
| `metadata_query` | Survey Metadata Retrieval | local | From data completeness |
| `seismic_extraction` | Inline/Crossline/Timeslice Extract | local | From data quality metrics |
| `amplitude_analysis` | Amplitude Statistics Computation | local | From statistical significance |
| `spatial_analysis` | Lateral Continuity / Extent Analysis | local | From spatial consistency |
| `coherence_check` | Adjacent Inline Comparison | local | From coherence computation |
| `snr_computation` | Signal-to-Noise Ratio Calculation | local | From computed SNR value |
| `interpretation` | Geological Interpretation | cloud | From validation pass rate |
| `validation` | Rule Engine Evaluation | local | Passthrough (no mass) |
| `remediation` | Auto-Remediation Attempt | cloud | Elevated m(Θ) |
| `confidence_score` | DS Combination + Final Scoring | local | Combined from parents |

### 3.6 DataRef

```python
class DataRef:
    ref_type: Literal["survey", "inline", "crossline", "timeslice", "statistics", "interpretation"]
    uri: str          # sd://opendes/converter/Fault_Amplitude_t2.55
    parameters: Dict  # {"inline_number": 2150, "sample_range": [0, 3990]}
```

---

## 4. Validation Rules (MVP Set)

### 4.1 CRITICAL Rules (block output, trigger remediation)

| Rule ID | Category | Trigger | Remediation | DS Impact |
|---|---|---|---|---|
| VR-C01 | Provenance | Numerical seismic value cited without tool call provenance | Execute the extraction tool to compute the value | Increases m(Θ) by 0.15 |
| VR-C02 | Geological Naming | Formation name cited without well data reference | Retrieve formation tops via well log query | Increases m(Θ) by 0.20 |
| VR-C03 | Data Consistency | Amplitude described as "high" or "low" without quantitative comparison | Compute amplitude statistics for anomaly zone vs background | Increases m(Θ) by 0.10 |
| VR-C04 | Interpretation Logic | SNR or quality claim without computation | Compute actual SNR from trace statistics | Increases m(Θ) by 0.15 |

### 4.2 WARNING Rules (flag but don't block)

| Rule ID | Category | Trigger | DS Impact |
|---|---|---|---|
| VR-W01 | Interpretation Logic | Geological inference stated without hedging language | Increases m(Θ) by 0.05 |
| VR-W02 | Units | Depth/time value without unit specification | Increases m(Θ) by 0.05 |
| VR-W03 | Spatial Validity | Coordinates referenced without CRS context | Increases m(Θ) by 0.05 |
| VR-W04 | Interpretation Logic | No polarity convention specified when discussing reflectors | Increases m(Θ) by 0.03 |
| VR-W05 | Provenance | Single data source used for multi-factor interpretation | Increases m(Θ) by 0.10 |

---

## 5. Dempster-Shafer Mass Function Computation from Real Data

### 5.1 Principle

Every mass function is derived from **measurable properties** of the extracted seismic data. No assumed values. The mapping from measurement to mass function is deterministic and documented.

### 5.2 Seismic Extraction Mass Function

When an inline/crossline/timeslice is extracted, the mass function reflects data quality:

**Inputs (computed from the actual extracted buffer):**
- `amplitude_range`: max - min of extracted amplitudes
- `null_trace_ratio`: fraction of traces that are NaN or sentinel value
- `dynamic_range_db`: 20 × log10(max_abs / noise_floor_estimate)
- `sample_count`: number of samples in the extraction

**Computation:**
```
data_quality = 1.0 - null_trace_ratio

If dynamic_range_db >= 40:
    signal_quality = 0.9    # excellent SNR
elif dynamic_range_db >= 25:
    signal_quality = 0.7    # good SNR
elif dynamic_range_db >= 15:
    signal_quality = 0.5    # fair SNR
else:
    signal_quality = 0.3    # poor SNR

base_belief = data_quality × signal_quality × 0.7
# Cap at 0.7 because a single seismic section cannot be definitive

m(H) = base_belief
m(¬H) = (1 - data_quality) × 0.3    # bad data weakly contradicts
m(Θ) = 1.0 - m(H) - m(¬H)          # remainder is ignorance
```

**Why these thresholds:** A 40dB dynamic range is industry-standard for high-quality post-stack seismic. Below 15dB, the data is marginal for interpretation. The 0.7 cap reflects the fundamental limitation that a single 2D section from a 3D volume cannot prove a geological hypothesis — it can only support it.

### 5.3 Amplitude Analysis Mass Function

When amplitude statistics are computed for an anomaly zone vs background:

**Inputs (computed from actual data):**
- `anomaly_mean`: mean amplitude in the anomaly window
- `background_mean`: mean amplitude in the surrounding region
- `anomaly_std`: standard deviation in anomaly window
- `background_std`: standard deviation in background
- `contrast_ratio`: |anomaly_mean - background_mean| / background_std

**Computation:**
```
If contrast_ratio >= 3.0:
    m(H) = 0.60    # anomaly is statistically significant (3σ)
    m(¬H) = 0.05
elif contrast_ratio >= 2.0:
    m(H) = 0.45    # notable but not definitive (2σ)
    m(¬H) = 0.10
elif contrast_ratio >= 1.0:
    m(H) = 0.30    # marginal difference (1σ)
    m(¬H) = 0.20
else:
    m(H) = 0.15    # no significant anomaly
    m(¬H) = 0.35

m(Θ) = 1.0 - m(H) - m(¬H)
```

**Why:** The sigma thresholds are standard statistical significance levels. A 3σ anomaly has <0.3% probability of being noise. But even a 3σ seismic anomaly has multiple possible geological causes, so m(H) caps at 0.60 — the anomaly is real, but its cause remains uncertain.

### 5.4 Lateral Continuity Mass Function

When comparing an anomaly across adjacent inlines/crosslines:

**Inputs (computed from actual data):**
- `num_lines_checked`: number of adjacent lines compared
- `num_lines_present`: number where the anomaly persists
- `amplitude_correlation`: cross-correlation coefficient between anomaly zones

**Computation:**
```
continuity_ratio = num_lines_present / num_lines_checked

If continuity_ratio >= 0.8 and amplitude_correlation >= 0.7:
    m(H) = 0.55    # strong lateral continuity
    m(¬H) = 0.05
elif continuity_ratio >= 0.5:
    m(H) = 0.35    # partial continuity (ambiguous)
    m(¬H) = 0.25
else:
    m(H) = 0.15    # poor continuity (likely artifact)
    m(¬H) = 0.45

m(Θ) = 1.0 - m(H) - m(¬H)
```

**Why:** Geological features (faults, channels, reefs) are laterally continuous. Processing artifacts and noise are not. An anomaly present on 80%+ of adjacent lines with high amplitude correlation is almost certainly geological.

### 5.5 Coherence/Discontinuity Mass Function

When checking for structural discontinuity (fault evidence):

**Inputs (computed from actual data):**
- `coherence_drop`: normalized coherence difference across suspected fault zone
- `trace_count_in_zone`: number of traces spanning the discontinuity

**Computation:**
```
If coherence_drop >= 0.4 and trace_count_in_zone >= 5:
    m(H) = 0.55    # strong discontinuity across multiple traces
    m(¬H) = 0.05
elif coherence_drop >= 0.2:
    m(H) = 0.40    # moderate discontinuity
    m(¬H) = 0.15
else:
    m(H) = 0.20    # weak or absent discontinuity
    m(¬H) = 0.30

m(Θ) = 1.0 - m(H) - m(¬H)
```

**Why:** Faults cause abrupt breaks in seismic coherence. A coherence drop of 0.4+ across 5+ traces is a textbook fault signature in post-stack data. But coherence drops also occur at survey edges, acquisition footprint boundaries, and processing artifacts — hence the cap.

### 5.6 SNR Computation Mass Function

When signal-to-noise ratio is explicitly computed:

**Inputs (computed from actual data):**
- `snr_db`: computed SNR in decibels
- `computation_method`: how SNR was derived (e.g., signal window / noise window)

**Computation:**
```
If snr_db >= 20:
    m(H) = 0.70    # excellent data quality for interpretation
    m(¬H) = 0.02
elif snr_db >= 10:
    m(H) = 0.55    # good data quality
    m(¬H) = 0.05
elif snr_db >= 5:
    m(H) = 0.35    # marginal but usable
    m(¬H) = 0.15
else:
    m(H) = 0.15    # poor quality, interpretation unreliable
    m(¬H) = 0.35

m(Θ) = 1.0 - m(H) - m(¬H)
```

**Why:** SNR is a direct computation backed by the actual data. Tool-computed values deserve higher belief than LLM inference. The 0.70 cap (vs 0.60 for statistical analysis) reflects that explicit computation is stronger evidence than statistical comparison.

### 5.7 Interpretation Mass Function (Cloud LLM)

When Claude generates a geological interpretation:

**Inputs:**
- `validation_pass_rate`: fraction of validation rules that passed
- `was_remediated`: whether this is a second attempt after CRITICAL failure

**Computation:**
```
base = validation_pass_rate × 0.5  # interpretation alone caps at 0.5

If was_remediated:
    m(H) = base × 0.85    # 15% penalty for needing remediation
    m(¬H) = 0.10
    m(Θ) = 1.0 - m(H) - m(¬H)  # elevated ignorance
else:
    m(H) = base
    m(¬H) = 0.05
    m(Θ) = 1.0 - m(H) - m(¬H)
```

**Why:** An LLM interpretation with no tool-backed evidence is at most 50% belief — it's reasoning without data. The remediation penalty (elevated m(Θ)) follows the patent: the initial reasoning was unreliable, so even the corrected version carries residual uncertainty.

### 5.8 Dempster Combination

When an ActivityInstance has multiple parents providing evidence for the same claim:

```
For sources m₁ and m₂:

K = m₁(H)·m₂(¬H) + m₁(¬H)·m₂(H)     # conflict

m_combined(H) = [m₁(H)·m₂(H) + m₁(H)·m₂(Θ) + m₁(Θ)·m₂(H)] / (1-K)
m_combined(¬H) = [m₁(¬H)·m₂(¬H) + m₁(¬H)·m₂(Θ) + m₁(Θ)·m₂(¬H)] / (1-K)
m_combined(Θ) = [m₁(Θ)·m₂(Θ)] / (1-K)

For >2 sources: apply iteratively (associative)
```

### 5.9 Sequential Propagation

For sequential dependencies (output of one → input of next):

```
m_downstream(H) = m_operation(H) × Bel_upstream
m_downstream(Θ) = 1.0 - m_downstream(H) - m_downstream(¬H)
```

### 5.10 Chain Decay

```
Bel_final = Bel_computed × α^n
where α = 0.99, n = number of hops from data source to final output
```

---

## 6. Demo Scenarios

### 6.1 Scenario 1: Fault Interpretation with Corroborating Evidence

#### Synopsis

A geoscientist asks GeoAgent whether a fault system is visible in a seismic survey. GeoAgent extracts multiple views of the data — an inline, a perpendicular crossline, and computes coherence between adjacent lines. Each view provides independent evidence. Dempster-Shafer combination of three corroborating sources concentrates belief and reduces ignorance, producing high confidence.

**What we are proving:** When multiple independent seismic observations agree, the system quantifies that agreement mathematically. The final confidence is higher than any single source — and the ignorance gap tells the geoscientist exactly what additional data (e.g., coherence attribute volume) would further resolve remaining uncertainty.

#### Dataset

`sd://opendes/converter/Fault_Amplitude_t2.55` — 3D seismic volume with known fault structures.
- Inline range: 2000-2299
- Crossline range: 7500-8300
- Time range: 0-3990ms

#### User Query

"Is there a fault system visible in the Fault_Amplitude survey? Show me evidence from multiple views."

#### DAG Chain

```
[1] UserQuery
 └→ [2] MetadataQuery (survey bounds, sample interval, channel count)
      └→ [3] InlineExtraction (inline 2150 — middle of survey)
           ├→ [4] CrosslineExtraction (XL 7900 — perpendicular through anomaly zone)
           │    └→ [5] AmplitudeAnalysis (compute stats: anomaly zone vs background)
           └→ [6] AdjacentInlineComparison (inlines 2149, 2150, 2151 — coherence check)
                └→ [7] CoherenceAnalysis (compute normalized coherence drop across fault zone)
                     └→ [8] Interpretation (Claude: describes fault with provenance tags)
                          └→ [9] Validation (rules VR-C01, VR-C03, VR-W01, VR-W04 evaluated)
                               └→ [10] ConfidenceScore (DS combination of 3 seismic sources)
```

#### DS Scoring Walkthrough

**Node 3 — InlineExtraction:**
- Extract inline 2150, compute amplitude stats
- Measured: dynamic_range_db=38, null_trace_ratio=0.0
- → data_quality=1.0, signal_quality=0.7
- → **m(H)=0.49, m(¬H)=0.0, m(Θ)=0.51**

**Node 4 — CrosslineExtraction:**
- Extract crossline 7900, compute amplitude stats
- Measured: dynamic_range_db=36, null_trace_ratio=0.01
- → data_quality=0.99, signal_quality=0.7
- → **m(H)=0.48, m(¬H)=0.003, m(Θ)=0.517**

**Node 7 — CoherenceAnalysis:**
- Compute coherence between inlines 2149-2151 across XL 7700-8100
- Measured: coherence_drop=0.45 across 8 traces at XL 7800-7850
- → **m(H)=0.55, m(¬H)=0.05, m(Θ)=0.40**

**Dempster Combination (nodes 3 + 4):**
- K = 0.49×0.003 + 0.0×0.48 = 0.0015 (near-zero conflict)
- m_combined(H) = 0.733 / 0.999 = 0.734
- m_combined(¬H) = 0.003 / 0.999 = 0.003
- m_combined(Θ) = 0.264 / 0.999 = 0.264

**Dempster Combination (above + node 7):**
- K = 0.734×0.05 + 0.003×0.55 = 0.038 (low conflict)
- m_combined(H) = 0.862 / 0.962 ≈ 0.896
- m_combined(¬H) = 0.008 / 0.962 ≈ 0.008
- m_combined(Θ) = 0.106 / 0.962 ≈ 0.110

**Chain decay (α=0.99, n=8 hops):**
- Bel_final = 0.896 × 0.99⁸ = 0.896 × 0.923 = 0.827

**Final output:**
- **Belief: 82.7%**
- **Plausibility: 99.2%**
- **Conflict K: 0.038 (low — sources agree)**
- **Ignorance gap: 16.5%**

#### VERITY Footer

```
─── VERITY ──────────────────────────────────
Confidence: [Bel: 82.7%, Pl: 99.2%]  ████████████████░░ HIGH
Conflict: K = 0.04 (low — all 3 seismic views agree)
Evidence: inline 2150 + crossline 7900 + coherence analysis
Ignorance: 16.5% (addressable with full coherence attribute volume)
Chain: 10 activities, 0 remediated, 0 warnings
Lineage: [View DAG →]
─────────────────────────────────────────────
```

---

### 6.2 Scenario 2: Amplitude Anomaly — Conflicting Evidence

#### Synopsis

A geoscientist asks whether a bright spot on an inline is a real geological feature or a processing artifact. GeoAgent examines the anomaly from multiple angles: amplitude statistics show a real anomaly (>3σ above background), but lateral continuity across adjacent inlines is only partial, and the timeslice map view shows an ambiguous spatial pattern. The evidence sources partially disagree — Dempster-Shafer combination detects moderate conflict.

**What we are proving:** Not all evidence agrees. When seismic sources contradict each other, the system doesn't hide the disagreement — it quantifies it. The conflict factor K tells the geoscientist that the evidence is mixed, the wide ignorance gap tells them how much additional data would help, and the system recommends specific next steps (coherence computation, well tie) based on which evidence types would most effectively resolve the ambiguity.

#### Dataset

`sd://opendes/converter/Fault_Amplitude_t2.55` — same survey, different question.

#### User Query

"Is the bright spot on inline 2200 around crossline 7800 at time 2500ms a real geological feature or a processing artifact?"

#### DAG Chain

```
[1] UserQuery
 └→ [2] MetadataQuery (survey bounds)
      └→ [3] InlineExtraction (inline 2200 — contains bright spot)
           └→ [4] AnomalyWindowStats (amplitude in window XL 7750-7850, T 2400-2600ms)
                └→ [5] BackgroundWindowStats (amplitude in surrounding region)
                     └→ [6] ContrastAnalysis (anomaly_mean vs background_mean, compute contrast_ratio)
                          ├→ [7] AdjacentInlines (extract inlines 2198, 2199, 2201, 2202)
                          │    └→ [8] LateralContinuityAnalysis (is anomaly present on adjacent lines?)
                          └→ [9] TimesliceExtraction (timeslice at 2500ms — map view)
                               └→ [10] SpatialExtentAnalysis (anomaly shape in map view)
                                    └→ [11] Interpretation (Claude: "anomaly is real but origin uncertain")
                                         └→ [12] Validation (rules evaluated — all PASS)
                                              └→ [13] ConfidenceScore (DS combination — conflict detected)
```

#### DS Scoring Walkthrough

**Node 6 — ContrastAnalysis:**
- Measured: contrast_ratio = 3.2 (anomaly is 3.2σ above background)
- → **m(H)=0.60, m(¬H)=0.05, m(Θ)=0.35**
- Interpretation: the anomaly is statistically significant — it's real in the data.

**Node 8 — LateralContinuityAnalysis:**
- Checked 4 adjacent inlines, anomaly present on 2 of 4
- Amplitude correlation across lines: 0.45
- → continuity_ratio=0.5, correlation<0.7
- → **m(H)=0.35, m(¬H)=0.25, m(Θ)=0.40**
- Interpretation: partial continuity — ambiguous. A geological feature should be on more lines.

**Node 10 — SpatialExtentAnalysis:**
- Timeslice shows anomaly has irregular, non-geological shape
- Measured: extent is 3 inlines × 5 crosslines, aspect ratio inconsistent with typical fault/channel
- → **m(H)=0.25, m(¬H)=0.35, m(Θ)=0.40**
- Interpretation: spatial pattern looks more like artifact than geology.

**Dempster Combination (nodes 6 + 8):**
- K = 0.60×0.25 + 0.05×0.35 = 0.150 + 0.0175 = 0.168 (moderate conflict!)
- m_combined(H) = [0.60×0.35 + 0.60×0.40 + 0.35×0.35] / 0.832 = 0.583 / 0.832 = 0.701
- m_combined(¬H) = [0.05×0.25 + 0.05×0.40 + 0.35×0.25] / 0.832 = 0.120 / 0.832 = 0.144
- m_combined(Θ) = [0.35×0.40] / 0.832 = 0.140 / 0.832 = 0.168

**Dempster Combination (above + node 10):**
- K = 0.701×0.35 + 0.144×0.25 = 0.245 + 0.036 = 0.281 (moderate-high conflict!)
- After normalization:
- m_combined(H) ≈ 0.52
- m_combined(¬H) ≈ 0.24
- m_combined(Θ) ≈ 0.09

Wait — this is interesting. Even with conflict, the amplitude evidence is strong enough that belief remains above 50%. But the conflict factor is high enough to flag.

**Chain decay (α=0.99, n=11 hops):**
- Bel_final = 0.52 × 0.99¹¹ = 0.52 × 0.895 = 0.465

**Final output:**
- **Belief: 46.5%**
- **Plausibility: 75.5%**
- **Conflict K: 0.28 (moderate — sources partially disagree)**
- **Ignorance gap: 29.0%**

#### VERITY Footer

```
─── VERITY ──────────────────────────────────
Confidence: [Bel: 46.5%, Pl: 75.5%]  █████████░░░░░░░░░ MODERATE
⚠ Conflict: K = 0.28 (moderate — amplitude vs spatial evidence disagree)
Evidence: amplitude contrast (3.2σ) supports, but spatial extent inconsistent
Ignorance: 29.0% (significant — additional data recommended)
Recommended:
  • Compute coherence attribute volume to clarify structural context
  • Check processing report for acquisition footprint artifacts
  • Well tie at nearest well if available
Chain: 13 activities, 0 remediated, 0 critical
Lineage: [View DAG →]
─────────────────────────────────────────────
```

---

### 6.3 Scenario 3: Multi-Survey Comparison with Auto-Remediation

#### Synopsis

A geoscientist asks GeoAgent to compare data quality between two surveys for structural interpretation suitability. Claude's first response makes an SNR claim based on amplitude range comparison — a common but incorrect proxy. The validation engine catches this (VR-C04: "SNR claim requires actual computation") and blocks the response. Auto-remediation triggers: GeoAgent computes actual SNR from trace statistics for both surveys, Claude regenerates with the real values, validation passes, but the remediated ActivityInstance carries elevated ignorance (the patent's m(Θ) penalty for needing correction).

**What we are proving:** The system catches a scientifically invalid shortcut that even experienced geoscientists sometimes make — equating amplitude range with signal-to-noise ratio. The auto-remediation loop replaces the bad claim with properly computed values. The VERITY score reflects that the initial reasoning was flawed: even though the final answer is correct, the elevated ignorance communicates that the system needed a second attempt, providing the geoscientist with appropriate context about the reliability of the reasoning process.

#### Datasets

- `sd://opendes/converter/Fault_Amplitude_t2.55` — Survey 1
- `sd://opendes/converter/gullfaks.vds` — Survey 2

#### User Query

"Compare the data quality between the Fault_Amplitude and gullfaks surveys. Which has better signal-to-noise for structural interpretation?"

#### DAG Chain

```
[1] UserQuery
 ├→ [2] MetadataQuery_S1 (Fault_Amplitude bounds, sample interval)
 └→ [3] MetadataQuery_S2 (gullfaks bounds, sample interval)
      ├→ [4] InlineExtraction_S1 (representative inline from middle)
      │    └→ [5] BasicStats_S1 (amplitude range, mean, std, null traces)
      ├→ [6] InlineExtraction_S2 (representative inline from middle)
      │    └→ [7] BasicStats_S2 (amplitude range, mean, std, null traces)
      └→ [8] Interpretation_v1 (Claude: "Fault_Amplitude has higher SNR based on amplitude range")
           └→ [9] Validation_v1 (VR-C04 CRITICAL FAIL: "SNR claim requires computation")
                └→ [10] Remediation
                     ├→ [11] SNRComputation_S1 (signal window / noise window ratio, in dB)
                     ├→ [12] SNRComputation_S2 (signal window / noise window ratio, in dB)
                     └→ [13] Interpretation_v2 (regenerated: "Fault_Amplitude SNR = X dB, gullfaks = Y dB")
                          └→ [14] Validation_v2 (all rules PASS — claims backed by computation)
                               └→ [15] ConfidenceScore (DS combination, remediation penalty applied)
```

#### DS Scoring Walkthrough

**Nodes 5, 7 — BasicStats:**
- Both produce well-computed statistics from real data
- S1: dynamic_range_db=38, null_trace_ratio=0.0 → **m(H)=0.49, m(¬H)=0.0, m(Θ)=0.51**
- S2: dynamic_range_db=32, null_trace_ratio=0.02 → **m(H)=0.48, m(¬H)=0.006, m(Θ)=0.514**

**Node 8 — Interpretation_v1:**
- **BLOCKED by validation** — never reaches user
- VR-C04 triggered: "SNR claim without computation"

**Nodes 11, 12 — SNRComputation:**
- Computation-backed values deserve higher belief
- S1: computed snr_db=22 → **m(H)=0.70, m(¬H)=0.02, m(Θ)=0.28**
- S2: computed snr_db=18 → **m(H)=0.55, m(¬H)=0.05, m(Θ)=0.40**

**Node 13 — Interpretation_v2 (remediated):**
- validation_pass_rate=1.0, was_remediated=true
- m(H) = 1.0 × 0.5 × 0.85 = **0.425** (remediation penalty applied)
- m(¬H) = 0.10
- m(Θ) = **0.475** (elevated ignorance — patent requirement)

**Dempster Combination (all evidence sources):**
- Combine Stats_S1 + Stats_S2 + SNR_S1 + SNR_S2 + Interpretation_v2
- Sources broadly agree (both surveys are good quality, S1 slightly better)
- K across all combinations stays low (~0.04-0.06)
- Combined: m(H) ≈ 0.88, m(¬H) ≈ 0.02, m(Θ) ≈ 0.10

**Chain decay (α=0.99, n=13 hops):**
- Bel_final = 0.88 × 0.99¹³ = 0.88 × 0.878 = 0.773

**Final output (user sees only this, not the failed v1):**
- **Belief: 77.3%**
- **Plausibility: 98.0%**
- **Conflict K: 0.05 (low)**
- **Ignorance gap: 20.7%** (higher than Scenario 1 due to remediation penalty)
- **Remediation note:** "1 auto-remediation applied — initial SNR claim lacked computational basis"

#### VERITY Footer

```
─── VERITY ──────────────────────────────────
Confidence: [Bel: 77.3%, Pl: 98.0%]  ███████████████░░░ HIGH
Conflict: K = 0.05 (low — computed metrics agree)
Evidence: computed SNR (S1: 22dB, S2: 18dB) + amplitude statistics
Ignorance: 20.7% (elevated: 1 auto-remediation applied)
Note: Initial response rejected — SNR claim required computation.
      Regenerated with actual SNR values. See lineage for details.
Chain: 15 activities, 1 remediated, 0 warnings
Lineage: [View DAG →]
─────────────────────────────────────────────
```

---

## 7. Architecture Layers

### 7.1 Implementation Structure

```
verity/
├── core/                          # Pure Python, zero external deps
│   ├── __init__.py
│   ├── activity.py                # ActivityInstance, ActivityDAG
│   ├── ds_engine.py               # MassFunction, combination, propagation
│   ├── rule_engine.py             # ValidationRule, RuleEngine, enforcement
│   ├── mass_functions.py          # Real-data-driven mass computation (Section 5)
│   └── templates.py               # Activity Templates (Section 3.5)
│
├── integration/                   # Connects VERITY to GeoAgent
│   ├── __init__.py
│   ├── chat_interceptor.py        # Auto-creates ActivityInstance per tool call
│   ├── validation_pipeline.py     # Runs rules on Claude output
│   └── remediation.py             # Auto-remediation loop (max 2 retries)
│
├── persistence/                   # Storage adapters
│   ├── __init__.py
│   ├── local_store.py             # SQLite for DAG + mass functions
│   ├── osdu_adapter.py            # Maps to OSDU Activity WPC
│   └── export.py                  # JSON / W3C PROV export
│
└── tests/                         # Full test coverage
    ├── test_ds_engine.py           # DS math unit tests
    ├── test_rule_engine.py         # Rule evaluation tests
    ├── test_mass_functions.py      # Mass computation from real data
    ├── test_activity_dag.py        # DAG construction + traversal
    ├── test_scenarios.py           # E2E scenario tests
    └── test_osdu_adapter.py        # OSDU mapping tests
```

### 7.2 Integration Points

| GeoAgent Component | VERITY Integration |
|---|---|
| `chat.py` (tool dispatch) | `chat_interceptor` wraps every tool call in an ActivityInstance |
| `chat.py` (response delivery) | `validation_pipeline` runs rules before sending to user |
| `chat.py` (streaming) | VERITY footer appended to final response |
| `vds_client.py` (extraction) | Extraction stats feed mass function computation |
| `osdu_activity.py` (existing) | Replaced by VERITY's `osdu_adapter` |
| `seismic_cop.py` (existing) | Rules formalized into VERITY rule structure |
| `SettingsModal.tsx` | Granularity selector, VERITY enable/disable |
| `ChatPage.tsx` | New LineagePanel option, ConfidenceBadge in messages |

### 7.3 UX Components

**ConfidenceBadge** — inline in chat message:
```
[Bel: 82.7%, Pl: 99.2%]  ████████████████░░ HIGH
```

Color coding:
- GREEN (Bel ≥ 70%): High confidence
- YELLOW (40% ≤ Bel < 70%): Moderate confidence
- RED (Bel < 40%): Low confidence
- ORANGE border when K ≥ 0.15: Conflict detected

**VERITY Footer** — collapsible section below response (see scenario examples above)

**LineagePanel** — right-side panel (alongside Map/3D/ScaleOut):
- DAG visualization with nodes colored by confidence
- Edges showing parent-child relationships
- Click node → detail card with mass function, validation result, data refs
- Remediated nodes shown with distinct repair icon
- Conflict edges highlighted in orange
- Export DAG as JSON

---

## 8. Persistence Schema (SQLite)

```sql
CREATE TABLE activity_instances (
    id TEXT PRIMARY KEY,
    template_id TEXT NOT NULL,
    name TEXT NOT NULL,
    compute_tier TEXT NOT NULL,
    session_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed',
    m_h REAL NOT NULL,
    m_not_h REAL NOT NULL,
    m_theta REAL NOT NULL,
    belief REAL,
    plausibility REAL,
    conflict_k REAL,
    validation_tier TEXT,
    remediation_attempted INTEGER DEFAULT 0,
    remediation_succeeded INTEGER DEFAULT 0,
    parameters_json TEXT,
    input_refs_json TEXT,
    output_refs_json TEXT,
    validation_json TEXT,
    timestamp_start TEXT NOT NULL,
    timestamp_end TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE activity_edges (
    parent_id TEXT NOT NULL,
    child_id TEXT NOT NULL,
    PRIMARY KEY (parent_id, child_id),
    FOREIGN KEY (parent_id) REFERENCES activity_instances(id),
    FOREIGN KEY (child_id) REFERENCES activity_instances(id)
);

CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    user_query TEXT,
    final_belief REAL,
    final_plausibility REAL,
    final_conflict_k REAL,
    node_count INTEGER,
    remediation_count INTEGER,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX idx_session ON activity_instances(session_id);
CREATE INDEX idx_template ON activity_instances(template_id);
CREATE INDEX idx_parent ON activity_edges(parent_id);
CREATE INDEX idx_child ON activity_edges(child_id);
```

---

## 9. OSDU Mapping

When OSDU is available, each ActivityInstance maps to:

```json
{
    "kind": "osdu:wks:work-product-component--Activity:1.2.0",
    "data": {
        "Name": "<activity name>",
        "Source": "GeoAgent/VERITY",
        "Description": "<activity description>",
        "ActivityTemplateID": "<template reference>",
        "ParentActivityID": "<parent OSDU ID>",
        "Parameters": [
            {"Title": "ComputeTier", "StringParameter": "local"},
            {"Title": "InputRef", "StringParameter": "sd://opendes/converter/..."}
        ],
        "ExtensionProperties": {
            "VERITY": {
                "mass_function": {"m_h": 0.49, "m_not_h": 0.0, "m_theta": 0.51},
                "belief": 0.827,
                "plausibility": 0.992,
                "conflict_k": 0.038,
                "validation_tier": "PASS",
                "remediation_attempted": false,
                "session_id": "<session UUID>"
            }
        }
    }
}
```

The VERITY data lives in `ExtensionProperties.VERITY` — OSDU stores it but doesn't interpret it. VERITY's own DAG traversal and DS computation operate on the local SQLite store for performance; OSDU sync is background/eventual.

---

## 10. What Is NOT in MVP

- Context-adaptive calibration (80-dimensional feature vector, analogue retrieval)
- Lineage-aware re-interpretation (forward traversal for staleness)
- Well data cross-reference (no Well DDMS in current OSDU instance)
- Formation name validation against OSDU reference data
- W3C PROV export
- Multi-session lineage (each conversation is independent DAG)
- Cloud-burst HPC dispatch
- Feedback loop for weight matrix refinement
