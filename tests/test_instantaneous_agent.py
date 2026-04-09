"""Tests for InstantaneousAgent — Phase 4C.

TDD RED phase: tests define the contract for instantaneous_agent.py.

The agent computes instantaneous attributes via Hilbert transform:
  - envelope (instantaneous amplitude): |analytic signal|
  - instantaneous phase: angle(analytic signal)
  - instantaneous frequency: d(phase)/dt / (2π·dt)

Returns summary statistics for VERITY mass function integration:
  - envelope_mean, envelope_std
  - phase_stability: fraction of traces with smooth phase transitions
  - frequency_mean_hz, frequency_std_hz, frequency_bandwidth_hz

Pure-computation tests require numpy + scipy.
Interceptor tests are pure-Python and always runnable.
"""

import pytest

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


@pytest.mark.skipif(not HAS_NUMPY, reason="numpy not available")
class TestInstantaneousPureComputation:
    """Test compute_instantaneous_from_data() — pure numpy/scipy, no VDS."""

    def test_sine_wave_envelope(self):
        """Pure sine wave → envelope ≈ constant (amplitude of sine)."""
        from src.compute_agents.instantaneous_agent import InstantaneousAgent

        agent = InstantaneousAgent()
        sample_rate_ms = 4.0
        num_samples = 256
        t = np.arange(num_samples) * sample_rate_ms / 1000.0
        amplitude = 50.0
        data = (amplitude * np.sin(2 * np.pi * 25 * t)).astype(np.float32).reshape(1, -1)

        result = agent.compute_instantaneous_from_data(data, sample_rate_ms)

        assert "envelope_mean" in result
        # Envelope of a pure sine should be close to the amplitude
        # Allow 20% tolerance for edge effects
        assert abs(result["envelope_mean"] - amplitude) < amplitude * 0.2

    def test_known_frequency_detected(self):
        """30 Hz sine → frequency_mean ≈ 30 Hz."""
        from src.compute_agents.instantaneous_agent import InstantaneousAgent

        agent = InstantaneousAgent()
        sample_rate_ms = 4.0
        num_samples = 256
        t = np.arange(num_samples) * sample_rate_ms / 1000.0
        data = np.sin(2 * np.pi * 30 * t).astype(np.float32).reshape(1, -1)

        result = agent.compute_instantaneous_from_data(data, sample_rate_ms)

        assert "frequency_mean_hz" in result
        assert abs(result["frequency_mean_hz"] - 30.0) < 5.0

    def test_stable_phase_for_clean_signal(self):
        """Clean sine → high phase_stability (> 0.8)."""
        from src.compute_agents.instantaneous_agent import InstantaneousAgent

        agent = InstantaneousAgent()
        sample_rate_ms = 4.0
        num_samples = 256
        t = np.arange(num_samples) * sample_rate_ms / 1000.0
        data = np.sin(2 * np.pi * 25 * t).astype(np.float32).reshape(1, -1)

        result = agent.compute_instantaneous_from_data(data, sample_rate_ms)

        assert "phase_stability" in result
        assert result["phase_stability"] > 0.8

    def test_noisy_signal_lower_phase_stability(self):
        """Noisy signal → lower phase_stability than clean signal."""
        from src.compute_agents.instantaneous_agent import InstantaneousAgent

        agent = InstantaneousAgent()
        sample_rate_ms = 4.0
        num_samples = 256
        rng = np.random.default_rng(42)
        # Pure noise — no coherent phase
        data = rng.normal(0, 50, (5, num_samples)).astype(np.float32)

        result = agent.compute_instantaneous_from_data(data, sample_rate_ms)

        # Noise should have lower phase stability than a clean sine
        assert result["phase_stability"] < 0.9

    def test_frequency_bandwidth(self):
        """Multi-frequency signal → frequency_bandwidth > 0."""
        from src.compute_agents.instantaneous_agent import InstantaneousAgent

        agent = InstantaneousAgent()
        sample_rate_ms = 4.0
        num_samples = 256
        t = np.arange(num_samples) * sample_rate_ms / 1000.0
        signal = (np.sin(2 * np.pi * 15 * t) + np.sin(2 * np.pi * 45 * t))
        data = signal.astype(np.float32).reshape(1, -1)

        result = agent.compute_instantaneous_from_data(data, sample_rate_ms)

        assert "frequency_bandwidth_hz" in result
        assert result["frequency_bandwidth_hz"] > 0.0

    def test_all_nan_returns_graceful_fallback(self):
        """All-NaN input → fallback values, no crash."""
        from src.compute_agents.instantaneous_agent import InstantaneousAgent

        agent = InstantaneousAgent()
        data = np.full((1, 128), np.nan, dtype=np.float32)

        result = agent.compute_instantaneous_from_data(data, sample_rate_ms=4.0)

        assert result["envelope_mean"] == 0.0
        assert result["phase_stability"] == 0.0
        assert result["frequency_mean_hz"] == 0.0

    def test_result_contains_expected_keys(self):
        """Output dict has all required keys for VERITY integration."""
        from src.compute_agents.instantaneous_agent import InstantaneousAgent

        agent = InstantaneousAgent()
        rng = np.random.default_rng(42)
        data = rng.normal(0, 50, (3, 128)).astype(np.float32)

        result = agent.compute_instantaneous_from_data(data, sample_rate_ms=4.0)

        assert "envelope_mean" in result
        assert "envelope_std" in result
        assert "phase_stability" in result
        assert "frequency_mean_hz" in result
        assert "frequency_std_hz" in result
        assert "frequency_bandwidth_hz" in result
        assert "execution_time_ms" in result


