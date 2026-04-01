# Well-Seismic Correlation Mass Functions

## Purpose

This document defines Dempster-Shafer mass functions derived from well-seismic integration — the evidence that connects subsurface measurements (wells) with remote sensing (seismic). These complement the 7 existing seismic-only mass functions in VERITY_SDD.md Section 5.

The existing mass functions (5.2–5.7) operate entirely within the seismic domain. Well data introduces a fundamentally different evidence type: direct physical measurement at a point vs. indirect imaging of a volume. When these two agree, confidence is much higher than either alone. When they disagree, the conflict is highly informative.

---

## Existing Mass Functions (from VERITY SDD)

For reference, the 7 existing mass function types and what they measure:

| # | Name | Domain | What it measures | Max m(H) |
|---|------|--------|-----------------|----------|
| 5.2 | Seismic Extraction | Seismic | Data quality of the extracted section (dynamic range, null traces) | 0.70 |
| 5.3 | Amplitude Analysis | Seismic | Statistical significance of an amplitude anomaly (sigma units) | 0.60 |
| 5.4 | Lateral Continuity | Seismic | Whether an anomaly persists across adjacent lines | 0.55 |
| 5.5 | Coherence/Discontinuity | Seismic | Structural break evidence from coherence drop | 0.55 |
| 5.6 | SNR Computation | Seismic | Signal-to-noise ratio from explicit computation | 0.70 |
| 5.7 | Interpretation | LLM | Validation pass rate of Claude's geological interpretation | 0.50 |
| 5.8 | Dempster Combination | Math | Merging multiple sources via Dempster's rule | N/A |

**Key observation:** All seismic mass functions cap well below 1.0. A single seismic section (5.2) caps at 0.70. An amplitude anomaly (5.3) caps at 0.60. This reflects a fundamental geophysical truth: seismic is an indirect measurement. You're imaging acoustic impedance contrasts, not directly measuring rock properties. Ambiguity is inherent.

Well data is different. A GR log directly measures natural radioactivity. A core sample directly measures porosity. These are ground truth — but only at a single point. The mass functions below reflect this: well measurements have higher potential belief but are spatially limited.

---

## Well-Seismic Mass Function Types

### WS-1: Trace-Log Correlation

**Claim being evaluated:** "The seismic response at this well location is consistent with the well's measured rock properties."

**Inputs (all computed from real data):**
- `correlation_r`: Pearson correlation coefficient between seismic trace and resampled log curve
- `n_samples`: number of overlapping samples used in the correlation
- `method`: "direct" (GR, RHOB, NPHI) or "reflection_coefficient" (DT/DTS)
- `curve_name`: which log curve was used

**Why the method matters:**

Seismic measures *reflectivity* — the contrast between adjacent layers, not absolute rock properties. A sonic log (DT) converted to reflection coefficients is the physically correct comparison because both now measure the same thing. A GR log measures radioactivity, which correlates with lithology, which correlates with impedance — but through two levels of indirection. The method determines how much belief the correlation deserves.

**Computation:**

