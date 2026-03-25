# Interpretation Display — Phased Development Plan

## Goal

Extend GeoAgent's visualization panel to provide a standard subsurface interpretation display comparable to Petrel/OpendTect — seismic sections with well trajectories, formation tops, log curves, and map view with wells. Phased for incremental demo value.

---

## Current State

**What exists:**
- Seismic section images (inline, crossline, timeslice) via matplotlib → base64 PNG
- 3D viewer with OrbitControls (textured planes in Three.js)
- Slice navigation sliders (inline/crossline/time)
- Map panel (Kibana iframe, survey locations only)
- Well data in OSDU (17 wells, 10 with log curves, 8 with formation tops)
- All data accessible from OSDU — no disk dependency

**What's missing:**
- Formation tops overlaid on seismic sections
- Well trajectory on seismic sections
- Log curves displayed alongside seismic
- Wells on the map
- Amplitude extraction at well locations
- Multi-survey comparison view

---

## Phase 1: Formation Tops on Seismic Sections

**Value:** Immediately answers "What formations are expected at depth X?" and is the foundation for every subsequent phase.

### What it does

When extracting a seismic section that passes near a well, overlay labeled horizontal markers at formation top positions. The user asks "show me inline 2150 from the Volve survey with well F-11 B formation tops" and sees:

```
                    Inline 2150
        ┌──────────────────────────────┐
        │ ~~~~~~~~~~~~~~~~~~~~~~~~~~~~ │
        │ ═══════ Utsira Fm (882m) ═══ │ ← labeled horizontal line
        │ ~~~~~~~~~~~~~~~~~~~~~~~~~~~~ │
        │ ~~~~~~~~~~~~~~~~~~~~~~~~~~~~ │
        │ ~~~~~~~~~~~~~~~~~~~~~~~~~~~~ │
        │ ═══ Draupne Fm (2846m) ═════ │
        │ ~~~~~~~~~~~~~~~~~~~~~~~~~~~~ │
        │ ═══ Hugin Fm (2884m) ═══════ │
        │ ~~~~~~~~~~~~~~~~~~~~~~~~~~~~ │
        └──────────────────────────────┘
```

### Changes required

**Server-side only — no frontend changes:**

1. **`seismic_viz.py`** — New method `create_inline_image_with_overlays()`:
   - Accepts optional `formation_tops: List[{name, twt_ms}]`
   - After `ax.imshow()`, draws `ax.axhline()` at each formation TWT position
   - Labels with formation name (right-aligned, small font, semi-transparent background)
   - Color: distinct from seismic colormap (e.g., yellow lines with white labels)

2. **`vds_client.py`** — Update `extract_inline_image()`:
   - New optional parameter `well_name: str`
   - If provided, fetch formation tops from OSDU via `osdu_get_well_info`
   - Convert formation marker MD to TWT using checkshot data
   - Pass tops to `create_inline_image_with_overlays()`
   - Same for `extract_crossline_image()` and `extract_timeslice_image()`

3. **`openvds_mcp_server.py`** — Update tool definitions:
   - Add `well_name` optional parameter to `extract_inline_image`, `extract_crossline_image`
   - Claude can say "show inline 2150 with well F-11 B tops"

4. **Depth-to-time conversion:**
   - Formation markers have MD (measured depth)
   - Seismic is in TWT (two-way time)
   - Need checkshot data (MD → TWT) from OSDU
   - If no checkshot available, use TVD with a simple velocity model as fallback (with warning)

### Demo scenario enabled

**"What formations are expected at depth X?"**
- User: "Show me inline 2150 from the Volve survey with formation tops from well F-11 B"
- GeoAgent: Extracts inline, fetches F-11 B formation tops from OSDU, overlays on section
- Output: Seismic image with Utsira, Draupne, Hugin, Ekofisk markers labeled

### Effort: 2-3 days

---

## Phase 2: Well Trajectory + Log Curve on Section

**Value:** The classic well-seismic tie display. Answers "Is this amplitude anomaly consistent with what the well sees?"

### What it does

A vertical line (well trajectory) appears on the seismic section at the well's crossline position, with a GR or impedance log curve plotted as a colored wiggle alongside it.

