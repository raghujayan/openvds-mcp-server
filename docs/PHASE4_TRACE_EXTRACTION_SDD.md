# Phase 4: Amplitude Extraction at Well Location — Specification

## Overview

Extract a 1D seismic amplitude trace at the exact well bore position from a VDS volume. Optionally compare with well log curves and generate a side-by-side visualization. Foundation for VERITY DS confidence scoring.

## Requirements

### R1: VDSClient.extract_trace()

New method on VDSClient:

```python
async def extract_trace(
    self, survey_id: str, inline: float, crossline: float
) -> dict:
    """Extract a single seismic trace at the given IL/XL position.

    Snaps to nearest valid grid point. Returns all samples along the
    sample axis.

    Returns:
        {
            "amplitudes": List[float],      # 1D trace values
            "sample_start": float,          # first sample coordinate
            "sample_end": float,            # last sample coordinate
            "sample_interval": float,       # from VDS axis descriptor
            "sample_count": int,            # len(amplitudes)
            "sample_unit": str,             # "ms" or "m" from VDS
            "inline_actual": int,           # snapped IL
            "crossline_actual": int,        # snapped XL
            "inline_requested": float,      # original request
            "crossline_requested": float,   # original request
        }
    """
```

Constraints:
- Sample interval derived from VDS axis descriptor, never hardcoded
- Sample unit derived from VDS metadata (time vs depth domain)
- IL/XL snapped to nearest valid grid point using axis descriptor `coordinateToIndex()`
- Returns error dict if IL/XL is outside survey bounds
- Uses the same VDS handle caching as other extract methods

### R2: compute_well_survey_position()

New function in `well_positioning.py` that consolidates the CRS pipeline:

```python
def compute_well_survey_position(
    well_lat: float, well_lon: float,
    vds_handle, layout
) -> Optional[WellPosition]:
    """Compute a well's inline/crossline position in a survey.

    Pipeline:
    1. Extract CRS WKT from VDS metadata
    2. Transform WGS84 (lat/lon) to survey CRS via pyproj
    3. Solve affine transform for IL/XL using VDS origin + spacing vectors
    4. Report inside_survey flag

    Returns None if VDS lacks CRS metadata.
    """
```

Constraints:
- CRS from VDS WKT metadata, never hardcoded EPSG
- Handles missing CRS gracefully (returns None)
- Defensive type handling for lat/lon (convert to float, handle None)

### R3: MCP Tool — extract_trace_at_well

New tool registered in `openvds_mcp_server.py`:

```
Tool: extract_trace_at_well
Input:
  survey_id: str       (required)
  well_name: str       (required)
  include_logs: bool   (default: false)
  log_curves: str[]    (optional, e.g. ["GR", "DT"])
```

Pipeline:
1. Fetch well lat/lon from OSDU (`get-well-info`)
2. Open VDS, compute well IL/XL via `compute_well_survey_position()`
3. Extract trace via `extract_trace()`
4. If `include_logs`: fetch log curves + checkshots, convert to TWT
5. Generate visualization via `create_trace_comparison_image()`
6. Return image + trace data + position info

### R4: Trace Visualization

New method `SeismicVisualizer.create_trace_comparison_image()`:

```python
def create_trace_comparison_image(
    self,
    trace_amplitudes: np.ndarray,
    sample_range: Tuple[float, float],
    sample_interval: float,
    well_name: str,
    log_curves: Optional[Dict[str, Dict]] = None,  # name -> {twt, values}
    formation_tops: Optional[List[Dict]] = None,    # [{name, twt_ms}]
    colormap: str = "seismic",
) -> bytes:
```

Layout:
- Panel 1 (left): Seismic wiggle trace with fill (positive=red, negative=blue)
- Panel 2+ (middle): One panel per log curve in TWT (filled wiggle, curve-specific colors)
- Formation tops: horizontal tick marks across all panels
- Y-axis: TWT (ms) or depth (m) — derived from VDS sample unit
- Title: well name + survey ID + IL/XL position
- Correlation coefficient displayed if log data available

### R5: Backend Direct API

`POST /api/traces/extract`:

```json
Request: {
  "survey_id": "sd://opendes/converter/VolveCompressedWithCRS",
  "well_name": "15/9-F-11 B",
  "include_logs": true,
  "log_curves": ["GR"]
}
Response: {
  "success": true,
  "image": "<base64>",
  "trace": {
    "sample_count": 1126,
    "sample_start": 0,
    "sample_end": 4500,
    "sample_interval": 4.0,
    "sample_unit": "ms"
  },
  "well_position": {
    "inline": 10151,
    "crossline": 2276,
    "inside_survey": true
  }
}
```

### R6: No Hardcoded Values

- No hardcoded EPSG codes — CRS from VDS WKT
- No hardcoded sample intervals — from VDS axis descriptor
- No hardcoded well coordinates — from OSDU
- No hardcoded depth ranges — from VDS sample axis min/max
- No hardcoded correlation thresholds
- No fake/placeholder trace data

### R7: Defensive Type Handling

- Well lat/lon: convert to float, handle None/string
- Trace amplitudes: validate numpy array, handle NaN
- Log values: handle None in bulk data (existing pattern)
- Checkshot MD/TWT: validate before math operations

## Non-Requirements

- Synthetic seismogram generation (requires wavelet estimation — future)
- Cross-correlation lag optimization (future)
- Multi-well trace comparison (future)
- Trace extraction at arbitrary coordinates (only at well positions for now)
