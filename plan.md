# GeoAgent / VERITY — Implementation Roadmap

## Completed Phases

### Phase 1: Fix Broken + Low-Hanging Fruit (2026-04-04)
- Fixed `contrast_ratio` routing in `extract_window` and `detect_outliers`
- Implemented `compute_snr` (SNR compute agent + MCP tool)
- Implemented `compute_lateral_continuity` (lateral continuity agent + MCP tool)

### Phase 2: Well-Seismic Integration (2026-04-04)
- `WellTieAgent` — acoustic impedance → reflectivity → synthetic seismogram → cross-correlation
- `FormationTopAgent` — gradient-based formation top confirmation from log curves
- MCP tools: `compute_well_tie`, `confirm_formation_tops`
- Mass functions: `well_seismic_tie_mass`, `formation_top_mass`
- 30/30 tests passing (unit + system against real OSDU DDMS data)
- Well data loader fix: merged wireline LAS for DT curves

### Phase 3: System Tests with Real OSDU Data (2026-04-04)
- Full-pipeline system tests: MCP tool → compute agent → real VDS → mass function → non-passthrough belief
- All seismic tools validated against Volve survey (`sd://opendes/converter/VolveCompressedWithCRS`)
- Performance baselines established (total suite: 20.8s)
- 12/12 system tests passing

### Phase 5: ADME Activity Sync + OSDU Activity Model UI (2026-04-05)

**Phase 5A: Backend Wiring**
- `OSDUActivitySync` wired into `ChatInterceptor` via `ValidationWrapper`
- `ActivityManager` initialized at startup from OSDU profile
- `activity_sync_enabled` setting added to `SettingsStore`
- `GET /api/chat/{id}/osdu-activities` endpoint for OSDU tab
- `DELETE /api/chat/{id}/lineage` endpoint for DAG reset
- Fire-and-forget async sync (non-blocking to chat stream)
- OSDU ancestry versioned ID handling fixed
- 24 unit/integration/E2E tests + 2 system tests against real ADME

**Phase 5B: Frontend**
- `LineagePanel` refactored to tabbed layout (VERITY | OSDU)
- Interactive DAG visualization with React Flow (`@xyflow/react`)
- `OSDUActivityTab` — sync status, record IDs, copy buttons, deep links
- Reset DAG button with confirmation dialog
- `OSDUActivityData` / `OSDUActivityNode` TypeScript types

**Bug fixes during Phase 5:**
- Streaming error handling: try/except around `chat_stream` loop
- Token overflow: smart summarization for large well log results (>30K chars)
- `-inf` JSON crash: float sanitization in lineage endpoint
- VR-C03 false CRITICAL: expanded tool allowlist for amplitude provenance
- Backend logs: `start-all.sh` now outputs to terminal via `tee`

---

## Current Phase

### Phase 9: Seismic Data Extraction Integrity (2026-04-07)

**Goal:** Prove that amplitude values extracted via MCP tools are 100% correct.
Three bugs found during manual QC of Volve survey near well 15/9-F-11 B.

#### Bug 1: Extraction stats computed on raw buffer including sentinels

**File:** `src/vds_client.py`, `_compute_extraction_stats()`, lines 237-239

**Problem:** `amplitude_range`, `mean_amplitude`, `std_amplitude` are computed on the raw buffer (including NaN and sentinel values), while `dynamic_range_db` correctly uses the `clean` array. If the VDS sentinel is `-3.4e38`, min amplitude shows `-3.4e38`. If the sentinel is NaN, mean/std return NaN.

**Fix:** Compute all stats from `clean` (the already-masked array at line 230). When `clean` is empty (all data is sentinel/NaN), return explicit `null` values with a clear `data_quality` flag.

#### Bug 2: `waitForCompletion()` return value not checked

**Files:**
- `src/compute_agents/coherence_agent.py`, line 436
- `src/vds_client.py`, line 266 (`_safe_wait_for_completion`)

**Problem:** OpenVDS `requestVolumeSubset().waitForCompletion()` returns `True` on success, `False` on error. Both call sites ignore the return value. A failed request silently leaves the buffer as uninitialized memory (or whatever `np.empty` allocated).

**Fix:** Check the return value. On failure, raise a clear exception with the error message from `request.getErrorMessage()` (OpenVDS API). In `coherence_agent.py`, also switch `np.empty` → `np.full(..., np.nan)` so uninitialized buffers are detectably invalid rather than random garbage.