```
                    Inline 2150
        ┌──────────────────────────────┐
        │ ~~~~~~~~~~~│GR│~~~~~~~~~~~~~ │
        │ ═══ Utsira │  │═════════════ │
        │ ~~~~~~~~~~~│  │~~~~~~~~~~~~~ │
        │ ~~~~~~~~~~~│  │~~~~~~~~~~~~~ │
        │ ═══ Draupne│  │═════════════ │
        │ ~~~~~~~~~~~│██│~~~~~~~~~~~~~ │ ← GR high (shale)
        │ ═══ Hugin  │  │═════════════ │
        │ ~~~~~~~~~~~│  │~~~~~~~~~~~~~ │
        └──────────────────────────────┘
                     ↑
                Well F-11 B at XL 7900
```

### Changes required

1. **`seismic_viz.py`** — Extend overlay method:
   - Accept `well_trajectory: {crossline_position, depth_range}` — vertical line
   - Accept `log_curve: {name, depths[], values[], unit}` — wiggle/fill plot
   - Draw well path as vertical line at the well's crossline
   - Plot log curve as `ax.fill_betweenx()` with amplitude mapped to horizontal offset
   - GR: filled yellow (sand) / gray (shale) at threshold
   - Impedance: colored by value

2. **`vds_client.py`** — Fetch log data:
   - Read curve from OSDU Well DDMS bulk API
   - Resample to seismic sample interval
   - Convert depth to time using checkshot

3. **Backend** — New helper:
   - `get_well_on_section(well_name, section_type, section_value)` — computes where well intersects the section
   - Returns crossline position (for inline section) or inline position (for crossline section)

### Demo scenarios enabled

**"Is this amplitude anomaly consistent with the regional geology?"**
- User: "Show inline at well F-11 T2 location with GR log"
- GeoAgent: Extracts inline at well XL, overlays GR curve, shows formation tops
- The user sees bright amplitudes correlating with low GR (sand) in the Hugin Fm — consistent

**Well-seismic tie (visual)**
- User: "Show well F-11 T2 sonic log on the seismic section"
- GeoAgent: Plots DT curve alongside seismic, formations labeled
- User can visually correlate reflectors with impedance contrasts

### Effort: 3-4 days

---

## Phase 3: Wells on Map

**Value:** Spatial context — see where wells are relative to seismic surveys. Answers "Where are the wells?" and enables spatial selection.

### What it does

The map panel shows well locations as labeled symbols. Clicking a well shows a popup with name, field, TD, available logs. Seismic survey outlines (if available) shown alongside.

### Changes required

1. **`SurveyMap.tsx`** — Add well markers:
   - Fetch well locations from `/api/tools/osdu/list-wells`
   - Render as colored circles (different from survey markers)
   - Popup on click: well name, TD, formation tops count, available log curves
   - Optional: color by data availability (green = full suite, yellow = partial)

2. **Backend** — Well location endpoint (already exists: `osdu_list_wells`)

3. **No MCP/server changes needed** — pure frontend

### Demo scenario enabled

**Spatial overview**
- User opens map panel → sees all 17 Volve wells + seismic survey outlines
- Clicks F-11 B → popup shows 33 formation tops, GR/RHOB/NPHI available
- Clicks "Show inline at this well" → triggers seismic extraction with well overlay

### Effort: 2 days

---

## Phase 4: Amplitude Extraction at Well Location

**Value:** Quantitative comparison — extract actual seismic amplitude at the well bore. Foundation for the patent's DS confidence scoring.

### What it does

Extract a 1D amplitude trace at the exact well location from the seismic volume. Compare with the log curve (impedance) to assess correlation.

```
    Seismic Trace    Well Log (AI)     Correlation
    at F-11 B        at F-11 B
    ┌────────┐       ┌────────┐       ┌──────────┐
    │ ~~~ +  │       │   ██   │       │ r = 0.82 │
    │  ~~~-  │       │  ██    │       │ HIGH     │
    │ ~~~+   │       │ ██     │       │          │
    │  ~~-   │       │   ██   │       │          │
    └────────┘       └────────┘       └──────────┘
```

### Changes required

1. **MCP server** — New tool `extract_trace_at_well`:
   - Input: survey_id, well_name
   - Compute well's inline/crossline position from coordinates
   - Extract single trace (all samples at that IL/XL)
   - Return amplitude array + depth/time array

2. **`seismic_viz.py`** — New method `create_well_tie_display()`:
   - Side-by-side panels: seismic trace, log curve, synthetic (if DT available)
   - Correlation coefficient computed and displayed
   - Formation tops as horizontal markers across all panels

