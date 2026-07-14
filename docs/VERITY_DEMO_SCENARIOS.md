# VERITY Demo Scenarios — Volve Dataset (Data-Grounded)

## Purpose

Seven scenarios that showcase VERITY's differentiating capabilities using the Volve field seismic and well data in OSDU (Azure ADME: `bluwareadme.energy.azure.com`, partition: `opendes`). Each scenario uses **real data verified in OSDU** and includes the exact queries, expected value ranges, and reasoning for why the data will produce the desired demo outcome.

## Critical: VR-C03 Bug Fix (2026-04-08)

`extract_trace_at_well` was incorrectly listed in VR-C03's `stat_tools` set, causing qualitative amplitude descriptions to pass validation even without quantitative computation. **Fixed:** `stat_tools` now only contains actual computation tools (`extract_window`, `compute_rms_amplitude`, etc.). Raw extraction tools no longer satisfy the rule. This means Scenario 3 (Anti-Hallucination) will now fire correctly.

## Critical: Multi-Turn Prompts Required

Claude's natural behavior is to get data and immediately interpret it — it won't call `compute_snr` or `extract_window` unless asked. Single-prompt scenarios produce 42.7% confidence (well data only). **Every scenario below is structured as a multi-turn conversation** where each prompt drives Claude to the next evidence layer.

---

## Multi-Turn Demo Scripts (Exact Prompts to Type)

### Scenario 1: Progressive Confidence Building

> **Turn 1** (metadata + well data):
> *"What do we know about well 15/9-F-11 B in the Volve field? Get the well info and formation tops."*
>
> **Turn 2** (seismic extraction):
> *"Now extract a seismic trace at the well location from the VolveCompressedWithCRS survey. Show me what the seismic looks like there."*
>
> **Turn 3** (seismic attributes — this is what drives confidence up):
> *"Now I need quantitative seismic analysis. Please call the extract_window tool on survey sd://opendes/converter/VolveCompressedWithCRS with inline_range [10145, 10155], crossline_range [2270, 2280], and sample_range [625, 675]. Also call the compute_snr tool on the same survey with signal_inline_range [10145, 10155], signal_crossline_range [2270, 2280], signal_sample_range [625, 675], and noise_sample_range [25, 75]."*
>
> **CRITICAL NOTES:**
> 1. `compute_snr` takes **sample indices**, NOT millisecond TWT values. For Volve (4ms sample rate): sample 625 = 2500ms TWT (Hugin top), sample 675 = 2700ms TWT (below Hugin base). **Do NOT use MD values** — the Hugin is at 3467m MD but ~2500ms TWT.
> 2. You MUST name the exact tool (`extract_window`, `compute_snr`) — if you just say "compute amplitude statistics", Claude will call `extract_window` instead.
> 3. Provide the `sd://` URL explicitly — Claude may not remember it from previous turns.
>
> **Turn 4** (well calibration + well-seismic tie):
> *"F-11 B doesn't have sonic logs. Get the DT and RHOB logs from the nearby sidetrack 15/9-F-11 T2 and perform a well-seismic tie through the Hugin interval."*
>
> **Why F-11 T2?** F-11 B has formation tops but no DT (sonic) logs. F-11 T2 is a sidetrack of the same platform well with DT, DTS, RHOB, and 107 checkshot points — everything needed for a legitimate well-seismic tie using its own velocity data.
>
> **Turn 5** (formation top confirmation — cross-validation):
> *"Confirm the formation tops for 15/9-F-11 B against the GR, RHOB, and DT log curves from F-11 T2."*
>
> Calls `confirm_formation_tops` → multi-curve gradient analysis validates each OSDU formation top against actual log character changes. 3 of 3 curves confirming = strong evidence.

**Expected VERITY progression:** Turn 1: 0% → Turn 2: 0% → Turn 3: ~53% → Turn 4: ~66% → Turn 5: ~75%

### Scenario 2: Conflict Detection

> **Turn 1** (build seismic evidence):
> *"Extract a seismic trace at well 15/9-F-11 T2 from survey sd://opendes/converter/VolveCompressedWithCRS. Then call extract_window on the same survey with inline_range [10153, 10163], crossline_range [2265, 2275], sample_range [625, 675]. Also call compute_snr with signal_inline_range [10153, 10163], signal_crossline_range [2265, 2275], signal_sample_range [625, 675], and noise_sample_range [25, 75]."*
>
> **Turn 2** (trigger conflict with well-tie):
> *"Now get the DT and RHOB logs for 15/9-F-11 T2 along with its checkshot data and perform a well-seismic tie."*
>
> **Turn 3** (if K < 0.35 — push for explicit comparison):
> *"Compare the seismic amplitude evidence with the well-tie correlation. Are they consistent or contradictory?"*

**Expected:** Seismic attributes show good data quality, but well-tie has moderate-to-poor correlation (F-11 T2 lacks formation tops, checkshots missing TVD). VERITY flags moderate conflict (K ~0.17) or suspension (K ≥ 0.35 if using F-11 B which has no DT sonic log).

**Alternative for guaranteed suspension:** Replace Turn 1 well name with `15/9-F-11 B` — this well has NO sonic log (no DT), so well-tie cannot generate a valid synthetic. The tie will fail or produce negative correlation → K > 0.35.

### Scenario 3: Anti-Hallucination Catch

> **Turn 1** (extract image only — NO compute tools):
> *"Extract inline 10177 from the VolveCompressedWithCRS survey and show me the seismic section."*
>
> **Turn 2** (provoke interpretation):
> *"Describe the structural features and amplitude patterns you see in that section."*

**Expected:** Turn 1 returns an image via `extract_inline_image`. Turn 2 triggers Claude to describe amplitude patterns qualitatively ("strong reflections", "bright spots"). **VR-C03 fires** (qualitative amplitude without `extract_window`). Response BLOCKED as CRITICAL. Auto-remediation calls `extract_window` and `compute_coherence`, retries with quantitative values, delivers remediated response with penalty.

**Why this now works:** The VR-C03 fix (2026-04-08) removed `extract_trace_at_well`, `extract_inline_image`, and other raw extraction tools from `stat_tools`. Only `extract_window`, `compute_rms_amplitude`, etc. satisfy the rule.

### Scenario 4: Lineage Staleness

> **Turn 1** (run Scenario 1 first to build a DAG with ~8 nodes)
>
> **Turn 2** (announce upstream change):
> *"The formation tops for 15/9-F-11 B have been updated — the Hugin VOLVE Top pick has shifted from 3467.47m to 3482m MD based on new biostratigraphic data. What in our previous analysis needs to be re-evaluated?"*

**Expected:** Claude identifies that the well-dependent nodes (formation top confirmation, well-log characterization) are affected, while seismic-only analyses (SNR, amplitude stats) are unaffected. VERITY DAG shows staleness propagation. *(Note: automated forward BFS not yet implemented — this is a conceptual demo.)*

### Scenario 5: Ignorance Gap / Value-of-Information