```
# Method weight: reflection_coefficient is the physically correct comparison
If method == "reflection_coefficient":
    method_weight = 1.0      # direct physics comparison
else:
    method_weight = 0.7      # indirect proxy correlation

# Sample count weight: more overlap = more reliable correlation
# Minimum useful correlation needs ~30 samples (statistics)
# The weight scales with log10 of sample count — diminishing returns
If n_samples < 30:
    sample_weight = n_samples / 30   # linear ramp up to minimum
else:
    sample_weight = min(1.0, 0.7 + 0.3 * log10(n_samples / 30))

# SNR-adaptive correlation thresholds
#
# The "strong/moderate/weak" r boundaries are not absolute — they depend
# on the seismic data quality. In noisy land data (low SNR), achieving
# r=0.5 is remarkable. In pristine marine data (high SNR), r=0.5 is
# mediocre. The seismic extraction mass function (5.2) and SNR mass
# function (5.6) already quantify data quality. Use them to shift the
# correlation thresholds.
#
# seismic_quality: m(H) from mass function 5.2 or 5.6, range [0.15, 0.70]
# This represents how "easy" it should be to see a good correlation.
# High quality → thresholds stay as-is (we expect good r)
# Low quality → thresholds shift down (lower r is still meaningful)

If seismic_quality is available:
    # quality_factor: 1.0 for best quality (thresholds unchanged),
    # down to 0.6 for worst quality (thresholds shifted 40% lower)
    quality_factor = 0.6 + 0.4 × (seismic_quality.m(H) / 0.70)
    quality_factor = clamp(quality_factor, 0.6, 1.0)
else:
    quality_factor = 1.0   # no quality info → conservative (use base thresholds)

# Correlation strength → belief (thresholds scaled by quality_factor)
abs_r = |correlation_r|
strong_threshold  = 0.7 × quality_factor    # e.g., 0.42 for poor data
moderate_threshold = 0.5 × quality_factor   # e.g., 0.30 for poor data
weak_threshold    = 0.3 × quality_factor    # e.g., 0.18 for poor data
marginal_threshold = 0.15 × quality_factor  # e.g., 0.09 for poor data

If abs_r >= strong_threshold:
    base_belief = 0.75      # strong agreement between well and seismic
    base_disbelief = 0.02
elif abs_r >= moderate_threshold:
    base_belief = 0.55      # moderate agreement
    base_disbelief = 0.05
elif abs_r >= weak_threshold:
    base_belief = 0.35      # weak agreement — detectable but not convincing
    base_disbelief = 0.15
elif abs_r >= marginal_threshold:
    base_belief = 0.20      # marginal — could be coincidence
    base_disbelief = 0.25
else:
    base_belief = 0.10      # essentially uncorrelated
    base_disbelief = 0.30

m(H)  = base_belief × method_weight × sample_weight
m(¬H) = base_disbelief × sample_weight
m(Θ)  = 1.0 - m(H) - m(¬H)
```

**Why these thresholds:**

- The 0.75 cap (higher than any seismic-only mass function) reflects that well-seismic tie is the strongest single evidence type in subsurface interpretation. When your well log directly predicts the seismic response, that's near-ground-truth confirmation.
- The `method_weight` of 0.7 for direct correlation (GR vs trace) reflects the two levels of indirection: GR → lithology → impedance → reflectivity. Each step adds uncertainty.
- The `sample_weight` using log10 reflects diminishing returns: going from 30 to 300 samples matters a lot, going from 3000 to 30000 barely matters.
- `abs_r >= 0.7` (at full quality) corresponds to R² >= 0.49 — the signal explains nearly half the variance. In noisy seismic data with imperfect depth-to-time conversion, this is genuinely strong.
- Below r=0.15, the correlation is within the range you'd expect from random signals. Any apparent agreement is likely coincidence.

**Why SNR modulation:**

The correlation thresholds shift based on seismic data quality because the achievable correlation depends on the noise floor. In a pristine deepwater marine survey (SNR 25dB, quality_factor≈1.0), r=0.5 is underwhelming — the data is clean enough that a real geological signal should produce r>0.7. In noisy land seismic with surface multiples and statics problems (SNR 8dB, quality_factor≈0.7), r=0.35 (which maps to the "moderate" threshold at 0.5×0.7=0.35) is genuinely impressive — the signal is getting through despite the noise.

This cross-modulation between mass functions (5.2/5.6 feeding into WS-1) is a key architectural principle: evidence sources are not independent silos. The seismic quality context changes what constitutes "good" correlation, and the DS framework encodes this naturally.

**What this means for the user:**

A high WS-1 mass function tells the geoscientist: "The seismic at this well location is doing what the well predicts it should. Interpretations extrapolated from this well into the seismic are on solid ground."

A low WS-1 mass function with high ignorance tells them: "We can't confirm that the seismic and well agree here. This could mean: (a) the depth-to-time conversion is inaccurate, (b) the seismic is too noisy at this location, (c) the well has borehole effects corrupting the logs, or (d) the geology between the well bore and the seismic sampling point is heterogeneous. Further investigation needed."

---

### WS-2: Reflector-Boundary Alignment

**Claim being evaluated:** "The formation boundaries identified from well data correspond to reflectors visible in the seismic."

**Inputs (all computed from real data):**
- `n_tops`: number of formation tops from the well
- `n_aligned`: number of tops where a seismic amplitude extremum (peak or trough) exists within ±1 sample of the top's TWT position
- `mean_offset_ms`: average TWT offset between top position and nearest extremum
- `sample_interval`: seismic sample interval (from VDS metadata)

**How to compute "aligned":**

For each formation top at TWT position `t`:
1. Extract the seismic trace at the well's IL/XL
2. Find the nearest amplitude peak or trough to `t` (local extremum within ±2 samples)
3. If an extremum exists within ±1 sample: aligned. If within ±2 samples: partially aligned. Beyond: not aligned.

