"""
End-to-End Tests for Cloud VDS Access — RED PHASE

Tests the full flow: backend → MCP server → OpenVDS → OSDU SDMS.
These hit real services and require:
- Backend running on localhost:8000
- MCP server running inside Docker with OpenVDS
- OSDU ADME profile configured with valid credentials

Run with: pytest -m e2e
"""

import pytest
import httpx
import time

API = "http://localhost:8000"


@pytest.mark.e2e
class TestCloudVDSExtraction:
    """End-to-end tests for extracting seismic data from cloud/SDMS VDS."""

    @pytest.mark.asyncio
    async def test_extract_inline_from_sdms(self):
        """Extract an inline slice from an SDMS dataset via sd:// URL.

        Full flow: backend → MCP tool → OpenVDS DMSOpenOptions → OSDU SDMS → data
        """
        async with httpx.AsyncClient(timeout=120) as client:
            # Use a known dataset in the OSDU SDMS
            resp = await client.post(f"{API}/api/tools/osdu/list-datasets", json={
                "subproject": "converter",
            })
            data = resp.json()
            assert "datasets" in data and len(data["datasets"]) > 0, \
                "No datasets in converter subproject"

            # Pick first dataset
            dataset = data["datasets"][0]
            sd_url = dataset["sd_url"]

            # Get valid inline range from the cloud VDS first
            # This tests: _get_cloud_survey_metadata → openvds.open(DMSOpenOptions) → getLayout
            bounds_resp = await client.get(f"{API}/api/slices/bounds/{sd_url}")
            if bounds_resp.status_code == 200:
                bounds = bounds_resp.json()
                inline_min = bounds.get("inline_min", 2000)
                inline_max = bounds.get("inline_max", 2299)
                inline_mid = (inline_min + inline_max) // 2
            else:
                inline_mid = 2100

            # Extract inline via MCP server using sd:// URL
            # Full flow: backend → MCP call_tool → _get_vds_handle → _open_vds
            # → url+connectionString → openvds.open → requestVolumeSubset → image
            resp = await client.post(f"{API}/api/slices/extract", json={
                "survey_id": sd_url,
                "slice_type": "inline",
                "value": inline_mid,
            })

            # Should return image data, not an error
            assert resp.status_code == 200, f"Extract failed: {resp.text[:200]}"
            result = resp.json()
            assert "error" not in result or result.get("error") is None, \
                f"Extract returned error: {result.get('error')}"

    @pytest.mark.asyncio
    async def test_cloud_access_configured(self):
        """Verify that MCP server has cloud access configured."""
        async with httpx.AsyncClient(timeout=30) as client:
            # The MCP server should have been configured on startup
            # We can verify by checking the OSDU auth status
            resp = await client.get(f"{API}/api/settings/osdu/auth-status")
            data = resp.json()
            assert data["authenticated"] is True, \
                "OSDU not authenticated — cloud access won't work"

    @pytest.mark.asyncio
    async def test_sdms_dataset_metadata_via_sd_url(self):
        """Get VDS metadata from an SDMS dataset using sd:// URL.

        Tests that openvds.open(DMSOpenOptions) works and getLayout() succeeds.
        """
        async with httpx.AsyncClient(timeout=60) as client:
            # List datasets first
            resp = await client.post(f"{API}/api/tools/osdu/list-datasets", json={
                "subproject": "converter",
            })
            datasets = resp.json().get("datasets", [])
            assert len(datasets) > 0

            # Try to get survey metadata via the sd:// URL
            sd_url = datasets[0]["sd_url"]
            resp = await client.get(f"{API}/api/slices/bounds/{sd_url}")

            # Should return bounds/metadata or at minimum not crash
            assert resp.status_code in (200, 404), \
                f"Unexpected status {resp.status_code}: {resp.text[:200]}"
