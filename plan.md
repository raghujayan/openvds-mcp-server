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

### Phase 6: UI Humanization (DS Engine → Plain Language) (2026-04-08)
- `verity/core/ui_mapping.py` — pure functions: `conflict_badge`, `disbelief_indicator`, `compute_recommendations`, `validation_display`, `remediation_indicator`, `template_plain_name`, `template_category`
- `validation_wrapper.py` `get_lineage_data()` — injects plain_name, category, compute_tier, conflict_badge, disbelief, recommendations into API response
- `LineagePanel.tsx` — three-level progressive disclosure: Summary (confidence bar, source agreement, What's Missing), Detail (plain-language timeline), Auditor (full DAG, unchanged)
- `chat.ts` — TypeScript types for ConflictBadge, Recommendation, DisbeliefIndicator, RemediationIndicator
- 38 tests passing (conflict badges, disbelief, recommendations, validation display, remediation, template names)

### Phase 9: Seismic Data Extraction Integrity (2026-04-07)
- Fixed extraction stats to use clean array (excluding NaN/sentinels) in `vds_client.py`
- `waitForCompletion()` return value checked — raises `VDSExtractionError` on failure
- `np.empty` → `np.full(..., np.nan)` in coherence agent for defense-in-depth
- DS conflict wiring fixes

---

### Phase 4: Advanced Seismic Attributes (2026-04-08)

**Implemented:** 3 compute agents + mass functions + thresholds + templates + interceptor wiring + UI mapping
- **4A: Spectral Decomposition** — `SpectralDecompAgent`, short-window DFT, `spectral_decomp_mass(bandwidth_hz, dominant_freq_hz)`
- **4B: RMS Amplitude** — `RMSAmplitudeAgent`, per-trace RMS + anomaly detection, `rms_amplitude_mass(rms_dynamic_range_db, anomalous_trace_ratio)`
- **4C: Instantaneous Attributes** — `InstantaneousAgent`, Hilbert transform → envelope/phase/freq, `instantaneous_attributes_mass(phase_stability, frequency_bandwidth_hz)`
- 4D (AVO) deferred — requires pre-stack data
- 41 new tests (pure computation + mass functions + interceptor routing), 482 total passing
- MCP tools: `compute_spectral_decomp`, `compute_rms_amplitude`, `compute_instantaneous_attributes` (registration pending in openvds_mcp_server.py — requires Docker rebuild)

**Detailed plan below (for reference):**

**Scope:** 4A (Spectral Decomposition), 4B (RMS Amplitude), 4C (Instantaneous Attributes). 4D (AVO) deferred — requires pre-stack data which Volve post-stack doesn't have.

Each sub-phase follows the same pattern (established in Phases 1-3):
1. Compute agent (`src/compute_agents/`) inheriting `BaseComputeAgent`
2. Mass function (`verity/core/mass_functions.py`)
3. Threshold dataclass (`verity/core/models.py`) added to `ThresholdConfig`
4. Template registered (`verity/core/templates.py`)
5. MCP tool definition + dispatch (`src/openvds_mcp_server.py`)
6. Chat interceptor wiring (`verity/integration/chat_interceptor.py`)
7. UI mapping (`verity/core/ui_mapping.py`)
8. Agent manager init (`src/agent_manager.py`, `src/compute_agents/__init__.py`)
9. Unit tests + interceptor routing tests
10. System test against Volve (Rule #2)

---

#### Phase 4A: Spectral Decomposition

**What:** Short-window DFT at user-specified target frequencies. Returns dominant frequency, spectral bandwidth, and per-frequency amplitude maps. Key for thin-bed detection, DHI identification, and stratigraphic analysis.

**Compute agent:** `src/compute_agents/spectral_decomp_agent.py`
- `SpectralDecompAgent(BaseComputeAgent)`
- `compute_spectral_from_data(data_2d, sample_rate_ms, target_freqs, window_samples)` — pure computation, testable without VDS
  - Short-window DFT (Hanning-windowed) centered at each sample
  - Returns: `dominant_frequency_hz`, `spectral_bandwidth_hz`, `peak_amplitude`, `frequency_amplitudes` dict
- `compute_spectral_decomp(survey_id, inline_range, crossline_range, sample_range, target_frequencies, window_ms)` — VDS extraction + compute

**Mass function:** `spectral_decomp_mass(bandwidth_hz, dominant_freq_hz, config)`
- Wider bandwidth = more frequencies preserved = better data quality for interpretation
- Thresholds: `bandwidth_excellent_hz=30`, `bandwidth_good_hz=15`, `bandwidth_fair_hz=8`
- High bandwidth → m(H)=0.60, m(¬H)=0.05 | Low bandwidth → m(H)=0.20, m(¬H)=0.30

**Threshold dataclass:** `SpectralDecompThresholds`
- `bandwidth_excellent_hz: float = 30`
- `bandwidth_good_hz: float = 15`
- `bandwidth_fair_hz: float = 8`
- `belief_cap: float = 0.65`

**Template:** `spectral_decomposition` → evidence_group `seismic_attribute`, compute_tier `local`

**MCP tool:** `compute_spectral_decomp` — inputs: survey_id, inline_range, crossline_range, sample_range, target_frequencies (array of Hz), window_ms (default 40)

---

#### Phase 4B: RMS Amplitude

**What:** Root-mean-square amplitude in a time window. Standard DHI (Direct Hydrocarbon Indicator) attribute. Used to map amplitude anomalies at horizon level.

**Compute agent:** `src/compute_agents/rms_amplitude_agent.py`
- `RMSAmplitudeAgent(BaseComputeAgent)`
- `compute_rms_from_data(data_2d, sample_rate_ms)` — pure computation
  - RMS per trace in window, mean/std across traces, anomaly detection (traces > 2σ from mean RMS)
  - Returns: `rms_mean`, `rms_std`, `rms_min`, `rms_max`, `anomalous_trace_ratio`, `dynamic_range_db`
- `compute_rms_amplitude(survey_id, inline_range, crossline_range, sample_range)` — VDS extraction + compute

**Mass function:** `rms_amplitude_mass(rms_dynamic_range_db, anomalous_trace_ratio, config)`
- High dynamic range + clear anomalies = stronger evidence
- Thresholds: `dynamic_range_strong_db=25`, `dynamic_range_moderate_db=15`, `anomaly_ratio_significant=0.1`

**Threshold dataclass:** `RMSAmplitudeThresholds`
- `dynamic_range_strong_db: float = 25`
- `dynamic_range_moderate_db: float = 15`
- `anomaly_ratio_significant: float = 0.1`
- `belief_cap: float = 0.65`

**Template:** `rms_amplitude` → evidence_group `seismic_attribute`, compute_tier `local`

**MCP tool:** `compute_rms_amplitude` — inputs: survey_id, inline_range, crossline_range, sample_range

---

#### Phase 4C: Instantaneous Attributes

**What:** Hilbert transform → analytic signal → envelope (instantaneous amplitude), instantaneous phase, instantaneous frequency. Three attributes from one computation. Core interpretation tools.

**Compute agent:** `src/compute_agents/instantaneous_agent.py`
- `InstantaneousAgent(BaseComputeAgent)`
- `compute_instantaneous_from_data(data_2d, sample_rate_ms)` — pure computation
  - Hilbert transform per trace → analytic signal
  - Envelope = |analytic|, Phase = angle(analytic), Frequency = d(phase)/dt / (2π·dt)
  - Returns: `envelope_mean`, `envelope_std`, `phase_stability` (fraction of traces with smooth phase), `frequency_mean_hz`, `frequency_std_hz`, `frequency_bandwidth_hz`
- `compute_instantaneous_attributes(survey_id, inline_range, crossline_range, sample_range)` — VDS extraction + compute

**Mass function:** `instantaneous_attributes_mass(phase_stability, frequency_bandwidth_hz, config)`
- Stable phase + wide frequency band = high-quality data for interpretation
- Thresholds: `phase_stability_strong=0.8`, `phase_stability_moderate=0.5`, `frequency_bandwidth_good_hz=20`

**Threshold dataclass:** `InstantaneousThresholds`
- `phase_stability_strong: float = 0.8`
- `phase_stability_moderate: float = 0.5`
- `frequency_bandwidth_good_hz: float = 20`
- `belief_cap: float = 0.60`

**Template:** `instantaneous_attributes` → evidence_group `seismic_attribute`, compute_tier `local`

**MCP tool:** `compute_instantaneous_attributes` — inputs: survey_id, inline_range, crossline_range, sample_range

---

#### Implementation Plan (TDD, 3 sub-phases)

##### Step 1: RED — Write failing tests for all 3 agents + mass functions + interceptor routing

**New test files:**
- `tests/test_spectral_decomp_agent.py` — pure computation + interceptor routing (≈10 tests)
- `tests/test_rms_amplitude_agent.py` — pure computation + interceptor routing (≈10 tests)
- `tests/test_instantaneous_agent.py` — pure computation + interceptor routing (≈10 tests)

**Tests per agent (same pattern as `test_snr_agent.py`):**

| Category | Tests |
|----------|-------|
| Pure computation — expected output | Signal with known freq → correct dominant_frequency |
| Pure computation — edge cases | All NaN → graceful fallback |
| Pure computation — output keys | Result contains all required keys |
| Mass function — tiered thresholds | Excellent/good/fair/poor → expected m(H) |
| Interceptor routing | Tool result → template_id → correct mass values |
| Interceptor diagnostics | Diagnostics populated with correct input keys |

Run → confirm all RED.

##### Step 2: GREEN — Implement all 3 agents + mass functions + wiring

For EACH agent (4A, 4B, 4C):
1. Add threshold dataclass to `verity/core/models.py` + wire into `ThresholdConfig`
2. Add mass function to `verity/core/mass_functions.py`
3. Add template to `verity/core/templates.py`
4. Add compute agent to `src/compute_agents/`
5. Add to `src/compute_agents/__init__.py`
6. Add to `src/agent_manager.py`
7. Add MCP tool definition + dispatch to `src/openvds_mcp_server.py`
8. Add tool→template mapping in `verity/integration/chat_interceptor.py`
9. Add stats extraction keys in `_extract_stats()` and `_extracted_stats` allowlist
10. Add `_compute_mass()` routing branch
11. Add `_compute_mass_diagnostics()` branch
12. Add to `_ATTRIBUTE_TEMPLATES` set
13. Add to `verity/core/ui_mapping.py` (TEMPLATE_PLAIN_NAMES + TEMPLATE_CATEGORIES)

Run tests → confirm GREEN.

##### Step 3: System tests against Volve (Rule #2)

**File:** `tests/test_seismic_system.py` (append)

| Test | Verifies |
|------|----------|
| `test_spectral_decomp_volve` | Spectral decomp on Volve IL 10150 → dominant_frequency > 0, bandwidth > 0 |
| `test_rms_amplitude_volve` | RMS amplitude on Volve zone → rms_mean > 0, finite values |
| `test_instantaneous_volve` | Instantaneous attrs on Volve IL 10150 → envelope_mean > 0, frequency finite |

Mark `@pytest.mark.system`.

##### Step 4: Full test suite regression check

- All new tests pass
- All pre-existing tests still pass
- No regressions

---

#### Files Changed (All 3 sub-phases combined)

| File | Change |
|------|--------|
| `src/compute_agents/spectral_decomp_agent.py` | New — spectral decomposition agent |
| `src/compute_agents/rms_amplitude_agent.py` | New — RMS amplitude agent |
| `src/compute_agents/instantaneous_agent.py` | New — instantaneous attributes agent |
| `src/compute_agents/__init__.py` | Add 3 new exports |
| `src/agent_manager.py` | Init 3 new agents |
| `src/openvds_mcp_server.py` | 3 new MCP tool defs + dispatch branches |
| `verity/core/models.py` | 3 new threshold dataclasses + ThresholdConfig fields |
| `verity/core/mass_functions.py` | 3 new mass functions |
| `verity/core/templates.py` | 3 new template registrations |
| `verity/core/ui_mapping.py` | 3 new entries in TEMPLATE_PLAIN_NAMES + TEMPLATE_CATEGORIES |
| `verity/integration/chat_interceptor.py` | 3 new tool→template mappings + mass routing + stats keys |
| `tests/test_spectral_decomp_agent.py` | New — ≈10 tests |
| `tests/test_rms_amplitude_agent.py` | New — ≈10 tests |
| `tests/test_instantaneous_agent.py` | New — ≈10 tests |
| `tests/test_seismic_system.py` | Append — 3 system tests |

---

## Future Phases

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