The ±1 sample window is not arbitrary — it's the Nyquist resolution limit. The seismic wavelet has finite bandwidth, so a sharp formation boundary maps to a reflector peak/trough within ±half-wavelength of the true position. At 4ms sampling and ~30Hz dominant frequency, half-wavelength ≈ 16ms ≈ 4 samples. Using ±1 sample (±4ms) as "aligned" is conservative.

**Computation:**

```
alignment_ratio = n_aligned / n_tops

If alignment_ratio >= 0.8:
    m(H) = 0.70       # most tops align with reflectors
    m(¬H) = 0.02
elif alignment_ratio >= 0.5:
    m(H) = 0.45       # partial alignment — some tops in transparent zones
    m(¬H) = 0.10
elif alignment_ratio >= 0.3:
    m(H) = 0.25       # poor alignment — depth conversion or data quality issue
    m(¬H) = 0.25
else:
    m(H) = 0.10       # tops don't correspond to reflectors
    m(¬H) = 0.40

# Offset penalty: large systematic offset suggests depth-time conversion error
If mean_offset_ms > 2 × sample_interval:
    m(H) *= 0.8       # 20% penalty for systematic shift
    m(Θ) adjustment   # shift belief to ignorance, not disbelief

m(Θ) = 1.0 - m(H) - m(¬H)
```

**Why these thresholds:**

- 80% alignment is excellent. Not all formation tops produce reflectors — gradational contacts (e.g., shale grading into siltstone) may not generate a detectable impedance contrast. So 100% alignment is not expected.
- 50% alignment is concerning but has geological explanations: thin beds below tuning thickness, subtle lithology changes, or wells in structurally complex areas.
- The offset penalty addresses a systematic problem: if all tops are consistently 20ms off from the nearest reflector, the checkshot data or velocity model is wrong. This isn't disbelief (the boundaries are real), it's ignorance (our positioning is uncertain).

**What this means for the user:**

High WS-2 tells the geoscientist: "The well's formation picks are visible as reflectors. You can confidently tie this well to the seismic section and extrapolate horizon picks away from the well."

Low WS-2 with high disbelief tells them: "The formation tops don't match reflectors. Either the tops are picked wrong, the depth-to-time conversion is off, or the seismic resolution can't resolve these boundaries. Don't trust horizon picks extrapolated from this well without further investigation."

---

### WS-3: Borehole Condition Quality

**Claim being evaluated:** "The well log data at this location is reliable and can be used as ground truth."

**Inputs (all computed from real log data):**
- `cali_values`: caliper log readings (borehole diameter)
- `bs_values`: bit size values (nominal hole diameter)
- Both in the same units, at the same depths

**Why this matters:**

Every well-derived mass function (WS-1, WS-2, WS-4, WS-5) assumes the log data is reliable. But in washed-out zones (CALI >> BS), the logging tool is not in contact with the formation wall, and readings are unreliable. A density log (RHOB) in a 16-inch washout of a 12.25-inch hole is measuring mud, not rock. Using that RHOB to compute impedance and correlate with seismic produces garbage correlation — but the garbage might accidentally look good or bad, giving false confidence either way.

WS-3 is a *modifier* — it doesn't produce evidence for a geological claim, it modulates the reliability of ALL other well-derived evidence.

**Computation:**

```
# For each depth sample, compute washout ratio
washout = (cali - bs) / bs   # 0 = gauge hole, positive = washout

# Fraction of well that is in good condition
good_ratio = count(washout < 0.15) / total_count
# 15% enlargement is the industry threshold for "in gauge"

If good_ratio >= 0.9:
    m(H) = 0.85       # excellent borehole — logs are trustworthy
    m(¬H) = 0.01
elif good_ratio >= 0.7:
    m(H) = 0.65       # mostly good — some washout zones to flag
    m(¬H) = 0.05
elif good_ratio >= 0.5:
    m(H) = 0.40       # problematic — half the well is washed out
    m(¬H) = 0.15
else:
    m(H) = 0.15       # bad hole — log data largely unreliable
    m(¬H) = 0.35

m(Θ) = 1.0 - m(H) - m(¬H)
```

**Why these thresholds:**

