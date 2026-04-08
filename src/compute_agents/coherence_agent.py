"""
Coherence Compute Agent - Zone-Based Seismic Coherence Analysis

Computes normalized cross-correlation (semblance) between adjacent traces
in both inline and crossline directions across a sub-volume window.

Purpose: Find discontinuities (faults, edges) by scanning a zone — the user
does NOT need to know where the fault is beforehand. The tool reports WHERE
coherence drops and by how much.

Returns coherence_drop and trace_count that feed directly into VERITY's
coherence_mass() function via the chat_interceptor.
"""

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .base import BaseComputeAgent

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    HAS_OPENVDS = False

logger = logging.getLogger("coherence-compute-agent")


def _windowed_semblance(
    traces_a: np.ndarray,
    traces_b: np.ndarray,
    window_size: int,
) -> np.ndarray:
    """Compute windowed normalized cross-correlation between two 2D trace arrays.

    Args:
        traces_a: (num_positions, num_samples) — traces on one side of boundary
        traces_b: (num_positions, num_samples) — traces on the other side
        window_size: sliding window length (odd recommended)

    Returns:
        (num_positions,) array of coherence values (0.0–1.0), one per position.
        Each value is the MINIMUM coherence along the sample axis for that position,
        representing the worst-case discontinuity at that trace location.
    """
    num_positions, num_samples = traces_a.shape

    if num_samples < window_size:
        window_size = max(num_samples, 1)

    # Compute running sums using cumsum — O(N) per trace, no inner loop.
    # For each position, we need: sum(a*b), sum(a^2), sum(b^2) over each window.
    ab = traces_a * traces_b  # (pos, samp)
    a2 = traces_a ** 2
    b2 = traces_b ** 2

    # Cumulative sums along sample axis
    cum_ab = np.cumsum(ab, axis=1)
    cum_a2 = np.cumsum(a2, axis=1)
    cum_b2 = np.cumsum(b2, axis=1)

    # Number of windows along sample axis
    num_windows = num_samples - window_size + 1
    if num_windows <= 0:
        # Not enough samples for even one window — return NaN
        return np.full(num_positions, np.nan)

    # Windowed sums: sum[i:i+w] = cum[i+w-1] - cum[i-1]
    # Shape: (num_positions, num_windows)
    end_idx = np.arange(window_size - 1, num_samples)  # (num_windows,)

    win_ab = cum_ab[:, end_idx].copy()
    win_a2 = cum_a2[:, end_idx].copy()
    win_b2 = cum_b2[:, end_idx].copy()

    if window_size > 1:
        start_idx = np.arange(0, num_windows)
        # Subtract the cumsum before the window start
        # cum[start-1] where start >= 1
        mask = start_idx > 0
        if mask.any():
            prev_idx = start_idx[mask] - 1
            win_ab[:, mask] -= cum_ab[:, prev_idx]
            win_a2[:, mask] -= cum_a2[:, prev_idx]
            win_b2[:, mask] -= cum_b2[:, prev_idx]

    # Semblance: (sum_ab)^2 / (sum_a2 * sum_b2)
    denom = win_a2 * win_b2
    # Avoid division by zero — where denom is ~0, both traces are near-zero
    # which means they're "identical" (both silent), so coherence = 1.0
    valid = denom > 1e-30
    semblance = np.ones_like(denom)
    semblance[valid] = (win_ab[valid] ** 2) / denom[valid]

    # Clamp to [0, 1] (numerical noise can push slightly outside)
    np.clip(semblance, 0.0, 1.0, out=semblance)

    # Per-position: return minimum coherence along sample axis
    # This captures the worst discontinuity at each trace location
    min_coherence = np.min(semblance, axis=1)

    return min_coherence


