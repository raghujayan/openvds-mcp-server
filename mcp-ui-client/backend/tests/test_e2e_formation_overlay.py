"""
E2E Tests for Formation Top Overlay — RED PHASE

Tests the full chain: extract seismic + fetch well tops + convert MD→TWT + render overlay.
"""

import pytest
import httpx

API = "http://localhost:8000"


@pytest.mark.e2e
class TestFormationOverlayE2E:
    @pytest.mark.asyncio
    async def test_extract_with_formation_tops(self):
        """Extract inline from VolveCompressedWithCRS with F-11 B formation tops overlaid."""
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{API}/api/slices/extract", json={
                "survey_id": "sd://opendes/converter/VolveCompressedWithCRS",
                "slice_type": "inline",
                "value": 10177,
                "well_name": "15/9-F-11 B",
            })
            assert r.status_code == 200
            data = r.json()
            assert data.get("success") is True, f"Extract failed: {data.get('error')}"
            assert data.get("image") is not None, "No image returned"
            # Metadata should include formation_tops_count
            meta = data.get("metadata", {})
            assert meta.get("formation_tops_count", 0) > 0, \
                "No formation tops overlaid on image"

    @pytest.mark.asyncio
    async def test_checkshots_endpoint_returns_data(self):
        """get-well-checkshots should return real MD/TWT pairs for F-11 B."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{API}/api/tools/osdu/get-well-checkshots", json={
                "well_name": "15/9-F-11 B",
            })
            assert r.status_code == 200
            data = r.json()
            assert data.get("count", 0) > 0, "No checkshot data returned"
            # Should have real TWT values
            for cs in data["checkshots"]:
                assert cs["md"] > 0
                assert cs["twt"] > 0