- 15% enlargement is the standard petrophysical cutoff. Below this, tools maintain wall contact and readings are valid.
- 90% in-gauge is excellent — nearly the entire well is usable.
- Below 50%, most of the well has borehole problems. The well "ground truth" isn't ground truth anymore — it's measuring drilling fluid properties.

**How it modifies other mass functions:**

WS-3 does NOT combine with WS-1/WS-2 via Dempster's rule (they're not independent evidence for the same claim). Instead, it acts as a *scaling factor*:

```
m_adjusted(H) = m_original(H) × borehole_quality.m(H)
m_adjusted(Θ) = increased by the difference  # uncertainty absorbed as ignorance
```

This means: if borehole quality is poor (m(H)=0.15), even a perfect correlation (WS-1 m(H)=0.75) gets reduced to m(H) ≈ 0.11. The correlation might look good, but we don't trust the data it's based on.

---

### WS-4: Stratigraphic Order Consistency

**Claim being evaluated:** "The formation tops from this well are geologically valid."

**Inputs (from OSDU formation tops):**
- `tops`: list of {name, measured_depth} ordered by depth
- `expected_order`: regional stratigraphic column for this basin

**Why this matters:**

This is the simplest and most powerful well validation. In the North Sea, Nordland Group is always above Hordaland, which is above Rogaland, which is above Shetland. If a well has Shetland above Nordland, either the picks are wrong or the well penetrated a major thrust fault (which would be documented). This catches:
- Hallucinated or misidentified formation names
- Tops picked at wrong depths
- Data entry errors in the source database

**Additional inputs for structural context:**
- `coherence_discontinuity`: m(H) from mass function 5.5, if available for this well's location
- `well_deviation`: maximum wellbore inclination from vertical (from trajectory data)
- `structural_complexity_flag`: automatically derived (see below), NOT manually set

**Computation:**

```
# Check each adjacent pair of tops for correct stratigraphic order
n_pairs = len(tops) - 1
n_correct = count of pairs where deeper top is stratigraphically younger
n_violations = n_pairs - n_correct

# Structural complexity detection — evidence-based, not manual
# If the seismic shows fault signatures near this well, or the well is
# highly deviated, violations may be geological discoveries, not errors.
structural_evidence = False
If coherence_discontinuity is not None and coherence_discontinuity.m(H) >= 0.4:
    structural_evidence = True    # seismic shows faults near this well
If well_deviation >= 60:
    structural_evidence = True    # highly deviated well — may cross faults

If n_violations == 0:
    m(H) = 0.80       # all tops in correct order
    m(¬H) = 0.01
elif n_violations <= 1:
    If structural_evidence:
        # One reversal WITH structural evidence — plausible thrust/fault
        m(H) = 0.60   # elevated: reversal is geologically explainable
        m(¬H) = 0.05
        m(Θ) = 0.35   # ignorance: is it a real structure or a data error?
    else:
        m(H) = 0.50   # one reversal without structural context
        m(¬H) = 0.15
elif n_violations <= 2:
    If structural_evidence:
        m(H) = 0.35   # possible but increasingly unlikely to all be structural
        m(¬H) = 0.20
    else:
        m(H) = 0.25   # multiple reversals — data quality issue likely
        m(¬H) = 0.40
else:
    m(H) = 0.05       # systematic disorder — data is unreliable
    m(¬H) = 0.70      # even in thrust belts, 3+ random reversals is bad data

m(Θ) = 1.0 - m(H) - m(¬H)
```

**Why these thresholds:**

- Zero violations gets 0.80 (not 1.0) because correct order is *necessary* but not *sufficient* — the tops could be in order but at wrong depths.
- One violation WITH structural evidence (fault signatures on seismic OR highly deviated well) gets elevated belief: the reversal has a geological explanation. The ignorance reflects that we can't distinguish a real thrust from a data error without more investigation.
- One violation WITHOUT structural evidence gets lower belief: nothing in the surrounding data supports the reversal being real.
- 3+ violations is almost certainly bad data even in thrust belts. Real structural complexity produces localized, predictable reversals (e.g., one repeated section from a thrust), not random scrambling.

**Note on expected_order:**

The stratigraphic column is NOT hardcoded per-basin. It is derived from the well data itself: if 15 of 17 wells in the dataset show the same ordering, that IS the expected order. A well that disagrees with 15 others is the outlier. This makes WS-4 generic across any basin — no Volve-specific knowledge required.

**Note on structural_complexity_flag:**

