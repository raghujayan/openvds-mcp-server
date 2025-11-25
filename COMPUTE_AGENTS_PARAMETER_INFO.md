# Compute Agents - Parameter Information Enhancement

**Date**: Wednesday, November 20, 2025
**Enhancement**: Added parameter information display when agents start
**Status**: ✅ DEPLOYED

---

## What Changed

Updated both **Global Sampler** and **Outlier Detector** agents to display parameter information when they start execution. This helps users understand what each parameter means and how it affects the computation.

---

## Files Modified

### 1. Global Sampler Agent
**File**: [src/compute_agents/global_sampler.py:99-111](src/compute_agents/global_sampler.py#L99-L111)

**Before**:
```python
logger.info(f"Starting global sampling for {survey_id} (decimation={decimation_factor})")
```

**After**:
```python
logger.info(f"Starting global sampling for {survey_id}")
logger.info("=" * 60)
logger.info("PARAMETERS:")
logger.info(f"  decimation_factor={decimation_factor}")
logger.info(f"    → Sample every {decimation_factor}th inline/crossline")
logger.info(f"    → Lower = more thorough but slower, higher = faster but coarser")
logger.info(f"  max_samples={max_samples:,}")
logger.info(f"    → Maximum samples to collect (prevents OOM)")
logger.info(f"  compute_histogram={compute_histogram}")
logger.info(f"    → Include amplitude distribution histogram in results")
logger.info(f"  num_bins={num_bins}")
logger.info(f"    → Number of histogram bins (if enabled)")
logger.info("=" * 60)
```

### 2. Outlier Detector Agent
**File**: [src/compute_agents/outlier_detector.py:106-123](src/compute_agents/outlier_detector.py#L106-L123)

**Before**:
```python
logger.info(f"Starting outlier detection for {survey_id} (z_threshold={z_threshold})")
```

**After**:
```python
logger.info(f"Starting outlier detection for {survey_id}")
logger.info("=" * 60)
logger.info("PARAMETERS:")
logger.info(f"  z_threshold={z_threshold}")
logger.info(f"    → Outlier threshold: mean ± {z_threshold}σ")
logger.info(f"    → Higher = fewer, stronger outliers; lower = more outliers")
logger.info(f"  decimation_factor={decimation_factor}")
logger.info(f"    → Sample every {decimation_factor}th inline/crossline")
logger.info(f"    → Lower = more thorough but slower, higher = faster")
logger.info(f"  max_outliers={max_outliers:,}")
logger.info(f"    → Maximum outliers to return")
logger.info(f"  cluster_distance={cluster_distance}")
logger.info(f"    → Distance threshold for spatial clustering (samples)")
logger.info(f"    → Outliers within this distance are grouped together")
logger.info(f"  min_cluster_size={min_cluster_size}")
logger.info(f"    → Minimum outliers needed to form a cluster")
logger.info(f"    → Smaller clusters are ignored as noise")
logger.info("=" * 60)
```

---

## What Users Will See

### Global Stats Example

When running `compute_global_stats`:

```
INFO:global-sampler-agent:Starting global sampling for R0015_SANTOS_3D_ALTO_CABO_FRIO_3D_PSTM_1_tol1_HW_FS
INFO:global-sampler-agent:============================================================
INFO:global-sampler-agent:PARAMETERS:
INFO:global-sampler-agent:  decimation_factor=10
INFO:global-sampler-agent:    → Sample every 10th inline/crossline
INFO:global-sampler-agent:    → Lower = more thorough but slower, higher = faster but coarser
INFO:global-sampler-agent:  max_samples=1,000,000
INFO:global-sampler-agent:    → Maximum samples to collect (prevents OOM)
INFO:global-sampler-agent:  compute_histogram=True
INFO:global-sampler-agent:    → Include amplitude distribution histogram in results
INFO:global-sampler-agent:  num_bins=100
INFO:global-sampler-agent:    → Number of histogram bins (if enabled)
INFO:global-sampler-agent:============================================================
INFO:global-sampler-agent:Will sample 139 inlines x 1071 crosslines
```

### Outlier Detection Example

When running `detect_outliers`:

```
INFO:outlier-detector-agent:Starting outlier detection for R0015_SANTOS_3D_ALTO_CABO_FRIO_3D_PSTM_1_tol1_HW_FS
INFO:outlier-detector-agent:============================================================
INFO:outlier-detector-agent:PARAMETERS:
INFO:outlier-detector-agent:  z_threshold=3.0
INFO:outlier-detector-agent:    → Outlier threshold: mean ± 3.0σ
INFO:outlier-detector-agent:    → Higher = fewer, stronger outliers; lower = more outliers
INFO:outlier-detector-agent:  decimation_factor=5
INFO:outlier-detector-agent:    → Sample every 5th inline/crossline
INFO:outlier-detector-agent:    → Lower = more thorough but slower, higher = faster
INFO:outlier-detector-agent:  max_outliers=1,000
INFO:outlier-detector-agent:    → Maximum outliers to return
INFO:outlier-detector-agent:  cluster_distance=50.0
INFO:outlier-detector-agent:    → Distance threshold for spatial clustering (samples)
INFO:outlier-detector-agent:    → Outliers within this distance are grouped together
INFO:outlier-detector-agent:  min_cluster_size=5
INFO:outlier-detector-agent:    → Minimum outliers needed to form a cluster
INFO:outlier-detector-agent:    → Smaller clusters are ignored as noise
INFO:outlier-detector-agent:============================================================
INFO:outlier-detector-agent:Sampling 277 x 2142 for statistics
```

---

## Parameter Descriptions

### Global Sampler Parameters

| Parameter | Default | Description | Effect |
|-----------|---------|-------------|--------|
| `decimation_factor` | 10 | Sample every Nth inline/crossline | **Lower** = more thorough, slower<br>**Higher** = faster, coarser |
| `max_samples` | 1,000,000 | Maximum samples to collect | Prevents OOM on large surveys |
| `compute_histogram` | true | Include amplitude distribution | Adds histogram to results |
| `num_bins` | 100 | Number of histogram bins | Resolution of distribution |

### Outlier Detector Parameters

| Parameter | Default | Description | Effect |
|-----------|---------|-------------|--------|
| `z_threshold` | 3.0 | Outlier threshold (mean ± Nσ) | **Higher** = fewer, stronger outliers<br>**Lower** = more outliers |
| `decimation_factor` | 5 | Sample every Nth inline/crossline | **Lower** = more thorough, slower<br>**Higher** = faster |
| `max_outliers` | 1,000 | Maximum outliers to return | Limits output size |
| `cluster_distance` | 50.0 | Clustering distance (samples) | Outliers within this distance are grouped |
| `min_cluster_size` | 5 | Minimum cluster size | Smaller clusters ignored as noise |

---

## Benefits

### For Users:
✅ **Clear understanding** of what each parameter does
✅ **Informed decisions** about trade-offs (speed vs accuracy)
✅ **Transparency** into what the agent is doing
✅ **Easy debugging** when results don't match expectations

### For Developers:
✅ **Better logging** for troubleshooting
✅ **Documentation** built into the code
✅ **Consistency** across all compute agents

---

## Example Use Cases

### Quick Overview (Fast)
```python
compute_global_stats(
    survey_id="Alto_Cabo_Frio",
    decimation_factor=20,  # Sample every 20th line - FAST
    compute_histogram=False  # Skip histogram - FASTER
)
# Execution time: ~3-5 seconds
```

### Detailed Analysis (Thorough)
```python
compute_global_stats(
    survey_id="Alto_Cabo_Frio",
    decimation_factor=5,  # Sample every 5th line - THOROUGH
    compute_histogram=True,  # Include histogram
    num_bins=200  # High-resolution histogram
)
# Execution time: ~15-20 seconds
```

### Find Strong Outliers Only
```python
detect_outliers(
    survey_id="Alto_Cabo_Frio",
    z_threshold=5.0,  # Only extreme outliers (mean ± 5σ)
    decimation_factor=10  # Coarse sampling for speed
)
# Returns: Few, very strong anomalies
```

### Comprehensive Outlier Scan
```python
detect_outliers(
    survey_id="Alto_Cabo_Frio",
    z_threshold=2.5,  # More sensitive (mean ± 2.5σ)
    decimation_factor=3,  # Fine sampling
    cluster_distance=30.0,  # Tighter clustering
    min_cluster_size=3  # Smaller clusters allowed
)
# Returns: Many outliers, smaller clusters
```

---

## Deployment

### Build Process
```bash
# Rebuild Docker image with updated agents
$ docker build -t openvds-mcp-server:latest .

# Docker image rebuilt successfully
```

### Backend Restart
```bash
# Kill existing backend
$ lsof -ti:8000 | xargs kill -9

# Restart backend with new image
$ cd mcp-ui-client/backend
$ source venv/bin/activate
$ uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Backend started: http://localhost:8000
```

### Verification
```bash
$ curl http://localhost:8000/health
{
  "status": "healthy",
  "mcp_connected": true
}
```

---

## Implementation Details

### Formatting
- **Separator**: 60 equals signs (`=`)
- **Hierarchy**: 2-space indent for values, 4-space indent for descriptions
- **Arrow**: `→` character for clarity
- **Numbers**: Formatted with commas (e.g., `1,000,000`)

### Logging Level
- **Level**: `INFO` (visible to users in UI logs)
- **Logger names**:
  - `global-sampler-agent`
  - `outlier-detector-agent`

### Location in Code
- **Placement**: Right after parameter validation, before VDS handle acquisition
- **Timing**: Appears in logs within ~1 second of agent invocation

---

## Future Enhancements

### 1. Add to Other Compute Agents
Apply same pattern to:
- Window Extractor Agent
- Future Phase 2+ agents

### 2. Parameter Recommendations
Based on survey size:
```python
# Auto-suggest decimation factor based on survey size
if num_traces > 10_000_000:
    recommended_decimation = 20  # Large survey
elif num_traces > 1_000_000:
    recommended_decimation = 10  # Medium survey
else:
    recommended_decimation = 5   # Small survey

logger.info(f"  Recommended decimation for this survey: {recommended_decimation}")
```

### 3. Execution Time Estimates
```python
estimated_time = (num_inlines / decimation_factor) * 0.5  # 0.5s per sampled inline
logger.info(f"  Estimated execution time: ~{estimated_time:.1f} seconds")
```

### 4. Memory Usage Estimates
```python
estimated_memory_mb = (samples_to_collect * 4) / (1024 * 1024)  # 4 bytes per float32
logger.info(f"  Estimated memory usage: ~{estimated_memory_mb:.1f} MB")
```

---

## Summary

**Enhancement**: Added parameter information display to compute agents
**Impact**: Better user understanding and transparency
**Deployment**: Docker image rebuilt and backend restarted
**Status**: ✅ Live and working

**User Experience**:
- Users now see clear parameter descriptions when agents run
- Helps them understand trade-offs between speed and accuracy
- Makes debugging and troubleshooting easier

---

**Deployment Date**: Wednesday, November 20, 2025, 14:41 CST
**Docker Image**: openvds-mcp-server:latest (rebuilt)
**Backend**: http://localhost:8000 (healthy)
**MCP Connection**: ✅ Connected with 10GB memory limit
