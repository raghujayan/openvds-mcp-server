"""
Tests for CoherenceComputeAgent — zone-based seismic coherence computation.

Tests the pure-array method (compute_coherence_from_volume) to validate
the algorithm without VDS dependency. The VDS integration is tested
separately via MCP tool integration tests.
"""

import numpy as np
import pytest


class TestCoherenceFromVolume:
    """Test compute_coherence_from_volume with synthetic 3D arrays."""

    def _make_agent(self):
        from src.compute_agents.coherence_agent import CoherenceComputeAgent
        return CoherenceComputeAgent(vds_client=None)

    # --- Test 1: Identical traces everywhere → high coherence, low drop ---

    def test_identical_volume(self):
        """Uniform repeating waveform across all inlines/crosslines → coherence ≈ 1.0."""
        agent = self._make_agent()

        # 10 inlines × 20 crosslines × 200 samples
        # Same waveform repeated at every position
        waveform = np.sin(np.linspace(0, 4 * np.pi, 200)).astype(np.float32)
        volume = np.tile(waveform, (10, 20, 1))

        result = agent.compute_coherence_from_volume(volume, window_size=21)

        assert result["coherence_drop"] < 0.1, (
            f"Identical traces should have coherence_drop ≈ 0, got {result['coherence_drop']}"
        )
        assert result["trace_count"] == 0, (
            "No traces should be below coherence threshold in a uniform volume"
        )

    # --- Test 2: Inline-direction fault ---

    def test_inline_direction_fault(self):
        """Discontinuity between inline 4 and 5 (different waveform) → detected in inline-direction map."""
        agent = self._make_agent()

        # 10 inlines × 20 crosslines × 200 samples
        waveform_a = np.sin(np.linspace(0, 4 * np.pi, 200)).astype(np.float32)
        waveform_b = np.sin(np.linspace(0, 8 * np.pi, 200)).astype(np.float32)  # different frequency

        volume = np.zeros((10, 20, 200), dtype=np.float32)
        volume[:5, :, :] = waveform_a  # inlines 0-4
        volume[5:, :, :] = waveform_b  # inlines 5-9

        result = agent.compute_coherence_from_volume(volume, window_size=21)

        # Should detect the fault
        assert result["coherence_drop"] > 0.3, (
            f"Inline fault should produce coherence_drop > 0.3, got {result['coherence_drop']}"
        )
        assert result["trace_count"] > 0, "Should have traces in the low-coherence region"

        # The fault should be localized at the inline boundary (between index 4 and 5)
        loc = result["min_coherence_location"]
        assert loc["inline_index"] == 4, (
            f"Fault should be at inline pair index 4 (between IL 4-5), got {loc['inline_index']}"
        )

        # Inline-direction summary should show low coherence
        il_summary = result["coherence_summary"]["inline_direction"]
        assert il_summary is not None, "Inline coherence summary should exist"
        assert il_summary["min"] < 0.5, (
            f"Inline-direction min coherence should be low at fault, got {il_summary['min']}"
        )

    # --- Test 3: Crossline-direction fault ---

    def test_crossline_direction_fault(self):
        """Discontinuity between crossline 9 and 10 → detected in crossline-direction map."""
        agent = self._make_agent()

        waveform_a = np.sin(np.linspace(0, 4 * np.pi, 200)).astype(np.float32)
        waveform_b = np.sin(np.linspace(0, 8 * np.pi, 200)).astype(np.float32)

        volume = np.zeros((10, 20, 200), dtype=np.float32)
        volume[:, :10, :] = waveform_a  # crosslines 0-9
        volume[:, 10:, :] = waveform_b  # crosslines 10-19

        result = agent.compute_coherence_from_volume(volume, window_size=21)

        assert result["coherence_drop"] > 0.3, (
            f"Crossline fault should produce coherence_drop > 0.3, got {result['coherence_drop']}"
        )
        assert result["trace_count"] > 0

        # Crossline-direction summary should show low coherence
        xl_summary = result["coherence_summary"]["crossline_direction"]
        assert xl_summary is not None, "Crossline coherence summary should exist"
        assert xl_summary["min"] < 0.5, (
            f"Crossline-direction min coherence should be low at fault, got {xl_summary['min']}"
        )

    # --- Test 4: Diagonal fault → detected in composite ---

    def test_diagonal_fault(self):
        """Diagonal discontinuity → composite map captures it even if neither direction alone is decisive."""
        agent = self._make_agent()

        waveform_a = np.sin(np.linspace(0, 4 * np.pi, 200)).astype(np.float32)
        waveform_b = np.sin(np.linspace(0, 8 * np.pi, 200)).astype(np.float32)

        volume = np.zeros((10, 20, 200), dtype=np.float32)
        for il in range(10):
            for xl in range(20):
                # Diagonal: above the line il + xl < 15 → waveform_a, else → waveform_b
                if il + xl < 15:
                    volume[il, xl, :] = waveform_a
                else:
                    volume[il, xl, :] = waveform_b

        result = agent.compute_coherence_from_volume(volume, window_size=21)

        assert result["coherence_drop"] > 0.3, (
            f"Diagonal fault should produce coherence_drop > 0.3, got {result['coherence_drop']}"
        )
        # Composite summary should show low coherence at the diagonal
        comp_summary = result["coherence_summary"]["composite"]
        assert comp_summary is not None, "Composite coherence summary should exist"
        assert comp_summary["min"] < 0.7, (
            f"Composite min should be low at diagonal boundary, got {comp_summary['min']}"
        )

    # --- Test 5: Required keys for VERITY integration ---

    def test_returns_required_keys(self):
        """Result must contain all keys needed by chat_interceptor (coherence_drop, trace_count)."""
        agent = self._make_agent()

        waveform = np.sin(np.linspace(0, 4 * np.pi, 200)).astype(np.float32)
        volume = np.tile(waveform, (5, 10, 1))

        result = agent.compute_coherence_from_volume(volume, window_size=21)

        # Keys required by chat_interceptor (lines 314-318)
        assert "coherence_drop" in result
        assert "trace_count" in result
        assert isinstance(result["coherence_drop"], float)
        assert isinstance(result["trace_count"], int)

        # Additional keys for spatial reporting
        assert "min_coherence_location" in result
        assert "coherence_summary" in result
        assert "inline_direction" in result["coherence_summary"]
        assert "crossline_direction" in result["coherence_summary"]
        assert "composite" in result["coherence_summary"]
        assert "low_coherence_regions" in result
        assert "data_quality" in result

    # --- Test 6: Empty / null data ---

    def test_empty_volume(self):
        """Volume of all zeros → should not crash, returns valid result."""
        agent = self._make_agent()

        volume = np.zeros((5, 10, 200), dtype=np.float32)
        result = agent.compute_coherence_from_volume(volume, window_size=21)

        assert "coherence_drop" in result
        assert "trace_count" in result
        # All-zero traces have undefined coherence (0/0) — agent should handle gracefully
        assert isinstance(result["coherence_drop"], float)

    def test_nan_volume(self):
        """Volume with NaN values → should handle gracefully."""
        agent = self._make_agent()

        volume = np.full((5, 10, 200), np.nan, dtype=np.float32)
        result = agent.compute_coherence_from_volume(volume, window_size=21)

        assert "coherence_drop" in result
        assert isinstance(result["coherence_drop"], float)
        # With all NaN, data quality should reflect this
        assert result["data_quality"]["valid_trace_pairs"] == 0

    # --- Test 7: Trace count reflects zone extent ---

    def test_trace_count_scales_with_fault_extent(self):
        """Wider fault zone → higher trace_count."""
        agent = self._make_agent()

        waveform_a = np.sin(np.linspace(0, 4 * np.pi, 200)).astype(np.float32)
        waveform_b = np.sin(np.linspace(0, 8 * np.pi, 200)).astype(np.float32)

        # Narrow fault: only 1 crossline transition
        volume_narrow = np.zeros((10, 20, 200), dtype=np.float32)
        volume_narrow[:, :, :] = waveform_a
        volume_narrow[:5, 10, :] = waveform_b  # single crossline disrupted on one side

        # Wide fault: 10 crosslines transition
        volume_wide = np.zeros((10, 20, 200), dtype=np.float32)
        volume_wide[:5, :, :] = waveform_a
        volume_wide[5:, :, :] = waveform_b  # all 20 crosslines disrupted

        result_narrow = agent.compute_coherence_from_volume(volume_narrow, window_size=21)
        result_wide = agent.compute_coherence_from_volume(volume_wide, window_size=21)

        assert result_wide["trace_count"] > result_narrow["trace_count"], (
            f"Wider fault should have more traces: wide={result_wide['trace_count']}, "
            f"narrow={result_narrow['trace_count']}"
        )


