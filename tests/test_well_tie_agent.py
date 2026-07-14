"""
Tests for WellTieAgent — well-to-seismic synthetic tie computation.

Tests the pure-array method (compute_well_tie) to validate the algorithm
without VDS or OSDU dependency. System tests with real OSDU data are in
test_well_tie_system.py.
"""

import numpy as np
import pytest


class TestRickerWavelet:
    """Test Ricker wavelet generation."""

    def _make_agent(self):
        from src.compute_agents.well_tie_agent import WellTieAgent
        return WellTieAgent(vds_client=None)

    def test_ricker_is_zero_phase(self):
        """Ricker wavelet should be symmetric (zero-phase) around center."""
        agent = self._make_agent()
        wavelet = agent.ricker_wavelet(freq_hz=25.0, dt_ms=4.0, length_ms=200.0)

        center = len(wavelet) // 2
        # Symmetric: left half mirrors right half
        left = wavelet[:center]
        right = wavelet[center + 1:][::-1]
        np.testing.assert_allclose(left, right, atol=1e-10,
                                   err_msg="Ricker wavelet must be zero-phase (symmetric)")

    def test_ricker_peak_at_center(self):
        """Maximum amplitude should be at the center sample."""
        agent = self._make_agent()
        wavelet = agent.ricker_wavelet(freq_hz=25.0, dt_ms=4.0, length_ms=200.0)

        center = len(wavelet) // 2
        assert wavelet[center] == pytest.approx(np.max(wavelet)), \
            "Peak should be at center"

    def test_ricker_frequency_affects_width(self):
        """Higher frequency → narrower wavelet (less energy at edges)."""
        agent = self._make_agent()
        w_low = agent.ricker_wavelet(freq_hz=15.0, dt_ms=4.0, length_ms=200.0)
        w_high = agent.ricker_wavelet(freq_hz=40.0, dt_ms=4.0, length_ms=200.0)

        # Higher freq should have less energy in outer 25% of samples
        n = len(w_low)
        quarter = n // 4
        outer_energy_low = np.sum(w_low[:quarter] ** 2) + np.sum(w_low[-quarter:] ** 2)
        outer_energy_high = np.sum(w_high[:quarter] ** 2) + np.sum(w_high[-quarter:] ** 2)

        assert outer_energy_high < outer_energy_low, \
            "Higher frequency wavelet should have less energy at edges"


class TestImpedanceAndReflectivity:
    """Test acoustic impedance and reflectivity computation."""

    def _make_agent(self):
        from src.compute_agents.well_tie_agent import WellTieAgent
        return WellTieAgent(vds_client=None)

    def test_impedance_from_sonic_density(self):
        """Z = density * velocity = density * (1e6 / DT)."""
        agent = self._make_agent()

        # DT in µs/m, density in g/cc
        sonic = np.array([200.0, 100.0, 150.0])  # µs/m
        density = np.array([2.0, 2.5, 2.2])  # g/cc

        impedance = agent.compute_impedance(sonic, density)

        expected = density * (1e6 / sonic)  # velocity = 1e6/DT
        np.testing.assert_allclose(impedance, expected, rtol=1e-10)

    def test_reflectivity_from_impedance(self):
        """RC[i] = (Z[i+1] - Z[i]) / (Z[i+1] + Z[i]), length = N-1."""
        agent = self._make_agent()

        impedance = np.array([10000.0, 12000.0, 8000.0, 15000.0])
        rc = agent.compute_reflectivity(impedance)

        assert len(rc) == len(impedance) - 1
        # Manual: (12000-10000)/(12000+10000) = 2000/22000 ≈ 0.0909
        assert rc[0] == pytest.approx(2000.0 / 22000.0, rel=1e-6)
        # (8000-12000)/(8000+12000) = -4000/20000 = -0.2
        assert rc[1] == pytest.approx(-0.2, rel=1e-6)

    def test_reflectivity_uniform_impedance(self):
        """Uniform impedance → all-zero RC."""
        agent = self._make_agent()
        impedance = np.full(100, 15000.0)
        rc = agent.compute_reflectivity(impedance)
        np.testing.assert_allclose(rc, 0.0, atol=1e-12)


