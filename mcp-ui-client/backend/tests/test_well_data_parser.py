"""
Tests for Well Data Parser — RED PHASE

Tests parsing of real Volve well data files from FATSO.
No synthetic data — all tests read actual Equinor Volve files.
"""

import numpy as np
import pytest
from pathlib import Path

from app.well_data_parser import (
    parse_well_headers,
    parse_formation_markers,
    parse_checkshots,
    parse_las_file,
    merge_las_curves,
    WellHeader,
    FormationMarker,
    CheckshotEntry,
    WellLogData,
)

# Real data paths
VOLVE_BASE = Path("/Volumes/FATSO/VDS/Equinor/Volve")
WELLS_DIR = VOLVE_BASE / "Fault_Well_Repo" / "Wells"
ORIGINAL_WELLS = VOLVE_BASE / "Original Wells"
HEADER_FILE = WELLS_DIR / "Well_Header" / "WellHeaderOfficial.txt"
MARKERS_DIR = WELLS_DIR / "Well_Markers"
CHECKSHOTS_DIR = WELLS_DIR / "Well_Checkshots"
LAS_DIR = ORIGINAL_WELLS / "Well_logs_pr_WELL"


# Skip all tests if FATSO not mounted
pytestmark = pytest.mark.skipif(
    not HEADER_FILE.exists(),
    reason="FATSO drive not mounted — Volve data not available"
)


# =============================================================================
# Well Header Parsing
# =============================================================================

class TestParseWellHeaders:
    def test_returns_list_of_well_headers(self):
        """Should return a list of WellHeader objects."""
        headers = parse_well_headers(HEADER_FILE)
        assert isinstance(headers, list)
        assert len(headers) > 0
        assert all(isinstance(h, WellHeader) for h in headers)

    def test_parses_8_volve_wells(self):
        """Volve header file contains 8 wells."""
        headers = parse_well_headers(HEADER_FILE)
        assert len(headers) == 8

    def test_well_has_name(self):
        """Each well must have a non-empty name."""
        headers = parse_well_headers(HEADER_FILE)
        for h in headers:
            assert h.name, f"Well has empty name"

    def test_well_has_coordinates(self):
        """Each well must have easting and northing."""
        headers = parse_well_headers(HEADER_FILE)
        for h in headers:
            assert h.easting > 0, f"{h.name}: easting must be positive"
            assert h.northing > 0, f"{h.name}: northing must be positive"

    def test_well_has_depths(self):
        """Each well must have MD and TVD."""
        headers = parse_well_headers(HEADER_FILE)
        for h in headers:
            assert h.md > 0, f"{h.name}: MD must be positive"
            assert h.tvd > 0, f"{h.name}: TVD must be positive"

    def test_md_greater_equal_tvd(self):
        """Measured depth must be >= true vertical depth."""
        headers = parse_well_headers(HEADER_FILE)
        for h in headers:
            assert h.md >= h.tvd, f"{h.name}: MD {h.md} < TVD {h.tvd}"

    def test_f11_well_exists(self):
        """The patent example well F-11 B must be present."""
        headers = parse_well_headers(HEADER_FILE)
        names = [h.name for h in headers]
        assert any("F-11" in n for n in names), f"F-11 not found in {names}"

    def test_f11_coordinates(self):
        """F-11 B coordinates should be in the Volve area."""
        headers = parse_well_headers(HEADER_FILE)
        f11 = next(h for h in headers if "F-11" in h.name)
        # UTM31N ED50: Easting ~435000, Northing ~6478000
        assert 430000 < f11.easting < 440000
        assert 6470000 < f11.northing < 6480000


# =============================================================================
# Formation Marker Parsing
# =============================================================================

class TestParseFormationMarkers:
    def test_returns_list_of_markers(self):
        """Should return a list of FormationMarker objects."""
        markers = parse_formation_markers(MARKERS_DIR / "15_9_F_11_B_Marker.txt")
        assert isinstance(markers, list)
        assert len(markers) > 0
        assert all(isinstance(m, FormationMarker) for m in markers)

    def test_f11_has_utsira(self):
        """F-11 B must have Utsira Fm. Top marker (patent example)."""
        markers = parse_formation_markers(MARKERS_DIR / "15_9_F_11_B_Marker.txt")
        formation_names = [m.formation_name for m in markers]
        assert any("Utsira" in n for n in formation_names), f"Utsira not in {formation_names}"

    def test_utsira_depth(self):
        """Utsira Fm. Top should be at ~882m TVD for F-11."""
        markers = parse_formation_markers(MARKERS_DIR / "15_9_F_11_B_Marker.txt")
        utsira = next(m for m in markers if "Utsira" in m.formation_name)
        assert 870 < utsira.tvd < 900, f"Utsira TVD {utsira.tvd} not ~882m"

    def test_marker_has_required_fields(self):
        """Each marker must have formation_name, md, tvd."""
        markers = parse_formation_markers(MARKERS_DIR / "15_9_F_11_B_Marker.txt")
        for m in markers:
            assert m.formation_name, "Empty formation name"
            assert m.md > 0, f"{m.formation_name}: MD must be positive"
            assert m.tvd > 0, f"{m.formation_name}: TVD must be positive"

    def test_marker_has_coordinates(self):
        """Markers should have easting and northing."""
        markers = parse_formation_markers(MARKERS_DIR / "15_9_F_11_B_Marker.txt")
        for m in markers:
            assert m.easting > 0, f"{m.formation_name}: missing easting"
            assert m.northing > 0, f"{m.formation_name}: missing northing"

    def test_parse_all_marker_files(self):
        """All 8 marker files should parse without errors."""
        marker_files = list(MARKERS_DIR.glob("*_Marker.txt"))
        assert len(marker_files) == 8
        total_markers = 0
        for f in marker_files:
            markers = parse_formation_markers(f)
            assert len(markers) > 0, f"No markers in {f.name}"
            total_markers += len(markers)
        assert total_markers > 100, f"Expected >100 total markers, got {total_markers}"

    def test_marker_tvd_less_equal_md(self):
        """TVD must be <= MD for all markers."""
        markers = parse_formation_markers(MARKERS_DIR / "15_9_F_11_B_Marker.txt")
        for m in markers:
            assert m.tvd <= m.md, f"{m.formation_name}: TVD {m.tvd} > MD {m.md}"