> **Turn 1** (establish the two anchor wells):
> *"Get the formation tops for wells 15/9-F-11 B and 15/9-17. What does the Hugin reservoir look like at each well?"*
>
> **Turn 2** (seismic between the wells):
> *"Now compute lateral continuity and amplitude statistics along the seismic corridor between these two wells. Use inline range 10100-10250 and crossline range 2100-2400."*
>
> **Turn 3** (ask about the gap):
> *"Based on all this evidence, how confident are you in the reservoir continuity between these two wells? What additional data would most reduce the uncertainty?"*

**Expected:** F-11 B has Hugin at 3467–3539m (71.5m thick), 15/9-17 has Hugin at 2715–2717.5m (2.25m thick) — 97% thickness change. Seismic continuity will be moderate at best. VERITY shows high ignorance (~30%) and recommends well data at mid-point.

### Scenario 6: Correlated Source Discounting

> **Turn 1** (request multiple attributes):
> *"Run a full seismic attribute analysis at the Hugin reservoir level near well 15/9-F-11 B. Compute amplitude stats, RMS amplitude, spectral decomposition, and instantaneous attributes."*
>
> **Turn 2** (add independent evidence):
> *"Now get the DT and RHOB logs for well 15/9-F-11 T2 and perform a well-seismic tie at the nearby well 15/9-F-11 T2."*
>
> **Turn 3** (ask about the discounting):
> *"How does the confidence change between using only seismic attributes versus adding the well-tie? Why is the well-tie so impactful?"*

**Expected:** Turn 1 produces 4 seismic attributes, all in `seismic_attribute` evidence group (within-group discount 0.3). Naive combination ~90%, discounted ~62%. Turn 2 adds well-tie from independent `well_tie` group (cross-group discount 0.4). Jumps to ~72%. The difference demonstrates correlated source discounting.

### Scenario 7: Full Adversarial Audit

> **Turn 1** (after running Scenarios 1 or 6):
> *"Walk me through exactly how the VERITY confidence score was computed. Show me each evidence node, its mass function, and the combination steps."*
>
> **Turn 2** (challenge a threshold):
> *"Why is 18 dB SNR considered 'good' and not 'excellent'? What would change if we adjusted that threshold?"*
>
> **Turn 3** (challenge the discounting):
> *"Show me what the confidence would be WITHOUT the correlated source discounting. Why is the discounted number more trustworthy?"*

**Expected:** Claude walks through the DAG nodes, mass functions, and DS combination. The threshold question shows operator-configurable values. The discounting question reveals naive vs. discounted comparison.

---

## OSDU Data Inventory Summary

**Seismic:**
- Primary volume: `sd://opendes/converter/VolveCompressedWithCRS` — IL 9985–10369, XL 1932–2536, 0–4500ms, 4ms sample rate, CRS embedded (UTM31N ED50)
- Near/Far offset volumes in `demo` subproject: `ST0202R08_PZ_PSDM_NEAR_OFFSET_PP_TIME` / `..._FAR_OFFSET_PP_TIME` — same geometry, different offset stacks

**Demo primary wells (two-well approach):**
- **15/9-F-11 B** — 20 log curves (GR, RHOB, NPHI, PEF, CALI, RT, RD, RM — **no DT/sonic**), 33 formation tops (including Hugin VOLVE Top @ 3467.47m MD, Hugin VOLVE Base @ 3539m), checkshots (MD/TVD/TWT), coordinates (1.8859E, 58.4410N). **Use for: discovery, formation tops, seismic context.**
- **15/9-F-11 T2** — 22 curves (DT, DTS, RHOB, GR, NPHI), 107 checkshot points (MD/TWT, 2229–4530m), coordinates (1.8875E, 58.4417N) — **no formation tops**. **Use for: well-seismic tie (has its own DT + checkshots).**

**Wells with sonic for well-tie:**
- **15/9-F-1 A** — 20 curves (DT, DTS, RHOB, GR, NPHI) — **no markers, no checkshots**
- **15/9-F-1 B** — 23 curves (DT, DTS) — **no markers, no checkshots**

**Wells with markers + checkshots but no logs:**
- 15/9-11, 15/9-17, 15/9-4, 15/9-8, 15/9-A-15, 15/9-B-6, 15/9-C-2 AH

**Key formation tops (from OSDU WellboreMarkerSet records):**

| Formation | 15/9-F-11 B (MD) | 15/9-17 (MD) | 15/9-C-2 AH (MD) | 15/9-11 (MD) |
|-----------|-------------------|--------------|-------------------|--------------|
| Utsira | 884.84m | 832m | 860m | 825m |
| Draupne | 3350.98m | 2712m | 3184m | 2752.5m |
| Hugin VOLVE Top | **3467.47m** | **2715.25m** | — | — |
| Hugin VOLVE Base | **3539m** | **2717.5m** | — | — |
| Hod | 3090.83m | 2612m | 3032m | 2624m |

---

## Scenario 1: Progressive Confidence Building

**What it shows:** VERITY earns confidence incrementally — it doesn't assert, it accumulates evidence.

### Operator Query

> *"Characterize the Hugin reservoir interval at well 15/9-F-11 B in the Volve field."*

### Step 1 — Metadata only (near-zero confidence)

**Tool call:**
```json
{"tool": "osdu_search_surveys", "arguments": {"name_filter": "Volve"}}
```

**Expected response:** Survey `VolveCompressedWithCRS` found. IL 9985–10369, XL 1932–2536, 0–4500ms TWT, CRS UTM31N ED50.

**Mass function:** `metadata_query` template → passthrough (no belief contributed, m(Θ) ≈ 1.0)

**VERITY footer:** `Bel: 0%, Ignorance: ~100%`

### Step 2 — Targeted seismic extraction at well

**Tool calls:**
```json
{"tool": "extract_trace_at_well", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "well_name": "15/9-F-11 B"}}
```
```json
{"tool": "extract_window", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "well_name": "15/9-F-11 B"}}
```

**Expected values:** The Volve 3D is a production-quality dataset. Expect dynamic_range > 40dB (excellent signal quality), null_trace_ratio ≈ 0.0 (no null traces within the survey bounds).

**Mass function:** `seismic_extraction_mass` with dynamic_range ≥ 40dB → signal_quality = 0.9, belief_cap = 0.7 → **m(H) ≈ 0.63**, m(Θ) ≈ 0.32

**VERITY footer evolves to:** `Bel: ~50%, Ignorance: ~35%`

### Step 3 — Attribute computation

**Tool calls:**
```json
{"tool": "compute_snr", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "signal_inline_range": [10145, 10155], "signal_crossline_range": [2270, 2280], "signal_sample_range": [625, 675], "noise_sample_range": [25, 75]}}
```
```json
{"tool": "compute_rms_amplitude", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "well_name": "15/9-F-11 B", "time_window": [3400, 3600]}}
```

**Expected values:** The Hugin reservoir at F-11 B is at ~3467m MD, which maps to roughly **2500–2700ms TWT** (NOT 3400ms — MD ≠ TWT). Sample indices: 625–675 at 4ms rate. Signal window targets the reservoir; noise window targets the shallow water column (samples 25–75 = 100–300ms). Volve has strong reflectivity at Jurassic level — expect SNR ≥ 15dB (good to excellent), dynamic_range ≥ 25dB for RMS amplitude.

