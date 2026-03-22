"""
Tests for OSDU Client-Side TTL Cache — RED PHASE

Tests in-memory caching for OSDUClient read operations:
- Cache hits avoid network calls
- TTL expiry triggers fresh fetch
- Writes invalidate the cache
- Manual purge clears all cached data
"""

import time
import pytest
import httpx
import respx

from app.osdu_client import OSDUClient
from app.osdu_auth import ManualTokenProvider
from app.osdu_cache import TTLCache

from tests.conftest import OSDU_BASE_URL, OSDU_PARTITION, FAKE_ACCESS_TOKEN


def make_client() -> OSDUClient:
    return OSDUClient(
        base_url=OSDU_BASE_URL,
        data_partition_id=OSDU_PARTITION,
        token_provider=ManualTokenProvider(token=FAKE_ACCESS_TOKEN),
    )


# =============================================================================
# TTLCache Unit Tests
# =============================================================================

class TestTTLCache:
    def test_get_returns_none_on_miss(self):
        """Cache miss returns None."""
        cache = TTLCache(default_ttl=60)
        assert cache.get("missing-key") is None

    def test_set_and_get(self):
        """Cached value is retrievable."""
        cache = TTLCache(default_ttl=60)
        cache.set("key1", {"data": "hello"})
        assert cache.get("key1") == {"data": "hello"}

    def test_ttl_expiry(self):
        """Value expires after TTL."""
        cache = TTLCache(default_ttl=0.1)  # 100ms TTL
        cache.set("key1", "value")
        time.sleep(0.15)
        assert cache.get("key1") is None

    def test_not_expired_within_ttl(self):
        """Value is available within TTL."""
        cache = TTLCache(default_ttl=10)
        cache.set("key1", "value")
        assert cache.get("key1") == "value"

    def test_clear_removes_all(self):
        """clear() removes all cached entries."""
        cache = TTLCache(default_ttl=60)
        cache.set("a", 1)
        cache.set("b", 2)
        cache.clear()
        assert cache.get("a") is None
        assert cache.get("b") is None

    def test_invalidate_removes_one(self):
        """invalidate() removes a specific key."""
        cache = TTLCache(default_ttl=60)
        cache.set("a", 1)
        cache.set("b", 2)
        cache.invalidate("a")
        assert cache.get("a") is None
        assert cache.get("b") == 2

    def test_stats(self):
        """stats() returns hit/miss counts."""
        cache = TTLCache(default_ttl=60)
        cache.set("a", 1)
        cache.get("a")   # hit
        cache.get("a")   # hit
        cache.get("b")   # miss
        stats = cache.stats()
        assert stats["hits"] == 2
        assert stats["misses"] == 1
        assert stats["size"] == 1


# =============================================================================
# OSDUClient Cache Integration
# =============================================================================

class TestOSDUClientCaching:
    @respx.mock
    @pytest.mark.asyncio
    async def test_search_cached_on_second_call(self):
        """Second identical search should return cached result, no HTTP call."""
        route = respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [{"id": "r1"}], "totalCount": 1})
        )

        client = make_client()
        r1 = await client.search(kind="osdu:wks:test:1.0.0")
        r2 = await client.search(kind="osdu:wks:test:1.0.0")

        assert r1.totalCount == r2.totalCount
        assert route.call_count == 1  # only one HTTP call

    @respx.mock
    @pytest.mark.asyncio
    async def test_list_subprojects_cached(self):
        """Second list_subprojects call should hit cache."""
        route = respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/subproject/tenant/{OSDU_PARTITION}"
        ).mock(
            return_value=httpx.Response(200, json=[{"name": "demo"}])
        )

        client = make_client()
        r1 = await client.sdms_list_subprojects()
        r2 = await client.sdms_list_subprojects()

        assert r1 == r2
        assert route.call_count == 1

    @respx.mock
    @pytest.mark.asyncio
    async def test_list_datasets_cached(self):
        """Second list_datasets call for same subproject should hit cache."""
        route = respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/dataset/tenant/{OSDU_PARTITION}/subproject/demo"
        ).mock(
            return_value=httpx.Response(200, json=[{"name": "ds1", "path": "/"}])
        )

        client = make_client()
        r1 = await client.sdms_list_datasets("demo")
        r2 = await client.sdms_list_datasets("demo")

        assert len(r1) == len(r2)
        assert route.call_count == 1

    @respx.mock
    @pytest.mark.asyncio
    async def test_create_records_invalidates_cache(self):
        """Writing records should invalidate the search cache."""
        search_route = respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )
        respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={"recordCount": 1, "recordIds": ["id1"]})
        )

        client = make_client()

        # First search — populates cache
        await client.search(kind="osdu:wks:test:1.0.0")
        assert search_route.call_count == 1

        # Write — should invalidate
        await client.create_records([{"kind": "test"}])

        # Second search — cache was invalidated, should make new HTTP call
        await client.search(kind="osdu:wks:test:1.0.0")
        assert search_route.call_count == 2

    @respx.mock
    @pytest.mark.asyncio
    async def test_clear_cache(self):
        """clear_cache() should force fresh fetches on next call."""
        route = respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )

        client = make_client()
        await client.search(kind="osdu:wks:test:1.0.0")
        assert route.call_count == 1

        client.clear_cache()

        await client.search(kind="osdu:wks:test:1.0.0")
        assert route.call_count == 2

    def test_cache_stats(self):
        """Client should expose cache stats."""
        client = make_client()
        stats = client.cache_stats()
        assert "hits" in stats
        assert "misses" in stats
        assert "size" in stats


# =============================================================================
# Clear Cache API Endpoint
# =============================================================================

class TestClearCacheEndpoint:
    @pytest.fixture
    def app_client(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.api.osdu_settings import router
        from app.osdu_client import set_osdu_client, reset_osdu_client

        app = FastAPI()
        app.include_router(router)
        set_osdu_client(make_client())
        yield TestClient(app)
        reset_osdu_client()

    def test_clear_cache_endpoint(self, app_client):
        """POST /api/settings/osdu/clear-cache should return success."""
        resp = app_client.post("/api/settings/osdu/clear-cache")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    def test_cache_stats_endpoint(self, app_client):
        """GET /api/settings/osdu/cache-stats should return cache statistics."""
        resp = app_client.get("/api/settings/osdu/cache-stats")
        assert resp.status_code == 200
        data = resp.json()
        assert "hits" in data
        assert "misses" in data
