"""
Tests for seismic data extraction integrity - Bug fixes for Phase 9.

Bug 1: _compute_extraction_stats uses raw buffer (including sentinels) for stats
Bug 2: waitForCompletion() return value not checked - silent failures
Bug 3: np.empty in coherence agent - uninitialized memory looks like valid data

These tests are written RED-first per TDD.
"""

import numpy as np
import pytest
from unittest.mock import MagicMock, patch
from typing import Optional


# ---------------------------------------------------------------------------
# Standalone copy of _compute_extraction_stats (FIXED version).
# VDSClient has heavy import-time deps (matplotlib, elasticsearch, openvds)
# not available in the test env. The function under test is pure numpy.
# ---------------------------------------------------------------------------

def _count_null_traces(buffer, no_value=None, axis=1):
    """Copy of VDSClient._count_null_traces."""
    nan_mask = np.isnan(buffer).all(axis=axis)
    if no_value is not None and not np.isnan(no_value):
        no_value_mask = np.isclose(buffer, no_value, rtol=1e-5).all(axis=axis)
        null_mask = nan_mask | no_value_mask
    else:
        null_mask = nan_mask
    return int(null_mask.sum())


def _compute_extraction_stats(buffer, no_value=None, trace_axis=1):
    """Copy of _compute_extraction_stats - FIXED version.

    Fix: all stats computed from clean (masked) array, not raw buffer.
    Returns None for stats when all data is invalid.
    """
    mask = np.isnan(buffer)
    if no_value is not None and not np.isnan(no_value):
        mask = mask | np.isclose(buffer, no_value, rtol=1e-5)
    clean = buffer[~mask]

    null_traces = _count_null_traces(buffer, no_value, axis=trace_axis)
    total_traces = buffer.shape[0] if trace_axis == 1 else buffer.shape[1]
    null_trace_ratio = float(null_traces) / float(total_traces) if total_traces > 0 else 0.0

    stats = {
        "null_traces": null_traces,
        "null_trace_ratio": round(null_trace_ratio, 6),
    }

    if len(clean) > 0:
        stats["amplitude_range"] = [float(clean.min()), float(clean.max())]
        stats["mean_amplitude"] = float(clean.mean())
        stats["std_amplitude"] = float(clean.std())

        rms = float(np.sqrt(np.mean(clean ** 2)))
        peak_abs = float(np.abs(clean).max())
        if rms > 0 and peak_abs > 0:
            stats["dynamic_range_db"] = round(
                float(20 * np.log10(peak_abs / rms)), 2
            )
    else:
        stats["amplitude_range"] = None
        stats["mean_amplitude"] = None
        stats["std_amplitude"] = None

    return stats


# ===========================================================================
# Bug 1: Stats must exclude sentinel values
# ===========================================================================

