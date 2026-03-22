"""
OSDU Client — Async HTTP Client for OSDU Platform Services

Wraps Search, Storage, Schema, and Seismic DDMS APIs.
Follows the same patterns as scaleout_client.py and datahub_client.py.

Usage:
    client = OSDUClient(base_url="https://bluwareadme.energy.azure.com",
                        data_partition_id="opendes",
                        token_provider=provider)
    results = await client.search(kind="osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0")
"""

import hashlib
import json as json_mod
import logging
from typing import Dict, List, Any, Optional

import httpx

from .osdu_auth import TokenProvider
from .osdu_cache import TTLCache
from .models.osdu import (
    OSDUSearchRequest,
    OSDUSearchResponse,
    OSDUStorageResponse,
    SeismicSurvey,
    SeismicDataset,
)

logger = logging.getLogger("osdu-client")


class OSDUClient:
    """Async client for OSDU Platform APIs."""

    def __init__(
        self,
        base_url: str,
        data_partition_id: str = "opendes",
        token_provider: Optional[TokenProvider] = None,
        timeout: float = 60.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.data_partition_id = data_partition_id
        self.token_provider = token_provider
        self.timeout = timeout
        # Singleton pooled client — reuses TCP connections across requests
        self._client = httpx.AsyncClient(
            verify=False,
            timeout=timeout,
            follow_redirects=True,
        )
        # In-memory TTL cache for read operations
        self._cache = TTLCache(default_ttl=60.0)

    async def _get_headers(self) -> Dict[str, str]:
        """Build request headers with current auth token."""
        headers = {
            "Content-Type": "application/json",
            "Data-Partition-Id": self.data_partition_id,
        }
        if self.token_provider:
            token = await self.token_provider.get_token()
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        json: Optional[Dict] = None,
        params: Optional[Dict] = None,
    ) -> Any:
        """Make an API request to OSDU."""
        url = f"{self.base_url}{path}"
        headers = await self._get_headers()
        response = await self._client.request(
            method, url, json=json, params=params, headers=headers
        )
        if response.status_code >= 400:
            try:
                error_body = response.json()
            except Exception:
                error_body = response.text
            logger.error(f"OSDU API error {response.status_code} {method} {path}: {error_body}")
            response.raise_for_status()
        if response.status_code == 204:
            return {"success": True}
        return response.json()

    # =========================================================================
    # Cache helpers
    # =========================================================================

    def _cache_key(self, *parts) -> str:
        """Build a deterministic cache key from arguments."""
        raw = json_mod.dumps(parts, sort_keys=True, default=str)
        return hashlib.md5(raw.encode()).hexdigest()

    def clear_cache(self) -> None:
        """Clear all cached data."""
        self._cache.clear()

    def cache_stats(self) -> Dict[str, Any]:
        """Return cache hit/miss statistics."""
        return self._cache.stats()

    # =========================================================================
    # Search Service
    # =========================================================================

    async def search(
        self,
        kind: str,
        query: str = "*",
        limit: int = 100,
        offset: int = 0,
        returned_fields: Optional[List[str]] = None,
    ) -> OSDUSearchResponse:
        """Query OSDU Search Service."""
        cache_key = self._cache_key("search", kind, query, limit, offset, returned_fields)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        body: Dict[str, Any] = {
            "kind": kind,
            "query": query,
            "limit": limit,
            "offset": offset,
        }
        if returned_fields:
            body["returnedFields"] = returned_fields
        data = await self._request("POST", "/api/search/v2/query", json=body)
        result = OSDUSearchResponse(**data)
        self._cache.set(cache_key, result)
        return result

    async def search_seismic_surveys(
        self,
        name_filter: Optional[str] = None,
        limit: int = 100,
    ) -> List[SeismicSurvey]:
        """Search for seismic acquisition surveys, mapped to GeoAgent model."""
        query = f'data.Name: "{name_filter}"' if name_filter else "*"
        response = await self.search(
            kind="osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0",
            query=query,
            limit=limit,
        )
        return [SeismicSurvey.from_osdu_record(r) for r in response.results]

    # =========================================================================
    # Storage Service
    # =========================================================================

    async def get_record(self, record_id: str) -> Dict[str, Any]:
        """Retrieve a single record by ID."""
        return await self._request("GET", f"/api/storage/v2/records/{record_id}")

    async def create_records(self, records: List[Dict[str, Any]]) -> OSDUStorageResponse:
        """Create or update records via Storage Service."""
        data = await self._request("PUT", "/api/storage/v2/records", json=records)
        # Invalidate search cache — new records should be discoverable
        self._cache.clear()
        return OSDUStorageResponse(**data)

    async def delete_record(self, record_id: str) -> Dict[str, Any]:
        """Logically delete a record."""
        result = await self._request("POST", f"/api/storage/v2/records/{record_id}:delete")
        self._cache.clear()
        return result

    # =========================================================================
    # Seismic DDMS
    # =========================================================================

    async def sdms_list_subprojects(self) -> List[Dict[str, Any]]:
        """List subprojects in Seismic DDMS."""
        cache_key = self._cache_key("sdms_subprojects")
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        result = await self._request(
            "GET", f"/seistore-svc/api/v3/subproject/tenant/{self.data_partition_id}"
        )
        self._cache.set(cache_key, result)
        return result

    async def sdms_list_datasets(self, subproject: str) -> List[SeismicDataset]:
        """List seismic datasets in a subproject."""
        cache_key = self._cache_key("sdms_datasets", subproject)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        data = await self._request(
            "GET",
            f"/seistore-svc/api/v3/dataset/tenant/{self.data_partition_id}/subproject/{subproject}",
        )
        # SDMS may return a list directly or {"datasets": [...]}
        if isinstance(data, list):
            datasets = data
        else:
            datasets = data.get("datasets", [])
        result = [
            SeismicDataset(
                name=d.get("name", "") if isinstance(d, dict) else str(d),
                subproject=subproject,
                path=d.get("path", "") if isinstance(d, dict) else "",
                sd_url=f"sd://{self.data_partition_id}/{subproject}/{d.get('name', '') if isinstance(d, dict) else d}",
                metadata=d if isinstance(d, dict) else {"name": str(d)},
            )
            for d in datasets
        ]
        self._cache.set(cache_key, result)
        return result

    async def sdms_get_dataset(self, subproject: str, dataset_name: str) -> Dict[str, Any]:
        """Get metadata for a specific dataset."""
        return await self._request(
            "GET",
            f"/seistore-svc/api/v3/dataset/tenant/{self.data_partition_id}/subproject/{subproject}/dataset/{dataset_name}",
        )

    def get_sdms_connection_string(self) -> str:
        """Build OpenVDS connection string for sd:// access."""
        return f"SdAuthorityUrl={self.base_url}/seistore-svc/api/v3;SdApiKey="

    # =========================================================================
    # Health / Connectivity
    # =========================================================================

    async def test_connection(self) -> Dict[str, Any]:
        """Test connectivity to OSDU services."""
        try:
            await self.search(kind="osdu:wks:master-data--Well:1.0.0", limit=1)
            return {"connected": True, "message": "Successfully connected to OSDU"}
        except Exception as e:
            return {"connected": False, "message": str(e)}


# =============================================================================
# Singleton
# =============================================================================

_osdu_client: Optional[OSDUClient] = None


def get_osdu_client() -> Optional[OSDUClient]:
    """Get the OSDU client singleton."""
    return _osdu_client


def set_osdu_client(client: OSDUClient) -> None:
    """Set the OSDU client singleton."""
    global _osdu_client
    _osdu_client = client


def reset_osdu_client() -> None:
    """Reset the OSDU client singleton."""
    global _osdu_client
    _osdu_client = None
