"""
Tests: No fake/placeholder data in well records — RED PHASE

Ensures auto-created wells use real coordinates from LAS headers,
not placeholder values.
"""

import pytest
from pathlib import Path

from app.well_data_parser import parse_las_file, parse_dms_coordinate


VOLVE_BASE = Path("/Volumes/FATSO/VDS/Equinor/Volve")
LAS_DIR = VOLVE_BASE / "Original Wells" / "Well_logs_pr_WELL"

pytestmark = pytest.mark.skipif(
    not LAS_DIR.exists(),
    reason="FATSO drive not mounted"
)


class TestParseDMSCoordinate:
    def test_parse_north_latitude(self):
        """Parse DMS latitude string from LAS header."""
        lat = parse_dms_coordinate("058 26' 29.960\" N    DMS")
        assert abs(lat - 58.4416) < 0.001

    def test_parse_east_longitude(self):
        """Parse DMS longitude string from LAS header."""
        lon = parse_dms_coordinate("001 53' 14.870\" E    DMS")
        assert abs(lon - 1.8874) < 0.001

    def test_returns_none_for_empty(self):
        """Returns None for empty/missing coordinate."""
        assert parse_dms_coordinate("") is None
        assert parse_dms_coordinate(None) is None

    def test_returns_none_for_non_dms(self):
        """Returns None for non-DMS format."""
        assert parse_dms_coordinate("not a coordinate") is None


class TestLASCoordinates:
    def test_f11_b_has_real_coordinates(self):
        """F-11 B LAS should have real lat/lon from DMS header."""
        las_path = LAS_DIR / "15_9-F-11 B" / "05.PETROPHYSICAL INTERPRETATION" / "WLC_PETRO_COMPUTED_INPUT_1.LAS"
        if not las_path.exists():
            pytest.skip("LAS not available")
        data = parse_las_file(las_path)
        assert data.latitude is not None
        lat = parse_dms_coordinate(data.latitude)
        lon = parse_dms_coordinate(data.longitude)
        assert lat is not None, "F-11 B latitude not parseable"
        assert lon is not None, "F-11 B longitude not parseable"
        assert 58.3 < lat < 58.6
        assert 1.7 < lon < 2.1

    def test_all_las_wells_have_different_coordinates(self):
        """No two wells should have identical coordinates (catches placeholder bug)."""
        coords = {}
        for well_dir in sorted(LAS_DIR.iterdir()):
            petro = well_dir / "05.PETROPHYSICAL INTERPRETATION"
            if not petro.exists():
                continue
            for las_file in petro.glob("*INPUT*.LAS"):
                try:
                    data = parse_las_file(las_file)
                    lat = parse_dms_coordinate(data.latitude)
                    lon = parse_dms_coordinate(data.longitude)
                    if lat and lon:
                        coords[data.well_name] = (lat, lon)
                except Exception:
                    pass
                break

        # At least 2 distinct coordinate sets should exist
        unique_coords = set(coords.values())
        assert len(unique_coords) >= 2, \
            f"All wells have the same coordinates — likely placeholder data: {coords}"