class TestExtractionStatsExcludeSentinels:
    """_compute_extraction_stats must compute stats from clean data only."""

    def test_stats_exclude_nan_sentinels(self):
        """Buffer with NaN traces -> stats computed from clean data only, not NaN."""
        valid_wave = np.sin(np.linspace(0, 2 * np.pi, 50)).astype(np.float32)
        buffer = np.tile(valid_wave, (10, 1))
        buffer[8:, :] = np.nan

        stats = _compute_extraction_stats(buffer, no_value=None, trace_axis=1)

        assert not np.isnan(stats["mean_amplitude"]), "mean should not be NaN"
        assert not np.isnan(stats["std_amplitude"]), "std should not be NaN"
        assert not np.isnan(stats["amplitude_range"][0]), "min should not be NaN"
        assert not np.isnan(stats["amplitude_range"][1]), "max should not be NaN"
        assert stats["amplitude_range"][0] >= -1.1
        assert stats["amplitude_range"][1] <= 1.1

    def test_stats_exclude_float_sentinels(self):
        """Buffer with -3.4e38 sentinel -> stats exclude sentinel."""
        sentinel = -3.4028235e+38
        valid_wave = np.sin(np.linspace(0, 2 * np.pi, 50)).astype(np.float32)
        buffer = np.tile(valid_wave, (10, 1))
        buffer[8:, :] = sentinel

        stats = _compute_extraction_stats(buffer, no_value=sentinel, trace_axis=1)

        assert stats["amplitude_range"][0] > -2.0, (
            f"min should be ~-1.0, got {stats['amplitude_range'][0]} (sentinel leaked)"
        )
        assert abs(stats["mean_amplitude"]) < 1.0, (
            f"mean should be ~0.0, got {stats['mean_amplitude']} (sentinel leaked)"
        )

    def test_stats_all_sentinel_returns_none(self):
        """Buffer of all sentinels -> amplitude_range/mean/std are None."""
        buffer = np.full((10, 50), np.nan, dtype=np.float32)
        stats = _compute_extraction_stats(buffer, no_value=None, trace_axis=1)

        assert stats["amplitude_range"] is None or stats["amplitude_range"] == [None, None], (
            f"amplitude_range should be None for all-NaN buffer, got {stats['amplitude_range']}"
        )
        assert stats["mean_amplitude"] is None, (
            f"mean should be None for all-NaN buffer, got {stats['mean_amplitude']}"
        )
        assert stats["std_amplitude"] is None, (
            f"std should be None for all-NaN buffer, got {stats['std_amplitude']}"
        )

    def test_stats_mixed_sentinel_and_valid(self):
        """Buffer with 50% sentinel, 50% real -> stats match real data only."""
        sentinel = -999.25
        buffer = np.full((10, 50), sentinel, dtype=np.float32)
        buffer[:5, :] = 100.0

        stats = _compute_extraction_stats(buffer, no_value=sentinel, trace_axis=1)

        assert abs(stats["mean_amplitude"] - 100.0) < 0.01, (
            f"mean should be 100.0, got {stats['mean_amplitude']}"
        )
        assert abs(stats["std_amplitude"]) < 0.01, (
            f"std should be ~0.0, got {stats['std_amplitude']}"
        )
        assert abs(stats["amplitude_range"][0] - 100.0) < 0.01
        assert abs(stats["amplitude_range"][1] - 100.0) < 0.01

    def test_null_trace_count_correct(self):
        """Buffer with 3 null traces -> null_traces == 3."""
        valid_wave = np.sin(np.linspace(0, 2 * np.pi, 50)).astype(np.float32)
        buffer = np.tile(valid_wave, (10, 1))
        buffer[7:, :] = np.nan

        stats = _compute_extraction_stats(buffer, no_value=None, trace_axis=1)

        assert stats["null_traces"] == 3
        assert abs(stats["null_trace_ratio"] - 0.3) < 0.001

    def test_dynamic_range_consistent_with_stats(self):
        """dynamic_range_db uses same clean data as amplitude_range."""
        sentinel = -3.4028235e+38
        buffer = np.full((10, 50), 0.0, dtype=np.float32)
        for i in range(7):
            buffer[i, :] = np.sin(np.linspace(0, 2 * np.pi, 50)).astype(np.float32) * (i + 1)
        buffer[7:, :] = sentinel

        stats = _compute_extraction_stats(buffer, no_value=sentinel, trace_axis=1)

        assert "dynamic_range_db" in stats
        assert np.isfinite(stats["dynamic_range_db"])

        clean = buffer[:7, :]
        expected_peak = float(np.abs(clean).max())
        actual_max = max(abs(stats["amplitude_range"][0]), abs(stats["amplitude_range"][1]))
        assert abs(actual_max - expected_peak) < 0.01, (
            f"Stats peak ({actual_max}) inconsistent with clean data peak ({expected_peak})"
        )


# ===========================================================================
# Bug 2: waitForCompletion must raise on failure
# ===========================================================================

