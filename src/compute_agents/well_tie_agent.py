"""
Well Tie Compute Agent - Well-to-Seismic Synthetic Tie

Generates a synthetic seismogram from sonic + density logs and cross-correlates
with the extracted seismic trace at the well location. Returns correlation
coefficient and optimal time shift that feed into VERITY's well_seismic_tie_mass().

Algorithm:
1. Resample sonic + density to seismic TWT grid
2. Compute acoustic impedance: Z = density * (1e6 / DT)
3. Compute reflectivity: RC[i] = (Z[i+1] - Z[i]) / (Z[i+1] + Z[i])
4. Generate Ricker wavelet at specified frequency
5. Convolve RC with wavelet → synthetic seismogram
6. Cross-correlate synthetic with real seismic trace (normalized)
7. Find lag of maximum correlation → time_shift_ms
"""

import logging
from typing import Any, Dict, List, Optional

import numpy as np

from .base import BaseComputeAgent

logger = logging.getLogger("well-tie-agent")


class WellTieAgent(BaseComputeAgent):
    """Compute well-to-seismic synthetic tie."""

    def ricker_wavelet(
        self,
        freq_hz: float = 25.0,
        dt_ms: float = 4.0,
        length_ms: float = 200.0,
    ) -> np.ndarray:
        """Generate a zero-phase Ricker wavelet.

        Args:
            freq_hz: Dominant frequency in Hz.
            dt_ms: Sample interval in milliseconds.
            length_ms: Total wavelet length in milliseconds.

        Returns:
            1D array of wavelet amplitudes, centered (zero-phase).
        """
        dt_s = dt_ms / 1000.0
        n_half = int(length_ms / 2.0 / dt_ms)
        t = np.arange(-n_half, n_half + 1) * dt_s  # symmetric around 0

        # Ricker: (1 - 2π²f²t²) * exp(-π²f²t²)
        pi2_f2_t2 = (np.pi * freq_hz * t) ** 2
        wavelet = (1.0 - 2.0 * pi2_f2_t2) * np.exp(-pi2_f2_t2)

        return wavelet

    def compute_impedance(
        self,
        sonic: np.ndarray,
        density: np.ndarray,
    ) -> np.ndarray:
        """Compute acoustic impedance from sonic and density logs.

        Args:
            sonic: Sonic log values in µs/m (slowness).
            density: Density log values in g/cc.

        Returns:
            Acoustic impedance array: Z = density * velocity = density * (1e6 / DT).
        """
        # Guard against zero/negative sonic values
        safe_sonic = np.clip(sonic, 1.0, None)
        velocity = 1e6 / safe_sonic  # m/s
        return density * velocity

    def compute_reflectivity(self, impedance: np.ndarray) -> np.ndarray:
        """Compute reflection coefficient series from impedance.

        Args:
            impedance: Acoustic impedance array.

        Returns:
            RC series of length N-1: RC[i] = (Z[i+1] - Z[i]) / (Z[i+1] + Z[i]).
        """
        z1 = impedance[:-1]
        z2 = impedance[1:]
        denominator = z1 + z2
        # Guard against zero denominator
        denominator = np.where(denominator == 0, 1.0, denominator)
        return (z2 - z1) / denominator

    def compute_well_tie(
        self,
        sonic_twt: np.ndarray,
        sonic_values: np.ndarray,
        density_twt: np.ndarray,
        density_values: np.ndarray,
        seismic_trace: np.ndarray,
        seismic_twt: np.ndarray,
        wavelet_freq_hz: float = 25.0,
        max_shift_samples: int = 20,
        twt_window: Optional[tuple] = None,
    ) -> Dict[str, Any]:
        """Compute well-to-seismic synthetic tie.

        All inputs must be in TWT domain (not MD). Caller is responsible for
        MD→TWT conversion using checkshots.

        Args:
            sonic_twt: TWT values for sonic log samples (ms).
            sonic_values: Sonic log values (µs/m).
            density_twt: TWT values for density log samples (ms).
            density_values: Density log values (g/cc).
            seismic_trace: Extracted seismic trace amplitudes.
            seismic_twt: TWT values for seismic trace samples (ms).
            wavelet_freq_hz: Ricker wavelet dominant frequency (Hz).
            max_shift_samples: Maximum lag for cross-correlation search.
            twt_window: Optional (min_ms, max_ms) to scope the tie to a formation
                interval (e.g. Hugin top–base). The overlap window is intersected
                with this range; a window that doesn't overlap the data yields an
                empty (no-tie) result.

        Returns:
            Dict with correlation_coefficient, time_shift_ms, synthetic_trace,
            seismic_trace, n_samples, twt_range.
        """
        sonic_twt = np.asarray(sonic_twt, dtype=np.float64)
        sonic_values = np.asarray(sonic_values, dtype=np.float64)
        density_twt = np.asarray(density_twt, dtype=np.float64)
        density_values = np.asarray(density_values, dtype=np.float64)
        seismic_trace = np.asarray(seismic_trace, dtype=np.float64)
        seismic_twt = np.asarray(seismic_twt, dtype=np.float64)

        # Filter to valid-data windows only.  Petrophysical logs often
        # cover only part of the well (e.g. wireline run in the deeper
        # section).  Passing NaN regions to np.interp would propagate NaN
        # through impedance → reflectivity → correlation.
        sonic_valid = ~np.isnan(sonic_values)
        if not np.any(sonic_valid):
            logger.warning("Sonic log is entirely NaN — cannot compute tie")
            return self._empty_result()
        sonic_twt = sonic_twt[sonic_valid]
        sonic_values = sonic_values[sonic_valid]

        density_valid = ~np.isnan(density_values)
        if not np.any(density_valid):
            logger.warning("Density log is entirely NaN — cannot compute tie")
            return self._empty_result()
        density_twt = density_twt[density_valid]
        density_values = density_values[density_valid]

        # Determine the common TWT range across all inputs
        twt_min = max(sonic_twt.min(), density_twt.min(), seismic_twt.min())
        twt_max = min(sonic_twt.max(), density_twt.max(), seismic_twt.max())

        # Optionally scope the tie to a formation interval (TWT window).
        if twt_window is not None:
            twt_min = max(twt_min, float(twt_window[0]))
            twt_max = min(twt_max, float(twt_window[1]))

        if twt_max <= twt_min:
            logger.warning("No overlapping TWT range between logs and seismic")
            return self._empty_result()

        # Determine dt from seismic trace (regular grid).
        # Enforce minimum 1ms to stay at seismic resolution — log-resolution
        # grids (0.02ms) create excessively long wavelets and numerical issues.
        if len(seismic_twt) >= 2:
            dt_ms = float(seismic_twt[1] - seismic_twt[0])
        else:
            dt_ms = 4.0
        if dt_ms < 1.0:
            dt_ms = 2.0  # standard seismic resolution

        # Build common TWT grid at seismic resolution
        common_twt = np.arange(twt_min, twt_max, dt_ms)
        if len(common_twt) < 10:
            logger.warning(f"Overlapping window too short: {len(common_twt)} samples")
            return self._empty_result()

        # Resample sonic and density to common grid
        sonic_resampled = np.interp(common_twt, sonic_twt, sonic_values)
        density_resampled = np.interp(common_twt, density_twt, density_values)

        # Compute impedance and reflectivity
        impedance = self.compute_impedance(sonic_resampled, density_resampled)
        rc = self.compute_reflectivity(impedance)

        if len(rc) < 5:
            logger.warning(f"RC series too short: {len(rc)} samples")
            return self._empty_result()

        # Generate wavelet and convolve
        wavelet = self.ricker_wavelet(
            freq_hz=wavelet_freq_hz,
            dt_ms=dt_ms,
            length_ms=min(200.0, len(rc) * dt_ms * 0.5),
        )
        synthetic = np.convolve(rc, wavelet, mode="same")

        # Resample seismic to same common grid
        seismic_resampled = np.interp(common_twt[:len(synthetic)], seismic_twt, seismic_trace)

        # Trim to same length
        n = min(len(synthetic), len(seismic_resampled))
        synthetic = synthetic[:n]
        seismic_resampled = seismic_resampled[:n]

        # Normalized cross-correlation to find optimal shift
        corr_coeff, shift_samples = self._normalized_crosscorrelation(
            synthetic, seismic_resampled, max_shift_samples
        )

        time_shift_ms = float(shift_samples * dt_ms)

        return {
            "correlation_coefficient": float(corr_coeff),
            "time_shift_ms": abs(time_shift_ms),
            "synthetic_trace": synthetic.tolist(),
            "seismic_trace": seismic_resampled.tolist(),
            "n_samples": n,
            "twt_range": [float(common_twt[0]), float(common_twt[min(n - 1, len(common_twt) - 1)])],
        }

    def _normalized_crosscorrelation(
        self,
        a: np.ndarray,
        b: np.ndarray,
        max_shift: int,
    ) -> tuple:
        """Normalized cross-correlation with bounded lag search.

        Returns (max_correlation, optimal_shift_in_samples).
        Positive shift means b is delayed relative to a.
        """
        n = len(a)
        a_norm = a - np.mean(a)
        b_norm = b - np.mean(b)

        std_a = np.std(a_norm)
        std_b = np.std(b_norm)

        if std_a < 1e-12 or std_b < 1e-12:
            return 0.0, 0

        best_corr = -2.0
        best_shift = 0

        max_shift = min(max_shift, n // 2)

        for shift in range(-max_shift, max_shift + 1):
            if shift >= 0:
                aa = a_norm[shift:]
                bb = b_norm[:n - shift]
            else:
                aa = a_norm[:n + shift]
                bb = b_norm[-shift:]

            if len(aa) < 5:
                continue

            corr = np.sum(aa * bb) / (np.sqrt(np.sum(aa ** 2) * np.sum(bb ** 2)) + 1e-30)

            if corr > best_corr:
                best_corr = corr
                best_shift = shift

        return float(best_corr), best_shift

    def _empty_result(self) -> Dict[str, Any]:
        """Return empty result when computation is not possible."""
        return {
            "correlation_coefficient": 0.0,
            "time_shift_ms": 0.0,
            "synthetic_trace": [],
            "seismic_trace": [],
            "n_samples": 0,
            "twt_range": [0.0, 0.0],
        }
