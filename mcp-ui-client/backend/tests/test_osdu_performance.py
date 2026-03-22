"""
OSDU Performance Threshold Tests

These tests run against the REAL OSDU API and fail if latency exceeds baselines.
Baselines were established after connection pooling + parallelization fixes.

To update baselines: python scripts/benchmark_osdu.py

Skip in CI with: pytest -m "not perf"
"""

import time
import json
import pytest
import httpx
from pathlib import Path

API = "http://localhost:8000"
BASELINES_FILE = Path(__file__).parent / "osdu_baselines.json"

# Minimum threshold floor — sub-ms baselines get this floor
MIN_THRESHOLD_MS = 50

# Margin above measured baseline — allows for normal network variance
# Threshold = max(measured_p95 * MARGIN_MULTIPLIER, MIN_THRESHOLD_MS)
MARGIN_MULTIPLIER = 2.0


def _load_baselines():
    if not BASELINES_FILE.exists():
        pytest.skip("No baselines file — run scripts/benchmark_osdu.py first")
    return json.loads(BASELINES_FILE.read_text())


def _threshold(name: str) -> float:
    """Get the p95 threshold for an endpoint in milliseconds.

    Uses 2x measured P95 with a 50ms floor for local endpoints.
    Network endpoints naturally vary — the margin absorbs spikes.
    """
    baselines = _load_baselines()
    if name not in baselines:
        pytest.skip(f"No baseline for '{name}'")
    return max(baselines[name]["p95_ms"] * MARGIN_MULTIPLIER, MIN_THRESHOLD_MS)


async def _time_request(method: str, path: str, body=None) -> float:
    """Make a request and return elapsed time in ms."""
    async with httpx.AsyncClient(timeout=60) as client:
        start = time.perf_counter()
        if method == "GET":
            await client.get(f"{API}{path}")
        else:
            await client.post(f"{API}{path}", json=body or {})
        return (time.perf_counter() - start) * 1000


# =============================================================================
# Performance tests — marked with 'perf' for selective runs
# =============================================================================

@pytest.mark.perf
class TestOSDUPerformance:
    """Each test asserts a real OSDU call completes within its P95 threshold."""

    @pytest.mark.asyncio
    async def test_settings_latency(self):
        """GET /api/settings/osdu must respond within threshold."""
        threshold = _threshold("GET /api/settings/osdu")
        elapsed = await _time_request("GET", "/api/settings/osdu")
        assert elapsed < threshold, f"Settings took {elapsed:.0f}ms, threshold {threshold:.0f}ms"

    @pytest.mark.asyncio
    async def test_auth_status_latency(self):
        """GET /api/settings/osdu/auth-status must respond within threshold."""
        threshold = _threshold("GET /api/settings/osdu/auth-status")
        elapsed = await _time_request("GET", "/api/settings/osdu/auth-status")
        assert elapsed < threshold, f"Auth status took {elapsed:.0f}ms, threshold {threshold:.0f}ms"

    @pytest.mark.asyncio
    async def test_search_records_latency(self):
        """POST search-records must respond within threshold."""
        threshold = _threshold("POST search-records (File.Generic)")
        elapsed = await _time_request(
            "POST", "/api/tools/osdu/search-records",
            {"kind": "osdu:wks:dataset--File.Generic:1.0.0", "limit": 5}
        )
        assert elapsed < threshold, f"Search records took {elapsed:.0f}ms, threshold {threshold:.0f}ms"

    @pytest.mark.asyncio
    async def test_list_subprojects_latency(self):
        """POST list-subprojects must respond within threshold."""
        threshold = _threshold("POST list-subprojects")
        elapsed = await _time_request("POST", "/api/tools/osdu/list-subprojects", {})
        assert elapsed < threshold, f"List subprojects took {elapsed:.0f}ms, threshold {threshold:.0f}ms"

    @pytest.mark.asyncio
    async def test_list_datasets_latency(self):
        """POST list-datasets must respond within threshold."""
        threshold = _threshold("POST list-datasets (converter)")
        elapsed = await _time_request(
            "POST", "/api/tools/osdu/list-datasets", {"subproject": "converter"}
        )
        assert elapsed < threshold, f"List datasets took {elapsed:.0f}ms, threshold {threshold:.0f}ms"

    @pytest.mark.asyncio
    async def test_connection_test_latency(self):
        """POST test-connection must respond within threshold."""
        threshold = _threshold("POST test-connection")
        elapsed = await _time_request("POST", "/api/settings/osdu/test")
        assert elapsed < threshold, f"Connection test took {elapsed:.0f}ms, threshold {threshold:.0f}ms"

    @pytest.mark.asyncio
    async def test_migrate_dryrun_latency(self):
        """POST migrate dry-run must respond within threshold."""
        threshold = _threshold("POST migrate-sdms dry-run (converter)")
        elapsed = await _time_request(
            "POST", "/api/tools/osdu/migrate-sdms",
            {"dry_run": True, "subprojects": ["converter"]}
        )
        assert elapsed < threshold, f"Migrate dry-run took {elapsed:.0f}ms, threshold {threshold:.0f}ms"