This is NEVER a manual toggle. It is automatically derived from two independent data sources: (1) seismic coherence analysis at the well location (mass function 5.5), and (2) wellbore trajectory deviation. If either indicates structural complexity, the system adjusts its interpretation of stratigraphic violations. This prevents the system from penalizing geologically valid discoveries while still catching genuine data errors in structurally simple areas.

---

### WS-5: Data Coverage Completeness

**Claim being evaluated:** "We have sufficient well data to support this interpretation."

**Inputs (from OSDU well data):**
- `available_curves`: list of curve mnemonics in the well
- `depth_coverage`: for each curve, the fraction of the interpretation zone that has non-null data
- `interpretation_type`: what kind of interpretation is being made

**Why this matters:**

An interpretation of "this is a sand" based on GR + RHOB + NPHI + DT (four independent lithology indicators all agreeing) is much stronger than one based on GR alone. Similarly, a correlation with the seismic using DT (the physically correct curve) is stronger than using GR (a proxy).

This mass function doesn't evaluate whether the data agrees — it evaluates whether we *have enough data to even ask the question*.

**Computation:**

```
# Weight curves by their relevance to seismic interpretation
curve_weights = {
    "DT": 1.0,    # sonic — directly measures velocity (impedance = RHOB × V)
    "DTS": 0.9,   # shear sonic — used for AVO
    "RHOB": 0.9,  # density — the other half of impedance
    "GR": 0.5,    # lithology proxy — indirect
    "NPHI": 0.4,  # porosity — indirect
    "SP": 0.3,    # spontaneous potential — indirect
    "RT": 0.2,    # resistivity — fluid indicator, not impedance
}

# Compute weighted coverage
total_weight = 0
achieved_weight = 0
for curve in available_curves:
    w = curve_weights.get(curve.upper(), 0.1)
    total_weight += w
    achieved_weight += w × depth_coverage[curve]

coverage_score = achieved_weight / max(total_weight, 1.0)

If coverage_score >= 0.7:
    m(H) = 0.70       # rich well data — strong basis for interpretation
    m(¬H) = 0.02
elif coverage_score >= 0.4:
    m(H) = 0.45       # partial data — some curves missing or sparse
    m(¬H) = 0.05
elif coverage_score >= 0.2:
    m(H) = 0.25       # minimal data — interpretation thinly supported
    m(¬H) = 0.10
else:
    m(H) = 0.10       # insufficient data
    m(¬H) = 0.15

m(Θ) = 1.0 - m(H) - m(¬H)
```

**Why these weights:**

The weights reflect how directly each curve contributes to seismic interpretation:
- DT (1.0): velocity is literally what seismic measures. This is the gold standard.
- RHOB (0.9): density × velocity = impedance. Having both DT and RHOB gives you acoustic impedance directly.
- GR (0.5): a lithology indicator that *correlates* with impedance but doesn't *measure* it. Useful, not definitive.
- RT (0.2): resistivity tells you about fluid content, not mechanical properties. Relevant for AVO interpretation but not standard well-seismic tie.

---

## How These Combine with Existing Mass Functions

### Scenario: Well-Seismic Tie Interpretation

User asks: "Is the reservoir sand at well F-11 B visible as a seismic anomaly?"

**Evidence chain:**

```
[1] Extract seismic trace at F-11 B              → 5.2 Seismic Extraction
[2] Compute GR-trace correlation                  → WS-1 Trace-Log Correlation
[3] Check formation top alignment with reflectors → WS-2 Reflector-Boundary Alignment
[4] Check borehole condition                       → WS-3 Borehole Quality (modifier)
[5] Check stratigraphic order                      → WS-4 Stratigraphic Order
[6] Assess data coverage                           → WS-5 Data Coverage
[7] Claude interprets the combined evidence        → 5.7 Interpretation
```

**Combination strategy:**

Not all of these combine via Dempster's rule. They fall into three categories:

**Category A — Independent evidence for the claim (combine via Dempster):**
- 5.2 (seismic data quality) + WS-1 (trace-log correlation) + WS-2 (reflector alignment)
- These are three independent tests of the same hypothesis. If all agree → concentrated belief. If they conflict → K rises.

**Category B — Modifiers (scale other mass functions):**
- WS-3 (borehole quality): scales WS-1 and WS-2 before they enter Dempster combination
- WS-5 (data coverage): scales the overall well-derived evidence weight