#### Bug 3: `np.empty` used for volume allocation in coherence agent

**File:** `src/compute_agents/coherence_agent.py`, lines 419 and 423

**Problem:** `np.empty` allocates uninitialized memory. If a VDS request fails silently (bug 2), the buffer contains random floats that could pass `np.isfinite()` checks — making garbage data look like valid seismic amplitudes.

**Fix:** Use `np.full((shape), np.nan, dtype=np.float32)` so unwritten regions are always detectable as invalid. This is defense-in-depth alongside bug 2's fix.

---

#### Implementation Plan (TDD)

##### Step 1: RED — Write failing tests for Bug 1

**File:** `tests/test_extraction_stats.py` (new)

| Test | Verifies |
|------|----------|
| `test_stats_exclude_nan_sentinels` | Buffer with NaN traces → stats computed from clean data only, not NaN |
| `test_stats_exclude_float_sentinels` | Buffer with `-3.4e38` sentinel → stats exclude sentinel, report clean min/max/mean |
| `test_stats_all_sentinel_returns_null` | Buffer of all sentinels → amplitude_range/mean/std are `None`, not NaN/`-inf` |
| `test_stats_mixed_sentinel_and_valid` | Buffer with 50% sentinel, 50% real → stats match real data only |
| `test_null_trace_count_correct` | Buffer with 3 null traces → `null_traces` == 3 regardless of sentinel type |
| `test_dynamic_range_consistent_with_stats` | `dynamic_range_db` uses same clean data as `amplitude_range` |

Run tests → confirm RED (all 6 fail because current code uses raw buffer).

##### Step 2: GREEN — Fix Bug 1

Edit `src/vds_client.py` `_compute_extraction_stats()`:
- Replace `buffer.min()/max()/mean()/std()` with `clean` equivalents
- Handle empty `clean` array → return `None` for numeric stats
- Ensure `null_traces` and `null_trace_ratio` remain correct

Run tests → confirm GREEN.

##### Step 3: RED — Write failing tests for Bug 2

**File:** `tests/test_extraction_stats.py` (append)

| Test | Verifies |
|------|----------|
| `test_safe_wait_raises_on_failure` | Mock VDS request returning False → raises `VDSExtractionError` |
| `test_coherence_agent_raises_on_vds_failure` | Coherence agent with mock failing request → raises, not silent garbage |

Run tests → confirm RED.

##### Step 4: GREEN — Fix Bug 2

- `src/vds_client.py`: Check return value of `waitForCompletion()` in `_safe_wait_for_completion`. Raise `VDSExtractionError` on failure.
- `src/compute_agents/coherence_agent.py`: Check return value at line 436. Raise on failure.

Run tests → confirm GREEN.

##### Step 5: RED — Write failing test for Bug 3

**File:** `tests/test_extraction_stats.py` (append)

| Test | Verifies |
|------|----------|
| `test_coherence_unwritten_buffer_is_nan` | Volume allocated but never written → all NaN, detected by `valid_count == 0` |

Run tests → confirm RED (currently uses `np.empty` which may contain finite garbage).

##### Step 6: GREEN — Fix Bug 3

- `src/compute_agents/coherence_agent.py`: Change `np.empty` → `np.full(..., np.nan)` at lines 419 and 423.

Run tests → confirm GREEN.

##### Step 7: Run full test suite

- All new tests pass
- All 26 pre-existing passing tests still pass
- No regressions

##### Step 8: System test against Volve (Rule #2)

**File:** `tests/test_seismic_system.py` (append)

| Test | Verifies |
|------|----------|
| `test_inline_stats_exclude_sentinels` | Extract inline 10150 from Volve → stats are finite, not NaN |
| `test_coherence_returns_valid_data` | Coherence for IL 10100-10200, XL 2100-2300, samples 300-700 → `valid_voxels > 0` |

Mark `@pytest.mark.system`.

---

#### Files Changed

| File | Change |
|------|--------|
| `tests/test_extraction_stats.py` | New — 9 unit tests for all 3 bugs |
| `tests/test_seismic_system.py` | Append — 2 system tests against Volve |
| `src/vds_client.py` | Fix `_compute_extraction_stats()` + `_safe_wait_for_completion()` |
| `src/compute_agents/coherence_agent.py` | Fix `waitForCompletion` check + `np.empty` → `np.full` |

---

## Future Phases