# =============================================================================
# Checkshot Parsing
# =============================================================================

class TestParseCheckshots:
    def test_returns_list_of_entries(self):
        """Should return a list of CheckshotEntry objects."""
        entries = parse_checkshots(CHECKSHOTS_DIR / "15_9_F_11_B_Checkshot.txt")
        assert isinstance(entries, list)
        assert len(entries) > 0
        assert all(isinstance(e, CheckshotEntry) for e in entries)

    def test_has_md_tvd_twt(self):
        """Each entry must have MD, TVD, and optionally TWT."""
        entries = parse_checkshots(CHECKSHOTS_DIR / "15_9_F_11_B_Checkshot.txt")
        for e in entries:
            assert e.md > 0
            assert e.tvd > 0

    def test_parse_all_checkshot_files(self):
        """All 8 checkshot files should parse."""
        files = list(CHECKSHOTS_DIR.glob("*_Checkshot.txt"))
        assert len(files) == 8
        for f in files:
            entries = parse_checkshots(f)
            assert len(entries) > 0, f"No entries in {f.name}"


# =============================================================================
# LAS File Parsing
# =============================================================================

class TestParseLASFile:
    def test_parses_f11_b_petrophysical(self):
        """Should parse F-11 B petrophysical LAS file."""
        las_path = LAS_DIR / "15_9-F-11 B" / "05.PETROPHYSICAL INTERPRETATION" / "WLC_PETRO_COMPUTED_INPUT_1.LAS"
        if not las_path.exists():
            pytest.skip("F-11 B LAS not available")
        log_data = parse_las_file(las_path)
        assert isinstance(log_data, WellLogData)

    def test_has_well_name(self):
        """Parsed LAS should contain the well name."""
        las_path = LAS_DIR / "15_9-F-11 B" / "05.PETROPHYSICAL INTERPRETATION" / "WLC_PETRO_COMPUTED_INPUT_1.LAS"
        if not las_path.exists():
            pytest.skip("F-11 B LAS not available")
        log_data = parse_las_file(las_path)
        assert "F-11" in log_data.well_name or "15/9" in log_data.well_name

    def test_has_depth_range(self):
        """Parsed LAS should have valid depth range."""
        las_path = LAS_DIR / "15_9-F-11 B" / "05.PETROPHYSICAL INTERPRETATION" / "WLC_PETRO_COMPUTED_INPUT_1.LAS"
        if not las_path.exists():
            pytest.skip("F-11 B LAS not available")
        log_data = parse_las_file(las_path)
        assert log_data.start_depth < log_data.stop_depth
        assert log_data.start_depth >= 0

    def test_has_curves(self):
        """Parsed LAS should have curve data."""
        las_path = LAS_DIR / "15_9-F-11 B" / "05.PETROPHYSICAL INTERPRETATION" / "WLC_PETRO_COMPUTED_INPUT_1.LAS"
        if not las_path.exists():
            pytest.skip("F-11 B LAS not available")
        log_data = parse_las_file(las_path)
        assert len(log_data.curve_names) > 0
        assert "GR" in log_data.curve_names

    def test_f11_t2_has_sonic(self):
        """F-11 T2 petrophysical LAS must have DT (sonic) curve."""
        las_path = LAS_DIR / "15_9-F-11 T2" / "05.PETROPHYSICAL INTERPRETATION" / "WLC_PETRO_COMPUTED_INPUT_1.LAS"
        if not las_path.exists():
            pytest.skip("F-11 T2 LAS not available")
        log_data = parse_las_file(las_path)
        assert "DT" in log_data.curve_names, f"DT not in {log_data.curve_names}"

    def test_f1a_has_full_suite(self):
        """F-1 A must have DT, DTS, RHOB, GR, NPHI, RT."""
        las_path = LAS_DIR / "15_9-F-1 A" / "05.PETROPHYSICAL INTERPRETATION" / "WLC_PETRO_COMPUTED_INPUT_1.LAS"
        if not las_path.exists():
            pytest.skip("F-1 A LAS not available")
        log_data = parse_las_file(las_path)
        for curve in ["DT", "DTS", "RHOB", "GR", "NPHI", "RT"]:
            assert curve in log_data.curve_names, f"{curve} missing from F-1 A"

    def test_curve_data_shape(self):
        """Curve data arrays must match depth array length."""
        las_path = LAS_DIR / "15_9-F-11 B" / "05.PETROPHYSICAL INTERPRETATION" / "WLC_PETRO_COMPUTED_INPUT_1.LAS"
        if not las_path.exists():
            pytest.skip("F-11 B LAS not available")
        log_data = parse_las_file(las_path)
        depth_len = len(log_data.depth_values)
        assert depth_len > 0
        for curve_name, curve_data in log_data.curves.items():
            assert len(curve_data) == depth_len, \
                f"{curve_name}: {len(curve_data)} samples != {depth_len} depth samples"