**Category C — Validators (gate the output):**
- WS-4 (stratigraphic order): if this fails (m(¬H) high), it casts doubt on ALL well-derived evidence, not just one claim. It's a meta-check.
- 5.7 (interpretation validation): gates whether the output is delivered at all.

**Worked example with realistic values:**

Assume:
- Seismic extraction: good quality, dynamic_range=36dB → m(H)=0.49, m(¬H)=0.0, m(Θ)=0.51
- GR-trace correlation: r=0.42 (moderate), direct method, 634 samples
  - base_belief = 0.35, method_weight=0.7, sample_weight=0.93
  - → m(H)=0.23, m(¬H)=0.14, m(Θ)=0.63
- Reflector alignment: 22 of 27 tops aligned (81%)
  - → m(H)=0.70, m(¬H)=0.02, m(Θ)=0.28
- Borehole quality: 92% in gauge
  - → modifier m(H)=0.85
- Stratigraphic order: all correct
  - → m(H)=0.80 (validator passes)
- Data coverage: GR full, RHOB partial, no DT
  - → m(H)=0.45, coverage_score≈0.45

**Step 1: Apply modifiers**
- WS-1 adjusted: m(H) = 0.23 × 0.85 = 0.20, m(¬H)=0.14, m(Θ)=0.66
- WS-2 adjusted: m(H) = 0.70 × 0.85 = 0.60, m(¬H)=0.02, m(Θ)=0.38

**Step 2: Dempster combination of independent evidence**

Combine 5.2 (seismic quality) + adjusted WS-1 (correlation) + adjusted WS-2 (alignment):

5.2 + WS-1:
- K = 0.49×0.14 + 0.0×0.20 = 0.069
- m_c(H) = (0.49×0.20 + 0.49×0.66 + 0.51×0.20) / 0.931 = 0.523 / 0.931 = 0.562
- m_c(¬H) = (0.0×0.14 + 0.0×0.66 + 0.51×0.14) / 0.931 = 0.071 / 0.931 = 0.076
- m_c(Θ) = (0.51×0.66) / 0.931 = 0.337 / 0.931 = 0.362

Above + WS-2:
- K = 0.562×0.02 + 0.076×0.60 = 0.011 + 0.046 = 0.057
- m_c(H) = (0.562×0.60 + 0.562×0.38 + 0.362×0.60) / 0.943 = 0.768 / 0.943 = 0.814
- m_c(¬H) = (0.076×0.02 + 0.076×0.38 + 0.362×0.02) / 0.943 = 0.037 / 0.943 = 0.039
- m_c(Θ) = (0.362×0.38) / 0.943 = 0.138 / 0.943 = 0.146

**Step 3: Final result**
- Belief: 81.4%
- Plausibility: 96.1%
- Conflict K: 0.057 (low — evidence agrees)
- Ignorance: 14.6%

**Interpretation:** The seismic data quality is good, the formation tops align well with reflectors (strong evidence), but the GR-to-trace correlation is only moderate (GR is an indirect proxy). The low conflict means the evidence is consistent. The 14.6% ignorance gap would be reduced by computing a DT-based reflection coefficient correlation (WS-1 with method_weight=1.0) — this is the actionable recommendation.

---

## Conflict Diagnostics

Dempster's combination rule produces a conflict factor K that measures disagreement between evidence sources. The VERITY patent flags K thresholds (Section 1, Component 8): K < 0.15 agree, K 0.15–0.35 flag, K >= 0.35 suspend.

But K alone is not enough. *Which* sources conflict, and *what* the conflict pattern means geophysically, is critical diagnostic information. The system must not just flag "high conflict" — it must explain *why* and suggest *what to do about it*.

### Diagnostic Patterns

**Pattern 1: High WS-1 (correlation) + Low WS-2 (alignment) → "Stretch-and-Squeeze"**

K will be elevated because the log *amplitudes* track the seismic but the *event positions* don't match. This is the classic symptom of an incorrect velocity model — the depth-to-time conversion is wrong in certain intervals, compressing or stretching the log relative to the seismic.

```
Diagnostic: "Velocity model mismatch detected"
Evidence:   WS-1 r=0.65 (strong), WS-2 alignment=35% (poor)
Conflict:   K = 0.28 (moderate-high)
Action:     "Checkshot data may be sparse in the misaligned interval.
            Consider: (1) Acquire VSP data, (2) Use sonic log integration
            for time-depth calibration, (3) Apply stretch/squeeze correction."
```

This requires human intervention — an automated system cannot resolve velocity model errors.

