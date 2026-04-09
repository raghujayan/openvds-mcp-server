"""
Spectral Decomposition Compute Agent — Phase 4A

Synchrosqueezing Transform (SST) built on CWT with Morlet wavelet.

Algorithm:
  1. CWT with complex Morlet wavelet computed in the Fourier domain
  2. Analytic instantaneous frequency via Im(dW/W)/(2π), where dW uses
     frequency-domain differentiation (multiplication by iω)
  3. Reassign CWT energy to true instantaneous frequency bins
  4. Result: sharpened time-frequency representation

Advantages over STFT:
  - Adaptive time-frequency resolution (CWT)
  - Synchrosqueezing concentrates energy to true frequency ridges
  - Better thin-bed resolution and closely-spaced reflector separation
  - FFT-domain computation: fast and numerically stable

Returns: dominant_frequency_hz, spectral_bandwidth_hz, peak_amplitude,
         frequency_amplitudes dict.

Feeds into VERITY's spectral_decomp_mass(bandwidth_hz, dominant_freq_hz).
Returns ONLY numerical results, no interpretation.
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

logger = logging.getLogger("spectral-decomp-agent")

# Morlet wavelet central angular frequency. Standard value.
_OMEGA0 = 6.0


def _scales_from_frequencies(frequencies: np.ndarray) -> np.ndarray:
    """Convert frequencies (Hz) to CWT scales for Morlet wavelet.

    Scale a = ω₀ / (2π·f) in physical units (seconds).
    """
    return _OMEGA0 / (2.0 * np.pi * frequencies)


def _cwt_fft(
    trace: np.ndarray,
    scales: np.ndarray,
    dt: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """CWT via FFT-domain multiplication. Returns (W, dW).

    W[i, :] = CWT at scale i
    dW[i, :] = time-derivative of CWT at scale i (for SST inst. freq.)

    The Morlet wavelet in the frequency domain:
      ψ̂(ξ) = π^(1/4) · √(2a) · exp(-½(aξ - ω₀)²) · H(ξ)
    where H(ξ) is the Heaviside function (analytic wavelet, positive freq only).

    Time derivative in frequency domain: dW/db = IFFT[iξ · X · ψ̂_a]
    """
    n = len(trace)
    X = np.fft.fft(trace)
    xi = 2.0 * np.pi * np.fft.fftfreq(n, dt)  # angular frequency (rad/s)

    W = np.zeros((len(scales), n), dtype=np.complex128)
    dW = np.zeros((len(scales), n), dtype=np.complex128)

    for i, a in enumerate(scales):
        # Wavelet in frequency domain
        psi_hat = (np.pi ** 0.25) * np.sqrt(2.0 * a) * np.exp(
            -0.5 * (a * xi - _OMEGA0) ** 2
        )
        psi_hat[xi < 0] = 0.0  # analytic (positive frequencies only)

        X_psi = X * psi_hat
        W[i, :] = np.fft.ifft(X_psi)
        dW[i, :] = np.fft.ifft(1j * xi * X_psi)

    return W, dW


def _synchrosqueeze(
    W: np.ndarray,
    dW: np.ndarray,
    freq_bins: np.ndarray,
) -> np.ndarray:
    """Synchrosqueezing: reassign CWT energy to instantaneous frequency bins.

    Instantaneous frequency: ω(a,b) = Im(dW/W) / (2π)
    Energy at each (scale, time) is reassigned to the nearest freq bin.

    Args:
        W: complex CWT matrix (num_scales, num_samples)
        dW: complex derivative CWT (num_scales, num_samples)
        freq_bins: output frequency grid (Hz)

    Returns:
        SST energy matrix (num_freq_bins, num_samples)
    """
    num_scales, num_samples = W.shape
    num_bins = len(freq_bins)
    sst = np.zeros((num_bins, num_samples), dtype=np.float64)

    df = freq_bins[1] - freq_bins[0] if num_bins > 1 else 1.0
    f0 = freq_bins[0]

    for i in range(num_scales):
        amplitude = np.abs(W[i, :])
        threshold = np.max(amplitude) * 1e-4
        if threshold < 1e-30:
            continue

        significant = amplitude > threshold
        energy = amplitude[significant] ** 2

        # Instantaneous frequency from analytic derivative
        inst_freq = np.imag(dW[i, significant] / W[i, significant]) / (2.0 * np.pi)

        # Map to bin indices
        bin_indices = np.round((inst_freq - f0) / df).astype(np.intp)

        # Scatter energy into bins (vectorized where possible)
        valid = (bin_indices >= 0) & (bin_indices < num_bins)
        t_indices = np.where(significant)[0][valid]
        b_indices = bin_indices[valid]
        e_values = energy[valid]

        np.add.at(sst, (b_indices, t_indices), e_values)

    return sst


class SpectralDecompAgent(BaseComputeAgent):
    """Synchrosqueezing spectral decomposition from seismic data."""

    def __init__(self, vds_client=None):
        super().__init__(vds_client)

    def compute_spectral_from_data(
        self,
        data_2d: np.ndarray,
        sample_rate_ms: float,
        target_frequencies: List[float],
        window_samples: int = 64,
    ) -> Dict[str, Any]:
        """Compute spectral decomposition via synchrosqueezing transform.

        Pure-computation method, testable without VDS.

        Args:
            data_2d: (num_traces, num_samples) array
            sample_rate_ms: sample interval in milliseconds
            target_frequencies: list of frequencies (Hz) to evaluate
            window_samples: ignored (kept for API compat); SST uses adaptive windows

        Returns:
            Dict with dominant_frequency_hz, spectral_bandwidth_hz,
            peak_amplitude, frequency_amplitudes, execution_time_ms
        """
        start_time = time.time()

        if data_2d.ndim == 1:
            data_2d = data_2d.reshape(1, -1)

        num_traces, num_samples = data_2d.shape
        dt = sample_rate_ms / 1000.0
        nyquist = 1.0 / (2.0 * dt)

        # Check for all-NaN
        valid_mask = np.isfinite(data_2d)
        if not valid_mask.any():
            return self._empty_result(target_frequencies, start_time)

        # Output frequency grid: 1 Hz bins from 1 Hz to Nyquist
        freq_step = 1.0
        freq_bins = np.arange(1.0, min(nyquist, 200.0), freq_step)

        # Analysis scales: log-spaced from high freq to low freq
        min_freq = max(2.0, min(target_frequencies) * 0.5)
        max_freq = min(nyquist * 0.9, max(target_frequencies) * 2.0)
        num_scales = min(64, max(16, int(max_freq - min_freq)))
        analysis_freqs = np.geomspace(min_freq, max_freq, num_scales)
        scales = _scales_from_frequencies(analysis_freqs)

        # Accumulate SST across traces
        avg_sst = np.zeros((len(freq_bins), num_samples), dtype=np.float64)
        valid_traces = 0

        for trace_idx in range(num_traces):
            trace = data_2d[trace_idx].astype(np.float64)
            if np.isfinite(trace).sum() < 8:
                continue

            # Replace NaN with 0
            trace = np.where(np.isfinite(trace), trace, 0.0)

            # CWT + derivative CWT via FFT
            W, dW = _cwt_fft(trace, scales, dt)

            # Synchrosqueeze
            sst = _synchrosqueeze(W, dW, freq_bins)
            avg_sst += sst
            valid_traces += 1

        if valid_traces == 0:
            return self._empty_result(target_frequencies, start_time)

        avg_sst /= valid_traces

        # Time-averaged spectrum (mean over time axis)
        avg_spectrum = np.mean(avg_sst, axis=1)

        # Dominant frequency (skip very low freqs to avoid DC leakage)
        start_idx = max(0, int(2.0 / freq_step))
        if start_idx >= len(avg_spectrum):
            start_idx = 0
        dominant_idx = start_idx + np.argmax(avg_spectrum[start_idx:])
        dominant_frequency_hz = float(freq_bins[dominant_idx])
        peak_amplitude = float(np.sqrt(max(0, avg_spectrum[dominant_idx])))

        # Spectral bandwidth: range between outermost frequencies with
        # significant energy. SST concentrates energy into sharp peaks, so
        # half-max of a single peak would give near-zero bandwidth for
        # broadband signals with separated peaks. Instead, use 5% of peak
        # as the significance threshold — this captures the full occupied band.
        sig_threshold = avg_spectrum[dominant_idx] * 0.05
        significant_freqs = freq_bins[avg_spectrum >= sig_threshold]
        if len(significant_freqs) >= 2:
            spectral_bandwidth_hz = float(significant_freqs[-1] - significant_freqs[0])
        else:
            spectral_bandwidth_hz = 0.0

        # Target frequency amplitudes from SST
        frequency_amplitudes = {}
        for f in target_frequencies:
            idx = np.argmin(np.abs(freq_bins - f))
            frequency_amplitudes[str(f)] = float(np.sqrt(max(0, avg_spectrum[idx])))

        return {
            "dominant_frequency_hz": dominant_frequency_hz,
            "spectral_bandwidth_hz": spectral_bandwidth_hz,
            "peak_amplitude": peak_amplitude,
            "frequency_amplitudes": frequency_amplitudes,
            "method": "synchrosqueezing_transform",
            "num_scales": num_scales,
            "valid_traces": valid_traces,
            "execution_time_ms": (time.time() - start_time) * 1000,
        }

    def _empty_result(
        self, target_frequencies: List[float], start_time: float
    ) -> Dict[str, Any]:
        return {
            "dominant_frequency_hz": 0.0,
            "spectral_bandwidth_hz": 0.0,
            "peak_amplitude": 0.0,
            "frequency_amplitudes": {str(f): 0.0 for f in target_frequencies},
            "method": "synchrosqueezing_transform",
            "execution_time_ms": (time.time() - start_time) * 1000,
        }

    def compute_spectral_decomp(
        self,
        survey_id: str,
        inline_range: Tuple[int, int],
        crossline_range: Tuple[int, int],
        sample_range: Optional[Tuple[int, int]] = None,
        target_frequencies: Optional[List[float]] = None,
        window_ms: float = 40.0,
    ) -> Dict[str, Any]:
        """Compute spectral decomposition from VDS data.

        Args:
            survey_id: Survey identifier
            inline_range: (min, max) inline coordinates
            crossline_range: (min, max) crossline coordinates
            sample_range: (min, max) sample indices (None = full depth)
            target_frequencies: frequencies to evaluate (Hz); default [10, 20, 30, 40, 50, 60]
            window_ms: kept for API compat; SST uses adaptive windows internally
        """
        if not self.vds_client:
            raise ValueError("VDS client not initialized")

        if target_frequencies is None:
            target_frequencies = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0]

        logger.info(
            f"Spectral decomp (SST) for {survey_id}: IL {inline_range}, XL {crossline_range}"
        )

        handle = self.vds_client._get_vds_handle(survey_id)
        layout = openvds.getLayout(handle)
        manager = openvds.getAccessManager(handle)
        no_value = self.get_vds_no_value(survey_id)

        # Get sample rate from VDS metadata
        sample_axis = layout.getAxisDescriptor(0)
        sample_rate_ms = abs(sample_axis.getCoordinateStep())
        if sample_rate_ms <= 0:
            sample_rate_ms = 4.0

        window_samples = max(8, int(round(window_ms / sample_rate_ms)))

        # Axis conversion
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

        # Extract data — flatten inline/crossline into traces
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
                "dominant_frequency_hz": 0.0,
                "spectral_bandwidth_hz": 0.0,
                "peak_amplitude": 0.0,
                "frequency_amplitudes": {str(f): 0.0 for f in target_frequencies},
                "method": "synchrosqueezing_transform",
                "sample_rate_ms": sample_rate_ms,
                "trace_count": 0,
                "execution_time_ms": 0.0,
            }

        data_2d = np.array(traces, dtype=np.float32)
        result = self.compute_spectral_from_data(
            data_2d, sample_rate_ms, target_frequencies, window_samples
        )
        result["sample_rate_ms"] = sample_rate_ms
        result["trace_count"] = len(traces)
        return result