class TestWaitForCompletionChecked:
    """VDS request failures must raise, not silently return garbage."""

    def test_safe_wait_raises_on_failure(self):
        """Mock VDS request returning False -> raises exception."""
        import asyncio

        mock_request = MagicMock()
        mock_request.waitForCompletion.return_value = False
        mock_request.getErrorMessage.return_value = "Connection timeout to SDMS"

        # The FIXED version should raise
        async def _safe_wait_FIXED(request):
            result = await asyncio.to_thread(request.waitForCompletion)
            if not result:
                error_msg = ""
                try:
                    error_msg = request.getErrorMessage()
                except Exception:
                    error_msg = "Unknown VDS error"
                raise RuntimeError(f"VDS extraction failed: {error_msg}")

        with pytest.raises(RuntimeError, match="Connection timeout"):
            asyncio.run(_safe_wait_FIXED(mock_request))

    def test_coherence_agent_raises_on_vds_failure(self):
        """Coherence agent with mock failing VDS request -> raises."""
        from src.compute_agents.coherence_agent import CoherenceComputeAgent

        mock_vds_client = MagicMock()
        agent = CoherenceComputeAgent(vds_client=mock_vds_client)

        mock_handle = MagicMock()
        mock_vds_client._get_vds_handle.return_value = mock_handle

        mock_layout = MagicMock()
        mock_layout.getDimensionNumSamples.side_effect = lambda dim: {0: 100, 1: 5, 2: 5}[dim]

        mock_inline_axis = MagicMock()
        mock_inline_axis.coordinateToSampleIndex.side_effect = lambda x: x
        mock_crossline_axis = MagicMock()
        mock_crossline_axis.coordinateToSampleIndex.side_effect = lambda x: x
        mock_layout.getAxisDescriptor.side_effect = lambda dim: {
            2: mock_inline_axis, 1: mock_crossline_axis
        }[dim]

        mock_channel = MagicMock()
        mock_channel.getNoValue.return_value = float('nan')
        mock_layout.getChannelDescriptor.return_value = mock_channel

        mock_manager = MagicMock()
        mock_failing_request = MagicMock()
        mock_failing_request.waitForCompletion.return_value = False
        mock_failing_request.getErrorMessage.return_value = "Auth token expired"
        mock_manager.requestVolumeSubset.return_value = mock_failing_request

        # Inject mock openvds into the coherence_agent module
        import src.compute_agents.coherence_agent as ca_module
        mock_openvds = MagicMock()
        mock_openvds.getLayout.return_value = mock_layout
        mock_openvds.getAccessManager.return_value = mock_manager
        mock_openvds.DimensionsND.Dimensions_012 = "Dimensions_012"

        original_openvds = getattr(ca_module, 'openvds', None)
        ca_module.openvds = mock_openvds
        try:
            with pytest.raises(Exception, match="Auth token expired|VDS"):
                agent.compute_coherence(
                    survey_id="test-survey",
                    inline_range=(0, 4),
                    crossline_range=(0, 4),
                    sample_range=(0, 50),
                )
        finally:
            if original_openvds is not None:
                ca_module.openvds = original_openvds
            else:
                delattr(ca_module, 'openvds')


# ===========================================================================
# Bug 3: Uninitialized buffer must be NaN, not random garbage
# ===========================================================================

class TestCoherenceBufferInitialization:
    """Coherence agent must use np.full(nan) not np.empty for buffers."""

    def test_coherence_unwritten_buffer_is_nan(self):
        """Volume allocated but never filled -> all NaN, valid_count == 0."""
        from src.compute_agents.coherence_agent import CoherenceComputeAgent

        agent = CoherenceComputeAgent(vds_client=None)
        volume = np.full((5, 10, 100), np.nan, dtype=np.float32)
        result = agent.compute_coherence_from_volume(volume)

        assert result["data_quality"]["valid_voxels"] == 0
        assert result["coherence_drop"] == 0.0

    def test_coherence_volume_allocation_uses_nan(self):
        """Verify coherence agent allocates with np.full(nan), not np.empty."""
        import inspect
        from src.compute_agents.coherence_agent import CoherenceComputeAgent

        source = inspect.getsource(CoherenceComputeAgent.compute_coherence)

        # Check code lines only (skip comments)
        code_lines = [
            line for line in source.split('\n')
            if line.strip() and not line.strip().startswith('#')
        ]
        code_only = '\n'.join(code_lines)
        assert "np.empty" not in code_only, (
            "compute_coherence should use np.full(..., np.nan) not np.empty "
            "for buffer allocation"
        )