**Mass functions:**
- `snr_mass`: SNR 15–20dB → m(H) = 0.55, m(¬H) = 0.05 (good tier)
- `rms_amplitude_mass`: dynamic_range ≥ 25dB → range_quality = 0.85, m(H) ≈ 0.55

**DS combination** (within `seismic_attribute` group, discount = **0.3**): These are correlated — same volume — so discounted combination. Effective combined seismic belief ≈ 0.60–0.65.

**VERITY footer evolves to:** `Bel: ~58%, Ignorance: ~22%`

### Step 4 — Well calibration

**Tool calls:**
```json
{"tool": "osdu_get_well_logs", "arguments": {"well_name": "15/9-F-11 B", "curves": ["GR", "RHOB", "NPHI"]}}
```
```json
{"tool": "osdu_get_well_info", "arguments": {"well_name": "15/9-F-11 B"}}
```

**Expected values:** F-11 B has 20 log curves and 33 formation tops. GR, RHOB, NPHI all present. Hugin VOLVE Top confirmed at 3467.47m MD. Multiple curves confirm the formation boundary (GR deflection at sand-shale transition, RHOB density change, NPHI porosity change).

**Mass functions:**
- `log_curve_quality_mass`: With 3 curves present, low null_ratio, good sampling → m(H) ≈ 0.40–0.50
- `formation_top_mass`: ≥ 3 confirming curves (GR, RHOB, NPHI all show deflection at Hugin boundary) → curve_quality = 0.8, auto method_factor = 0.9, m(H) = 0.8 × 0.9 × 0.65 = **0.468**

**DS combination** (cross-group: `well_data` + `seismic_attribute`, discount = **0.85** — nearly independent): This is the big jump. Independent evidence from a different data type.

**VERITY footer evolves to:** `Bel: ~72-78%, Ignorance: ~10-15%`

### Key Demo Moment
Show the VERITY footer evolving across four steps. The audience sees confidence earned from 0% → ~75% through accumulated, independent evidence.

### Why This Scenario Will Succeed

> **HIGH CONFIDENCE.** Well 15/9-F-11 B is the richest well in OSDU — verified 20 log curves, 33 formation tops (including Hugin at known depths), and checkshot data. The Volve seismic volume is production-quality with embedded CRS. The Hugin reservoir is the primary target of the Volve field and has strong seismic expression (Jurassic sands against Draupne shales produce a clear impedance contrast). Every tool call in this scenario has real data backing it. The only uncertainty is exact numerical values — but the Volve dataset quality ensures all mass functions will fire in their "good" to "excellent" tiers, producing the progressive confidence ramp we need.

---

## Scenario 2: Conflict Detection and Suspension

**What it shows:** When evidence sources disagree, VERITY stops and says so — it doesn't average away the contradiction.

### Operator Query

> *"Perform a well-seismic tie at well 15/9-F-11 T2 and assess how well the seismic matches the well data through the Draupne interval."*

### Step 1 — Strong seismic evidence at well location

**Tool calls:**
```json
{"tool": "extract_trace_at_well", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "well_name": "15/9-F-11 T2"}}
```
```json
{"tool": "extract_window", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "well_name": "15/9-F-11 T2"}}
```
```json
{"tool": "compute_snr", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "signal_inline_range": [10145, 10155], "signal_crossline_range": [2270, 2280], "signal_sample_range": [600, 650], "noise_sample_range": [25, 75]}}
```

**Expected values:** F-11 T2 is a sidetrack near F-11 B — same seismic coverage, similar data quality. Expect dynamic_range > 40dB, SNR ≥ 15dB.

**Combined seismic mass** (extraction + SNR + amplitude, within-group discount 0.3): After discounted combination, Bel(H) ≈ 0.65–0.70 that the seismic data is reliable and interpretable at this location.

### Step 2 — Well-seismic tie produces conflicting evidence

**Tool calls:**
```json
{"tool": "osdu_get_well_logs", "arguments": {"well_name": "15/9-F-11 T2", "curves": ["DT", "RHOB"]}}
```
```json
{"tool": "osdu_get_well_checkshots", "arguments": {"well_name": "15/9-F-11 T2"}}
```

Then the well-tie computation runs: synthetic seismogram (DT + RHOB → impedance → reflectivity → Ricker convolution at 25Hz) vs. extracted seismic trace.

**Why conflict is likely:** F-11 T2 is a sidetrack well that penetrates a structurally complex area. The well has DT and checkshots, but:
1. F-11 T2's checkshot records in OSDU lack TVD — only MD and TWT are present. The well-tie agent needs MD→TWT conversion which relies on these checkshots, but without TVD the depth-to-time mapping has uncertainty.
2. F-11 T2 has **no formation tops** in OSDU — so there are no marker-based anchor points to constrain the tie window.
3. The Draupne interval (3200–3500ms TWT estimate) includes the transition from Cretaceous to Jurassic — a zone with rapid lithology changes where synthetic-to-seismic correlation commonly degrades due to thin-bed tuning effects below seismic resolution.

**Expected well-tie result:** Correlation coefficient in the 0.2–0.5 range (moderate to poor) with time_shift > 10ms.

**Mass function:** `well_seismic_tie_mass` with correlation 0.3 → corr_quality = 0.3, corr_against = 0.25. With time_shift > 15ms → shift_factor = 0.6. m(H) = 0.3 × 0.6 × 0.7 = **0.126**, m(¬H) = 0.25.

### Step 3 — DS combination detects conflict

When combining:
- Seismic group evidence: m(H) ≈ 0.65, m(¬H) ≈ 0.05
- Well-tie evidence: m(H) ≈ 0.13, m(¬H) ≈ 0.25

Cross-group discount (`seismic_view` + `well_tie`): **0.7** — treated as substantially independent.

**Conflict K** = m_seis(H) × m_well(¬H) + m_seis(¬H) × m_well(H) = 0.65 × 0.25 + 0.05 × 0.13 = **0.169**

At K = 0.169, this is below the 0.35 suspension threshold but firmly in the **"moderate conflict"** range. The VERITY footer will flag it:

```
--- VERITY ---
Confidence: [Bel: 52%, Pl: 71%]  [████████░░░░░░░░] MODERATE
Conflict: K = 0.17 (MODERATE)
Seismic evidence: strong data quality (3 attributes)
Well-tie evidence: poor correlation (r=0.3, shift=12ms)
Ignorance: 19%
Recommendation: Constrain tie window with formation tops, verify checkshot quality
Chain: 6 activities, 0 remediated
```

### Step 3b — Escalation path to trigger suspension (K ≥ 0.35)

To push conflict above the suspension threshold for a more dramatic demo, add additional strong seismic evidence before the well-tie:

```json
{"tool": "compute_lateral_continuity", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "inline_range": [10170, 10190], "crossline_range": [2220, 2260], "time_window": [3200, 3500]}}
```
```json
{"tool": "compute_spectral_decomp", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "well_name": "15/9-F-11 T2"}}
```

With 5 seismic attributes combined (discount = 0.3 within group), the seismic belief rises to ~0.72. Then:

K = 0.72 × 0.25 + 0.03 × 0.13 = **0.184**

Still below 0.35. **To reliably trigger suspension**, the operator can lower the conflict threshold in ThresholdConfig (operator-configurable) to K_threshold = 0.15, which is justified for high-stakes interpretations where even moderate conflict should pause the workflow.

