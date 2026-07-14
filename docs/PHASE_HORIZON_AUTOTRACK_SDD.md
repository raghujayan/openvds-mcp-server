# Phase B SDD — Horizon Auto-Track & Validation

**Status:** Spec (Step 0)
**Goal:** A compute tool that **seeds from a real formation-top TWT at a well**, auto-tracks
that reflector across the **real** seismic section through the well, validates the tracked
horizon against the tie, and returns a section image with the horizon overlaid — the
"2 — Horizon Validation" demo panel.

## Data-integrity stance (RULE #1, no fake data)

- **Seed** is a real formation marker (`*_Marker.txt` MD → TWT via real checkshots).
- **Track** follows real amplitude extrema across real extracted traces. No interpolation
  of invented values; a trace where tracking fails is recorded as `null`, not guessed.
- **Validation** compares the tracked horizon's TWT *at the well* to the seed TWT — a real
  residual. The horizon is tool-backed evidence, fed through a mass function and lineage;
  it is never eyeballed.

## Scope

Track across the **2-D inline section that passes through the well** (seeded at the well's
crossline), not the full 3-D volume. This is what the demo panel shows (a section with the
picked horizon) and is cheap. Full-volume tracking is a documented non-goal/extension.

## Contract

### Pure tracker core — `HorizonTrackAgent.track_horizon_2d`

```
track_horizon_2d(
    section: np.ndarray,          # shape (n_traces, n_samples), real amplitudes
    sample_start_ms: float,       # TWT of sample 0 (from VDS)
    sample_interval_ms: float,    # TWT spacing (from VDS)
    seed_trace_idx: int,          # crossline index of the well within the section
    seed_twt_ms: float,           # real marker TWT at the well
    search_radius_ms: float = 12.0,
) -> dict
```

Algorithm (amplitude auto-tracker):
1. Convert `seed_twt_ms` → seed sample; **snap** to the nearest extremum (peak or trough)
   within `search_radius_ms`. The snapped sample's sign defines the tracked **polarity**.
2. Walk left and right from `seed_trace_idx`. For each neighbour, search within
   `search_radius_ms` of the *previous trace's* pick for the nearest **same-polarity**
   extremum; record its TWT. If none within the window, record `None` (gap) and stop
   propagating past a configurable run of gaps.
3. Return:
   ```
   {
     "horizon_twt": [float | None, ...],   # one per trace, indexed by section trace
     "polarity": "peak" | "trough",
     "seed_trace_idx": int,
     "seed_twt_ms": float,                 # snapped seed TWT
     "tracked_count": int,
     "coverage": float,                    # tracked / n_traces
   }
   ```

Pure numpy, no VDS/OSDU — unit-testable with a constructed dipping-reflector section.

### Mass function — `horizon_consistency_mass`

```
horizon_consistency_mass(residual_ms: float, coverage: float, config=None) -> MassFunction
```
- `residual_ms` = |tracked horizon TWT at well − seed TWT| (alignment with the tie).
- `coverage` = fraction of the section successfully tracked (auto-track quality).
- Small residual + high coverage → belief; large residual → disbelief; low coverage →
  ignorance. Thresholds from new `ThresholdConfig.horizon` group (model-level configurable;
  UI exposure is a follow-up, tracked separately).

### Section overlay — `SeismicVisualizer.create_horizon_section_image`

Renders the real inline section (reuse existing colormap/clip logic) with the tracked
horizon drawn as a polyline over trace indices (gaps left as breaks), the well crossline
marked, the seed marker annotated, and residual + coverage in the title.

### MCP tool — `track_horizon`

Inputs: `survey_id`, `well_name`, `formation_name` (seed selector) OR explicit `seed_twt_ms`,
optional `search_radius_ms`. Steps:
1. Resolve well inline/crossline via `compute_well_survey_position` (real CRS).
2. Seed TWT: fetch the formation marker for the well, MD → TWT via real checkshots. If
   `seed_twt_ms` is given explicitly, use it.
3. Extract the **inline section** through the well (`extract_inline`, `return_data=True`).
4. `track_horizon_2d(...)` seeded at the well crossline + seed TWT.
5. Validate: residual = |horizon_twt[well_xl] − seed_twt|; coverage from tracker.
6. `horizon_consistency_mass(residual, coverage)`; emit lineage Activity Instance.
7. Render `create_horizon_section_image`; return `[ImageContent, TextContent(metadata)]`
   honoring `send_to_claude`. Metadata carries residual, coverage, polarity, mass, lineage.

Graceful degradation: missing CRS / marker / checkshots / outside-survey → text error
(no fabricated seed), same as `compute_well_tie`.

## Tests
- **Unit** `tests/test_horizon_track_agent.py`: snap-to-extremum; tracks a known dipping
  reflector across a synthetic section; polarity detection; gap handling; coverage.
- **Unit** `verity/tests/test_horizon_mass.py`: residual/coverage → mass monotonicity,
  `m_h+m_not_h+m_theta==1`, small-residual belief, large-residual disbelief, low-coverage
  ignorance.
- **Unit** `tests/test_horizon_section_image.py`: overlay renders valid PNG, gaps handled.
- **System** `tests/test_horizon_system.py` (`@pytest.mark.system`): seed = real Hugin Top,
  track across real Volve inline, assert horizon + residual + PNG returned.
- **Baselines (RULE #3):** if the new mass function enters any demo scenario, recompute via
  `python3 -m verity.tests.compute_demo_baselines` and update `_S*_BASELINES`. (The new mass
  function is additive; existing scenarios are unaffected — verify by running the suite.)

## Non-goals
- Full 3-D volume tracking / horizon grid export.
- Settings-UI exposure of `ThresholdConfig.horizon` (model-level config only this phase).
- Multi-seed / fault-aware tracking (single seed, stop at gap runs).
