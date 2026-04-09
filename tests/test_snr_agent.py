"""Tests for SNRComputeAgent — Phase 1B.

TDD RED phase: tests define the contract for snr_agent.py.

The agent computes signal-to-noise ratio from seismic data:
  SNR_dB = 20 * log10(RMS_signal / RMS_noise)

Pure-computation tests require numpy (run in Docker or with numpy installed).
Interceptor tests are pure-Python and always runnable.
"""

import pytest

# Guard numpy-dependent tests
try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


@pytest.mark.skipif(not HAS_NUMPY, reason="numpy not available")
class TestSNRPureComputation:
    """Test compute_snr_from_data() — pure numpy, no VDS."""

    def test_perfect_signal_high_snr(self):
        """Strong sinusoid + weak noise → high SNR (>20 dB)."""
        from src.compute_agents.snr_agent import SNRComputeAgent

        agent = SNRComputeAgent()
        rng = np.random.default_rng(42)

        signal = np.sin(np.linspace(0, 4 * np.pi, 200)).astype(np.float32) * 100
        noise = rng.normal(0, 1, 200).astype(np.float32)

        result = agent.compute_snr_from_data(signal, noise)

        assert "snr_db" in result
        assert result["snr_db"] > 20.0
        assert "signal_rms" in result
        assert "noise_rms" in result
        assert result["signal_rms"] > result["noise_rms"]

    def test_equal_signal_noise_zero_snr(self):
        """Same RMS for signal and noise → SNR ≈ 0 dB."""
        from src.compute_agents.snr_agent import SNRComputeAgent

        agent = SNRComputeAgent()
        rng = np.random.default_rng(42)

        data = rng.normal(0, 50, 1000).astype(np.float32)
        signal = data[:500]
        noise = data[500:]

        result = agent.compute_snr_from_data(signal, noise)
        assert abs(result["snr_db"]) < 3.0

    def test_weak_signal_negative_snr(self):
        """Weak signal + strong noise → negative SNR."""
        from src.compute_agents.snr_agent import SNRComputeAgent

        agent = SNRComputeAgent()
        rng = np.random.default_rng(42)

        signal = rng.normal(0, 1, 200).astype(np.float32)
        noise = rng.normal(0, 100, 200).astype(np.float32)

        result = agent.compute_snr_from_data(signal, noise)
        assert result["snr_db"] < 0.0

    def test_zero_noise_returns_capped_snr(self):
        """Zero noise → capped SNR (not infinity)."""
        from src.compute_agents.snr_agent import SNRComputeAgent

        agent = SNRComputeAgent()
        signal = np.ones(100, dtype=np.float32) * 50
        noise = np.zeros(100, dtype=np.float32)

        result = agent.compute_snr_from_data(signal, noise)
        assert result["snr_db"] > 40
        assert np.isfinite(result["snr_db"])

    def test_zero_signal_returns_very_low_snr(self):
        """Zero signal → very low SNR."""
        from src.compute_agents.snr_agent import SNRComputeAgent

        agent = SNRComputeAgent()
        signal = np.zeros(100, dtype=np.float32)
        noise = np.ones(100, dtype=np.float32) * 50

        result = agent.compute_snr_from_data(signal, noise)
        assert result["snr_db"] < -20

    def test_nan_values_handled(self):
        """NaN values in input should be filtered, not crash."""
        from src.compute_agents.snr_agent import SNRComputeAgent

        agent = SNRComputeAgent()
        signal = np.array([1, 2, np.nan, 4, 5, np.nan, 7, 8, 9, 10], dtype=np.float32)
        noise = np.array([0.1, 0.2, 0.1, np.nan, 0.2, 0.1, 0.2, 0.1, 0.2, 0.1], dtype=np.float32)

        result = agent.compute_snr_from_data(signal, noise)
        assert np.isfinite(result["snr_db"])

    def test_result_contains_expected_keys(self):
        """Output dict has all required keys for VERITY integration."""
        from src.compute_agents.snr_agent import SNRComputeAgent

        agent = SNRComputeAgent()
        rng = np.random.default_rng(42)
        signal = rng.normal(0, 50, 200).astype(np.float32)
        noise = rng.normal(0, 10, 200).astype(np.float32)

        result = agent.compute_snr_from_data(signal, noise)

        assert "snr_db" in result
        assert "signal_rms" in result
        assert "noise_rms" in result
        assert "signal_sample_count" in result
        assert "noise_sample_count" in result


class TestSNRInterceptorRouting:
    """compute_snr tool result → interceptor → snr_mass → non-passthrough belief."""

    def test_snr_excellent(self):
        """snr_db=22 → excellent → m(H)=0.70."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"snr_db": 22.0}
        ai = ci.on_tool_call("compute_snr", {}, result, "sess-1")
        assert ai.template_id == "snr_computation"
        assert abs(ai.mass.m_h - 0.70) < 0.01

    def test_snr_marginal(self):
        """snr_db=7 → marginal → m(H)=0.35."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"snr_db": 7.0}
        ai = ci.on_tool_call("compute_snr", {}, result, "sess-1")
        assert abs(ai.mass.m_h - 0.35) < 0.01

    def test_snr_poor(self):
        """snr_db=3 → poor → m(H)=0.15."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"snr_db": 3.0}
        ai = ci.on_tool_call("compute_snr", {}, result, "sess-1")
        assert abs(ai.mass.m_h - 0.15) < 0.01

    def test_snr_diagnostics_populated(self):
        """Diagnostics should show snr_db inputs."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"snr_db": 18.0}
        ai = ci.on_tool_call("compute_snr", {}, result, "sess-1")
        diag = ai.parameters.get("_diagnostics", {})
        assert diag.get("inputs", {}).get("snr_db") is not None