**Pattern 2: Low WS-1 (correlation) + High WS-2 (alignment) → "Right Events, Wrong Amplitudes"**

The formation tops sit on reflectors (structural match), but the amplitude magnitudes don't correlate with the log values. This typically means:
- The log curve used is not the right proxy (e.g., GR doesn't track impedance in carbonates)
- The seismic has amplitude-preserving processing issues (AGC artifacts, scaling problems)
- The well has borehole effects corrupting absolute log readings

```
Diagnostic: "Structural tie good, amplitude tie poor"
Evidence:   WS-1 r=0.15 (negligible), WS-2 alignment=85% (excellent)
Conflict:   K = 0.18 (moderate)
Action:     "Formation positions are well-calibrated but amplitude response
            doesn't match log predictions. Consider: (1) Use DT-based
            reflection coefficient instead of GR, (2) Check for AGC
            artifacts in the seismic processing, (3) Check borehole quality
            (WS-3) in the correlation interval."
```

**Pattern 3: High WS-1 + High WS-2 + Low WS-4 (stratigraphic order) → "Good Data, Bad Picks"**

The seismic-well tie is excellent but the formation names/depths in OSDU are in the wrong order. The most likely cause: the formation tops were entered incorrectly in the source database, or the well penetrated a fault that the picks don't account for.

```
Diagnostic: "Seismic tie excellent but formation picks inconsistent"
Evidence:   WS-1 r=0.72 (strong), WS-2 alignment=90%, WS-4 violations=2
Conflict:   K = 0.12 (low between WS-1/WS-2, but WS-4 raises concern)
Action:     "The seismic and well data agree strongly, but 2 formation
            tops are in incorrect stratigraphic order. Review the picks
            for [specific formation names] at [specific depths]. The
            seismic tie quality suggests the data is good — the issue
            is likely in the formation identification, not the
            measurements."
```

### Implementation Note

These diagnostics are generated by pattern matching on the mass function results AFTER Dempster combination. They are NOT additional mass functions — they are interpretive overlays that translate the mathematical conflict into geophysical language. The conflict factor K triggers the diagnostic; the pattern of contributing mass functions determines which message to show.

The diagnostic messages reference specific actions (acquire VSP, check borehole quality, review picks) because high conflict always has a cause, and the pattern of agreement/disagreement narrows the possible causes.

### K Thresholds and Behavior

| K Range | Label | System Behavior |
|---------|-------|----------------|
| K < 0.15 | Low | Sources agree. Proceed with combined belief. |
| 0.15 ≤ K < 0.35 | Moderate | Flag to user. Run diagnostic pattern matching. Show specific conflict explanation. Proceed with combined result but annotate with diagnostic. |
| K ≥ 0.35 | High | Suspend automated interpretation. Show conflict explanation. Require human review before proceeding. The evidence sources fundamentally disagree — the combined result is mathematically valid but geophysically unreliable. |

---

## Design Principles

1. **Every threshold has a "Why"** — grounded in geophysics, signal processing, or statistics. No arbitrary numbers.

2. **Caps reflect fundamental limits** — a single well-seismic correlation can't prove a geological model (cap at 0.75). Multiple corroborating sources are needed for high belief.

3. **Ignorance is not failure** — high m(Θ) means "get more data," not "the interpretation is wrong." The gap between Bel and Pl tells the user exactly how much additional evidence would help.

4. **Modifiers vs. combiners** — borehole quality and data coverage modify the strength of well evidence *before* it enters Dempster combination. They're not independent evidence for the geological claim.

5. **Method awareness** — the physics of the measurement determines how much belief it deserves. A reflection coefficient correlation (DT) gets full weight because it compares like with like. A GR correlation gets 70% because it's an indirect proxy.

6. **No basin-specific knowledge** — stratigraphic order is derived from the data, not hardcoded. Curve weights are based on measurement physics, not field-specific calibration. The system works for Volve, Gullfaks, or any other field.

7. **Cross-modulation between mass functions** — evidence sources are not independent silos. Seismic data quality (5.2/5.6) shifts the correlation thresholds in WS-1. Coherence analysis (5.5) informs the structural complexity assessment in WS-4. The DS framework encodes these dependencies naturally.

8. **Conflict is diagnostic, not just numeric** — K > 0.15 triggers pattern matching against known geophysical failure modes. The system doesn't just say "sources disagree" — it explains the likely cause and recommends specific remediation steps.
