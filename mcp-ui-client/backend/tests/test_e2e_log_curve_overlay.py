"""
E2E Test for Log Curve Overlay on Seismic Section

Tests the full chain: extract seismic + fetch well tops + fetch GR log
from OSDU + convert to TWT + render composite display.
"""

import pytest
import httpx

API = "http://localhost:8000"


@pytest.mark.e2e
class TestLogCurveOverlayE2E:
    @pytest.mark.asyncio
    async def test_extract_with_gr_log(self):
        """Extract inline with GR log curve from F-11 B."""
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{API}/api/slices/extract", json={
                "survey_id": "sd://opendes/converter/VolveCompressedWithCRS",
                "slice_type": "inline",
                "value": 10177,
                "well_name": "15/9-F-11 B",
                "log_curve_name": "GR",
            })
            assert r.status_code == 200
            data = r.json()
            assert data.get("success") is True, f"Extract failed: {data.get('error')}"
            assert data.get("image") is not None, "No image returned"
