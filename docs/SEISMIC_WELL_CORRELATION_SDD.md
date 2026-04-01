# Seismic-to-Well Correlation Coefficient — Specification

## Overview

Compute a quantitative correlation between the seismic amplitude trace at a well location and the well's log curve data. This is the first real Dempster-Shafer mass function input for VERITY — measuring belief that seismic and well evidence are consistent.

## Requirements

### R1: Correlation Computation

New function `compute_trace_log_correlation()`:

```python
def compute_trace_log_correlation(
    trace_amplitudes: np.ndarray,    # seismic trace at well location
    trace_twt: np.ndarray,           # TWT axis for trace (from VDS)
    log_twt: List[float],            # log curve TWT values (from checkshot conversion)
    log_values: List[float],         # log curve values
    curve_name: str,                 # e.g., "GR", "DT", "RHOB"
) -> dict:
```

Returns:
```python
{
    "correlation_coefficient": float,  # Pearson r, [-1, 1]
    "p_value": float,                  # statistical significance
    "n_samples": int,                  # number of overlapping samples used
    "twt_window": [float, float],      # TWT range of overlap
    "method": str,                     # "direct" or "reflection_coefficient"
    "curve_name": str,
    "interpretation": str,             # human-readable: "strong positive", "weak", etc.
}
```

### R2: Correlation Method Selection

The method depends on the log curve type:

**DT/DTS (sonic):**
- Compute reflection coefficient series: `RC[i] = (Z[i+1] - Z[i]) / (Z[i+1] + Z[i])` where Z = impedance
- If RHOB available: `Z = RHOB * (1e6 / DT)` (acoustic impedance)
- If RHOB not available: `Z = 1e6 / DT` (velocity proxy)
- Correlate RC series with seismic trace (seismic measures reflectivity)
- Method: `"reflection_coefficient"`

**GR, RHOB, NPHI, other curves:**
- Direct Pearson correlation between resampled log and seismic trace
- This is an indirect measure (GR doesn't measure impedance)
- Method: `"direct"`

### R3: Resampling

The seismic trace and log curve are on different sample grids:
- Seismic: regular grid (e.g., every 4ms), from VDS axis descriptor
- Log: irregular TWT values (from checkshot conversion of MD samples)

Resample the log curve to the seismic TWT grid using linear interpolation over the overlapping TWT window. Use `np.interp()` — no hardcoded intervals.

### R4: Integration with extract_trace_at_well

When `include_logs=True`, the MCP tool computes correlation for each requested log curve and includes results in the response metadata:

```json
{
  "correlations": {
    "GR": {
      "correlation_coefficient": 0.42,
      "p_value": 0.001,
      "n_samples": 634,
      "twt_window": [167, 2711],
      "method": "direct",
      "interpretation": "moderate positive"
    }
  }
}
```

### R5: Visualization

The correlation coefficient is displayed on the trace comparison image:
- Text annotation between panels: `r = 0.42 (moderate)`
- Color-coded: green for |r| > 0.6, yellow for 0.3-0.6, red for < 0.3

### R6: Interpretation Thresholds

Derived from the absolute value of correlation coefficient:
- |r| >= 0.7: "strong"
- |r| >= 0.4: "moderate"
- |r| >= 0.2: "weak"
- |r| < 0.2: "negligible"

Sign: "positive" or "negative" (negative for DT — high slowness = low impedance = trough)

These are standard statistical thresholds, not domain-hardcoded values.

### R7: No Hardcoded Values

- Resampling interval from seismic trace (VDS metadata)
- TWT overlap window computed from actual data intersection
- No hardcoded correlation thresholds beyond standard statistical categories
- No assumed curve types — method selected from curve name

## Non-Requirements

- Wavelet estimation and synthetic seismogram (future VERITY phase)
- Time shift optimization / lag correlation (future)
- Multi-well correlation comparison (future)
