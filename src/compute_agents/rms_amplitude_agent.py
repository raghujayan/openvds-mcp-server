"""
RMS Amplitude Compute Agent — Phase 4B

Root-mean-square amplitude per trace in a time window.
Returns: rms_mean, rms_std, rms_min, rms_max, anomalous_trace_ratio, dynamic_range_db.

Feeds into VERITY's rms_amplitude_mass(rms_dynamic_range_db, anomalous_trace_ratio).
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

logger = logging.getLogger("rms-amplitude-agent")

_DR_FLOOR_DB = 0.0
_DR_CAP_DB = 80.0


class RMSAmplitudeAgent(BaseComputeAgent):
    """RMS amplitude computation from seismic data."""

    def __init__(self, vds_client=None):
        super().__init__(vds_client)

    def compute_rms_from_data(
        self,
        data_2d: np.ndarray,
        sample_rate_ms: float,
    ) -> Dict[str, Any]:
        """Compute RMS amplitude from pre-extracted 2D data.

        Pure-computation method, testable without VDS.

        Args:
            data_2d: (num_traces, num_samples) array
            sample_rate_ms: sample interval in milliseconds

        Returns:
            Dict with rms_mean, rms_std, rms_min, rms_max,
            anomalous_trace_ratio, dynamic_range_db, execution_time_ms
        """
        start_time = time.time()

        if data_2d.ndim == 1:
            data_2d = data_2d.reshape(1, -1)

        num_traces, num_samples = data_2d.shape

        # Compute per-trace RMS, skipping NaN
        trace_rms = []
        for i in range(num_traces):
            trace = data_2d[i].astype(np.float64)
            valid = trace[np.isfinite(trace)]
            if len(valid) == 0:
                continue
            rms = float(np.sqrt(np.mean(valid ** 2)))
            trace_rms.append(rms)

        if not trace_rms:
            return {
                "rms_mean": 0.0,
                "rms_std": 0.0,
                "rms_min": 0.0,
                "rms_max": 0.0,
                "anomalous_trace_ratio": 0.0,
                "dynamic_range_db": 0.0,
                "trace_count": num_traces,
                "execution_time_ms": (time.time() - start_time) * 1000,
            }

        rms_arr = np.array(trace_rms)
        rms_mean = float(np.mean(rms_arr))
        rms_std = float(np.std(rms_arr))
        rms_min = float(np.min(rms_arr))
        rms_max = float(np.max(rms_arr))

        # Anomalous traces: > 2σ from mean
        if rms_std > 0 and len(rms_arr) > 1:
            anomalous = np.sum(np.abs(rms_arr - rms_mean) > 2.0 * rms_std)
            anomalous_trace_ratio = float(anomalous / len(rms_arr))
        else:
            anomalous_trace_ratio = 0.0

        # Dynamic range in dB
        if rms_min > 1e-30:
            dynamic_range_db = float(np.clip(
                20.0 * np.log10(rms_max / rms_min),
                _DR_FLOOR_DB, _DR_CAP_DB
            ))
        elif rms_max > 1e-30:
            dynamic_range_db = _DR_CAP_DB
        else:
            dynamic_range_db = _DR_FLOOR_DB

        return {
            "rms_mean": rms_mean,
            "rms_std": rms_std,
            "rms_min": rms_min,
            "rms_max": rms_max,
            "anomalous_trace_ratio": anomalous_trace_ratio,
            "dynamic_range_db": dynamic_range_db,
            "rms_dynamic_range_db": dynamic_range_db,
            "trace_count": len(trace_rms),
            "execution_time_ms": (time.time() - start_time) * 1000,
        }

    def compute_rms_amplitude(
        self,
        survey_id: str,
        inline_range: Tuple[int, int],
        crossline_range: Tuple[int, int],
        sample_range: Optional[Tuple[int, int]] = None,
    ) -> Dict[str, Any]:
        """Compute RMS amplitude from VDS data.

        Args:
            survey_id: Survey identifier
            inline_range: (min, max) inline coordinates
            crossline_range: (min, max) crossline coordinates
            sample_range: (min, max) sample indices (None = full depth)
        """
        if not self.vds_client:
            raise ValueError("VDS client not initialized")

        logger.info(
            f"RMS amplitude for {survey_id}: IL {inline_range}, XL {crossline_range}"
        )

        handle = self.vds_client._get_vds_handle(survey_id)
        layout = openvds.getLayout(handle)
        manager = openvds.getAccessManager(handle)
        no_value = self.get_vds_no_value(survey_id)

        sample_axis = layout.getAxisDescriptor(0)
        sample_rate_ms = abs(sample_axis.getCoordinateStep())
        if sample_rate_ms <= 0:
            sample_rate_ms = 4.0

        inline_axis = layout.getAxisDescriptor(2)
        crossline_axis = layout.getAxisDescriptor(1)
        num_samples_total = layout.getDimensionNumSamples(0)

        il_min = round(inline_axis.coordinateToSampleIndex(inline_range[0]))
        il_max = round(inline_axis.coordinateToSampleIndex(inline_range[1]))
        xl_min = round(crossline_axis.coordinateToSampleIndex(crossline_range[0]))
        xl_max = round(crossline_axis.coordinateToSampleIndex(crossline_range[1]))

        il_min = max(0, min(il_min, layout.getDimensionNumSamples(2) - 1))
        il_max = max(il_min + 1, min(il_max + 1, layout.getDimensionNumSamples(2)))
        xl_min = max(0, min(xl_min, layout.getDimensionNumSamples(1) - 1))
        xl_max = max(xl_min + 1, min(xl_max + 1, layout.getDimensionNumSamples(1)))

        s_min = sample_range[0] if sample_range else 0
        s_max = sample_range[1] if sample_range else num_samples_total
        s_min = max(0, min(s_min, num_samples_total - 1))
        s_max = max(s_min + 1, min(s_max, num_samples_total))

        traces = []
        for il_idx in range(il_min, il_max):
            buffer = np.full((xl_max - xl_min, s_max - s_min), np.nan, dtype=np.float32)
            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=(s_min, xl_min, il_idx),
                max=(s_max, xl_max, il_idx + 1),
                lod=0, channel=0,
            )
            if not request.waitForCompletion():
                logger.warning(f"VDS request failed for IL {il_idx}")
                continue
            for xl_offset in range(buffer.shape[0]):
                trace = buffer[xl_offset]
                clean, _ = self.clean_samples(trace, no_value=no_value)
                if len(clean) > 0:
                    traces.append(trace)

        if not traces:
            return {
                "rms_mean": 0.0, "rms_std": 0.0, "rms_min": 0.0, "rms_max": 0.0,
                "anomalous_trace_ratio": 0.0, "dynamic_range_db": 0.0,
                "rms_dynamic_range_db": 0.0,
                "trace_count": 0, "execution_time_ms": 0.0,
            }

        data_2d = np.array(traces, dtype=np.float32)
        result = self.compute_rms_from_data(data_2d, sample_rate_ms)
        return result