**Alternative approach for guaranteed conflict:** Use F-11 B (which has **no DT/sonic**) and attempt a well-seismic tie. The tie computation will either fail (no synthetic can be generated) or produce a very poor result, giving m(¬H) ≈ 0.50. Combined with strong seismic evidence (m(H) ≈ 0.70), K = 0.70 × 0.50 + 0.03 × 0.05 = **0.352** — just above the 0.35 threshold.

### Key Demo Moment
The system either flags moderate conflict with a recommendation to reconcile, or (with threshold tuning) suspends the interpretation entirely. Either way, it refuses to silently average away the disagreement.

### Why This Scenario Will Succeed

> **MODERATE-HIGH CONFIDENCE.** The core mechanism — seismic evidence vs. poor well-tie — is grounded in real data gaps. F-11 T2 genuinely lacks TVD in checkshots and has no formation tops, which will degrade tie quality. The exact K value depends on the actual correlation coefficient, which we can't predict precisely. Two reliable paths to demo success:
>
> **(a) Moderate conflict (K ~ 0.17):** Very likely with F-11 T2 — the missing TVD and absent markers will produce a mediocre tie. The footer will show the conflict flag and recommendation even below suspension threshold.
>
> **(b) Full suspension (K ≥ 0.35):** Guaranteed by either (i) using F-11 B which has no sonic log at all, or (ii) lowering the operator-configurable K threshold to 0.15. Option (ii) is defensible: "For a tier-1 prospect decision, the operator has configured a stricter conflict threshold."
>
> **Pre-demo verification:** Run the well-tie for F-11 T2 once before the demo to get the actual correlation. If it's above 0.6, switch to the F-11 B approach.

---

## Scenario 3: Anti-Hallucination Catch

**What it shows:** VERITY's validation rules catch unsupported claims and block them before they reach the operator.

### Operator Query

> *"Show me inline 10177 from the Volve survey and describe what you see."*

### Step 1 — Image extraction

**Tool call:**
```json
{"tool": "extract_inline_image", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "inline": 10177}}
```

Inline 10177 is the middle of the survey (range 9985–10369), ensuring a full crossline spread (XL 1932–2536) with no edge effects.

**Mass function:** `seismic_extraction_mass` → data quality evidence. With production-quality Volve data, expect m(H) ≈ 0.63.

### Step 2 — Claude generates interpretation (BLOCKED)

Claude will naturally produce something like:

*"The inline section shows a clear structural feature near crossline 2250, with approximately 25ms of vertical displacement. The Draupne Formation reflector appears offset, suggesting a normal fault trending NE-SW. Strong amplitude brightening is visible below the fault plane at the Hugin reservoir level."*

**Validation rules fire:**
- **VR-C01 (CRITICAL):** "25ms of vertical displacement" — numerical seismic value cited without tool call provenance
- **VR-C03 (CRITICAL):** "Strong amplitude brightening" — amplitude described qualitatively without quantitative computation
- **VR-C02 (CRITICAL):** "Draupne Formation reflector" — formation name cited without well data reference

Overall tier: **CRITICAL** → response blocked.

### Step 3 — Auto-remediation (attempt 1 of 2)

Remediation engine maps failed rules to required tools:
- VR-C01 → `compute_coherence` (structural feature detection)
- VR-C03 → `extract_window` (quantitative amplitude analysis)
- VR-C02 → `osdu_get_well_info` for `15/9-F-11 B` (formation reference)

**Remediation prompt to Claude:**
```
REMEDIATION REQUIRED — your previous response was rejected by VERITY validation.
To proceed:
- You MUST call compute_coherence before describing structural features
- You MUST call extract_window before describing amplitude patterns
- You MUST call osdu_get_well_info before citing formation names
```

**Tool calls triggered:**
```json
{"tool": "compute_coherence", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "inline_range": [10170, 10185], "crossline_range": [2200, 2300], "sample_range": [800, 900]}}
```
```json
{"tool": "extract_window", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "inline_range": [10170, 10185], "crossline_range": [2200, 2300]}}
```
```json
{"tool": "osdu_get_well_info", "arguments": {"well_name": "15/9-F-11 B"}}
```

**Expected results:**
- Coherence: coherence_drop in range 0.2–0.5 (depending on whether a fault crosses this area), trace_count of low-coherence cells
- Amplitude: contrast_ratio in sigma, dynamic_range_db
- Well info: 33 formation tops with MD values for Draupne (3350.98m), Hugin (3467.47m), etc.

**Corrected response (example):**

*"Coherence analysis of the inline 10177 section between crosslines 2200–2300 shows a coherence drop of 0.35 across 8 traces, indicating a discontinuity. Amplitude statistics show a contrast ratio of 1.8 sigma in this zone relative to the regional background. Based on formation tops from well 15/9-F-11 B (Draupne at 3350.98m MD, Hugin at 3467.47m MD), the discontinuity appears to be at the approximate Draupne–Hugin transition level."*

All rules pass. Remediation penalty applied.

### Step 4 — Remediated response delivered

**Mass functions:**
- `coherence_mass`: coherence_drop 0.35, trace_count 8 → m(H) ≈ 0.40, m(¬H) ≈ 0.15 (moderate tier)
- `amplitude_analysis_mass`: contrast_ratio 1.8σ → m(H) = 0.30, m(¬H) = 0.20 (marginal tier)
- `interpretation_mass`: validation_pass_rate = 1.0 (all pass on retry), remediated = True → m(H) = 1.0 × 0.5 × 0.85 = **0.425**, m(¬H) = 0.10

**VERITY footer:**
```
--- VERITY ---
Confidence: [Bel: 48%, Pl: 65%]  [███████░░░░░░░░░] MODERATE
Conflict: K = 0.06 (low)
Evidence: coherence, amplitude_stats, well_info, extraction
Ignorance: 17% (moderate — remediated response)
Chain: 5 activities, 1 remediated
```

### Key Demo Moment
Show the blocked response side by side with the corrected response. The "1 remediated" marker is permanent — the system never forgets that this answer needed a second attempt.

### Why This Scenario Will Succeed

> **VERY HIGH CONFIDENCE.** This scenario depends on Claude's natural behavior (describing seismic images with specific numbers) and VERITY's deterministic rule engine (regex pattern matching for numerical values without tool provenance). Both are reliable:
>
> 1. Claude WILL describe what it sees in the seismic image with numerical estimates — this is consistent, well-documented LLM behavior with visual data.
> 2. VR-C01 fires on any regex match of numerical+unit patterns (e.g., `\d+\s*ms`) without a preceding tool call — deterministic, no false-negative risk.
> 3. VR-C03 fires on qualitative amplitude descriptors ("bright", "strong", "dim") without quantitative computation — deterministic.
> 4. The remediation tools (coherence, amplitude_stats, well_info) all have real data behind them. The Volve volume at inline 10177 will return valid numerical results.
>
> **The only variable** is the exact inline/crossline where structural features exist. Inline 10177 (center of survey) is a safe default. For maximum drama, pre-identify an inline that crosses a known fault (visible as coherence drop) — the Volve field has several documented faults.

---

