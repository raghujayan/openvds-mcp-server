"""
Tests for merge_las_curves — synthetic data only, no disk dependency.

Verifies that multiple LAS files for the same well can be merged
into a single WellLogData with all curves aligned on a common depth grid.
"""

import numpy as np
import pytest

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.well_data_parser import merge_las_curves, WellLogData


def _make_log(well_name, depth, curves, curve_names=None):
    """Create a WellLogData from arrays."""
    if curve_names is None:
        curve_names = list(curves.keys())
    return WellLogData(
        well_name=well_name,
        start_depth=float(depth[0]),
        stop_depth=float(depth[-1]),
        step=float(depth[1] - depth[0]) if len(depth) > 1 else 0.0,
        depth_values=np.array(depth, dtype=np.float64),
        curve_names=curve_names,
        curves={k: np.array(v, dtype=np.float64) for k, v in curves.items()},
    )


class TestMergeLasCurves:
    """Test merging curves from multiple LAS files."""

    def test_single_source_unchanged(self):
        """Single source with no others returns the same data."""
        depth = np.arange(100) * 0.1524 + 500.0
        primary = _make_log("TestWell", depth, {"GR": np.full(100, 60.0)})

        result = merge_las_curves(primary)
        assert result.curve_names == ["GR"]
        assert len(result.curves["GR"]) == 100

    def test_new_curve_added_from_secondary(self):
        """Secondary adds DT curve that primary doesn't have."""
        depth = np.arange(100) * 0.1524 + 500.0
        primary = _make_log("TestWell", depth, {"GR": np.full(100, 60.0)})
        secondary = _make_log("TestWell", depth, {"DT": np.full(100, 120.0)})

        result = merge_las_curves(primary, secondary)
        assert "GR" in result.curve_names
        assert "DT" in result.curve_names
        assert len(result.curves["DT"]) == 100
        np.testing.assert_allclose(result.curves["DT"], 120.0)

    def test_primary_curve_not_overwritten(self):
        """If both have GR, primary's GR takes priority."""
        depth = np.arange(100) * 0.1524 + 500.0
        primary = _make_log("TestWell", depth, {"GR": np.full(100, 60.0)})
        secondary = _make_log("TestWell", depth, {"GR": np.full(100, 999.0)})

        result = merge_las_curves(primary, secondary)
        np.testing.assert_allclose(result.curves["GR"], 60.0,
                                   err_msg="Primary GR should not be overwritten")

    def test_different_depth_ranges_interpolated(self):
        """Secondary with different depth range is interpolated onto primary grid."""
        primary_depth = np.arange(100) * 0.1524 + 500.0  # 500 to ~515m
        secondary_depth = np.arange(200) * 0.1524 + 490.0  # 490 to ~520m (wider)

        primary = _make_log("TestWell", primary_depth, {"GR": np.full(100, 60.0)})
        # DT with a linear trend for easy interpolation verification
        dt_values = 100.0 + secondary_depth * 0.1  # linearly increasing
        secondary = _make_log("TestWell", secondary_depth, {"DT": dt_values})

        result = merge_las_curves(primary, secondary)
        assert "DT" in result.curve_names
        assert len(result.curves["DT"]) == 100  # same length as primary

        # Verify interpolated values are close to expected linear trend
        expected_dt = 100.0 + primary_depth * 0.1
        np.testing.assert_allclose(result.curves["DT"], expected_dt, atol=0.1)

    def test_multiple_secondaries(self):
        """Three sources: petro (GR, RHOB), wireline (DT, DTS), composite (NPHI)."""
        depth = np.arange(100) * 0.1524 + 500.0
        primary = _make_log("TestWell", depth,
                            {"GR": np.full(100, 60.0), "RHOB": np.full(100, 2.3)})
        wireline = _make_log("TestWell", depth,
                             {"DT": np.full(100, 120.0), "DTS": np.full(100, 200.0)})
        composite = _make_log("TestWell", depth,
                              {"NPHI": np.full(100, 0.15)})

        result = merge_las_curves(primary, wireline, composite)
        assert set(result.curve_names) == {"GR", "RHOB", "DT", "DTS", "NPHI"}

    def test_secondary_valid_values_interpolated(self):
        """Valid values from secondary are interpolated onto primary grid.

        np.interp uses only valid (non-NaN) points from the source, so
        NaN gaps in the secondary are interpolated through — this is
        correct behavior for depth-domain curve merging.
        """
        depth = np.arange(100) * 0.1524 + 500.0
        primary = _make_log("TestWell", depth, {"GR": np.full(100, 60.0)})

        dt = np.full(100, 120.0)
        dt[50:60] = np.nan  # gap in source data
        secondary = _make_log("TestWell", depth, {"DT": dt})

        result = merge_las_curves(primary, secondary)
        # Interpolation fills through NaN gaps using surrounding valid points
        assert not np.isnan(result.curves["DT"][55])
        assert not np.isnan(result.curves["DT"][30])
        # All values should be close to 120.0 (constant on both sides of gap)
        np.testing.assert_allclose(result.curves["DT"][55], 120.0, atol=0.1)

    def test_non_overlapping_depth_fills_nan(self):
        """Secondary with non-overlapping depth range → NaN where no data."""
        primary_depth = np.arange(100) * 0.1524 + 500.0  # 500 to ~515m
        secondary_depth = np.arange(50) * 0.1524 + 600.0  # 600 to ~607m (no overlap)

        primary = _make_log("TestWell", primary_depth, {"GR": np.full(100, 60.0)})
        secondary = _make_log("TestWell", secondary_depth, {"DT": np.full(50, 120.0)})

        result = merge_las_curves(primary, secondary)
        # DT should NOT be added because there's no overlap
        assert "DT" not in result.curve_names

    def test_metadata_from_primary(self):
        """Merged result uses primary's metadata (well name, coordinates, etc.)."""
        depth = np.arange(100) * 0.1524 + 500.0
        primary = _make_log("PrimaryWell", depth, {"GR": np.full(100, 60.0)})
        primary.latitude = "58 26 30 N"
        primary.longitude = "001 53 30 E"
        primary.field_name = "VOLVE"

        secondary = _make_log("SecondaryWell", depth, {"DT": np.full(100, 120.0)})
        secondary.latitude = "wrong"

        result = merge_las_curves(primary, secondary)
        assert result.well_name == "PrimaryWell"
        assert result.latitude == "58 26 30 N"
        assert result.field_name == "VOLVE"