class TestWellTieComputation:
    """Test the full well tie computation."""

    def _make_agent(self):
        from src.compute_agents.well_tie_agent import WellTieAgent
        return WellTieAgent(vds_client=None)

    def test_synthetic_vs_itself_perfect_correlation(self):
        """Synthetic correlated with itself → r ≈ 1.0, shift ≈ 0."""
        agent = self._make_agent()

        # Create a realistic impedance series with layer boundaries
        n_samples = 200
        dt_ms = 4.0
        twt = np.arange(n_samples) * dt_ms  # 0, 4, 8, ... 796 ms

        # Two-layer model: fast layer over slow layer
        sonic = np.full(n_samples, 150.0)  # µs/m (slow)
        sonic[:100] = 100.0  # µs/m (fast) — top half
        density = np.full(n_samples, 2.3)  # g/cc uniform

        # Generate synthetic
        impedance = agent.compute_impedance(sonic, density)
        rc = agent.compute_reflectivity(impedance)
        wavelet = agent.ricker_wavelet(freq_hz=25.0, dt_ms=dt_ms, length_ms=200.0)
        synthetic = np.convolve(rc, wavelet, mode='same')

        # Use synthetic as both the "seismic" and the "synthetic"
        result = agent.compute_well_tie(
            sonic_twt=twt,
            sonic_values=sonic,
            density_twt=twt,
            density_values=density,
            seismic_trace=synthetic,
            seismic_twt=twt[:len(synthetic)],
            wavelet_freq_hz=25.0,
        )

        assert result["correlation_coefficient"] > 0.95, \
            f"Self-correlation should be ~1.0, got {result['correlation_coefficient']}"
        assert abs(result["time_shift_ms"]) < dt_ms, \
            f"Self-correlation shift should be ~0, got {result['time_shift_ms']}"

    def test_shifted_synthetic_recovers_shift(self):
        """Known time shift → recovered by cross-correlation."""
        agent = self._make_agent()

        n_samples = 200
        dt_ms = 4.0
        twt = np.arange(n_samples) * dt_ms

        # Create layered model
        sonic = np.full(n_samples, 150.0)
        sonic[:80] = 100.0
        sonic[80:120] = 200.0
        density = np.full(n_samples, 2.3)

        # Generate synthetic
        impedance = agent.compute_impedance(sonic, density)
        rc = agent.compute_reflectivity(impedance)
        wavelet = agent.ricker_wavelet(freq_hz=25.0, dt_ms=dt_ms, length_ms=200.0)
        synthetic = np.convolve(rc, wavelet, mode='same')

        # Shift the "seismic trace" by 3 samples (12 ms)
        shift_samples = 3
        expected_shift_ms = shift_samples * dt_ms
        seismic = np.zeros_like(synthetic)
        seismic[shift_samples:] = synthetic[:-shift_samples]

        result = agent.compute_well_tie(
            sonic_twt=twt,
            sonic_values=sonic,
            density_twt=twt,
            density_values=density,
            seismic_trace=seismic,
            seismic_twt=twt[:len(seismic)],
            wavelet_freq_hz=25.0,
            max_shift_samples=20,
        )

        assert result["correlation_coefficient"] > 0.8, \
            f"Shifted correlation should still be high, got {result['correlation_coefficient']}"
        assert abs(result["time_shift_ms"] - expected_shift_ms) <= dt_ms, \
            f"Should recover shift of {expected_shift_ms}ms, got {result['time_shift_ms']}ms"

    def test_uncorrelated_noise_low_correlation(self):
        """Random noise vs synthetic → low correlation."""
        agent = self._make_agent()

        n_samples = 200
        dt_ms = 4.0
        twt = np.arange(n_samples) * dt_ms

        sonic = np.full(n_samples, 150.0)
        sonic[:100] = 100.0
        density = np.full(n_samples, 2.3)

        rng = np.random.RandomState(42)
        noise = rng.randn(n_samples - 1)  # RC length

        result = agent.compute_well_tie(
            sonic_twt=twt,
            sonic_values=sonic,
            density_twt=twt,
            density_values=density,
            seismic_trace=noise,
            seismic_twt=twt[:len(noise)],
            wavelet_freq_hz=25.0,
        )

        assert abs(result["correlation_coefficient"]) < 0.5, \
            f"Noise correlation should be low, got {result['correlation_coefficient']}"

    def test_output_structure(self):
        """Result dict has all required keys for mass function integration."""
        agent = self._make_agent()

        n_samples = 100
        dt_ms = 4.0
        twt = np.arange(n_samples) * dt_ms
        sonic = np.full(n_samples, 120.0)
        density = np.full(n_samples, 2.4)
        seismic = np.sin(np.linspace(0, 4 * np.pi, n_samples - 1))

        result = agent.compute_well_tie(
            sonic_twt=twt,
            sonic_values=sonic,
            density_twt=twt,
            density_values=density,
            seismic_trace=seismic,
            seismic_twt=twt[:len(seismic)],
        )

        required_keys = [
            "correlation_coefficient", "time_shift_ms",
            "synthetic_trace", "seismic_trace",
            "n_samples", "twt_range",
        ]
        for key in required_keys:
            assert key in result, f"Missing required key: {key}"

        assert isinstance(result["correlation_coefficient"], float)
        assert isinstance(result["time_shift_ms"], float)
        assert -1.0 <= result["correlation_coefficient"] <= 1.0
        assert isinstance(result["synthetic_trace"], list)
        assert isinstance(result["seismic_trace"], list)

    def test_different_sample_grids_resampled(self):
        """Sonic/density on different TWT grid than seismic → resampled correctly."""
        agent = self._make_agent()

        # Sonic at 0.5ms intervals (high resolution log)
        n_log = 400
        log_twt = np.arange(n_log) * 0.5  # 0, 0.5, 1.0, ... 199.5 ms

        sonic = np.full(n_log, 150.0)
        sonic[:200] = 100.0  # boundary at 100ms
        density = np.full(n_log, 2.3)

        # Seismic at 4ms intervals
        n_seis = 50
        seis_twt = np.arange(n_seis) * 4.0  # 0, 4, 8, ... 196 ms
        seismic = np.sin(np.linspace(0, 4 * np.pi, n_seis))

        result = agent.compute_well_tie(
            sonic_twt=log_twt,
            sonic_values=sonic,
            density_twt=log_twt,
            density_values=density,
            seismic_trace=seismic,
            seismic_twt=seis_twt,
        )

        # Should not crash; should have valid output
        assert result["n_samples"] > 0
        assert result["correlation_coefficient"] is not None