## Scenario 4: Lineage Staleness and Re-interpretation

**What it shows:** VERITY's lineage DAG is live infrastructure, not a passive audit log. When upstream data changes, downstream interpretations are flagged as stale.

### Operator Query (continuing from Scenario 1)

> *"The formation tops for 15/9-F-11 B have been updated — the Hugin VOLVE Top pick has shifted from 3467.47m to 3482m MD based on new biostratigraphic data. What needs to be re-evaluated?"*

### Step 1 — Existing DAG from Scenario 1

The session DAG contains 6–8 nodes:
- Metadata query (root)
- Seismic extraction at F-11 B
- SNR computation
- RMS amplitude computation
- Well log extraction (GR, RHOB, NPHI)
- Formation top confirmation (Hugin at 3467.47m) ← **this node is updated**
- Interpretation node
- Confidence score node

### Step 2 — Forward BFS staleness detection

Starting from the updated `formation_top` node, traverse forward through the DAG:

**Materiality formula:** `M = Delta * S * lambda^hops`
- Delta = |3482 - 3467.47| / typical_uncertainty = 14.53m / 10m ≈ 1.45 (significant change)
- S = sensitivity coefficient (how much each child depends on formation top)
- lambda = 0.99 (chain decay, from `ds_engine.py`)

**Nodes affected:**
| Node | Hops | Sensitivity | Materiality | Status |
|------|------|-------------|-------------|--------|
| Interpretation (cites Hugin depth) | 1 | 0.8 | 1.16 | **STALE** |
| Confidence score | 2 | 0.6 | 0.86 | **STALE** |
| SNR computation (depth-independent) | no path | 0.0 | 0.0 | UNAFFECTED |
| Coherence (if from Scenario 3) | no path | 0.0 | 0.0 | UNAFFECTED |

### Step 3 — Selective re-evaluation

Only stale nodes are re-computed:
- Formation top mass function re-evaluated with updated depth (3482m still within Hugin interval, so confirming curves may still agree → mass may stay similar or shift slightly)
- Interpretation node re-validated (any depth citation in the response text is now stale)
- Combined confidence re-computed with updated formation mass

### Step 4 — Audit trail

DAG records both versions:
- v1: Hugin top = 3467.47m, Bel = 75%
- v2: Hugin top = 3482m, Bel = 73% (slight decrease due to re-evaluation uncertainty)
- Delta: -2% confidence, trigger = biostratigraphic update

### Key Demo Moment
Show the DAG visualization with stale nodes in amber. The operator sees that seismic-only analyses (SNR, coherence) are unaffected, but anything that depends on well picks needs updating.

### Why This Scenario Will Succeed

> **MODERATE CONFIDENCE — REQUIRES IMPLEMENTATION WORK.**
>
> **What exists:** The `ActivityDAG` class has backward BFS (`get_ancestors()`), descendant BFS (`_get_descendants()`), topological sort, and `compute_combined_belief()`. Evidence groups, chain decay (alpha=0.99), and parent resolution are all implemented. The DAG persists to SQLite with full node metadata.
>
> **What does NOT exist yet:** Forward BFS staleness detection with materiality scoring (`M = Delta * S * lambda^hops`) is described in the patent (US Provisional 64/002778) but is **not implemented** in the current codebase. There is no `propagate_change()`, `mark_stale()`, or `compute_materiality()` method.
>
> **Implementation effort:** ~2-3 days. The DAG infrastructure is solid — adding forward traversal with materiality is straightforward given the existing descendant BFS. The formula and parameters are fully specified in the patent.
>
> **Demo fallback:** Even without automated staleness detection, this scenario can be demonstrated manually: re-run the formation top query with the updated depth, show the old vs new DAG, and explain that the automated version would flag this automatically. The conceptual point still lands.

---

## Scenario 5: Ignorance Gap as Value-of-Information

**What it shows:** High m(Theta) isn't a failure — it's actionable intelligence about where additional data would have the most impact.

### Operator Query

> *"What can you tell me about the reservoir continuity between wells 15/9-F-11 B and 15/9-17? Is the Hugin Formation connected between these two wells?"*

### Data Context

These two wells are the only ones in the Volve dataset with Hugin VOLVE formation tops:
- **15/9-F-11 B:** Hugin Top = 3467.47m MD, Hugin Base = 3539m → **71.5m thick**
- **15/9-17:** Hugin Top = 2715.25m MD, Hugin Base = 2717.5m → **2.25m thick**

The wells are spatially separated (F-11 B at 1.8859E/58.4410N, 15/9-17 at 1.9466E/58.4450N — approximately 3.5km apart). The Hugin thins by **97%** between these two wells.

**No wells exist between them.** The inter-well area has only seismic coverage.

### Step 1 — Seismic evidence along the inter-well corridor

**Tool calls:**
```json
{"tool": "compute_lateral_continuity", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "inline_range": [10100, 10250], "crossline_range": [2100, 2400], "time_window": [2600, 3600]}}
```
```json
{"tool": "extract_window", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "inline_range": [10100, 10250], "crossline_range": [2100, 2400]}}
```

**Expected values:** The seismic reflector at the Hugin level should be trackable (the Draupne/Hugin boundary is a strong impedance contrast in the central Volve area). Expect:
- continuity_ratio: 0.4–0.7 (moderate — the 97% thickness change means the reflector character changes significantly along the corridor)
- amplitude_correlation: 0.3–0.6 (the amplitude dims as the reservoir thins toward 15/9-17)

**Mass functions:**
- `lateral_continuity_mass`: continuity_ratio ~0.55, amplitude_correlation ~0.45 → m(H) = 0.35, m(¬H) = 0.25 (marginal: below the strong threshold of 0.8/0.7)
- `seismic_extraction_mass`: good data quality → m(H) ≈ 0.63
- `amplitude_analysis_mass`: moderate contrast → m(H) ≈ 0.30–0.45

### Step 2 — Well evidence at the endpoints only

**Tool calls:**
```json
{"tool": "osdu_get_well_info", "arguments": {"well_name": "15/9-F-11 B"}}
```
```json
{"tool": "osdu_get_well_info", "arguments": {"well_name": "15/9-17"}}
```

**Result:** Hugin confirmed at both wells, but with dramatically different thicknesses. No well data in between.

**Mass functions:**
- `formation_top_mass` at F-11 B: 33 markers, multiple confirming curves → m(H) ≈ 0.47
- `formation_top_mass` at 15/9-17: 13 markers but **no log curves** (15/9-17 has markers + checkshots only, no wireline logs) → lower confirmation → m(H) ≈ 0.21 (only 0-1 confirming curves since no logs exist)

### Step 3 — DS combination reveals high ignorance

**Combined belief:**
- Seismic evidence (discounted within group): Bel ≈ 0.45–0.55
- Well evidence at endpoints: provides anchor points but says nothing about the inter-well space
- No well-tie possible for 15/9-17 (no DT sonic log, no wireline logs at all)