def _find_low_coherence_regions(
    composite_map: np.ndarray,
    threshold: float,
) -> List[Dict[str, Any]]:
    """Find connected regions of low coherence using simple flood-fill.

    Args:
        composite_map: 2D coherence map (inline_pairs × crossline_pairs or similar)
        threshold: coherence values below this are considered low

    Returns:
        List of region dicts with center, extent, mean_coherence, trace_count
    """
    if composite_map.size == 0:
        return []

    low_mask = composite_map < threshold
    if not low_mask.any():
        return []

    # Simple connected-component labeling (4-connectivity)
    rows, cols = composite_map.shape
    visited = np.zeros_like(low_mask, dtype=bool)
    regions = []

    for r in range(rows):
        for c in range(cols):
            if low_mask[r, c] and not visited[r, c]:
                # BFS flood-fill
                component = []
                stack = [(r, c)]
                visited[r, c] = True
                while stack:
                    cr, cc = stack.pop()
                    component.append((cr, cc))
                    for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                        nr, nc = cr + dr, cc + dc
                        if 0 <= nr < rows and 0 <= nc < cols and not visited[nr, nc] and low_mask[nr, nc]:
                            visited[nr, nc] = True
                            stack.append((nr, nc))

                coords = np.array(component)
                values = composite_map[coords[:, 0], coords[:, 1]]
                regions.append({
                    "center_inline_index": int(np.mean(coords[:, 0])),
                    "center_crossline_index": int(np.mean(coords[:, 1])),
                    "extent_inlines": int(coords[:, 0].max() - coords[:, 0].min() + 1),
                    "extent_crosslines": int(coords[:, 1].max() - coords[:, 1].min() + 1),
                    "trace_count": len(component),
                    "mean_coherence": float(np.mean(values)),
                    "min_coherence": float(np.min(values)),
                })

    # Sort by trace_count descending (largest region first)
    regions.sort(key=lambda r: r["trace_count"], reverse=True)
    return regions


