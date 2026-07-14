# Phase A SDD — Well-to-Seismic Tie Image

**Status:** Spec (Step 0)
**Goal:** `compute_well_tie` returns a wiggle-plot PNG (synthetic vs. real seismic, aligned)
alongside its existing numeric result, so GeoAgent can show the tie in chat — the
"1 — Well-to-Seismic Tie" demo panel.

## Motivation

`compute_well_tie` already computes the tie from **real** DT+RHOB logs and the **real**
extracted seismic trace, returning `correlation_coefficient`, `time_shift_ms`, and the
`synthetic_trace` / `seismic_trace` arrays as JSON. There is no image, and the raw arrays
are dumped as text. This phase renders those arrays as a domain-standard tie display and
returns it as MCP `ImageContent`. No new data, no new computation — only visualization of
values the tool already produced (RULE #1: tool-backed evidence only).

## Contract

### New renderer — `SeismicVisualizer.create_well_tie_image`

```
create_well_tie_image(
    synthetic_trace: np.ndarray | list[float],
    seismic_trace:   np.ndarray | list[float],
    twt_range:       tuple[float, float] | list[float],   # [start_ms, end_ms]
    well_name:       str,
    correlation_coefficient: float,
    time_shift_ms:   float,
    wavelet_freq_hz: float = 25.0,
    formation_tops:  Optional[list[dict]] = None,          # [{"name": str, "twt_ms": float}]
) -> bytes      # PNG bytes
```

**Rendering (matches existing wiggle house style in `create_trace_comparison_image`):**
- Two panels sharing an inverted TWT y-axis (deeper = lower): **Synthetic** | **Seismic**.
- Each panel: normalized wiggle with positive-fill `#FF4444`, negative-fill `#4444FF`,
  black trace line, zero reference line.
- Optional formation tops as green horizontal lines + labels across both panels.
- Suptitle: `Well-to-Seismic Tie: {well_name}   r={corr:.2f}   Δt={shift:.1f} ms   ({freq:.0f} Hz Ricker)`.
- Returns PNG bytes via existing `_fig_to_bytes`.

**Edge cases:**
- Empty or length-<5 traces → raise `ValueError` (caller falls back to text-only result).
- Synthetic and seismic of differing length → trim to the shorter (defensive).
- TWT axis derived from `twt_range` endpoints by `linspace` over the trace length (the tie
  grid is regular, so endpoints are exact).

### Tool wiring — `compute_well_tie` in `openvds_mcp_server.py`

After the numeric `result` is built (with `well_position`, `data_window`):
1. If `result["n_samples"] >= 5` and both traces non-empty, render via
   `create_well_tie_image(...)` and store raw PNG bytes in `result["image_data"]`.
2. Return follows the **same image pattern** as `extract_inline_image`
   (honor `send_to_claude` consent):
   - consent → `[ImageContent(base64 png), TextContent(metadata json)]`
   - privacy → `[TextContent(metadata json only)]`
   - The metadata JSON carries `correlation_coefficient`, `time_shift_ms`, `well_name`,
     `well_position`, `twt_range`, `n_samples`, `data_window` — **not** the raw trace
     arrays (the image conveys them; keeps the text payload small).
3. If rendering raises / traces empty → fall through to the existing text-only return
   (no regression; the empty-tie / error cases still return JSON).

## Tests

**Unit (`tests/test_well_tie_image.py`, no OSDU):**
- Returns valid PNG (starts with `\x89PNG`) for representative synthetic+seismic arrays.
- Formation-tops overlay path renders without error and returns PNG.
- Empty traces → `ValueError`.
- Mismatched lengths → trimmed, still returns PNG.

**System (`tests/test_well_tie_system.py`, `@pytest.mark.system`):**
- `compute_well_tie` over `sd://opendes/converter/VolveCompressedWithCRS` returns a result
  whose envelope contains image content (real DT+RHOB, real trace).

**Perf:** record `create_well_tie_image` wall-clock; set a baseline assertion (< 3 s).

## Non-goals
- Formation-top fetching inside the tie tool (tops are Phase B / Panel 2). `formation_tops`
  is accepted but optional and not populated by `compute_well_tie` in this phase.