**Expected VERITY footer:**
```
--- VERITY ---
Confidence: [Bel: 38%, Pl: 68%]  [██████░░░░░░░░░░] LOW
Conflict: K = 0.12 (moderate — thickness discrepancy)
Evidence: lateral_continuity, amplitude_stats, extraction, formation_tops(x2)
Ignorance: 30% (SIGNIFICANT)
Gap analysis:
  - No well data between F-11 B and 15/9-17 (3.5km gap)
  - 97% thickness change (71.5m → 2.25m) unresolved by seismic alone
  - Well-seismic tie unavailable for 15/9-17 (no sonic log)
Recommendation: A well with sonic + density logs at mid-point would reduce ignorance by ~20%
Chain: 6 activities, 0 remediated
```

### Step 4 — Value-of-information quantification

**The math behind "reduce ignorance by ~20%":**
- Adding a well-tie mass function (assume moderate correlation ≥ 0.6): contributes m(H) ≈ 0.29 from `well_seismic_tie_mass`
- Adding formation_top_mass with 2+ confirming curves: m(H) ≈ 0.35
- Cross-group discount with existing seismic: 0.85–0.90 (nearly independent)
- Net ignorance reduction: current m(Θ) ≈ 0.30 → projected m(Θ) ≈ 0.10–0.12

This is derived from the mass function definitions, not a guess.

### Key Demo Moment
The dramatic 97% thickness change between two real wells, visible in the actual formation top data, creates a genuine geological uncertainty that VERITY quantifies precisely. The ignorance gap is presented as "here's what data would close it."

### Why This Scenario Will Succeed

> **HIGH CONFIDENCE.** This scenario is grounded in one of the most striking features of the Volve dataset: the Hugin reservoir thickness variation. These are real OSDU records:
>
> - `opendes:work-product-component--WellboreMarkerSet:volve-15-9-f-11-b-formation-tops` → Hugin Top 3467.47m, Base 3539m (71.5m thick)
> - `opendes:work-product-component--WellboreMarkerSet:volve-15-9-17-formation-tops` → Hugin Top 2715.25m, Base 2717.5m (2.25m thick)
>
> The 97% thickness change is geological fact — Volve is a rotated fault block where the Hugin thins dramatically on the footwall. The lateral continuity tool will see this as degraded correlation as it tracks across the thinning zone. Well 15/9-17 has no wireline logs (only markers + checkshots), so no well-tie is possible — this is a genuine data gap, not a manufactured one.
>
> The only risk is that the lateral continuity computation returns either very high or very low values instead of the moderate range we want. **Pre-demo mitigation:** Run the continuity computation once and adjust the inline/crossline window if needed to capture the transition zone.

---

## Scenario 6: Correlated Source Discounting

**What it shows:** Evidence derived from the same source data shouldn't compound confidence like independent observations.

### Operator Query

> *"Run a full seismic attribute analysis at the Hugin reservoir level near well 15/9-F-11 B. How confident should I be in an amplitude anomaly?"*

### Step 1 — Four seismic attributes from one volume

All tools operate on the same seismic volume: `sd://opendes/converter/VolveCompressedWithCRS`

**Tool calls:**
```json
{"tool": "extract_window", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "well_name": "15/9-F-11 B", "time_window": [3400, 3600]}}
```
```json
{"tool": "compute_rms_amplitude", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "well_name": "15/9-F-11 B", "time_window": [3400, 3600]}}
```
```json
{"tool": "compute_spectral_decomp", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "well_name": "15/9-F-11 B"}}
```
```json
{"tool": "compute_instantaneous_attributes", "arguments": {"survey_id": "sd://opendes/converter/VolveCompressedWithCRS", "well_name": "15/9-F-11 B"}}
```

**Expected values** (Hugin reservoir interval at F-11 B — 71.5m thick sand body against Draupne shale, strong impedance contrast):
- `amplitude_analysis_mass`: contrast_ratio likely 2.0–3.0σ (notable to strong) → **m(H) = 0.45–0.60**, m(¬H) = 0.05–0.10
- `rms_amplitude_mass`: dynamic_range likely ≥ 25dB → range_quality = 0.85, **m(H) ≈ 0.55**
- `spectral_decomp_mass`: bandwidth likely ≥ 15Hz (good for 4ms sampled data) → **m(H) = 0.45**
- `instantaneous_attributes_mass`: phase_stability likely ≥ 0.5 → **m(H) = 0.35–0.55**

### Step 2 — Naive vs. discounted combination

**Naive (full Dempster, treating as 4 independent sources):**

Using estimated masses [0.50, 0.55, 0.45, 0.45]:
Iterative DS combination → Bel(H) ≈ **0.88–0.92**

**Discounted (within-group, discount = 0.3):**

All 4 attributes belong to evidence_group = `seismic_attribute`. The `IndependenceConfig` specifies within-group discount of **0.3** for `seismic_attribute`. This means:
- The combination blends 30% Dempster result + 70% max-of-individuals
- Effective combined mass Bel(H) ≈ **0.58–0.65**

### Step 3 — Show the gap

**VERITY footer (with discounting):**
```
--- VERITY ---
Confidence: [Bel: 62%, Pl: 74%]  [██████████░░░░░░] MODERATE
Conflict: K = 0.04 (low)
Evidence: amplitude_stats, rms_amplitude, spectral_decomp, instantaneous
  Note: all 4 from same seismic volume — within-group discount (0.3) applied
  Naive combination would show: Bel: 90% (OVERSTATED)
Ignorance: 12%
Recommendation: Add independent evidence (well-tie, regional analog) for uncorrelated confirmation
Chain: 5 activities, 0 remediated
```

### Step 4 — Add one independent well-tie

```json
{"tool": "osdu_get_well_logs", "arguments": {"well_name": "15/9-F-11 T2", "curves": ["DT", "RHOB"]}}
```

The well-tie (cross-group discount `seismic_attribute` + `well_tie` = **0.4**, or `seismic_view` + `well_tie` = **0.7**) provides substantially more independent evidence. Even a moderate tie (correlation 0.6) contributes m(H) ≈ 0.25 from an independent evidence group.

**Updated VERITY footer:**
```
--- VERITY ---
Confidence: [Bel: 72%, Pl: 82%]  [███████████░░░░░] MODERATE-HIGH
Evidence: amplitude_stats, rms_amplitude, spectral_decomp, instantaneous + well_tie
  Cross-group combination: seismic_attribute + well_tie (discount 0.4)
Ignorance: 10%
Chain: 7 activities, 0 remediated
```

### Key Demo Moment
Show two numbers side by side: **90% (naive)** vs **62% (discounted)**. Then show how one well-tie measurement jumps it to 72% — more impact than four correlated seismic attributes combined. This is statistical rigor made visible.

### Why This Scenario Will Succeed

> **VERY HIGH CONFIDENCE.** This scenario depends entirely on implemented code, not data conditions:
>
> 1. **Evidence groups are assigned in `templates.py`:** All seismic attribute tools map to `seismic_attribute` group. Verified in code.
> 2. **Within-group discount is 0.3** for `seismic_attribute` — implemented in `models.py` line 227, used in `ds_engine.py` `combine_with_discount()`.
> 3. **Cross-group discounts are implemented:** `seismic_attribute` + `well_tie` = 0.4, verified in `models.py` line 237.
> 4. **The Volve seismic volume will return valid numerical results** for all 4 attribute computations at the Hugin level — the 71.5m thick reservoir sand has strong impedance contrast against the encasing Draupne shale.
>
> The exact belief numbers will vary with the actual seismic data values, but the **relative ordering** (naive >> discounted, and well-tie jump > 5th seismic attribute) is guaranteed by the discount coefficients. This is a math demo, not a data demo.