class TestWellTieWithPartialNaN:
    """Well tie with partial NaN data — realistic scenario where petrophysical
    logs only cover a subset of the depth range (e.g. wireline run in deeper section).

    The agent must produce valid results using only the valid-data window,
    not propagate NaN through impedance/reflectivity/correlation.
    """

    def _make_agent(self):
        from src.compute_agents.well_tie_agent import WellTieAgent
        return WellTieAgent(vds_client=None)

    def test_partial_nan_sonic_produces_valid_result(self):
        """Sonic with 50% NaN (shallow section) should still produce a valid tie
        using only the deep section where data exists."""
        agent = self._make_agent()

        n_samples = 200
        dt_ms = 4.0
        twt = np.arange(n_samples) * dt_ms  # 0 to 796 ms

        # Sonic: NaN in first half (no wireline), valid in second half
        sonic = np.full(n_samples, np.nan)
        sonic[100:] = 150.0
        sonic[100:150] = 100.0  # fast layer
        # Density: same pattern
        density = np.full(n_samples, np.nan)
        density[100:] = 2.3

        # Seismic covers full range
        seismic = np.sin(np.linspace(0, 8 * np.pi, n_samples))

        result = agent.compute_well_tie(
            sonic_twt=twt,
            sonic_values=sonic,
            density_twt=twt,
            density_values=density,
            seismic_trace=seismic,
            seismic_twt=twt,
        )

        assert result["n_samples"] > 0, "Should produce valid result from non-NaN window"
        assert not np.isnan(result["correlation_coefficient"]), \
            "Correlation must not be NaN"
        # TWT range should reflect the valid window (400+ ms), not start at 0
        assert result["twt_range"][0] >= 400.0 - dt_ms, \
            f"TWT range should start at valid data (~400ms), got {result['twt_range'][0]}"

    def test_all_nan_sonic_returns_empty_result(self):
        """If sonic is entirely NaN, should return empty result, not crash."""
        agent = self._make_agent()

        n_samples = 100
        dt_ms = 4.0
        twt = np.arange(n_samples) * dt_ms

        sonic = np.full(n_samples, np.nan)
        density = np.full(n_samples, 2.3)
        seismic = np.sin(np.linspace(0, 4 * np.pi, n_samples))

        result = agent.compute_well_tie(
            sonic_twt=twt,
            sonic_values=sonic,
            density_twt=twt,
            density_values=density,
            seismic_trace=seismic,
            seismic_twt=twt,
        )

        assert result["n_samples"] == 0, "All-NaN input should return empty result"
        assert result["correlation_coefficient"] == 0.0

    def test_partial_nan_does_not_corrupt_impedance(self):
        """Impedance computed from windowed data must contain no NaN."""
        agent = self._make_agent()

        sonic = np.array([np.nan, np.nan, 100.0, 150.0, 120.0])
        density = np.array([np.nan, np.nan, 2.3, 2.5, 2.4])

        # Filter valid window
        valid = ~(np.isnan(sonic) | np.isnan(density))
        impedance = agent.compute_impedance(sonic[valid], density[valid])

        assert not np.any(np.isnan(impedance)), "Impedance from clean data must not contain NaN"
        assert len(impedance) == 3


