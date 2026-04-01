"""
Seismic-to-Well Correlation — Unit Tests (RED phase)

Tests per SEISMIC_WELL_CORRELATION_SDD.md.
"""

import pytest
import numpy as np
import sys
import os

# Add src to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'src'))


class TestCorrelationComputation:
    """R1: compute_trace_log_correlation returns correct structure."""

    def test_returns_required_fields(self):
        from seismic_viz import compute_trace_log_correlation

        trace = np.sin(np.linspace(0, 10 * np.pi, 500))
        trace_twt = np.linspace(0, 2000, 500)
        log_twt = np.linspace(200, 1800, 300)
        log_vals = np.sin(np.linspace(0, 8 * np.pi, 300))

        result = compute_trace_log_correlation(
            trace, trace_twt, log_twt.tolist(), log_vals.tolist(), "GR"
        )
        assert "correlation_coefficient" in result
        assert "p_value" in result
        assert "n_samples" in result
        assert "twt_window" in result
        assert "method" in result
        assert "curve_name" in result
        assert "interpretation" in result

    def test_correlation_in_valid_range(self):
        from seismic_viz import compute_trace_log_correlation

        trace = np.random.randn(500)
        trace_twt = np.linspace(0, 2000, 500)
        log_twt = np.linspace(100, 1900, 200)
        log_vals = np.random.randn(200)

        result = compute_trace_log_correlation(
            trace, trace_twt, log_twt.tolist(), log_vals.tolist(), "GR"
        )
        assert -1.0 <= result["correlation_coefficient"] <= 1.0

    def test_perfect_positive_correlation(self):
        from seismic_viz import compute_trace_log_correlation

        twt = np.linspace(0, 1000, 250)
        signal = np.sin(np.linspace(0, 6 * np.pi, 250))

        result = compute_trace_log_correlation(
            signal, twt, twt.tolist(), signal.tolist(), "GR"
        )
        assert result["correlation_coefficient"] > 0.95

    def test_anticorrelated_signals(self):
        from seismic_viz import compute_trace_log_correlation

        twt = np.linspace(0, 1000, 250)
        signal = np.sin(np.linspace(0, 6 * np.pi, 250))

        result = compute_trace_log_correlation(
            signal, twt, twt.tolist(), (-signal).tolist(), "GR"
        )
        assert result["correlation_coefficient"] < -0.95


class TestMethodSelection:
    """R2: Method depends on curve type."""

    def test_gr_uses_direct_method(self):
        from seismic_viz import compute_trace_log_correlation

        twt = np.linspace(0, 1000, 100)
        vals = np.random.randn(100)

        result = compute_trace_log_correlation(vals, twt, twt.tolist(), vals.tolist(), "GR")
        assert result["method"] == "direct"

    def test_dt_uses_reflection_coefficient_method(self):
        from seismic_viz import compute_trace_log_correlation

        twt = np.linspace(0, 1000, 100)
        # DT values in us/ft (realistic range 40-140)
        dt_vals = 80 + 20 * np.sin(np.linspace(0, 4 * np.pi, 100))

        result = compute_trace_log_correlation(
            np.random.randn(100), twt, twt.tolist(), dt_vals.tolist(), "DT"
        )
        assert result["method"] == "reflection_coefficient"

    def test_rhob_uses_direct_method(self):
        from seismic_viz import compute_trace_log_correlation

        twt = np.linspace(0, 1000, 100)
        vals = np.random.randn(100)

        result = compute_trace_log_correlation(vals, twt, twt.tolist(), vals.tolist(), "RHOB")
        assert result["method"] == "direct"


class TestResampling:
    """R3: Log resampled to seismic grid, no hardcoded intervals."""

    def test_handles_different_sample_grids(self):
        from seismic_viz import compute_trace_log_correlation

        # Seismic: 4ms interval, 0-2000ms
        trace_twt = np.arange(0, 2000, 4, dtype=float)
        trace = np.sin(np.linspace(0, 10 * np.pi, len(trace_twt)))
        # Log: irregular, 200-1500ms
        log_twt = [200, 250, 310, 400, 500, 700, 900, 1100, 1300, 1500]
        log_vals = [50, 60, 45, 80, 70, 55, 90, 65, 75, 60]

        result = compute_trace_log_correlation(
            trace, trace_twt, log_twt, log_vals, "GR"
        )
        assert result["n_samples"] > 0
        assert result["twt_window"][0] >= 200
        assert result["twt_window"][1] <= 1500

    def test_no_overlap_returns_zero_samples(self):
        from seismic_viz import compute_trace_log_correlation

        trace_twt = np.linspace(0, 100, 50)
        trace = np.random.randn(50)
        log_twt = [500, 600, 700]
        log_vals = [1.0, 2.0, 3.0]

        result = compute_trace_log_correlation(
            trace, trace_twt, log_twt, log_vals, "GR"
        )
        assert result["n_samples"] == 0
        assert result["correlation_coefficient"] is None


class TestInterpretation:
    """R6: Human-readable interpretation."""

    def test_strong_correlation_label(self):
        from seismic_viz import compute_trace_log_correlation

        twt = np.linspace(0, 1000, 200)
        signal = np.sin(np.linspace(0, 6 * np.pi, 200))

        result = compute_trace_log_correlation(
            signal, twt, twt.tolist(), signal.tolist(), "GR"
        )
        assert "strong" in result["interpretation"]

    def test_negligible_correlation_label(self):
        from seismic_viz import compute_trace_log_correlation

        np.random.seed(42)
        twt = np.linspace(0, 1000, 500)
        # Uncorrelated signals
        trace = np.random.randn(500)
        log_vals = np.random.randn(500)

        result = compute_trace_log_correlation(
            trace, twt, twt.tolist(), log_vals.tolist(), "GR"
        )
        assert result["interpretation"] in ("negligible positive", "negligible negative")


class TestEdgeCases:
    """Defensive handling."""

    def test_empty_log_returns_gracefully(self):
        from seismic_viz import compute_trace_log_correlation

        trace = np.random.randn(100)
        trace_twt = np.linspace(0, 1000, 100)

        result = compute_trace_log_correlation(
            trace, trace_twt, [], [], "GR"
        )
        assert result["n_samples"] == 0
        assert result["correlation_coefficient"] is None

    def test_single_log_point(self):
        from seismic_viz import compute_trace_log_correlation

        trace = np.random.randn(100)
        trace_twt = np.linspace(0, 1000, 100)

        result = compute_trace_log_correlation(
            trace, trace_twt, [500.0], [50.0], "GR"
        )
        # Can't compute correlation from 1 point
        assert result["n_samples"] <= 1

    def test_handles_nan_in_log(self):
        from seismic_viz import compute_trace_log_correlation

        twt = np.linspace(0, 1000, 100)
        trace = np.sin(np.linspace(0, 4 * np.pi, 100))
        log_vals = np.sin(np.linspace(0, 4 * np.pi, 100)).tolist()
        log_vals[10] = float('nan')
        log_vals[20] = None

        result = compute_trace_log_correlation(
            trace, twt, twt.tolist(), log_vals, "GR"
        )
        # Should still compute, just with fewer samples
        assert result["n_samples"] > 0
