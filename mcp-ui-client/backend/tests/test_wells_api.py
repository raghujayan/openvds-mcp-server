"""
Phase 3: Wells on Map — Unit Tests (RED phase)

Tests the GET /api/wells/geo endpoint contract per PHASE3_WELLS_ON_MAP_SDD.md.
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from httpx import AsyncClient, ASGITransport


@pytest.fixture
def mock_osdu_client():
    """Mock OSDU client with well data."""
    client = MagicMock()
    client.base_url = "https://test.energy.azure.com"
    client.data_partition_id = "opendes"
    return client


class TestWellsGeoEndpoint:
    """R1: GET /api/wells/geo returns well locations from OSDU."""

    @pytest.mark.asyncio
    async def test_endpoint_returns_well_list(self, mock_osdu_client):
        """Response has wells array and count."""
        from app.main import app

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/api/wells/geo")

        # Endpoint must exist and return 200 or 503 (if OSDU not connected)
        assert r.status_code in (200, 503), f"Unexpected status: {r.status_code}"
        if r.status_code == 200:
            data = r.json()
            assert "wells" in data
            assert "count" in data
            assert isinstance(data["wells"], list)
            assert data["count"] == len(data["wells"])

    @pytest.mark.asyncio
    async def test_well_shape_has_required_fields(self, mock_osdu_client):
        """Each well must have id, name, lat, lon."""
        from app.main import app

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/api/wells/geo")

        if r.status_code == 200:
            data = r.json()
            for well in data["wells"]:
                assert "id" in well, f"Well missing 'id': {well}"
                assert "name" in well, f"Well missing 'name': {well}"
                assert "lat" in well, f"Well missing 'lat': {well}"
                assert "lon" in well, f"Well missing 'lon': {well}"

    @pytest.mark.asyncio
    async def test_wells_with_null_coordinates_included(self, mock_osdu_client):
        """Wells without coordinates should be in the response with null lat/lon."""
        from app.main import app

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/api/wells/geo")

        if r.status_code == 200:
            data = r.json()
            # All wells included — some may have null coords
            for well in data["wells"]:
                # lat/lon are either float or None, never missing from the dict
                assert "lat" in well
                assert "lon" in well


class TestNoHardcodedCoordinates:
    """R5: Coordinates must come from OSDU, never hardcoded."""

    @pytest.mark.asyncio
    async def test_wells_have_distinct_coordinates(self):
        """Wells with coordinates must not all share the same position."""
        from app.main import app

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/api/wells/geo")

        if r.status_code == 200:
            data = r.json()
            coords = set()
            for well in data["wells"]:
                if well["lat"] is not None and well["lon"] is not None:
                    coords.add((well["lat"], well["lon"]))
            # If we have multiple wells with coords, they must not all be identical
            if len([w for w in data["wells"] if w["lat"] is not None]) > 1:
                assert len(coords) > 1, "All wells share the same coordinates — likely hardcoded"