class TestInstantaneousMassFunction:
    """Test instantaneous_attributes_mass() — pure Python."""

    def test_high_stability_wide_bandwidth(self):
        """High phase stability + wide bandwidth → m(H) ≈ 0.55."""
        from verity.core.mass_functions import instantaneous_attributes_mass

        m = instantaneous_attributes_mass(phase_stability=0.9, frequency_bandwidth_hz=30.0)
        assert abs(m.m_h - 0.55) < 0.01
        assert m.m_not_h < 0.10

    def test_moderate_stability(self):
        """Moderate phase stability → m(H) ≈ 0.35."""
        from verity.core.mass_functions import instantaneous_attributes_mass

        m = instantaneous_attributes_mass(phase_stability=0.6, frequency_bandwidth_hz=15.0)
        assert abs(m.m_h - 0.35) < 0.01

    def test_poor_stability(self):
        """Poor phase stability → m(H) ≈ 0.15."""
        from verity.core.mass_functions import instantaneous_attributes_mass

        m = instantaneous_attributes_mass(phase_stability=0.3, frequency_bandwidth_hz=10.0)
        assert abs(m.m_h - 0.15) < 0.01
        assert m.m_not_h > 0.25

    def test_mass_sums_to_one(self):
        """m(H) + m(¬H) + m(Θ) = 1.0 for any input."""
        from verity.core.mass_functions import instantaneous_attributes_mass

        for ps, bw in [(0.9, 30), (0.6, 15), (0.3, 10), (0.1, 5)]:
            m = instantaneous_attributes_mass(phase_stability=ps, frequency_bandwidth_hz=float(bw))
            assert abs(m.m_h + m.m_not_h + m.m_theta - 1.0) < 1e-9


class TestInstantaneousInterceptorRouting:
    """compute_instantaneous_attributes tool result → interceptor → mass."""

    def test_routes_to_correct_template(self):
        """Tool result routes to instantaneous_attributes template."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"phase_stability": 0.85, "frequency_bandwidth_hz": 25.0}
        ai = ci.on_tool_call("compute_instantaneous_attributes", {"survey_id": "test"}, result, "sess-1")
        assert ai.template_id == "instantaneous_attributes"

    def test_high_stability_mass(self):
        """High stability + bandwidth → high belief."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"phase_stability": 0.9, "frequency_bandwidth_hz": 30.0}
        ai = ci.on_tool_call("compute_instantaneous_attributes", {"survey_id": "test"}, result, "sess-1")
        assert ai.mass.m_h > 0.45

    def test_diagnostics_populated(self):
        """Diagnostics should show phase_stability inputs."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"phase_stability": 0.7, "frequency_bandwidth_hz": 20.0}
        ai = ci.on_tool_call("compute_instantaneous_attributes", {"survey_id": "test"}, result, "sess-1")
        diag = ai.parameters.get("_diagnostics", {})
        assert diag.get("inputs", {}).get("phase_stability") is not None