class TestWellTieMassFunctionIntegration:
    """E2E: WellTieAgent result → well_seismic_tie_mass() → non-passthrough belief."""

    def _make_agent(self):
        from src.compute_agents.well_tie_agent import WellTieAgent
        return WellTieAgent(vds_client=None)

    def test_good_tie_produces_nonpassthrough_mass(self):
        """Strong correlation + small shift → meaningful m(H)."""
        from verity.core.mass_functions import well_seismic_tie_mass

        agent = self._make_agent()

        n_samples = 200
        dt_ms = 4.0
        twt = np.arange(n_samples) * dt_ms

        sonic = np.full(n_samples, 150.0)
        sonic[:100] = 100.0
        density = np.full(n_samples, 2.3)

        # Generate synthetic and use it as seismic (perfect tie)
        impedance = agent.compute_impedance(sonic, density)
        rc = agent.compute_reflectivity(impedance)
        wavelet = agent.ricker_wavelet(freq_hz=25.0, dt_ms=dt_ms, length_ms=200.0)
        synthetic = np.convolve(rc, wavelet, mode='same')

        result = agent.compute_well_tie(
            sonic_twt=twt,
            sonic_values=sonic,
            density_twt=twt,
            density_values=density,
            seismic_trace=synthetic,
            seismic_twt=twt[:len(synthetic)],
        )

        mass = well_seismic_tie_mass(
            correlation_coefficient=result["correlation_coefficient"],
            time_shift_ms=result["time_shift_ms"],
        )

        # Non-passthrough: m(H) should be meaningful
        assert mass.m_h > 0.1, f"Good tie should produce m(H) > 0.1, got {mass.m_h}"
        assert mass.m_h + mass.m_not_h + mass.m_theta == pytest.approx(1.0)
        # Passthrough would be m_h ≈ 0, m_theta ≈ 1.0
        assert mass.m_theta < 0.9, f"Should not be passthrough, m(Θ) = {mass.m_theta}"