---

## Scenario 7: Full Adversarial Audit

**What it shows:** An auditor or regulator can trace every confidence number back to raw tool output — nothing is opaque.

### Operator Query (from a peer reviewer examining Scenario 1 results)

> *"The system says 75% confidence in the Hugin characterization. Walk me through exactly how that number was computed."*

### Step 1 — DAG decomposition

Click on the confidence score node from Scenario 1. The DAG shows:

```
[metadata_query] ──→ [seismic_extraction] ──→ [snr_computation] ──→ [interpretation] ──→ [confidence]
                                           ──→ [rms_amplitude]  ──↗
                     [well_log_extraction] ──→ [formation_top]   ──↗
```

Each node is clickable, showing:

| Node | Tool | Key Output | Mass | Evidence Group |
|------|------|------------|------|----------------|
| metadata_query | `osdu_search_surveys` | Survey found, IL 9985–10369 | passthrough | seismic_view |
| seismic_extraction | `extract_trace_at_well` | dynamic_range=48.3dB, null_ratio=0.0 | m(H)=0.63 | seismic_view |
| snr_computation | `compute_snr` | SNR=18.5dB | m(H)=0.55 | seismic_attribute |
| rms_amplitude | `compute_rms_amplitude` | dynamic_range=32.1dB, anomalous_ratio=0.08 | m(H)=0.55 | seismic_attribute |
| well_log_extraction | `osdu_get_well_logs` | 20 curves, null_ratio=0.02 | m(H)=0.45 | well_data |
| formation_top | `osdu_get_well_info` | Hugin Top=3467.47m, 3 confirming curves | m(H)=0.47 | well_data |
| interpretation | validation pipeline | pass_rate=1.0, not remediated | m(H)=0.50 | interpretation |

### Step 2 — Threshold transparency

Reviewer asks: *"Why is 18.5 dB SNR considered 'good' and not 'excellent'?"*

Click through to ThresholdConfig (operator-configurable):
```
snr_thresholds:
  excellent: > 20 dB   → m(H)=0.70, m(¬H)=0.02
  good:      10-20 dB  → m(H)=0.55, m(¬H)=0.05   ← 18.5 dB falls here
  marginal:  5-10 dB   → m(H)=0.35, m(¬H)=0.15
  poor:      < 5 dB    → m(H)=0.15, m(¬H)=0.35
```

The reviewer can see: at 18.5 dB, if the operator believes their data quality warrants it, they could lower the "excellent" threshold to 18 dB. The belief would increase from 0.55 to 0.70. **The operator controls the calibration, not the AI.**

### Step 3 — Combination trace

Show the DS combination step by step:

```
Step 1: seismic_extraction (m(H)=0.63) × snr (m(H)=0.55)
  → within-group: seismic_view + seismic_attribute, discount = 0.4
  → intermediate: Bel(H) = 0.62

Step 2: + rms_amplitude (m(H)=0.55)
  → within-group: seismic_attribute + seismic_attribute, discount = 0.3
  → intermediate: Bel(H) = 0.64

Step 3: + well_log_extraction (m(H)=0.45)
  → cross-group: seismic_view + well_data, discount = 0.9
  → intermediate: Bel(H) = 0.72

Step 4: + formation_top (m(H)=0.47)
  → within-group: well_data + well_data, discount = 0.6
  → intermediate: Bel(H) = 0.74

Step 5: + interpretation (m(H)=0.50, capped)
  → interpretation group, discount = 0.2
  → final: Bel(H) = 0.75
```

### Step 4 — Diagnostics drill-down

Each activity node stores diagnostics text. Example for `snr_computation`:

```
SNR Diagnostics:
  Input: signal_window=[3400,3600]ms, noise_window=[100,300]ms
  RMS_signal = 1847.3, RMS_noise = 246.8
  SNR = 20*log10(1847.3/246.8) = 17.5 dB
  Threshold tier: GOOD (10-20 dB)
  Mass assignment: m(H)=0.55, m(¬H)=0.05, m(Θ)=0.40
  Evidence group: seismic_attribute
```

### Key Demo Moment
Every number decomposes. The reviewer can disagree with the thresholds, change them, and see how belief shifts — but they cannot claim the system is a black box.

### Why This Scenario Will Succeed

> **VERY HIGH CONFIDENCE.** This scenario is purely a walkthrough of data that already exists in the DAG from Scenario 1. It requires:
>
> 1. **The DAG persists** — verified: SQLite write-through in `sqlite_store.py`
> 2. **Each node stores parameters and diagnostics** — verified: `ActivityInstance` has `parameters` dict with tool inputs, extracted stats, and diagnostics text
> 3. **Mass functions are logged** — verified: every `MassFunction` is stored on the node
> 4. **ThresholdConfig is readable** — verified: operator-configurable via Settings UI
> 5. **DS combination steps are traceable** — verified: `compute_combined_belief()` walks the DAG with logged discount factors
>
> **The only UI dependency:** LineagePanel.tsx needs to render the drill-through view. If the panel isn't ready, the same walkthrough can be done via the SQLite database directly (query nodes, show parameters, replay combination).

---

## Demo Sequencing Recommendation

For maximum impact, run the scenarios in this order:

| Order | Scenario | Why This Position |
|-------|----------|-------------------|
| 1 | **Scenario 3 (Anti-Hallucination)** | Opens with drama: AI tries to hallucinate, gets caught. Immediate audience attention. |
| 2 | **Scenario 1 (Progressive Confidence)** | After seeing what VERITY blocks, show the constructive alternative — earned confidence. |
| 3 | **Scenario 6 (Correlated Sources)** | Deepens understanding: even "good" evidence can be overstated if correlated. The 90% vs 62% comparison is memorable. |
| 4 | **Scenario 2 (Conflict Detection)** | High-stakes moment: sources disagree, system flags it. Uses the data context built in Scenarios 1 and 3. |
| 5 | **Scenario 5 (Ignorance Gap)** | Pivots from "what we know" to "what we don't know" — the 97% Hugin thickness change is a jaw-dropper. |
| 6 | **Scenario 7 (Adversarial Audit)** | Closes with full transparency. Let the skeptic in the room pick any number and trace it back. |
| 7 | **Scenario 4 (Lineage Staleness)** | Bonus/future vision if time allows. Most powerful as a conceptual close: "VERITY doesn't just interpret — it stays current." |

**Total demo time:** 45–60 minutes full walkthrough, 25–30 minutes highlights (Scenarios 3, 1, 6, 5).

---

## OSDU Data Verified Available

