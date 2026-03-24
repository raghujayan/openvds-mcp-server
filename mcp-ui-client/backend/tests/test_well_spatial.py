"""
Tests for Well Spatial Matching — RED PHASE

Tests coordinate extraction from OSDU Search results and
well-to-survey spatial matching.
"""

import pytest
from app.api.osdu_tools import _extract_well_coordinates


# =============================================================================
# Coordinate Extraction from Search Results
# =============================================================================

class TestExtractWellCoordinates:
    def test_search_geometrycollection_format(self):
        """OSDU Search returns SpatialLocation.Wgs84Coordinates as geometrycollection."""
        data = {
            "SpatialLocation.Wgs84Coordinates": {
                "type": "geometrycollection",
                "geometries": [
                    {"type": "point", "coordinates": [1.886, 58.441]}
                ]
            }
        }
        lat, lon = _extract_well_coordinates(data)
        assert abs(lat - 58.441) < 0.001
        assert abs(lon - 1.886) < 0.001

    def test_ddms_featurecollection_format(self):
        """DDMS GET returns nested FeatureCollection format."""
        data = {
            "SpatialLocation": {
                "Wgs84Coordinates": {
                    "type": "FeatureCollection",
                    "features": [
                        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [1.886, 58.441]}}
                    ]
                }
            }
        }
        lat, lon = _extract_well_coordinates(data)
        assert abs(lat - 58.441) < 0.001
        assert abs(lon - 1.886) < 0.001

    def test_virtual_properties_format(self):
        """Search also has VirtualProperties.DefaultLocation.Wgs84Coordinates."""
        data = {
            "VirtualProperties.DefaultLocation.Wgs84Coordinates": {
                "type": "geometrycollection",
                "geometries": [
                    {"type": "point", "coordinates": [1.886, 58.441]}
                ]
            }
        }
        lat, lon = _extract_well_coordinates(data)
        assert abs(lat - 58.441) < 0.001
        assert abs(lon - 1.886) < 0.001

    def test_no_coordinates_returns_none(self):
        """Returns (None, None) when no spatial data present."""
        data = {"FacilityName": "Test Well"}
        lat, lon = _extract_well_coordinates(data)
        assert lat is None
        assert lon is None

    def test_empty_geometries_returns_none(self):
        """Returns (None, None) when geometries list is empty."""
        data = {
            "SpatialLocation.Wgs84Coordinates": {
                "type": "geometrycollection",
                "geometries": []
            }
        }
        lat, lon = _extract_well_coordinates(data)
        assert lat is None
        assert lon is None

    def test_volve_f11_coordinates_in_north_sea(self):
        """F-11 B coordinates must be in the Volve area of the North Sea."""
        data = {
            "SpatialLocation.Wgs84Coordinates": {
                "type": "geometrycollection",
                "geometries": [
                    {"type": "point", "coordinates": [1.8858687225240605, 58.44104000719522]}
                ]
            }
        }
        lat, lon = _extract_well_coordinates(data)
        assert 58.3 < lat < 58.6, f"Latitude {lat} outside Volve area"
        assert 1.7 < lon < 2.1, f"Longitude {lon} outside Volve area"


# =============================================================================
# E2E: List Wells with Coordinates
# =============================================================================

@pytest.mark.e2e
class TestListWellsCoordinatesE2E:
    @pytest.mark.asyncio
    async def test_header_wells_have_coordinates(self):
        """The 8 header wells uploaded with WGS84 should have coordinates."""
        import httpx
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post("http://localhost:8000/api/tools/osdu/list-wells", json={})
            data = r.json()
            wells_with_coords = [w for w in data["wells"] if w.get("latitude")]
            assert len(wells_with_coords) >= 8, \
                f"Only {len(wells_with_coords)} wells have coords, expected >= 8"

    @pytest.mark.asyncio
    async def test_f11_has_correct_coordinates(self):
        """F-11 B must have coordinates in the Volve area."""
        import httpx
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post("http://localhost:8000/api/tools/osdu/list-wells", json={})
            wells = {w["name"]: w for w in r.json()["wells"]}
            f11 = wells.get("15/9-F-11 B")
            assert f11 is not None, "F-11 B not found"
            assert f11.get("latitude") is not None, "F-11 B has no latitude"
            assert 58.3 < f11["latitude"] < 58.6
            assert 1.7 < f11["longitude"] < 2.1

    @pytest.mark.asyncio
    async def test_find_wells_near_survey_returns_results(self):
        """find_wells_near_survey should return wells for Volve seismic."""
        import httpx
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post("http://localhost:8000/api/tools/osdu/find-wells-near-survey", json={
                "survey_id": "sd://opendes/converter/Fault_Amplitude_t2.55"
            })
            data = r.json()
            assert len(data["wells"]) > 0, "No wells found near Fault_Amplitude survey"
