"""Tests for SpectralDecompAgent — Phase 4A.

TDD RED phase: tests define the contract for spectral_decomp_agent.py.

The agent computes short-window DFT at target frequencies:
  - dominant_frequency_hz: strongest frequency in the signal
  - spectral_bandwidth_hz: frequency range with significant energy
  - peak_amplitude: amplitude at dominant frequency

Pure-computation tests require numpy + scipy (run in Docker or with deps installed).
Interceptor tests are pure-Python and always runnable.
"""

import pytest

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


@pytest.mark.skipif(not HAS_NUMPY, reason="numpy not available")
class TestSpectralDecompPureComputation:
    """Test compute_spectral_from_data() — pure numpy/scipy, no VDS."""

    def test_single_frequency_dominant(self):
        """Pure 30 Hz sine → dominant_frequency ≈ 30 Hz."""
        from src.compute_agents.spectral_decomp_agent import SpectralDecompAgent

        agent = SpectralDecompAgent()
        sample_rate_ms = 4.0  # 250 Hz Nyquist
        num_samples = 256
        t = np.arange(num_samples) * sample_rate_ms / 1000.0
        # Single trace as 2D array (1 trace × N samples)
        data = np.sin(2 * np.pi * 30 * t).astype(np.float32).reshape(1, -1)

        result = agent.compute_spectral_from_data(
            data, sample_rate_ms, target_frequencies=[15, 30, 60], window_samples=64
        )

        assert "dominant_frequency_hz" in result
        assert abs(result["dominant_frequency_hz"] - 30.0) < 5.0

    def test_broadband_signal_has_wide_bandwidth(self):
        """Broadband signal → spectral_bandwidth > 20 Hz."""
        from src.compute_agents.spectral_decomp_agent import SpectralDecompAgent

        agent = SpectralDecompAgent()
        sample_rate_ms = 4.0
        num_samples = 256
        rng = np.random.default_rng(42)
        t = np.arange(num_samples) * sample_rate_ms / 1000.0
        # Multi-frequency signal: 10 + 30 + 60 Hz
        signal = (np.sin(2 * np.pi * 10 * t) +
                  np.sin(2 * np.pi * 30 * t) +
                  np.sin(2 * np.pi * 60 * t))
        data = signal.astype(np.float32).reshape(1, -1)

        result = agent.compute_spectral_from_data(
            data, sample_rate_ms, target_frequencies=[10, 30, 60], window_samples=64
        )

        assert "spectral_bandwidth_hz" in result
        assert result["spectral_bandwidth_hz"] > 20.0

    def test_narrowband_signal_has_narrow_bandwidth(self):
        """Single frequency signal → spectral_bandwidth < 15 Hz."""
        from src.compute_agents.spectral_decomp_agent import SpectralDecompAgent

        agent = SpectralDecompAgent()
        sample_rate_ms = 4.0
        num_samples = 256
        t = np.arange(num_samples) * sample_rate_ms / 1000.0
        data = np.sin(2 * np.pi * 30 * t).astype(np.float32).reshape(1, -1)

        result = agent.compute_spectral_from_data(
            data, sample_rate_ms, target_frequencies=[10, 20, 30, 40, 50, 60], window_samples=64
        )

        assert result["spectral_bandwidth_hz"] < 15.0

    def test_all_nan_returns_graceful_fallback(self):
        """All-NaN input → fallback values, no crash."""
        from src.compute_agents.spectral_decomp_agent import SpectralDecompAgent

        agent = SpectralDecompAgent()
        data = np.full((1, 128), np.nan, dtype=np.float32)

        result = agent.compute_spectral_from_data(
            data, sample_rate_ms=4.0, target_frequencies=[30], window_samples=64
        )

        assert result["dominant_frequency_hz"] == 0.0
        assert result["spectral_bandwidth_hz"] == 0.0

    def test_result_contains_expected_keys(self):
        """Output dict has all required keys for VERITY integration."""
        from src.compute_agents.spectral_decomp_agent import SpectralDecompAgent

        agent = SpectralDecompAgent()
        rng = np.random.default_rng(42)
        data = rng.normal(0, 1, (3, 128)).astype(np.float32)

        result = agent.compute_spectral_from_data(
            data, sample_rate_ms=4.0, target_frequencies=[20, 40], window_samples=64
        )

        assert "dominant_frequency_hz" in result
        assert "spectral_bandwidth_hz" in result
        assert "peak_amplitude" in result
        assert "frequency_amplitudes" in result
        assert "execution_time_ms" in result

    def test_frequency_amplitudes_dict_matches_targets(self):
        """frequency_amplitudes keys match the requested target_frequencies."""
        from src.compute_agents.spectral_decomp_agent import SpectralDecompAgent

        agent = SpectralDecompAgent()
        rng = np.random.default_rng(42)
        data = rng.normal(0, 1, (2, 128)).astype(np.float32)
        targets = [15, 30, 60]

        result = agent.compute_spectral_from_data(
            data, sample_rate_ms=4.0, target_frequencies=targets, window_samples=64
        )

        freq_amps = result["frequency_amplitudes"]
        for f in targets:
            assert str(f) in freq_amps or f in freq_amps, f"Missing frequency {f} in amplitudes"


