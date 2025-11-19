# Phase 1 Compute Agents - Implementation Summary

## Architectural Shift: Orchestration Over Hypothesization

**Problem**: Claude was hypothesizing about seismic data instead of running real computations, leading to hallucinations caught by Seismic Cop.

**Solution**: Implement compute agents that Claude orchestrates to get REAL numerical results from VDS data.

## New Architecture

```
User Query → Claude orchestrates agents → Agents compute real data → Claude summarizes → APPROVED
```

## Phase 1 Agents Implemented

### 1. **GlobalSamplerAgent** (`src/compute_agents/global_sampler.py`)
**Prevents**: "The amplitude ranges from X to Y" without data

**What it does**:
- Samples every Nth inline/crossline (configurable decimation)
- Computes global statistics in 5-10 seconds
- Returns: min, max, mean, std, median, percentiles, RMS, histogram
- NO interpretation - just numbers

**Example output**:
```json
{
  "statistics": {
    "min": -2487.5,
    "max": 8234.2,
    "mean": 245.8,
    "std": 1834.4,
    "median": 189.3,
    "p95": 2456.7,
    "rms": 1858.2
  },
  "histogram": {
    "bins": [...],
    "counts": [...]
  },
  "execution_time_ms": 6247.3
}
```

### 2. **OutlierDetectorAgent** (`src/compute_agents/outlier_detector.py`)
**Prevents**: "There are bright spots at inline 10350" without analysis

**What it does**:
- Z-score analysis across volume (mean ± 3σ)
- Returns coordinates of outlier voxels
- Clusters nearby outliers into "zones of interest"
- Hierarchical clustering with configurable distance threshold

**Example output**:
```json
{
  "outliers": [
    {
      "inline": 10350,
      "crossline": 1195,
      "sample": 842,
      "time_ms": 1842.5,
      "amplitude": 8234.2,
      "z_score": 4.8,
      "cluster_id": 1
    }
  ],
  "clusters": [
    {
      "cluster_id": 1,
      "size": 47,
      "inline_range": [10340, 10360],
      "crossline_range": [1195, 1210],
      "time_range_ms": [1840.0, 1865.0],
      "mean_amplitude": 7845.3
    }
  ]
}
```

### 3. **WindowExtractorAgent** (`src/compute_agents/window_extractor.py`)
**Prevents**: "This zone has higher amplitudes" without comparison

**What it does**:
- Extracts sub-volume around specified coordinates
- Computes detailed stats for that window
- Compares to global background statistics
- Returns z-score and percentile rank

**Example output**:
```json
{
  "window_stats": {
    "mean": 3245.8,
    "std": 1234.5,
    "min": 234.5,
    "max": 8234.2
  },
  "background_stats": {
    "mean": 245.8,
    "std": 1834.4
  },
  "comparison": {
    "mean_difference": 3000.0,
    "z_score": 1.64,
    "percentile_rank": 94.5
  }
}
```

## Integration Status

### ✅ Completed
1. **Created agent implementations**:
   - `src/compute_agents/__init__.py` - Module initialization
   - `src/compute_agents/global_sampler.py` - Fast global statistics
   - `src/compute_agents/outlier_detector.py` - Anomaly detection
   - `src/compute_agents/window_extractor.py` - Sub-volume analysis

2. **Integrated into agent manager**:
   - Updated `src/agent_manager.py` to import agents
   - Initialized agents in `SeismicAgentManager.__init__()`
   - Agents accessible via `agent_manager.global_sampler`, etc.

3. **Dependencies added**:
   - Added `scipy>=1.10.0` to `requirements.txt` (for clustering)

### ⏳ Next Steps (Not Yet Done)

1. **Expose as MCP Tools**:
   - Add tool handlers in `src/openvds_mcp_server.py`
   - Register tools: `compute_global_stats`, `detect_outliers`, `extract_window`
   - Add tool schemas with proper parameter definitions

2. **Update Docker container**:
   - Rebuild container to include scipy dependency
   - Test agents in Docker environment

3. **Test with real queries**:
   - "What's the amplitude range of survey X?" → calls global_sampler
   - "Find bright spots in survey Y" → calls outlier_detector
   - "Compare inline 10340-10360 to background" → calls window_extractor

## Design Principles

All agents follow these rules:

1. **NO interpretation** - Only return numerical results
2. **Fast execution** - Phase 1 agents target <10 seconds
3. **JSON-serializable** - All outputs can be returned via MCP
4. **Focused purpose** - Each agent does ONE thing well
5. **Background comparison** - Window extractor compares to global stats
6. **Spatial awareness** - Outlier detector provides coordinates and clusters

## Performance Targets

- **GlobalSamplerAgent**: 5-10 seconds (decimation=10)
- **OutlierDetectorAgent**: 5-15 seconds (decimation=5, z_threshold=3.0)
- **WindowExtractorAgent**: 3-8 seconds (with background comparison)

## Usage Example (Once MCP Tools Added)

**Before (Hallucination)**:
```
User: "What's the amplitude range of survey X?"
Claude: "The amplitudes range from 100 to 5000" ← HALLUCINATION
Seismic Cop: ❌ REJECTED (no data access)
```

**After (Real Computation)**:
```
User: "What's the amplitude range of survey X?"
Claude: [Calls compute_global_stats tool]
Tool returns: {"min": -2487.5, "max": 8234.2, ...}
Claude: "Based on global sampling (decimation=10), the amplitude range is:
- Min: -2487.5
- Max: 8234.2
- Mean: 245.8
- Std: 1834.4
- P95: 2456.7"
Seismic Cop: ✅ APPROVED (tool provenance verified)
```

## Future Phases

**Phase 2**: Reconnaissance QC Suite
- `time_variant_stats_agent` - Vertical profiling
- `spatial_qc_mapper` - Heatmaps and fold coverage

**Phase 3**: Advanced Anomaly Detection
- `bright_spot_scanner` - Hydrocarbon indicators
- `frequency_anomaly_detector` - Spectral analysis
- `coherency_scanner` - Fault detection

**Phase 4**: Progressive Refinement
- `comparative_stats_agent` - A vs B statistical tests
- `attribute_computer_agent` - Seismic attributes
- `spatial_gradient_agent` - Dip/azimuth/curvature

## File Structure

```
src/
├── compute_agents/
│   ├── __init__.py
│   ├── global_sampler.py       ← Phase 1
│   ├── outlier_detector.py     ← Phase 1
│   └── window_extractor.py     ← Phase 1
├── agent_manager.py            ← Updated
├── openvds_mcp_server.py       ← Needs update for MCP tools
└── vds_client.py
```

## Testing Recommendation

Before exposing as MCP tools, test agents directly:

```python
from src.agent_manager import SeismicAgentManager
from src.vds_client import VDSClient

vds_client = VDSClient(...)
agent_mgr = SeismicAgentManager(vds_client)

# Test global sampler
result = agent_mgr.global_sampler.sample_volume(
    survey_id="your_survey",
    decimation_factor=10
)
print(result)

# Test outlier detector
result = agent_mgr.outlier_detector.detect_outliers(
    survey_id="your_survey",
    z_threshold=3.0
)
print(result)

# Test window extractor
result = agent_mgr.window_extractor.extract_window(
    survey_id="your_survey",
    inline_range=(10340, 10360),
    crossline_range=(1195, 1210),
    compute_background=True
)
print(result)
```

## Impact

This architectural shift transforms Claude from a hypothesizer to an orchestrator of real computation. Every claim about seismic data will be backed by actual VDS file analysis, eliminating hallucinations at the source.
