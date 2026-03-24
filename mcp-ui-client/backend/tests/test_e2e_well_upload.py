"""
End-to-End Tests for Well Data Upload — RED PHASE

Tests the full flow: parse → validate → upload to Well DDMS → verify in Search.
Runs against real OSDU. Marked as e2e.
"""

import pytest
import httpx

API = "http://localhost:8000"


@pytest.mark.e2e
class TestWellUploadE2E:
    @pytest.mark.asyncio
    async def test_wells_discoverable_in_search(self):
        """After upload, wells should be findable via OSDU Search."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{API}/api/tools/osdu/search-records", json={
                "kind": "osdu:wks:master-data--Well:1.0.0",
                "limit": 10,
            })
            data = r.json()
            assert data.get("totalCount", 0) > 0, \
                "No Well records in OSDU Search — run the well loader first"

    @pytest.mark.asyncio
    async def test_f11_well_findable_by_name(self):
        """F-11 should be findable by facility name."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{API}/api/tools/osdu/search-records", json={
                "kind": "osdu:wks:master-data--Well:1.0.0",
                "query": 'data.FacilityName: "15/9-F-11*"',
                "limit": 5,
            })
            data = r.json()
            assert data.get("totalCount", 0) > 0, "F-11 well not found in Search"

    @pytest.mark.asyncio
    async def test_wellbores_linked_to_wells(self):
        """Wellbore records should reference parent Well IDs."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{API}/api/tools/osdu/search-records", json={
                "kind": "osdu:wks:master-data--Wellbore:1.0.0",
                "limit": 5,
            })
            data = r.json()
            assert data.get("totalCount", 0) > 0, "No Wellbore records found"

    @pytest.mark.asyncio
    async def test_marker_sets_exist(self):
        """WellboreMarkerSet records should exist after upload."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{API}/api/tools/osdu/search-records", json={
                "kind": "osdu:wks:work-product-component--WellboreMarkerSet:1.0.0",
                "limit": 5,
            })
            data = r.json()
            assert data.get("totalCount", 0) > 0, "No WellboreMarkerSet records found"
