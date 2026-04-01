"""
Phase 3: Wells on Map — E2E Tests (RED phase)

Tests against live OSDU + backend stack.
"""

import pytest
import httpx

API = "http://localhost:8000"


@pytest.mark.e2e
class TestWellsOnMapE2E:

    @pytest.mark.asyncio
    async def test_wells_geo_returns_volve_wells(self):
        """GET /api/wells/geo returns wells from OSDU."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(f"{API}/api/wells/geo")
            assert r.status_code == 200
            data = r.json()
            assert data["count"] > 0, "No wells returned"
            assert len(data["wells"]) == data["count"]

    @pytest.mark.asyncio
    async def test_wells_have_valid_wgs84_coordinates(self):
        """Wells with coordinates must be valid WGS84."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(f"{API}/api/wells/geo")
            assert r.status_code == 200
            data = r.json()
            wells_with_coords = [w for w in data["wells"] if w["lat"] is not None]
            assert len(wells_with_coords) > 0, "No wells have coordinates"
            for well in wells_with_coords:
                assert -90 <= well["lat"] <= 90, f"Invalid lat {well['lat']} for {well['name']}"
                assert -180 <= well["lon"] <= 180, f"Invalid lon {well['lon']} for {well['name']}"

    @pytest.mark.asyncio
    async def test_wells_coordinates_not_all_identical(self):
        """Multiple wells must have distinct coordinates (not copy-pasted)."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(f"{API}/api/wells/geo")
            assert r.status_code == 200
            data = r.json()
            coords = set()
            for w in data["wells"]:
                if w["lat"] is not None:
                    coords.add((round(w["lat"], 6), round(w["lon"], 6)))
            if len(coords) > 1:
                # Good — distinct coordinates
                pass
            else:
                pytest.fail("All wells share identical coordinates — likely hardcoded or fake")
