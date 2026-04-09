"""
Lateral Continuity Agent - Reflector Tracking Analysis

Computes trace-to-trace normalized cross-correlation along a line
(inline or crossline direction) to measure how well a reflector tracks.

Different from coherence:
  - Coherence detects discontinuities (faults, edges)
  - Lateral continuity measures how well a reflector tracks across the survey

Output: continuity_ratio, amplitude_correlation → feeds into VERITY's
lateral_continuity_mass().

Returns ONLY numerical results, no interpretation.
"""

import logging
import time
from typing import Any, Dict, Optional, Tuple

import numpy as np

from .base import BaseComputeAgent

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    HAS_OPENVDS = False

logger = logging.getLogger("lateral-continuity-agent")


def _trace_correlation(trace_a: np.ndarray, trace_b: np.ndarray) -> float:
    """Compute normalized cross-correlation between two traces.

    Returns correlation coefficient in [-1, 1]. NaN if either trace is
    degenerate (zero variance or all NaN).
    """
    # Remove NaN positions from both traces (pairwise)
    valid = np.isfinite(trace_a) & np.isfinite(trace_b)
    if valid.sum() < 3:
        return np.nan

    a = trace_a[valid].astype(np.float64)
    b = trace_b[valid].astype(np.float64)

    a_mean = np.mean(a)
    b_mean = np.mean(b)
    a_centered = a - a_mean
    b_centered = b - b_mean

    denom = np.sqrt(np.sum(a_centered ** 2) * np.sum(b_centered ** 2))
    if denom < 1e-30:
        return np.nan

    return float(np.sum(a_centered * b_centered) / denom)


