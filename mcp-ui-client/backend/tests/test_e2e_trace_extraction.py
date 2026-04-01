"""
Phase 4: Trace Extraction — E2E Tests (RED phase)

Tests against live OSDU + MCP + backend stack.
"""

import pytest
import httpx

API = "http://localhost:8000"

SURVEY = "sd://opendes/converter/VolveCompressedWithCRS"
WELL = "15/9-F-11 B"


@pytest.mark.e2e
class TestTraceExtractionE2E:

    @pytest.mark.asyncio
    async def test_extract_trace_at_well(self):
        """Extract seismic trace at F-11 B location."""
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{API}/api/traces/extract", json={
                "survey_id": SURVEY,
                "well_name": WELL,
            })
            assert r.status_code == 200
            data = r.json()
            assert data["success"] is True, f"Failed: {data.get('error')}"
            assert data["trace"]["sample_count"] > 0
            assert data["trace"]["sample_interval"] > 0
            assert data["trace"]["sample_unit"] in ("ms", "m")
            assert data["well_position"]["inside_survey"] is True

    @pytest.mark.asyncio
    async def test_trace_sample_count_matches_survey(self):
        """Trace length must match survey sample count from bounds."""
        async with httpx.AsyncClient(timeout=120) as c:
            # Get survey bounds
            bounds_r = await c.get(f"{API}/api/slices/bounds/{SURVEY}")
            assert bounds_r.status_code == 200
            bounds = bounds_r.json()
            expected_samples = int(
                (bounds["time_max"] - bounds["time_min"]) / bounds["sample_interval"]
            ) + 1

            # Extract trace
            r = await c.post(f"{API}/api/traces/extract", json={
                "survey_id": SURVEY,
                "well_name": WELL,
            })
            assert r.status_code == 200
            data = r.json()
            assert data["success"] is True
            # Allow +/- 1 for rounding
            assert abs(data["trace"]["sample_count"] - expected_samples) <= 1, \
                f"Trace has {data['trace']['sample_count']} samples, expected ~{expected_samples}"

    @pytest.mark.asyncio
    async def test_trace_with_log_overlay(self):
        """Trace extraction with GR log returns image."""
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{API}/api/traces/extract", json={
                "survey_id": SURVEY,
                "well_name": WELL,
                "include_logs": True,
                "log_curves": ["GR"],
            })
            assert r.status_code == 200
            data = r.json()
            assert data["success"] is True
            assert data.get("image") is not None, "No image returned with log overlay"

    @pytest.mark.asyncio
    async def test_trace_returns_sample_metadata_from_vds(self):
        """sample_interval and sample_unit must come from VDS, not hardcoded."""
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{API}/api/traces/extract", json={
                "survey_id": SURVEY,
                "well_name": WELL,
            })
            assert r.status_code == 200
            data = r.json()
            trace = data["trace"]
            # These values are derived from VDS metadata
            assert trace["sample_start"] >= 0
            assert trace["sample_end"] > trace["sample_start"]
            assert trace["sample_interval"] > 0
            # sample_unit must be explicit, not assumed
            assert trace["sample_unit"] is not None