class CoherenceComputeAgent(BaseComputeAgent):
    """Zone-based seismic coherence analysis in both inline and crossline directions.

    Scans a sub-volume to FIND discontinuities, rather than requiring the user
    to know where they are beforehand.
    """

    def __init__(self, vds_client=None):
        super().__init__(vds_client)

    def compute_coherence_from_volume(
        self,
        volume: np.ndarray,
        window_size: int = 21,
        coherence_threshold: float = 0.6,
    ) -> Dict[str, Any]:
        """Compute zone-based coherence from a 3D numpy array.

        This is the pure-computation method, testable without VDS.

        Args:
            volume: (num_inlines, num_crosslines, num_samples) float32 array
            window_size: sliding window for semblance computation (samples)
            coherence_threshold: values below this are classified as low-coherence

        Returns:
            Dict with coherence_drop, trace_count, maps, regions, data_quality
        """
        start_time = time.time()

        num_inlines, num_crosslines, num_samples = volume.shape

        # Clamp window_size to available samples
        effective_window = min(window_size, num_samples)
        if effective_window < 1:
            effective_window = 1

        # --- Check for degenerate data ---
        valid_mask = np.isfinite(volume)
        valid_count = int(valid_mask.sum())
        total_count = volume.size

        if valid_count == 0:
            return self._empty_result(num_inlines, num_crosslines, start_time)

        # --- Inline-direction coherence ---
        # Compare inline i vs inline i+1 at each crossline position
        # Shape: (num_inlines-1, num_crosslines)
        if num_inlines >= 2:
            # traces_a[k] = volume[k, :, :], traces_b[k] = volume[k+1, :, :]
            # For each pair k, we compute semblance across all crosslines
            il_coherence = np.full((num_inlines - 1, num_crosslines), np.nan)
            for k in range(num_inlines - 1):
                traces_a = volume[k, :, :]    # (num_crosslines, num_samples)
                traces_b = volume[k + 1, :, :]
                # Check for valid trace pairs (both must have finite data)
                pair_valid = (
                    np.isfinite(traces_a).sum(axis=1) > effective_window
                ) & (
                    np.isfinite(traces_b).sum(axis=1) > effective_window
                )
                if pair_valid.any():
                    # Replace NaN with 0 for computation (won't affect valid windows)
                    a_clean = np.nan_to_num(traces_a[pair_valid], nan=0.0)
                    b_clean = np.nan_to_num(traces_b[pair_valid], nan=0.0)
                    il_coherence[k, pair_valid] = _windowed_semblance(
                        a_clean, b_clean, effective_window
                    )
        else:
            il_coherence = np.full((0, num_crosslines), np.nan)

        # --- Crossline-direction coherence ---
        # Compare crossline j vs crossline j+1 at each inline position
        # Shape: (num_inlines, num_crosslines-1)
        if num_crosslines >= 2:
            xl_coherence = np.full((num_inlines, num_crosslines - 1), np.nan)
            for j in range(num_crosslines - 1):
                traces_a = volume[:, j, :]    # (num_inlines, num_samples)
                traces_b = volume[:, j + 1, :]
                pair_valid = (
                    np.isfinite(traces_a).sum(axis=1) > effective_window
                ) & (
                    np.isfinite(traces_b).sum(axis=1) > effective_window
                )
                if pair_valid.any():
                    a_clean = np.nan_to_num(traces_a[pair_valid], nan=0.0)
                    b_clean = np.nan_to_num(traces_b[pair_valid], nan=0.0)
                    xl_coherence[pair_valid, j] = _windowed_semblance(
                        a_clean, b_clean, effective_window
                    )
        else:
            xl_coherence = np.full((num_inlines, 0), np.nan)

        # --- Composite map ---
        # Take element-wise minimum on the overlapping region
        # il_coherence: (N-1, M), xl_coherence: (N, M-1)
        # Overlap region: (N-1, M-1)
        if il_coherence.size > 0 and xl_coherence.size > 0:
            il_overlap = il_coherence[:, :num_crosslines - 1]  # (N-1, M-1)
            xl_overlap = xl_coherence[:num_inlines - 1, :]     # (N-1, M-1)
            # nanmin: treat NaN as "no data" — take the valid one if only one exists
            composite = np.fmin(il_overlap, xl_overlap)
        elif il_coherence.size > 0:
            composite = il_coherence
        elif xl_coherence.size > 0:
            composite = xl_coherence
        else:
            return self._empty_result(num_inlines, num_crosslines, start_time)

        # --- Compute outputs ---
        # Count valid trace pairs
        valid_il = int(np.isfinite(il_coherence).sum()) if il_coherence.size > 0 else 0
        valid_xl = int(np.isfinite(xl_coherence).sum()) if xl_coherence.size > 0 else 0
        valid_composite = np.isfinite(composite)

        if not valid_composite.any():
            return self._empty_result(num_inlines, num_crosslines, start_time)

        # coherence_drop = 1 - min(composite)
        min_val = float(np.nanmin(composite))
        coherence_drop = 1.0 - min_val

        # Location of worst discontinuity
        min_pos = np.unravel_index(np.nanargmin(composite), composite.shape)

        # trace_count: number of cells in composite below threshold
        low_mask = composite < coherence_threshold
        # Only count cells with valid (non-NaN) coherence
        trace_count = int((low_mask & valid_composite).sum())

        # Low-coherence regions
        # Build a map where NaN is treated as above-threshold for region detection
        region_map = np.where(valid_composite, composite, 1.0)
        regions = _find_low_coherence_regions(region_map, coherence_threshold)

        execution_time_ms = (time.time() - start_time) * 1000

        # Compute map-level summary stats (avoids serializing full maps)
        def _map_summary(arr):
            valid = arr[np.isfinite(arr)]
            if len(valid) == 0:
                return None
            return {
                "min": round(float(np.min(valid)), 4),
                "max": round(float(np.max(valid)), 4),
                "mean": round(float(np.mean(valid)), 4),
                "median": round(float(np.median(valid)), 4),
                "p10": round(float(np.percentile(valid, 10)), 4),
                "p90": round(float(np.percentile(valid, 90)), 4),
                "cells": int(len(valid)),
            }

        return {
            "coherence_drop": float(coherence_drop),
            "trace_count": int(trace_count),
            "min_coherence_location": {
                "inline_index": int(min_pos[0]),
                "crossline_index": int(min_pos[1]),
            },
            "coherence_summary": {
                "inline_direction": _map_summary(il_coherence),
                "crossline_direction": _map_summary(xl_coherence),
                "composite": _map_summary(composite),
            },
            "low_coherence_regions": regions,
            "data_quality": {
                "valid_trace_pairs": valid_il + valid_xl,
                "valid_inline_pairs": valid_il,
                "valid_crossline_pairs": valid_xl,
                "total_voxels": total_count,
                "valid_voxels": valid_count,
                "effective_window_size": effective_window,
            },
            "execution_time_ms": execution_time_ms,
        }

    def _empty_result(
        self, num_inlines: int, num_crosslines: int, start_time: float
    ) -> Dict[str, Any]:
        """Return a valid but empty result for degenerate inputs."""
        return {
            "coherence_drop": 0.0,
            "trace_count": 0,
            "min_coherence_location": {"inline_index": 0, "crossline_index": 0},
            "coherence_summary": {
                "inline_direction": None,
                "crossline_direction": None,
                "composite": None,
            },
            "low_coherence_regions": [],
            "data_quality": {
                "valid_trace_pairs": 0,
                "valid_inline_pairs": 0,
                "valid_crossline_pairs": 0,
                "total_voxels": num_inlines * num_crosslines,
                "valid_voxels": 0,
                "effective_window_size": 0,
            },
            "execution_time_ms": (time.time() - start_time) * 1000,
        }

    def compute_coherence(
        self,
        survey_id: str,
        inline_range: Tuple[int, int],
        crossline_range: Tuple[int, int],
        sample_range: Optional[Tuple[int, int]] = None,
        window_size: int = 21,
        coherence_threshold: float = 0.6,
    ) -> Dict[str, Any]:
        """Compute zone-based coherence from VDS data.

        Args:
            survey_id: Survey identifier
            inline_range: (min_inline, max_inline) in world coordinates
            crossline_range: (min_crossline, max_crossline) in world coordinates
            sample_range: (min_sample, max_sample) indices (None = full depth)
            window_size: sliding window for semblance (samples)
            coherence_threshold: values below this are low-coherence

        Returns:
            Dict with coherence_drop, trace_count, maps, regions, data_quality,
            plus world-coordinate metadata for the zone.
        """
        if not self.vds_client:
            raise ValueError("VDS client not initialized")

        logger.info(
            f"Computing coherence for {survey_id}: "
            f"IL {inline_range}, XL {crossline_range}, window={window_size}"
        )

        # Get VDS handle and layout
        handle = self.vds_client._get_vds_handle(survey_id)
        layout = openvds.getLayout(handle)
        manager = openvds.getAccessManager(handle)

        no_value = self.get_vds_no_value(survey_id)

        # Axis descriptors
        inline_axis = layout.getAxisDescriptor(2)
        crossline_axis = layout.getAxisDescriptor(1)
        num_samples_total = layout.getDimensionNumSamples(0)

        # Convert world coordinates to indices
        il_min_idx = round(inline_axis.coordinateToSampleIndex(inline_range[0]))
        il_max_idx = round(inline_axis.coordinateToSampleIndex(inline_range[1]))
        xl_min_idx = round(crossline_axis.coordinateToSampleIndex(crossline_range[0]))
        xl_max_idx = round(crossline_axis.coordinateToSampleIndex(crossline_range[1]))

        if sample_range:
            s_min, s_max = sample_range
        else:
            s_min, s_max = 0, num_samples_total

        # Clamp to bounds
        il_min_idx = max(0, min(il_min_idx, layout.getDimensionNumSamples(2) - 1))
        il_max_idx = max(il_min_idx + 1, min(il_max_idx + 1, layout.getDimensionNumSamples(2)))
        xl_min_idx = max(0, min(xl_min_idx, layout.getDimensionNumSamples(1) - 1))
        xl_max_idx = max(xl_min_idx + 1, min(xl_max_idx + 1, layout.getDimensionNumSamples(1)))
        s_min = max(0, min(s_min, num_samples_total - 1))
        s_max = max(s_min + 1, min(s_max, num_samples_total))

        num_il = il_max_idx - il_min_idx
        num_xl = xl_max_idx - xl_min_idx
        num_samp = s_max - s_min

        logger.info(
            f"Zone: {num_il} inlines × {num_xl} crosslines × {num_samp} samples"
        )

        # Extract sub-volume — use np.full(nan) so unwritten regions are
        # detectable as invalid (np.empty leaves uninitialized garbage)
        volume = np.full((num_il, num_xl, num_samp), np.nan, dtype=np.float32)

        for il_offset in range(num_il):
            il_idx = il_min_idx + il_offset
            buffer = np.full((num_xl, num_samp), np.nan, dtype=np.float32)

            voxel_min = (s_min, xl_min_idx, il_idx)
            voxel_max = (s_max, xl_max_idx, il_idx + 1)

            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0,
            )
            success = request.waitForCompletion()
            if not success:
                error_msg = "Unknown VDS error"
                try:
                    error_msg = request.getErrorMessage()
                except Exception:
                    pass
                raise RuntimeError(
                    f"VDS extraction failed for inline index {il_idx}: {error_msg}"
                )
            volume[il_offset, :, :] = buffer

        # Replace VDS sentinel values with NaN
        if no_value is not None and not np.isnan(no_value):
            sentinel_mask = np.isclose(volume, no_value, rtol=1e-5, equal_nan=False)
            sentinel_count = int(sentinel_mask.sum())
            volume[sentinel_mask] = np.nan
            if sentinel_count > 0:
                logger.info(f"Replaced {sentinel_count} VDS sentinel values with NaN")

        # Compute coherence
        result = self.compute_coherence_from_volume(
            volume,
            window_size=window_size,
            coherence_threshold=coherence_threshold,
        )

        # Add world-coordinate metadata
        result["zone"] = {
            "inline_range": [int(inline_range[0]), int(inline_range[1])],
            "crossline_range": [int(crossline_range[0]), int(crossline_range[1])],
            "sample_range": [int(s_min), int(s_max)],
            "num_inlines": int(num_il),
            "num_crosslines": int(num_xl),
            "num_samples": int(num_samp),
        }

        return result