### Phase 4: Advanced Seismic Attributes
New compute tools + mass functions for industry-standard attributes:
- **4A. Spectral Decomposition** — Short-window DFT/CWT at target frequencies, spectral bandwidth
- **4B. RMS Amplitude** — Root-mean-square in time window around horizon, DHI detection
- **4C. Instantaneous Attributes** — Hilbert transform → envelope, phase, frequency
- **4D. AVO Analysis** — Amplitude vs offset (requires pre-stack data)

### Phase 6: UI Humanization (DS Engine → Plain Language)

Reference: `docs/VERITY_DS_to_UI_Mapping.docx`

**Principle:** The engine thinks in mass functions. The UI speaks in recommendations. No DS notation, formulas, or variable names ever appear in the user interface.

**Frontend-only phase** — no backend changes needed. All data already exists in the lineage API responses.

#### Step 1: SDD — Define the three disclosure levels

**Level 1 — Summary (default view, always visible):**

| Current | New |
|---------|-----|
| Four separate cards: Belief, Plausibility, Conflict, Ignorance | Single confidence range bar: left edge = Belief, right edge = Plausibility |
| "Belief: 60.3%" | "Confidence: 60%" as headline |
| "Plausibility: 97.0%" | "Up to 97% with available evidence" (tooltip on bar right edge) |
| "Conflict: 0.000" | Green badge: "Sources agree" (or yellow/red per thresholds) |
| "Ignorance: 34.3% — Addressable with more data" | "What's Missing" card: "Could be strengthened by: well logs (high impact)" |
| "0 remediated" | Hidden unless > 0, then: "System caught and corrected 1 issue" prominently |

Conflict badge thresholds (from mapping doc):
- K < 0.15 → green "Sources agree"
- 0.15 ≤ K < 0.35 → yellow "Sources partially disagree" + expandable detail
- K ≥ 0.35 → red "Sources conflict — interpretation paused"

Evidence-against indicator (from mapping doc):
- m(¬H) > 0.15 → show "Evidence against this exists" — otherwise hidden

**Level 2 — Detail (tap/click to expand):**

| Current | New |
|---------|-----|
| Activity Chain as DAG nodes with template IDs | Timeline of plain-language steps: "Amplitude extraction" not "seismic_extraction" |
| Template badges: "seismic_view", "seismic_attribute" | "Seismic Data", "Quality Check", "Well Data" |
| Node detail: mass function computation steps | "This step contributed 49% confidence from seismic data quality analysis" |
| Compute tier not shown | Icon per step: laptop (local), cloud, rocket (HPC) |
| Duration not shown | "Completed in 4.2s" badge on each step |
| "5 activities, 4 hops, 0 remediated" | "5 steps taken, all sources agree" |

Validation display:
- All PASS → green check "Verified — all checks passed"
- WARNING(s) → yellow triangle "2 items flagged" with plain-language descriptions on expand
- CRITICAL (pre-remediation) → never shown, system auto-remediates
- CRITICAL + remediation failed → red "Could not verify — missing data" + what's needed
- Rule IDs (VR-C01, etc.) → never shown. Plain-language: "Amplitude values verified"

**Level 3 — Auditor (toggle in panel header, default OFF):**

| Element | Content |
|---------|---------|
| Interactive DAG | The current React Flow visualization (unchanged) |
| Mass function diagnostics | m(H), m(¬H), m(Θ), computation steps |
| Extracted stats | Raw stats from tool results |
| Conflict K value | Numeric value |
| Node IDs, template IDs | Technical identifiers |

This is the current view — it becomes the power-user/auditor view, hidden by default.

#### Step 2: SDD — Tooltip system

Every UI element gets a tooltip explaining what it means:

| Element | Tooltip |
|---------|---------|
| Confidence bar | "The shaded region shows the confidence range. Left edge: minimum supported confidence. Right edge: maximum possible with current evidence. The gap is uncertainty that more data could resolve." |
| Confidence % | "Based on {N} independent measurements. Higher means more evidence supports this interpretation." |
| "Sources agree" badge | "All evidence sources (seismic, well data, attributes) point in the same direction." |
| "Sources partially disagree" | "Some evidence sources give conflicting signals. Tap for details." |
| "What's Missing" card | "These additional data sources would most reduce uncertainty in this interpretation." |
| Timeline step | "Each step represents a tool call that produced evidence. Green = contributed confidence. Gray = structural (no evidence)." |
| Self-correction indicator | "VERITY detected an issue in the AI's response and automatically corrected it before showing you the result." |

#### Step 3: SDD — "What's Missing" recommendation engine