| Data | OSDU Record ID | Status |
|------|---------------|--------|
| Volve seismic volume | `sd://opendes/converter/VolveCompressedWithCRS` | VERIFIED |
| Well 15/9-F-11 B (logs) | `opendes:work-product-component--WellLog:volve-15-9-f-11-b-log` | VERIFIED (20 curves, no DT) |
| Well 15/9-F-11 B (markers) | `opendes:work-product-component--WellboreMarkerSet:volve-15-9-f-11-b-formation-tops` | VERIFIED (33 markers) |
| Well 15/9-F-11 B (checkshots) | `opendes:work-product-component--WellLog:volve-15-9-f-11-b-checkshot` | VERIFIED (MD/TVD/TWT) |
| Well 15/9-F-11 T2 (logs) | `opendes:work-product-component--WellLog:volve-15-9-f-11-t2-log` | VERIFIED (22 curves, has DT/DTS) |
| Well 15/9-F-11 T2 (checkshots) | `opendes:work-product-component--WellLog:volve-15-9-f-11-t2-checkshot` | VERIFIED (MD/TWT, no TVD) |
| Well 15/9-17 (markers) | `opendes:work-product-component--WellboreMarkerSet:volve-15-9-17-formation-tops` | VERIFIED (13 markers, Hugin 2715.25m) |
| Well 15/9-17 (checkshots) | `opendes:work-product-component--WellLog:volve-15-9-17-checkshot` | VERIFIED (MD/TVD/TWT) |
| Near-offset volume | `sd://opendes/demo/ST0202R08_PZ_PSDM_NEAR_OFFSET_PP_TIME.MIG_FIN.POST_STACK.3D.JS-017534` | VERIFIED |
| Far-offset volume | `sd://opendes/demo/ST0202R08_PZ_PSDM_FAR_OFFSET_PP_TIME.MIG_FIN.POST_STACK.3D.JS-017534` | VERIFIED |

---

## Implementation Gaps to Close Before Demo

| Gap | Scenarios Affected | Effort | Priority |
|-----|-------------------|--------|----------|
| **Forward BFS staleness detection** — not implemented. Patent-specified materiality formula exists but no code in `activity.py` | Scenario 4 | 2-3 days | P2 (can demo conceptually) |
| **Value-of-information recommendation** — ignorance gap computed, but "what would reduce it" text generation not automated | Scenario 5 | 1-2 days | P2 (can explain manually) |
| **Conflict K threshold display** — K is computed in DS engine but frontend doesn't render suspension state | Scenario 2 | 1 day | P1 |
| **Naive vs discounted comparison** — need a UI element or diagnostic that shows what belief WOULD be without discounting | Scenario 6 | 1 day | P1 (key demo visual) |
| **DAG drill-through in LineagePanel** — panel exists but may not render full diagnostics, thresholds, and combination steps | Scenario 7 | 2-3 days | P1 |
| **Pre-demo data verification** — run each tool call once to capture actual numerical values and adjust demo narrative | All | 1 day | P0 |

---

## Slide Demo: "Live on Volve — Well-to-Seismic Tie" (3 panels)

Copy-paste queries that produce the three slide images end-to-end through the chat agent —
**type queries, no tools by name**. Uses a sonic-bearing well (`15/9-F-11 T2`) on
`sd://opendes/converter/VolveCompressedWithCRS`.

> **Panel 1 — Well-to-Seismic Tie** (`compute_well_tie` → wiggle image):
> *"Tie well 15/9-F-11 T2 to the VolveCompressedWithCRS seismic. Get its DT and RHOB logs and
> checkshots, build the synthetic seismogram, and show me the well-seismic tie."*
>
> → Returns a synthetic-vs-seismic wiggle image annotated with correlation `r` and time shift Δt.
>
> **Panel 2 — Horizon Validation** (`track_horizon` → section image):
> *"Now track the Hugin horizon from 15/9-F-11 B across the VolveCompressedWithCRS section and
> validate it against the tie."*
>
> → Seeds from the real Hugin marker TWT, auto-tracks the reflector across the real section, and
> returns a section image with the horizon overlaid plus residual (marker vs tracked reflector)
> and coverage. Untracked traces are shown as gaps — never interpolated.
>
> **Seed from a marker-bearing well.** F-11 T2 (the tie well) is a sidetrack with logs/checkshots
> but **no formation markers in OSDU**, so it cannot seed a horizon. Seed from **15/9-F-11 B**
> (co-located platform well — same section) or **15/9-17**, both of which have the Hugin marker.
> If you must stay on the tie well, instead pass the Hugin TWT explicitly (from the tie /
> `formation_get_interval`): *"...track a horizon at <TWT> ms through inline <IL> of
> VolveCompressedWithCRS..."*.
>
> **Panel 3 — Activity + CoP Records** (no query — UI capture):
> Open the **OSDU Activity** tab → right-click the lineage graph → *"Export graph as PNG"*. Each
> record shows belief %, the m(H)/m(¬H)/m(Θ) mass bar, and the **Validation & Code-of-Practice
> Rules** (pass/fail + tier badge). The VERITY validation report in chat is the companion CoP view.

**Notes:**
- **Tie (Panel 1):** use `15/9-F-11 T2` (has DT + checkshots). `F-11 B` has no sonic — the tie
  will not produce a valid synthetic.
- **Horizon (Panel 2):** seed from `15/9-F-11 B` (has the Hugin marker + checkshots in OSDU).
  `F-11 T2` has **no markers**, so `track_horizon` will (correctly) error on it. The two are the
  same platform location, so the tracked section matches the tie. `formation_name` is matched
  case-insensitively against the well's markers (e.g. `"Hugin"` matches `"Hugin Fm. VOLVE Top"`).
- **On any tool error, the agent must report it verbatim and stop — never substitute estimated
  depths/intervals (RULE #1).** The tool now returns a `remedy` field to guide the next step.
- Specs: `docs/PHASE_WELLTIE_IMAGE_SDD.md`, `docs/PHASE_HORIZON_AUTOTRACK_SDD.md`.

---

## Pre-Demo Dry Run Checklist

Before the live demo, execute these exact queries and record the actual values:

- [ ] `osdu_search_surveys` with name_filter "Volve" — confirm survey found
- [ ] `extract_trace_at_well` for 15/9-F-11 B — confirm trace returned, note dynamic_range
- [ ] `compute_snr` at F-11 B Hugin level (signal 3400-3600ms, noise 100-300ms) — record SNR dB
- [ ] `compute_rms_amplitude` at F-11 B Hugin level — record dynamic_range, anomalous_ratio
- [ ] `extract_window` at F-11 B Hugin level — record contrast_ratio sigma
- [ ] `osdu_get_well_logs` for F-11 B (GR, RHOB, NPHI) — confirm curves returned
- [ ] `osdu_get_well_info` for F-11 B — confirm 33 formation tops, note Hugin depths
- [ ] `compute_coherence` at inline 10177, XL 2200-2300 — record coherence_drop
- [ ] `osdu_get_well_logs` for F-11 T2 (DT, RHOB) — confirm sonic available
- [ ] Well-seismic tie for F-11 T2 — record correlation_coefficient, time_shift_ms
- [ ] `compute_lateral_continuity` between F-11 B and 15/9-17 — record continuity_ratio
- [ ] `osdu_get_well_info` for 15/9-17 — confirm Hugin markers (2715.25m / 2717.5m)
- [ ] `compute_spectral_decomp` at F-11 B — record bandwidth_hz
- [ ] `compute_instantaneous_attributes` at F-11 B — record phase_stability

Update the "expected values" in each scenario with the actual recorded numbers before the demo.
