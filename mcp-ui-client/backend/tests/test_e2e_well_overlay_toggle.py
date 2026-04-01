"""
E2E Test for Well Overlay Toggle — RED phase

Tests the full chain: toggle formation tops on/off and log curves on/off
via the /api/slices/extract endpoint against a live OSDU + MCP stack.

Per SDD: independent toggles, well positioning preserved for log-only mode,
skip_formation_tops flag respected by MCP server.
"""

import pytest
import httpx

API = "http://localhost:8000"

SURVEY = "sd://opendes/converter/VolveCompressedWithCRS"
WELL = "15/9-F-11 B"
INLINE = 10177


@pytest.mark.e2e
class TestWellOverlayToggleE2E:

    @pytest.mark.asyncio
    async def test_tops_on_log_off(self):
        """Extract with formation tops ON, log OFF. Should show tops only."""
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{API}/api/slices/extract", json={
                "survey_id": SURVEY,
                "slice_type": "inline",
                "value": INLINE,
                "well_name": WELL,
                "show_formation_tops": True,
                # no log_curve_name
            })
            assert r.status_code == 200
            data = r.json()
            assert data["success"] is True, f"Failed: {data.get('error')}"
            assert data["image"] is not None
            meta = data.get("metadata", {})
            assert meta.get("formation_tops_count", 0) > 0, \
                "Formation tops should be rendered"

    @pytest.mark.asyncio
    async def test_tops_off_log_on(self):
        """Extract with formation tops OFF, log ON. Should show log only."""
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{API}/api/slices/extract", json={
                "survey_id": SURVEY,
                "slice_type": "inline",
                "value": INLINE,
                "well_name": WELL,
                "show_formation_tops": False,
                "log_curve_name": "GR",
            })
            assert r.status_code == 200
            data = r.json()
            assert data["success"] is True, f"Failed: {data.get('error')}"
            assert data["image"] is not None
            meta = data.get("metadata", {})
            # Tops should NOT be rendered
            assert meta.get("formation_tops_count", 0) == 0, \
                "Formation tops should NOT be rendered when show_formation_tops=False"

    @pytest.mark.asyncio
    async def test_both_off(self):
        """Extract with no overlays at all. Plain seismic."""
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{API}/api/slices/extract", json={
                "survey_id": SURVEY,
                "slice_type": "inline",
                "value": INLINE,
                # no well_name, no log_curve_name
            })
            assert r.status_code == 200
            data = r.json()
            assert data["success"] is True, f"Failed: {data.get('error')}"
            assert data["image"] is not None
            meta = data.get("metadata", {})
            assert meta.get("formation_tops_count", 0) == 0

    @pytest.mark.asyncio
    async def test_both_on(self):
        """Extract with both formation tops AND log curve."""
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{API}/api/slices/extract", json={
                "survey_id": SURVEY,
                "slice_type": "inline",
                "value": INLINE,
                "well_name": WELL,
                "show_formation_tops": True,
                "log_curve_name": "GR",
            })
            assert r.status_code == 200
            data = r.json()
            assert data["success"] is True, f"Failed: {data.get('error')}"
            assert data["image"] is not None
            meta = data.get("metadata", {})
            assert meta.get("formation_tops_count", 0) > 0, \
                "Formation tops should be rendered when both are on"

    @pytest.mark.asyncio
    async def test_default_show_tops_backward_compat(self):
        """Omitting show_formation_tops should default to True (backward compat)."""
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{API}/api/slices/extract", json={
                "survey_id": SURVEY,
                "slice_type": "inline",
                "value": INLINE,
                "well_name": WELL,
                # show_formation_tops omitted — should default to True
            })
            assert r.status_code == 200
            data = r.json()
            assert data["success"] is True
            meta = data.get("metadata", {})
            assert meta.get("formation_tops_count", 0) > 0, \
                "Default behavior should show formation tops"