class LateralContinuityAgent(BaseComputeAgent):
    """Trace-to-trace lateral continuity analysis along a seismic line.

    Inherits from BaseComputeAgent for proper VDS null value handling.
    """

    def __init__(self, vds_client=None):
        super().__init__(vds_client)

    def compute_continuity_from_traces(
        self,
        traces: np.ndarray,
        correlation_threshold: float = 0.7,
        sample_range: Optional[Tuple[int, int]] = None,
    ) -> Dict[str, Any]:
        """Compute lateral continuity from a 2D trace array.

        This is the pure-computation method, testable without VDS.

        Args:
            traces: (num_traces, num_samples) float32 array
            correlation_threshold: pairs above this are counted as "continuous"
            sample_range: optional (min, max) sample indices to restrict computation

        Returns:
            Dict with continuity_ratio, amplitude_correlation, num_trace_pairs,
            num_above_threshold, per_pair_correlations
        """
        start_time = time.time()

        num_traces, num_samples = traces.shape

        if num_traces < 2:
            return {
                "continuity_ratio": 0.0,
                "amplitude_correlation": 0.0,
                "num_trace_pairs": 0,
                "num_above_threshold": 0,
                "per_pair_correlations": [],
                "execution_time_ms": (time.time() - start_time) * 1000,
            }

        # Restrict to sample range if specified
        if sample_range is not None:
            s_min = max(0, sample_range[0])
            s_max = min(num_samples, sample_range[1])
            traces = traces[:, s_min:s_max]

        # Compute correlation for each adjacent trace pair
        correlations = []
        for i in range(num_traces - 1):
            corr = _trace_correlation(traces[i], traces[i + 1])
            if np.isfinite(corr):
                correlations.append(corr)

        if not correlations:
            return {
                "continuity_ratio": 0.0,
                "amplitude_correlation": 0.0,
                "num_trace_pairs": num_traces - 1,
                "num_above_threshold": 0,
                "per_pair_correlations": [],
                "execution_time_ms": (time.time() - start_time) * 1000,
            }

        num_above = sum(1 for c in correlations if c >= correlation_threshold)
        continuity_ratio = num_above / len(correlations)
        amplitude_correlation = float(np.mean(correlations))

        execution_time_ms = (time.time() - start_time) * 1000

        return {
            "continuity_ratio": continuity_ratio,
            "amplitude_correlation": amplitude_correlation,
            "num_trace_pairs": len(correlations),
            "num_above_threshold": num_above,
            "per_pair_correlations": [round(c, 4) for c in correlations],
            "correlation_threshold": correlation_threshold,
            "execution_time_ms": execution_time_ms,
        }

    def compute_lateral_continuity(
        self,
        survey_id: str,
        direction: str,
        line_number: int,
        sample_range: Optional[Tuple[int, int]] = None,
        correlation_threshold: float = 0.7,
    ) -> Dict[str, Any]:
        """Compute lateral continuity from VDS data along a line.

        Extracts all traces along the specified line and computes
        trace-to-trace correlation in the perpendicular direction.

        Args:
            survey_id: Survey identifier
            direction: "inline" or "crossline" — the fixed direction
            line_number: World coordinate of the line to analyze
            sample_range: Optional (min, max) sample indices
            correlation_threshold: Pairs above this are "continuous"

        Returns:
            Dict with continuity_ratio, amplitude_correlation, plus metadata
        """
        if not self.vds_client:
            raise ValueError("VDS client not initialized")

        logger.info(
            f"Computing lateral continuity for {survey_id}: "
            f"{direction} {line_number}"
        )

        handle = self.vds_client._get_vds_handle(survey_id)
        layout = openvds.getLayout(handle)
        manager = openvds.getAccessManager(handle)
        no_value = self.get_vds_no_value(survey_id)

        inline_axis = layout.getAxisDescriptor(2)
        crossline_axis = layout.getAxisDescriptor(1)
        num_samples_total = layout.getDimensionNumSamples(0)

        # Determine sample range
        if sample_range:
            s_min, s_max = sample_range
        else:
            s_min, s_max = 0, num_samples_total
        s_min = max(0, min(s_min, num_samples_total - 1))
        s_max = max(s_min + 1, min(s_max, num_samples_total))
        num_samp = s_max - s_min

        if direction == "inline":
            # Fixed inline, vary crosslines → traces along crossline direction
            line_idx = round(inline_axis.coordinateToSampleIndex(line_number))
            line_idx = max(0, min(line_idx, layout.getDimensionNumSamples(2) - 1))

            num_traces = layout.getDimensionNumSamples(1)
            traces = np.empty((num_traces, num_samp), dtype=np.float32)

            buffer = np.empty((num_traces, num_samp), dtype=np.float32)
            voxel_min = (s_min, 0, line_idx)
            voxel_max = (s_max, num_traces, line_idx + 1)

            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0,
            )
            request.waitForCompletion()
            traces = buffer

        elif direction == "crossline":
            # Fixed crossline, vary inlines → traces along inline direction
            line_idx = round(crossline_axis.coordinateToSampleIndex(line_number))
            line_idx = max(0, min(line_idx, layout.getDimensionNumSamples(1) - 1))

            num_inlines = layout.getDimensionNumSamples(2)
            traces = np.empty((num_inlines, num_samp), dtype=np.float32)

            for il_offset in range(num_inlines):
                buffer = np.empty((1, num_samp), dtype=np.float32)
                voxel_min = (s_min, line_idx, il_offset)
                voxel_max = (s_max, line_idx + 1, il_offset + 1)

                request = manager.requestVolumeSubset(
                    data_out=buffer,
                    dimensionsND=openvds.DimensionsND.Dimensions_012,
                    min=voxel_min,
                    max=voxel_max,
                    lod=0,
                    channel=0,
                )
                request.waitForCompletion()
                traces[il_offset, :] = buffer[0]
        else:
            raise ValueError(f"direction must be 'inline' or 'crossline', got '{direction}'")

        # Replace VDS sentinel values with NaN
        if no_value is not None and not np.isnan(no_value):
            sentinel_mask = np.isclose(traces, no_value, rtol=1e-5, equal_nan=False)
            traces[sentinel_mask] = np.nan

        # Compute continuity
        result = self.compute_continuity_from_traces(
            traces,
            correlation_threshold=correlation_threshold,
            sample_range=None,  # already sliced during extraction
        )

        # Add metadata
        result["direction"] = direction
        result["line_number"] = line_number
        result["num_traces_total"] = traces.shape[0]
        result["sample_range"] = [int(s_min), int(s_max)]

        return result