# =============================================================================
# Tests for merge_las_curves — synthetic data (no disk dependency)
# =============================================================================


class TestMergeLasCurves:
    """Test merging curves from multiple LAS files."""

    def _make_log(self, well_name, depth, curves, curve_names=None):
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

    def test_single_source_unchanged(self):
        """Single source with no others returns the same data."""
        depth = np.arange(100) * 0.1524 + 500.0
        primary = self._make_log("TestWell", depth, {"GR": np.full(100, 60.0)})

        result = merge_las_curves(primary)
        assert result.curve_names == ["GR"]
        assert len(result.curves["GR"]) == 100

    def test_new_curve_added_from_secondary(self):
        """Secondary adds DT curve that primary doesn't have."""
        depth = np.arange(100) * 0.1524 + 500.0
        primary = self._make_log("TestWell", depth, {"GR": np.full(100, 60.0)})
        secondary = self._make_log("TestWell", depth, {"DT": np.full(100, 120.0)})

        result = merge_las_curves(primary, secondary)
        assert "GR" in result.curve_names
        assert "DT" in result.curve_names
        assert len(result.curves["DT"]) == 100
        np.testing.assert_allclose(result.curves["DT"], 120.0)

    def test_primary_curve_not_overwritten(self):
        """If both have GR, primary's GR takes priority."""
        depth = np.arange(100) * 0.1524 + 500.0
        primary = self._make_log("TestWell", depth, {"GR": np.full(100, 60.0)})
        secondary = self._make_log("TestWell", depth, {"GR": np.full(100, 999.0)})

        result = merge_las_curves(primary, secondary)
        np.testing.assert_allclose(result.curves["GR"], 60.0,
                                   err_msg="Primary GR should not be overwritten")

    def test_different_depth_ranges_interpolated(self):
        """Secondary with different depth range is interpolated onto primary grid."""
        primary_depth = np.arange(100) * 0.1524 + 500.0  # 500 to ~515m
        secondary_depth = np.arange(200) * 0.1524 + 490.0  # 490 to ~520m (wider)

        primary = self._make_log("TestWell", primary_depth, {"GR": np.full(100, 60.0)})
        # DT with a linear trend for easy interpolation verification
        dt_values = 100.0 + secondary_depth * 0.1  # linearly increasing
        secondary = self._make_log("TestWell", secondary_depth, {"DT": dt_values})

        result = merge_las_curves(primary, secondary)
        assert "DT" in result.curve_names
        assert len(result.curves["DT"]) == 100  # same length as primary

        # Verify interpolated values are close to expected linear trend
        expected_dt = 100.0 + primary_depth * 0.1
        np.testing.assert_allclose(result.curves["DT"], expected_dt, atol=0.1)

    def test_multiple_secondaries(self):
        """Three sources: petro (GR, RHOB), wireline (DT, DTS), composite (NPHI)."""
        depth = np.arange(100) * 0.1524 + 500.0
        primary = self._make_log("TestWell", depth,
                                 {"GR": np.full(100, 60.0), "RHOB": np.full(100, 2.3)})
        wireline = self._make_log("TestWell", depth,
                                  {"DT": np.full(100, 120.0), "DTS": np.full(100, 200.0)})
        composite = self._make_log("TestWell", depth,
                                   {"NPHI": np.full(100, 0.15)})

        result = merge_las_curves(primary, wireline, composite)
        assert set(result.curve_names) == {"GR", "RHOB", "DT", "DTS", "NPHI"}

    def test_nan_in_secondary_preserved(self):
        """NaN values in secondary curves are preserved after merge."""
        depth = np.arange(100) * 0.1524 + 500.0
        primary = self._make_log("TestWell", depth, {"GR": np.full(100, 60.0)})

        dt = np.full(100, 120.0)
        dt[50:60] = np.nan  # gap in data
        secondary = self._make_log("TestWell", depth, {"DT": dt})

        result = merge_las_curves(primary, secondary)
        assert np.isnan(result.curves["DT"][55])  # NaN preserved
        assert not np.isnan(result.curves["DT"][30])  # valid data preserved
