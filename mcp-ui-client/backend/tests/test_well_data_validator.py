"""
Tests for Well Data Validator — RED PHASE

Tests pre-upload validation rules using real Volve data.
"""

import pytest
from pathlib import Path

from app.well_data_parser import (
    parse_well_headers, parse_formation_markers, parse_checkshots, parse_las_file,
)
from app.well_data_validator import (
    validate_well_headers,
    validate_formation_markers,
    validate_checkshots,
    validate_las_file,
    transform_coordinates,
    ValidationReport,
    ValidationIssue,
)

VOLVE_BASE = Path("/Volumes/FATSO/VDS/Equinor/Volve")
WELLS_DIR = VOLVE_BASE / "Fault_Well_Repo" / "Wells"
ORIGINAL_WELLS = VOLVE_BASE / "Original Wells"
HEADER_FILE = WELLS_DIR / "Well_Header" / "WellHeaderOfficial.txt"
MARKERS_DIR = WELLS_DIR / "Well_Markers"
CHECKSHOTS_DIR = WELLS_DIR / "Well_Checkshots"
LAS_DIR = ORIGINAL_WELLS / "Well_logs_pr_WELL"

pytestmark = pytest.mark.skipif(
    not HEADER_FILE.exists(),
    reason="FATSO drive not mounted"
)


# =============================================================================
# Validation Report Structure
# =============================================================================

class TestValidationReport:
    def test_report_has_issues_list(self):
        report = ValidationReport()
        assert isinstance(report.issues, list)

    def test_report_tracks_pass_fail(self):
        report = ValidationReport()
        assert report.passed == 0
        assert report.failed == 0
        assert report.warnings == 0

    def test_report_is_valid_when_no_blocks(self):
        report = ValidationReport()
        report.passed = 5
        report.warnings = 2
        assert report.is_valid is True

    def test_report_is_invalid_when_blocks(self):
        report = ValidationReport()
        report.failed = 1
        assert report.is_valid is False


# =============================================================================
# Well Header Validation
# =============================================================================

class TestValidateWellHeaders:
    def test_volve_headers_valid(self):
        """All 8 Volve well headers should pass validation."""
        headers = parse_well_headers(HEADER_FILE)
        report = validate_well_headers(headers)
        assert report.is_valid, f"Validation failed: {[i.message for i in report.issues if i.severity == 'BLOCK']}"

    def test_no_duplicate_names(self):
        """No duplicate well names."""
        headers = parse_well_headers(HEADER_FILE)
        report = validate_well_headers(headers)
        dup_issues = [i for i in report.issues if "duplicate" in i.message.lower()]
        assert len(dup_issues) == 0

    def test_all_coordinates_positive(self):
        """All coordinates should be valid UTM."""
        headers = parse_well_headers(HEADER_FILE)
        report = validate_well_headers(headers)
        coord_issues = [i for i in report.issues if "coordinate" in i.message.lower() and i.severity == "BLOCK"]
        assert len(coord_issues) == 0


# =============================================================================
# Formation Marker Validation
# =============================================================================

class TestValidateFormationMarkers:
    def test_f11_markers_valid(self):
        """F-11 B markers should pass validation."""
        markers = parse_formation_markers(MARKERS_DIR / "15_9_F_11_B_Marker.txt")
        headers = parse_well_headers(HEADER_FILE)
        report = validate_formation_markers(markers, headers)
        assert report.is_valid, f"Failed: {[i.message for i in report.issues if i.severity == 'BLOCK']}"

    def test_tvd_less_equal_md(self):
        """TVD <= MD for all markers."""
        markers = parse_formation_markers(MARKERS_DIR / "15_9_F_11_B_Marker.txt")
        headers = parse_well_headers(HEADER_FILE)
        report = validate_formation_markers(markers, headers)
        tvd_issues = [i for i in report.issues if "TVD" in i.message and "MD" in i.message and i.severity == "BLOCK"]
        assert len(tvd_issues) == 0


# =============================================================================
# Checkshot Validation
# =============================================================================

class TestValidateCheckshots:
    def test_f11_checkshots_valid(self):
        """F-11 B checkshots should pass validation."""
        entries = parse_checkshots(CHECKSHOTS_DIR / "15_9_F_11_B_Checkshot.txt")
        report = validate_checkshots(entries)
        assert report.is_valid


# =============================================================================
# LAS Validation
# =============================================================================

class TestValidateLAS:
    def test_f11_b_las_valid(self):
        """F-11 B petrophysical LAS should pass validation."""
        las_path = LAS_DIR / "15_9-F-11 B" / "05.PETROPHYSICAL INTERPRETATION" / "WLC_PETRO_COMPUTED_INPUT_1.LAS"
        if not las_path.exists():
            pytest.skip("LAS not available")
        log_data = parse_las_file(las_path)
        report = validate_las_file(log_data)
        assert report.is_valid

    def test_depth_range_valid(self):
        """Start < stop for LAS depth range."""
        las_path = LAS_DIR / "15_9-F-11 B" / "05.PETROPHYSICAL INTERPRETATION" / "WLC_PETRO_COMPUTED_INPUT_1.LAS"
        if not las_path.exists():
            pytest.skip("LAS not available")
        log_data = parse_las_file(las_path)
        report = validate_las_file(log_data)
        depth_issues = [i for i in report.issues if "depth" in i.message.lower() and i.severity == "BLOCK"]
        assert len(depth_issues) == 0


# =============================================================================
# Coordinate Transformation
# =============================================================================

class TestCoordinateTransform:
    def test_utm31n_to_wgs84(self):
        """Transform F-11 B UTM31N ED50 to WGS84 lat/lon."""
        lat, lon = transform_coordinates(435049.1, 6478568.2)
        # F-11 B should be in the Volve area: ~58.44°N, ~1.89°E
        assert 58.3 < lat < 58.6, f"Latitude {lat} outside Volve area"
        assert 1.7 < lon < 2.1, f"Longitude {lon} outside Volve area"

    def test_all_volve_wells_in_north_sea(self):
        """All 8 Volve wells should transform to valid North Sea coordinates."""
        headers = parse_well_headers(HEADER_FILE)
        for h in headers:
            lat, lon = transform_coordinates(h.easting, h.northing)
            assert 56 < lat < 62, f"{h.name}: lat {lat} outside North Sea"
            assert 0 < lon < 5, f"{h.name}: lon {lon} outside North Sea"