3. **Backend** — Coordinate-to-index conversion:
   - Well lat/lon → survey inline/crossline via spatial transform
   - This is the key technical challenge — need the survey's coordinate system

### Demo scenario enabled

**The patent example (Volve F-11)**
- User: "Extract amplitude at well F-11 B and compare with formation tops"
- GeoAgent: Pulls seismic trace + formation tops, shows correlation
- VERITY: DS scoring — seismic evidence + well evidence combined

### Effort: 3-4 days

---

## Phase 5: Multi-Survey Comparison

**Value:** Answers "Is this amplitude anomaly consistent with the regional geology?" by comparing attributes across surveys.

### What it does

Extract the same inline/crossline/depth window from multiple surveys side by side. Compute comparative statistics.

```
    Fault_Amplitude        gullfaks.vds
    ┌──────────────┐       ┌──────────────┐
    │ Inline 2150  │       │ Inline 526   │
    │ ~~~~~~~~~~~~ │       │ ~~~~~~~~~~~~ │
    │ ~~~~~~~~~~~~ │       │ ~~~~~~~~~~~~ │
    │ ~~~~~~~~~~~~ │       │ ~~~~~~~~~~~~ │
    └──────────────┘       └──────────────┘
    Amp: [-9470, 10679]    Amp: [-5200, 6100]
    SNR: 22 dB             SNR: 18 dB
```

### Changes required

1. **`seismic_viz.py`** — New method `create_comparison_display()`:
   - Accepts 2-4 section images + metadata
   - Renders side-by-side with consistent colorscale
   - Shows statistics comparison table below

2. **MCP tool** — New `extract_comparison`:
   - Input: list of survey_ids, section type, section value
   - Extract from each, generate comparison image

3. **Backend** — Comparison endpoint or Claude orchestrates multiple tool calls

### Demo scenario enabled

**"Is this anomaly consistent?"**
- User: "Compare data quality between Fault_Amplitude and gullfaks surveys"
- GeoAgent: Extracts representative inlines, shows side-by-side
- VERITY: DS scoring from Scenario 3 (SNR comparison with auto-remediation)

### Effort: 2-3 days

---

## Phase 6: Timeslice with Well Locations

**Value:** Map-view seismic with wells plotted — the classic "structure map" display.

### What it does

Timeslice image with well locations plotted as symbols, labeled with formation top depth at that time level.

```
         Timeslice at 2500ms
    ┌────────────────────────────┐
    │ ~~~~~~~~~~~~~~~~~~~~~~~~── │
    │ ~~~~~~ ⊕F-11B ~~~~~~~~~~~ │ ← well symbol at IL/XL position
    │ ~~~~~~ (Hugin 2884m) ~~~~~ │ ← formation at this TWT
    │ ~~~~~~~~~~~~~~~~~~~~~~~~── │
    │ ~~~ ⊕F-1A ~~~~~~~~~~~~~~~ │
    │ ~~~~~~~~~~~~~~~~~~~~~~~~── │
    └────────────────────────────┘
```

### Changes required

1. **`seismic_viz.py`** — Extend timeslice rendering:
   - Accept `wells: [{name, inline_pos, crossline_pos, formation_at_twt}]`
   - Plot well symbols with labels on the timeslice

2. **Coordinate conversion** — Same as Phase 4 (well lat/lon → IL/XL)

### Effort: 1-2 days (builds on Phase 4)

---

## Phase Summary

| Phase | Feature | Demo Value | Dependency | Effort |
|---|---|---|---|---|
| **1** | Formation tops on sections | "What formations at depth X?" | None | 2-3 days |
| **2** | Well trajectory + log curve | Well-seismic tie display | Phase 1 | 3-4 days |
| **3** | Wells on map | Spatial context | None | 2 days |
| **4** | Amplitude at well location | Quantitative well-seismic tie | Phase 2 | 3-4 days |
| **5** | Multi-survey comparison | Regional consistency check | None | 2-3 days |
| **6** | Timeslice with wells | Structure map view | Phase 4 | 1-2 days |

### Recommended execution order for EAGE demo

**Sprint 1 (immediate value):** Phase 1 + Phase 3
- Formation tops on seismic + wells on map
- Enables: "What formations at depth X?", spatial overview
- No complex coordinate transforms needed
- **5 days**

**Sprint 2 (well-seismic tie):** Phase 2 + Phase 4
- Log curves on section + amplitude at well
- Enables: full well-seismic tie display, patent example
- Needs: depth-to-time conversion, coordinate-to-index
- **7 days**

