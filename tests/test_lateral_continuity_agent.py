"""Tests for LateralContinuityAgent — Phase 1C.

TDD RED phase: tests define the contract for lateral_continuity_agent.py.

The agent computes trace-to-trace normalized cross-correlation along
a line (inline or crossline direction) to measure reflector tracking.

Different from coherence: coherence detects discontinuities (faults),
lateral continuity measures how well a reflector tracks across the survey.

Output: continuity_ratio, amplitude_correlation → feeds into
VERITY's lateral_continuity_mass().
"""

import pytest

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


@pytest.mark.skipif(not HAS_NUMPY, reason="numpy not available")
class TestLateralContinuityPureComputation:
    """Test compute_continuity_from_traces() — pure numpy, no VDS."""

    def test_identical_traces_perfect_continuity(self):
        """All traces identical → continuity_ratio=1.0, amplitude_correlation~1.0."""
        from src.compute_agents.lateral_continuity_agent import LateralContinuityAgent

        agent = LateralContinuityAgent()
        # 10 identical traces, 100 samples each
        base_trace = np.sin(np.linspace(0, 4 * np.pi, 100)).astype(np.float32)
        traces = np.tile(base_trace, (10, 1))  # (10, 100)

        result = agent.compute_continuity_from_traces(traces)

        assert "continuity_ratio" in result
        assert "amplitude_correlation" in result
        assert result["continuity_ratio"] >= 0.95
        assert result["amplitude_correlation"] >= 0.95

    def test_random_traces_low_continuity(self):
        """Random uncorrelated traces → low continuity."""
        from src.compute_agents.lateral_continuity_agent import LateralContinuityAgent

        agent = LateralContinuityAgent()
        rng = np.random.default_rng(42)
        traces = rng.normal(0, 1, (20, 100)).astype(np.float32)

        result = agent.compute_continuity_from_traces(traces)

        assert result["continuity_ratio"] < 0.5
        assert result["amplitude_correlation"] < 0.5

    def test_gradually_shifting_traces(self):
        """Traces that gradually shift phase → moderate continuity."""
        from src.compute_agents.lateral_continuity_agent import LateralContinuityAgent

        agent = LateralContinuityAgent()
        traces = np.zeros((10, 100), dtype=np.float32)
        for i in range(10):
            phase_shift = i * 0.3  # gradual phase shift
            traces[i] = np.sin(np.linspace(phase_shift, phase_shift + 4 * np.pi, 100))

        result = agent.compute_continuity_from_traces(traces)

        # Should be moderate — adjacent traces are similar but not identical
        assert 0.3 < result["continuity_ratio"] < 1.0
        assert 0.3 < result["amplitude_correlation"] < 1.0

    def test_nan_traces_handled(self):
        """NaN values in traces should be handled gracefully."""
        from src.compute_agents.lateral_continuity_agent import LateralContinuityAgent

        agent = LateralContinuityAgent()
        rng = np.random.default_rng(42)
        traces = rng.normal(0, 1, (10, 100)).astype(np.float32)
        traces[3, :] = np.nan  # one dead trace
        traces[7, 20:40] = np.nan  # partial dead trace

        result = agent.compute_continuity_from_traces(traces)
        assert np.isfinite(result["continuity_ratio"])
        assert np.isfinite(result["amplitude_correlation"])

    def test_two_traces_minimum(self):
        """At least 2 traces required — should work for exactly 2."""
        from src.compute_agents.lateral_continuity_agent import LateralContinuityAgent

        agent = LateralContinuityAgent()
        base = np.sin(np.linspace(0, 4 * np.pi, 100)).astype(np.float32)
        traces = np.stack([base, base * 0.9])  # (2, 100) — slightly different amplitude

        result = agent.compute_continuity_from_traces(traces)
        assert result["continuity_ratio"] >= 0.0
        assert result["amplitude_correlation"] >= 0.0

    def test_single_trace_returns_degenerate(self):
        """Single trace → cannot compute continuity."""
        from src.compute_agents.lateral_continuity_agent import LateralContinuityAgent

        agent = LateralContinuityAgent()
        traces = np.sin(np.linspace(0, 4 * np.pi, 100)).astype(np.float32).reshape(1, -1)

        result = agent.compute_continuity_from_traces(traces)
        assert result["continuity_ratio"] == 0.0
        assert result["amplitude_correlation"] == 0.0

    def test_result_contains_expected_keys(self):
        """Output dict has all required keys for VERITY integration."""
        from src.compute_agents.lateral_continuity_agent import LateralContinuityAgent

        agent = LateralContinuityAgent()
        rng = np.random.default_rng(42)
        traces = rng.normal(0, 1, (10, 100)).astype(np.float32)

        result = agent.compute_continuity_from_traces(traces)

        assert "continuity_ratio" in result
        assert "amplitude_correlation" in result
        assert "num_trace_pairs" in result
        assert "num_above_threshold" in result

    def test_custom_correlation_threshold(self):
        """Higher threshold → fewer pairs above threshold → lower continuity_ratio."""
        from src.compute_agents.lateral_continuity_agent import LateralContinuityAgent

        agent = LateralContinuityAgent()
        # Traces with moderate correlation
        base = np.sin(np.linspace(0, 4 * np.pi, 100)).astype(np.float32)
        rng = np.random.default_rng(42)
        traces = np.stack([base + rng.normal(0, 0.3, 100).astype(np.float32) for _ in range(10)])

        result_low = agent.compute_continuity_from_traces(traces, correlation_threshold=0.3)
        result_high = agent.compute_continuity_from_traces(traces, correlation_threshold=0.9)

        assert result_low["continuity_ratio"] >= result_high["continuity_ratio"]


class TestLateralContinuityInterceptorRouting:
    """compute_lateral_continuity → interceptor → lateral_continuity_mass."""

    def test_strong_continuity(self):
        """continuity_ratio=0.9, amplitude_correlation=0.8 → m(H)=0.55."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"continuity_ratio": 0.9, "amplitude_correlation": 0.8}
        ai = ci.on_tool_call("compute_lateral_continuity", {}, result, "sess-1")
        assert ai.template_id == "spatial_analysis"
        assert abs(ai.mass.m_h - 0.55) < 0.01

    def test_moderate_continuity(self):
        """continuity_ratio=0.5, amplitude_correlation=0.45 → m(H)=0.35."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"continuity_ratio": 0.5, "amplitude_correlation": 0.45}
        ai = ci.on_tool_call("compute_lateral_continuity", {}, result, "sess-1")
        assert abs(ai.mass.m_h - 0.35) < 0.01

    def test_poor_continuity(self):
        """continuity_ratio=0.2, amplitude_correlation=0.3 → m(H)=0.15."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"continuity_ratio": 0.2, "amplitude_correlation": 0.3}
        ai = ci.on_tool_call("compute_lateral_continuity", {}, result, "sess-1")
        assert abs(ai.mass.m_h - 0.15) < 0.01

    def test_diagnostics_populated(self):
        """Diagnostics should appear for spatial_analysis template."""
        from verity.integration.chat_interceptor import ChatInterceptor

        ci = ChatInterceptor()
        result = {"continuity_ratio": 0.8, "amplitude_correlation": 0.75}
        ai = ci.on_tool_call("compute_lateral_continuity", {}, result, "sess-1")
        assert ai.mass.m_h > 0.0
        assert ai.mass.m_theta < 1.0
