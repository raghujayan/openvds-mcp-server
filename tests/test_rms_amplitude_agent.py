"""Tests for RMSAmplitudeAgent — Phase 4B.

TDD RED phase: tests define the contract for rms_amplitude_agent.py.

The agent computes RMS amplitude in a time window:
  - rms_mean: mean RMS across all traces
  - rms_std: standard deviation of per-trace RMS
  - anomalous_trace_ratio: fraction of traces > 2σ from mean RMS
  - dynamic_range_db: 20*log10(max_rms / min_rms)

Pure-computation tests require numpy.
Interceptor tests are pure-Python and always runnable.
"""

import pytest

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


@pytest.mark.skipif(not HAS_NUMPY, reason="numpy not available")
class TestRMSAmplitudePureComputation:
    """Test compute_rms_from_data() — pure numpy, no VDS."""

    def test_constant_amplitude_uniform_rms(self):
        """Constant amplitude traces → all RMS equal, std ≈ 0."""
        from src.compute_agents.rms_amplitude_agent import RMSAmplitudeAgent

        agent = RMSAmplitudeAgent()
        # 10 traces, 100 samples each, all amplitude = 50
        data = np.full((10, 100), 50.0, dtype=np.float32)

        result = agent.compute_rms_from_data(data, sample_rate_ms=4.0)

        assert "rms_mean" in result
        assert abs(result["rms_mean"] - 50.0) < 1.0
        assert result["rms_std"] < 1.0
        assert result["anomalous_trace_ratio"] == 0.0

    def test_one_anomalous_trace(self):
        """One trace 10x louder → anomalous_trace_ratio > 0."""
        from src.compute_agents.rms_amplitude_agent import RMSAmplitudeAgent

        agent = RMSAmplitudeAgent()
        rng = np.random.default_rng(42)
        data = rng.normal(0, 10, (20, 100)).astype(np.float32)
        # Make one trace very loud
        data[5, :] = rng.normal(0, 200, 100).astype(np.float32)

        result = agent.compute_rms_from_data(data, sample_rate_ms=4.0)

        assert result["anomalous_trace_ratio"] > 0.0
        assert result["rms_std"] > 0.0

    def test_dynamic_range_computed(self):
        """Traces with varying amplitude → dynamic_range_db > 0."""
        from src.compute_agents.rms_amplitude_agent import RMSAmplitudeAgent

        agent = RMSAmplitudeAgent()
        rng = np.random.default_rng(42)
        # 5 quiet traces + 5 loud traces
        quiet = rng.normal(0, 1, (5, 100)).astype(np.float32)
        loud = rng.normal(0, 100, (5, 100)).astype(np.float32)
        data = np.vstack([quiet, loud])

        result = agent.compute_rms_from_data(data, sample_rate_ms=4.0)

        assert "dynamic_range_db" in result
        assert result["dynamic_range_db"] > 20.0

    def test_all_nan_returns_graceful_fallback(self):
        """All-NaN input → fallback values, no crash."""
        from src.compute_agents.rms_amplitude_agent import RMSAmplitudeAgent

        agent = RMSAmplitudeAgent()
        data = np.full((5, 100), np.nan, dtype=np.float32)

        result = agent.compute_rms_from_data(data, sample_rate_ms=4.0)

        assert result["rms_mean"] == 0.0
        assert result["anomalous_trace_ratio"] == 0.0

    def test_result_contains_expected_keys(self):
        """Output dict has all required keys for VERITY integration."""
        from src.compute_agents.rms_amplitude_agent import RMSAmplitudeAgent

        agent = RMSAmplitudeAgent()
        rng = np.random.default_rng(42)
        data = rng.normal(0, 50, (10, 100)).astype(np.float32)

        result = agent.compute_rms_from_data(data, sample_rate_ms=4.0)

        assert "rms_mean" in result
        assert "rms_std" in result
        assert "rms_min" in result
        assert "rms_max" in result
        assert "anomalous_trace_ratio" in result
        assert "dynamic_range_db" in result
        assert "execution_time_ms" in result

    def test_single_trace(self):
        """Single trace input → still works, no division by zero."""
        from src.compute_agents.rms_amplitude_agent import RMSAmplitudeAgent

        agent = RMSAmplitudeAgent()
        data = np.sin(np.linspace(0, 4 * np.pi, 100)).astype(np.float32).reshape(1, -1)

        result = agent.compute_rms_from_data(data, sample_rate_ms=4.0)

        assert result["rms_mean"] > 0.0
        assert np.isfinite(result["rms_mean"])


class TestRMSAmplitudeMassFunction:
    """Test rms_amplitude_mass() — pure Python."""

    def test_strong_dynamic_range_with_anomalies(self):
        """High dynamic range + anomalies → m(H) ≈ 0.55."""
        from verity.core.mass_functions import rms_amplitude_mass

        m = rms_amplitude_mass(rms_dynamic_range_db=30.0, anomalous_trace_ratio=0.15)
        assert abs(m.m_h - 0.55) < 0.01
        assert m.m_not_h < 0.10

    def test_moderate_dynamic_range(self):
        """Moderate dynamic range → moderate belief."""
        from verity.core.mass_functions import rms_amplitude_mass

        m = rms_amplitude_mass(rms_dynamic_range_db=20.0, anomalous_trace_ratio=0.05)
        assert 0.20 < m.m_h < 0.45
        assert m.m_not_h < 0.20

    def test_weak_dynamic_range(self):
        """Weak dynamic range, no anomalies → low belief."""
        from verity.core.mass_functions import rms_amplitude_mass

        m = rms_amplitude_mass(rms_dynamic_range_db=10.0, anomalous_trace_ratio=0.0)
        assert m.m_h < 0.25
        assert m.m_not_h > 0.10

    def test_mass_sums_to_one(self):
        """m(H) + m(¬H) + m(Θ) = 1.0 for any input."""
        from verity.core.mass_functions import rms_amplitude_mass

        for dr, ar in [(30, 0.15), (20, 0.05), (10, 0.0), (5, 0.0)]:
            m = rms_amplitude_mass(rms_dynamic_range_db=float(dr), anomalous_trace_ratio=float(ar))
            assert abs(m.m_h + m.m_not_h + m.m_theta - 1.0) < 1e-9


class TestRMSAmplitudeInterceptorRouting:
    """compute_rms_amplitude tool result → interceptor → mass → non-passthrough belief."""

    def test_rms_routes_to_correct_template(self):
        """Tool result routes to rms_amplitude template."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"rms_dynamic_range_db": 25.0, "anomalous_trace_ratio": 0.1}
        ai = ci.on_tool_call("compute_rms_amplitude", {"survey_id": "test"}, result, "sess-1")
        assert ai.template_id == "rms_amplitude"

    def test_rms_strong_mass(self):
        """Strong RMS signal → high belief."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"rms_dynamic_range_db": 30.0, "anomalous_trace_ratio": 0.15}
        ai = ci.on_tool_call("compute_rms_amplitude", {"survey_id": "test"}, result, "sess-1")
        assert ai.mass.m_h > 0.45

    def test_rms_diagnostics_populated(self):
        """Diagnostics should show rms inputs."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"rms_dynamic_range_db": 20.0, "anomalous_trace_ratio": 0.05}
        ai = ci.on_tool_call("compute_rms_amplitude", {"survey_id": "test"}, result, "sess-1")
        diag = ai.parameters.get("_diagnostics", {})
        assert diag.get("inputs", {}).get("rms_dynamic_range_db") is not None