The ignorance gap (m(Θ)) is currently just a number. The mapping doc says it should be an actionable recommendation. Logic:

1. Check which evidence groups are present in the DAG (seismic_view, seismic_attribute, well_data, well_tie)
2. For each MISSING group, estimate the confidence impact if it were added (based on typical mass function ranges from the threshold config)
3. Rank by expected impact and display: "Could be strengthened by: well logs (high impact), coherence check (moderate impact)"

This requires a small backend addition: `GET /api/chat/{id}/lineage` response includes a `recommendations` field computed from the DAG's missing evidence groups.

#### Step 4: TDD RED — Write tests

**File:** `verity/tests/test_ui_mapping.py` (new)

| Test | Verifies |
|------|----------|
| `test_conflict_badge_green` | K < 0.15 → "Sources agree" |
| `test_conflict_badge_yellow` | 0.15 ≤ K < 0.35 → "Sources partially disagree" |
| `test_conflict_badge_red` | K ≥ 0.35 → "Sources conflict" |
| `test_disbelief_hidden_when_low` | m(¬H) ≤ 0.15 → no "Evidence against" indicator |
| `test_disbelief_shown_when_high` | m(¬H) > 0.15 → "Evidence against this exists" |
| `test_recommendations_missing_well_data` | DAG with only seismic → recommends "well logs (high impact)" |
| `test_recommendations_missing_attributes` | DAG with extraction only → recommends "SNR, coherence (moderate impact)" |
| `test_recommendations_all_groups_present` | Full DAG → empty recommendations |
| `test_validation_display_all_pass` | All rules pass → "Verified — all checks passed" |
| `test_validation_display_warnings` | 2 warnings → "2 items flagged" |
| `test_remediation_indicator` | remediation_count > 0 → "System caught and corrected..." |
| `test_template_to_plain_language` | "seismic_extraction" → "Amplitude Extraction", "metadata_query" → "Metadata Lookup" |

#### Step 5: Implement backend recommendation engine

**File:** `mcp-ui-client/backend/app/validation_wrapper.py`

Add `recommendations` field to `get_lineage_data()` response:
```json
{
  "recommendations": [
    {"action": "Acquire well logs", "impact": "high", "expected_boost": 24},
    {"action": "Compute coherence", "impact": "moderate", "expected_boost": 12}
  ]
}
```

#### Step 6: Implement frontend — Level 1 (Summary)

**File:** `mcp-ui-client/frontend/src/components/LineagePanel.tsx`

Replace the four summary cards + confidence bar with:
- Single range bar (Belief to Plausibility)
- Confidence headline
- Source agreement badge
- "What's Missing" card
- Self-correction indicator (when applicable)

#### Step 7: Implement frontend — Level 2 (Detail)

**File:** `mcp-ui-client/frontend/src/components/LineagePanel.tsx`

Replace the DAG view (in default mode) with a vertical timeline:
- Plain-language step names
- Compute tier icons
- Duration badges
- Mini confidence dots (green/yellow/red)
- Validation summary

#### Step 8: Implement frontend — Level 3 (Auditor toggle)

Add a toggle button in the panel header: "Technical View" / "Summary View"
- Summary View (default): Levels 1 + 2
- Technical View: Current DAG + diagnostics (unchanged)

#### Step 9: Implement tooltips

Add tooltips to all interactive elements using a lightweight tooltip component (title attribute or custom hover component).

#### Files Changed

| File | Change |
|------|--------|
| `verity/tests/test_ui_mapping.py` | New — tests for mapping logic |
| `mcp-ui-client/backend/app/validation_wrapper.py` | Add `recommendations` to lineage response |
| `mcp-ui-client/frontend/src/components/LineagePanel.tsx` | Three-level progressive disclosure + tooltips |
| `mcp-ui-client/frontend/src/types/chat.ts` | Add recommendation types |

### Phase 7: Cross-Session Lineage
Deferred from AD-P3-03:
- DAG persistence across conversations (not just per-session)
- Forward BFS staleness detection with materiality M = Δ × S × λ^hops
- Re-interpretation triggers when upstream data changes
- Cross-session OSDU Activity linking

### Phase 8: Polish & Production Readiness
- Settings UI toggle for `activity_sync_enabled`
- Auto-refresh OSDU tab (poll until all nodes synced)
- Conversation management (new chat, conversation history)
- OSDU ActivityTemplate registration (formal schema, not convention IDs)
- Error retry queue for failed OSDU syncs