class TestCoherenceEdgeCases:
    """Edge cases and boundary conditions."""

    def _make_agent(self):
        from src.compute_agents.coherence_agent import CoherenceComputeAgent
        return CoherenceComputeAgent(vds_client=None)

    def test_minimum_volume_size(self):
        """2 inlines × 2 crosslines should still work (minimum for both directions)."""
        agent = self._make_agent()

        waveform = np.sin(np.linspace(0, 4 * np.pi, 100)).astype(np.float32)
        volume = np.tile(waveform, (2, 2, 1))

        result = agent.compute_coherence_from_volume(volume, window_size=11)
        assert "coherence_drop" in result

    def test_window_size_larger_than_samples(self):
        """Window size > sample count → should clamp or handle gracefully."""
        agent = self._make_agent()

        waveform = np.sin(np.linspace(0, 4 * np.pi, 10)).astype(np.float32)
        volume = np.tile(waveform, (5, 5, 1))

        result = agent.compute_coherence_from_volume(volume, window_size=21)
        assert "coherence_drop" in result

    def test_coherence_threshold_parameter(self):
        """Custom coherence_threshold changes trace_count classification."""
        agent = self._make_agent()

        waveform_a = np.sin(np.linspace(0, 4 * np.pi, 200)).astype(np.float32)
        waveform_b = np.sin(np.linspace(0, 8 * np.pi, 200)).astype(np.float32)

        volume = np.zeros((10, 20, 200), dtype=np.float32)
        volume[:5, :, :] = waveform_a
        volume[5:, :, :] = waveform_b

        result_strict = agent.compute_coherence_from_volume(
            volume, window_size=21, coherence_threshold=0.9
        )
        result_lenient = agent.compute_coherence_from_volume(
            volume, window_size=21, coherence_threshold=0.3
        )

        # Stricter threshold → more traces classified as low-coherence
        assert result_strict["trace_count"] >= result_lenient["trace_count"]