class TestSpectralDecompMassFunction:
    """Test spectral_decomp_mass() — pure Python."""

    def test_excellent_bandwidth(self):
        """bandwidth=35 Hz → m(H) ≈ 0.60."""
        from verity.core.mass_functions import spectral_decomp_mass

        m = spectral_decomp_mass(bandwidth_hz=35.0, dominant_freq_hz=30.0)
        assert abs(m.m_h - 0.60) < 0.01
        assert m.m_not_h < 0.10

    def test_good_bandwidth(self):
        """bandwidth=20 Hz → m(H) ≈ 0.45."""
        from verity.core.mass_functions import spectral_decomp_mass

        m = spectral_decomp_mass(bandwidth_hz=20.0, dominant_freq_hz=25.0)
        assert abs(m.m_h - 0.45) < 0.01

    def test_fair_bandwidth(self):
        """bandwidth=10 Hz → m(H) ≈ 0.30."""
        from verity.core.mass_functions import spectral_decomp_mass

        m = spectral_decomp_mass(bandwidth_hz=10.0, dominant_freq_hz=20.0)
        assert abs(m.m_h - 0.30) < 0.01

    def test_poor_bandwidth(self):
        """bandwidth=5 Hz → m(H) ≈ 0.15."""
        from verity.core.mass_functions import spectral_decomp_mass

        m = spectral_decomp_mass(bandwidth_hz=5.0, dominant_freq_hz=10.0)
        assert abs(m.m_h - 0.15) < 0.01
        assert m.m_not_h > 0.25

    def test_mass_sums_to_one(self):
        """m(H) + m(¬H) + m(Θ) = 1.0 for any input."""
        from verity.core.mass_functions import spectral_decomp_mass

        for bw in [5, 10, 20, 35]:
            m = spectral_decomp_mass(bandwidth_hz=float(bw), dominant_freq_hz=25.0)
            assert abs(m.m_h + m.m_not_h + m.m_theta - 1.0) < 1e-9


class TestSpectralDecompInterceptorRouting:
    """compute_spectral_decomp tool result → interceptor → mass → non-passthrough belief."""

    def test_spectral_decomp_routes_to_correct_template(self):
        """Tool result routes to spectral_decomposition template."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"spectral_bandwidth_hz": 30.0, "dominant_frequency_hz": 25.0}
        ai = ci.on_tool_call("compute_spectral_decomp", {"survey_id": "test"}, result, "sess-1")
        assert ai.template_id == "spectral_decomposition"

    def test_spectral_decomp_excellent_mass(self):
        """Excellent bandwidth → high belief."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"spectral_bandwidth_hz": 35.0, "dominant_frequency_hz": 30.0}
        ai = ci.on_tool_call("compute_spectral_decomp", {"survey_id": "test"}, result, "sess-1")
        assert ai.mass.m_h > 0.50

    def test_spectral_decomp_diagnostics_populated(self):
        """Diagnostics should show bandwidth inputs."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"spectral_bandwidth_hz": 20.0, "dominant_frequency_hz": 25.0}
        ai = ci.on_tool_call("compute_spectral_decomp", {"survey_id": "test"}, result, "sess-1")
        diag = ai.parameters.get("_diagnostics", {})
        assert diag.get("inputs", {}).get("spectral_bandwidth_hz") is not None
