"""
Instantaneous Attributes Compute Agent — Phase 4C

Hilbert transform → analytic signal → envelope, phase, frequency.
Returns: envelope_mean, envelope_std, phase_stability,
         frequency_mean_hz, frequency_std_hz, frequency_bandwidth_hz.

Feeds into VERITY's instantaneous_attributes_mass(phase_stability, frequency_bandwidth_hz).
Returns ONLY numerical results, no interpretation.
"""

import logging
import time
from typing import Any, Dict, Optional, Tuple

import numpy as np

from .base import BaseComputeAgent

try:
    from scipy.signal import hilbert
    HAS_SCIPY = True
except ImportError:
    HAS_SCIPY = False

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    HAS_OPENVDS = False

logger = logging.getLogger("instantaneous-agent")


class InstantaneousAgent(BaseComputeAgent):
    """Instantaneous attributes via Hilbert transform."""

    def __init__(self, vds_client=None):
        super().__init__(vds_client)

    def compute_instantaneous_from_data(
        self,
        data_2d: np.ndarray,
        sample_rate_ms: float,
    ) -> Dict[str, Any]:
        """Compute instantaneous attributes from pre-extracted 2D data.

        Pure-computation method, testable without VDS.

        Args:
            data_2d: (num_traces, num_samples) array
            sample_rate_ms: sample interval in milliseconds

        Returns:
            Dict with envelope_mean, envelope_std, phase_stability,
            frequency_mean_hz, frequency_std_hz, frequency_bandwidth_hz,
            execution_time_ms
        """
        start_time = time.time()

        if not HAS_SCIPY:
            raise ImportError("scipy is required for instantaneous attributes")

        if data_2d.ndim == 1:
            data_2d = data_2d.reshape(1, -1)

        num_traces, num_samples = data_2d.shape
        sample_rate_s = sample_rate_ms / 1000.0

        # Check for all-NaN
        valid_mask = np.isfinite(data_2d)
        if not valid_mask.any():
            return self._empty_result(start_time)

        envelopes = []
        inst_freqs = []
        phase_smooth_count = 0
        total_valid_traces = 0

        for i in range(num_traces):
            trace = data_2d[i].astype(np.float64)
            valid = np.isfinite(trace)
            if valid.sum() < 4:
                continue

            # Replace NaN with 0 for Hilbert
            clean_trace = np.where(valid, trace, 0.0)

            # Analytic signal
            analytic = hilbert(clean_trace)
            envelope = np.abs(analytic)
            phase = np.angle(analytic)

            envelopes.append(float(np.mean(envelope)))
            total_valid_traces += 1

            # Instantaneous frequency = d(phase)/dt / (2π)
            # Unwrap phase first to avoid discontinuities
            unwrapped = np.unwrap(phase)
            if len(unwrapped) > 1:
                dphase = np.diff(unwrapped)
                inst_freq = dphase / (2.0 * np.pi * sample_rate_s)

                # Filter out unreasonable frequencies (negative or > Nyquist)
                nyquist = 1.0 / (2.0 * sample_rate_s)
                reasonable = inst_freq[(inst_freq > 0) & (inst_freq < nyquist)]
                if len(reasonable) > 0:
                    inst_freqs.extend(reasonable.tolist())

                # Phase stability: fraction of samples with smooth phase transition
                # "Smooth" = phase difference < π/2 per sample
                smooth = np.sum(np.abs(dphase) < np.pi / 2)
                if smooth / len(dphase) > 0.7:
                    phase_smooth_count += 1

        if total_valid_traces == 0:
            return self._empty_result(start_time)

        env_arr = np.array(envelopes)
        envelope_mean = float(np.mean(env_arr))
        envelope_std = float(np.std(env_arr))

        phase_stability = float(phase_smooth_count / total_valid_traces)

        if inst_freqs:
            freq_arr = np.array(inst_freqs)
            frequency_mean_hz = float(np.mean(freq_arr))
            frequency_std_hz = float(np.std(freq_arr))
            # Bandwidth from percentile range (robust to outliers)
            p10 = float(np.percentile(freq_arr, 10))
            p90 = float(np.percentile(freq_arr, 90))
            frequency_bandwidth_hz = max(0.0, p90 - p10)
        else:
            frequency_mean_hz = 0.0
            frequency_std_hz = 0.0
            frequency_bandwidth_hz = 0.0

        return {
            "envelope_mean": envelope_mean,
            "envelope_std": envelope_std,
            "phase_stability": phase_stability,
            "frequency_mean_hz": frequency_mean_hz,
            "frequency_std_hz": frequency_std_hz,
            "frequency_bandwidth_hz": frequency_bandwidth_hz,
            "trace_count": total_valid_traces,
            "execution_time_ms": (time.time() - start_time) * 1000,
        }

    def _empty_result(self, start_time: float) -> Dict[str, Any]:
        return {
            "envelope_mean": 0.0,
            "envelope_std": 0.0,
            "phase_stability": 0.0,
            "frequency_mean_hz": 0.0,
            "frequency_std_hz": 0.0,
            "frequency_bandwidth_hz": 0.0,
            "trace_count": 0,
            "execution_time_ms": (time.time() - start_time) * 1000,
        }

    def compute_instantaneous_attributes(
        self,
        survey_id: str,
        inline_range: Tuple[int, int],
        crossline_range: Tuple[int, int],
        sample_range: Optional[Tuple[int, int]] = None,
    ) -> Dict[str, Any]:
        """Compute instantaneous attributes from VDS data.

        Args:
            survey_id: Survey identifier
            inline_range: (min, max) inline coordinates
            crossline_range: (min, max) crossline coordinates
            sample_range: (min, max) sample indices (None = full depth)
        """
        if not self.vds_client:
            raise ValueError("VDS client not initialized")

        logger.info(
            f"Instantaneous attributes for {survey_id}: IL {inline_range}, XL {crossline_range}"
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
            return self._empty_result(time.time())

        data_2d = np.array(traces, dtype=np.float32)
        return self.compute_instantaneous_from_data(data_2d, sample_rate_ms)