**Sprint 3 (comparison + structure):** Phase 5 + Phase 6
- Multi-survey comparison + timeslice with wells
- Enables: "Is this anomaly consistent?", structure maps
- Builds on Phase 4 coordinate conversion
- **4 days**

**Total: ~16 days for all 6 phases**

---

## Technical Risks

1. **Depth-to-time conversion** — Checkshot data in OSDU may not have TWT for all markers. Fallback: use TVD × 2 / velocity, flag as approximate.

2. **Well-to-survey coordinate mapping** — Converting well lat/lon to survey inline/crossline requires the survey's CRS and bin geometry. SDMS VDS volumes may not expose this via OpenVDS metadata. Fallback: use nearest-trace search.

3. **Performance** — Adding OSDU well data queries to every extraction adds latency. Mitigate: cache well data per session, fetch once on first overlay request.

4. **Image size** — Formation labels + log curves increase matplotlib rendering complexity. Keep under 800KB PNG for MCP transport.

---

---

## Execution Order

### Sprint 1: Formation Tops + Wells on Map (Phase 1 + Phase 3)

**Goal:** Immediate visual value — seismic sections with geological context, spatial overview.

**Execution:**
1. SDD: Spec formation top overlay parameters and rendering behavior
2. TDD RED: Write failing tests for `create_inline_image_with_overlays()` and formation top data flow
3. TDD GREEN: Implement matplotlib overlay rendering
4. TDD RED: Write failing tests for depth-to-time conversion
5. TDD GREEN: Implement checkshot-based MD→TWT conversion
6. Wire into MCP tools (add `well_name` parameter to extraction tools)
7. E2E test: "Show inline 2150 with F-11 B formation tops" → image has labeled markers
8. TDD RED: Write failing tests for wells on map (frontend)
9. TDD GREEN: Implement well markers on SurveyMap
10. E2E test: Map shows 17 wells with popups
11. Full regression + performance check

**Status:** COMPLETED 2026-03-25
- Formation top tick marks at real TWT positions (checkshot interpolation from OSDU)
- Well trajectory at real crossline position (CRS from VDS metadata, pyproj transform)
- CRS parsing generic (from_wkt, not hardcoded EPSG)
- All data from OSDU (checkshots uploaded as WellLog bulk, zero disk dependency)
- Data source mode (OSDU/Local/Mixed) with tool gating
- E2E tested

### Sprint 2: Well-Seismic Tie Display (Phase 2 + Phase 4)

**Goal:** Classic interpretation display — log curves on seismic, amplitude at well.

**Execution:**
1. SDD: Spec well trajectory + log curve overlay
2. TDD RED/GREEN: Well trajectory rendering (vertical line at well's XL position)
3. TDD RED/GREEN: Log curve wiggle/fill display alongside well trajectory
4. TDD RED/GREEN: Amplitude trace extraction at well coordinates
5. Wire coordinate-to-index conversion (well lat/lon → survey IL/XL)
6. E2E test: "Show well F-11 T2 with GR log on seismic" → composite display
7. E2E test: "Extract amplitude at F-11 B" → trace + formation tops
8. Full regression + performance check

**Status:** NOT STARTED

### Sprint 3: Multi-Survey + Structure Maps (Phase 5 + Phase 6)

**Goal:** Regional context — compare surveys, timeslice with wells.

**Execution:**
1. SDD: Spec comparison display layout and statistics
2. TDD RED/GREEN: Side-by-side rendering with consistent colorscale
3. TDD RED/GREEN: Timeslice with well symbols at IL/XL positions
4. Wire into MCP tools
5. E2E tests for all three VERITY demo scenarios
6. Full regression + performance check

**Status:** NOT STARTED

---

## Plan Maintenance

This document is the source of truth for the interpretation display feature. It must be updated:
- When a phase is completed (status → COMPLETED with date)
- When scope changes (additions noted with rationale)
- When technical risks materialize (risk → resolution documented)
- When effort estimates prove wrong (actual vs estimated recorded)

---

## What Is NOT in Scope

- Interactive picking/annotation on seismic sections
- Horizon interpretation (auto-tracking)
- 3D well trajectory rendering in Three.js canvas (2D overlay on matplotlib only for now)
- Synthetic seismogram computation (full convolution with wavelet)
- AVO analysis display
- Multi-well correlation panel
- Log curve editing/QC
