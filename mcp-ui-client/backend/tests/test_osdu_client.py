"""
Tests for OSDU Client — RED PHASE

Tests the OSDUClient contract: Search, Storage, SDMS, connectivity.
All tests should FAIL until implementation is complete.
"""

import pytest
import httpx
import respx

from app.osdu_client import (
    OSDUClient,
    get_osdu_client,
    set_osdu_client,
    reset_osdu_client,
)
from app.osdu_auth import ManualTokenProvider
from app.models.osdu import OSDUSearchResponse, OSDUStorageResponse, SeismicSurvey

from tests.conftest import (
    OSDU_BASE_URL,
    OSDU_PARTITION,
    FAKE_ACCESS_TOKEN,
)


# =============================================================================
# Helpers
# =============================================================================

def make_client(token: str = FAKE_ACCESS_TOKEN) -> OSDUClient:
    """Create a client with a manual token provider for testing."""
    return OSDUClient(
        base_url=OSDU_BASE_URL,
        data_partition_id=OSDU_PARTITION,
        token_provider=ManualTokenProvider(token=token),
    )


# =============================================================================
# Request Infrastructure
# =============================================================================

class TestOSDUClientRequest:
    @respx.mock
    @pytest.mark.asyncio
    async def test_request_injects_auth_header(self):
        """All requests must include Authorization: Bearer <token>."""
        route = respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )

        client = make_client()
        await client.search(kind="osdu:wks:test:1.0.0")

        assert route.calls[0].request.headers["authorization"] == f"Bearer {FAKE_ACCESS_TOKEN}"

    @respx.mock
    @pytest.mark.asyncio
    async def test_request_injects_partition_header(self):
        """All requests must include Data-Partition-Id header."""
        route = respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )

        client = make_client()
        await client.search(kind="osdu:wks:test:1.0.0")

        assert route.calls[0].request.headers["data-partition-id"] == OSDU_PARTITION

    @respx.mock
    @pytest.mark.asyncio
    async def test_request_raises_on_http_error(self):
        """HTTP 4xx/5xx responses should raise."""
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(403, json={"error": "Forbidden"})
        )

        client = make_client()
        with pytest.raises(Exception):
            await client.search(kind="osdu:wks:test:1.0.0")

    @respx.mock
    @pytest.mark.asyncio
    async def test_request_raises_on_network_error(self):
        """Network errors should raise."""
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            side_effect=httpx.ConnectError("refused")
        )

        client = make_client()
        with pytest.raises(Exception):
            await client.search(kind="osdu:wks:test:1.0.0")


# =============================================================================
# Search Service
# =============================================================================

class TestOSDUClientSearch:
    @respx.mock
    @pytest.mark.asyncio
    async def test_search_posts_to_correct_endpoint(self):
        """Search must POST to /api/search/v2/query."""
        route = respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )

        client = make_client()
        await client.search(kind="osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0")

        assert route.called

    @respx.mock
    @pytest.mark.asyncio
    async def test_search_sends_kind_in_body(self):
        """Search request body must include the kind field."""
        route = respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )

        client = make_client()
        await client.search(kind="osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0")

        import json
        body = json.loads(route.calls[0].request.content)
        assert body["kind"] == "osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0"

    @respx.mock
    @pytest.mark.asyncio
    async def test_search_returns_typed_response(self, sample_search_response):
        """Search should return OSDUSearchResponse."""
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json=sample_search_response)
        )

        client = make_client()
        result = await client.search(kind="osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0")

        assert isinstance(result, OSDUSearchResponse)
        assert result.totalCount == 1

    @respx.mock
    @pytest.mark.asyncio
    async def test_search_with_query_and_limit(self):
        """Search should pass query, limit, offset in the request body."""
        route = respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )

        client = make_client()
        await client.search(
            kind="osdu:wks:test:1.0.0",
            query='data.Name: "Volve"',
            limit=50,
            offset=10,
        )

        import json
        body = json.loads(route.calls[0].request.content)
        assert body["query"] == 'data.Name: "Volve"'
        assert body["limit"] == 50
        assert body["offset"] == 10

    @respx.mock
    @pytest.mark.asyncio
    async def test_search_seismic_surveys(self, sample_search_response):
        """search_seismic_surveys should return List[SeismicSurvey]."""
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json=sample_search_response)
        )

        client = make_client()
        surveys = await client.search_seismic_surveys(name_filter="Volve")

        assert len(surveys) == 1
        assert isinstance(surveys[0], SeismicSurvey)
        assert surveys[0].name == "Volve ST0202"
        assert surveys[0].source == "osdu"


# =============================================================================
# Storage Service
# =============================================================================

class TestOSDUClientStorage:
    @respx.mock
    @pytest.mark.asyncio
    async def test_get_record(self, sample_seismic_survey):
        """get_record should GET /api/storage/v2/records/{id}."""
        record_id = sample_seismic_survey["id"]
        respx.get(f"{OSDU_BASE_URL}/api/storage/v2/records/{record_id}").mock(
            return_value=httpx.Response(200, json=sample_seismic_survey)
        )

        client = make_client()
        result = await client.get_record(record_id)

        assert result["id"] == record_id

    @respx.mock
    @pytest.mark.asyncio
    async def test_create_records(self, sample_activity_record):
        """create_records should PUT to /api/storage/v2/records."""
        respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": [sample_activity_record["id"]],
            })
        )

        client = make_client()
        result = await client.create_records([sample_activity_record])

        assert isinstance(result, OSDUStorageResponse)
        assert result.recordCount == 1

    @respx.mock
    @pytest.mark.asyncio
    async def test_delete_record(self):
        """delete_record should POST to /api/storage/v2/records/{id}:delete."""
        record_id = "opendes:test:record-1"
        respx.post(f"{OSDU_BASE_URL}/api/storage/v2/records/{record_id}:delete").mock(
            return_value=httpx.Response(204)
        )

        client = make_client()
        result = await client.delete_record(record_id)
        assert result.get("success") is True


# =============================================================================
# Seismic DDMS
# =============================================================================

class TestOSDUClientSDMS:
    @respx.mock
    @pytest.mark.asyncio
    async def test_sdms_list_subprojects(self):
        """Should GET subprojects from SDMS endpoint."""
        respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/subproject/tenant/{OSDU_PARTITION}"
        ).mock(
            return_value=httpx.Response(200, json=[
                {"name": "seismic-surveys", "ltag": "legal-tag"},
            ])
        )

        client = make_client()
        result = await client.sdms_list_subprojects()

        assert len(result) == 1
        assert result[0]["name"] == "seismic-surveys"

    def test_get_sdms_connection_string(self):
        """Should build valid OpenVDS connection string."""
        client = make_client()
        conn_str = client.get_sdms_connection_string()

        assert "SdAuthorityUrl=" in conn_str
        assert OSDU_BASE_URL in conn_str

    @respx.mock
    @pytest.mark.asyncio
    async def test_sdms_list_datasets(self):
        """Should list datasets as SeismicDataset models."""
        respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/dataset/tenant/{OSDU_PARTITION}/subproject/surveys"
        ).mock(
            return_value=httpx.Response(200, json={
                "datasets": [{"name": "volve3d.vds", "path": "/surveys/volve3d.vds"}]
            })
        )

        client = make_client()
        datasets = await client.sdms_list_datasets("surveys")

        assert len(datasets) >= 1


# =============================================================================
# Connectivity
# =============================================================================

class TestOSDUClientConnectivity:
    @respx.mock
    @pytest.mark.asyncio
    async def test_test_connection_success(self):
        """test_connection should return connected=True on success."""
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )

        client = make_client()
        result = await client.test_connection()

        assert result["connected"] is True

    @respx.mock
    @pytest.mark.asyncio
    async def test_test_connection_failure(self):
        """test_connection should return connected=False on failure."""
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            side_effect=httpx.ConnectError("refused")
        )

        client = make_client()
        result = await client.test_connection()

        assert result["connected"] is False


# =============================================================================
# Singleton
# =============================================================================

class TestOSDUClientSingleton:
    def setup_method(self):
        reset_osdu_client()

    def teardown_method(self):
        reset_osdu_client()

    def test_initially_none(self):
        assert get_osdu_client() is None

    def test_set_and_get(self):
        client = make_client()
        set_osdu_client(client)
        assert get_osdu_client() is client

    def test_reset_clears(self):
        set_osdu_client(make_client())
        reset_osdu_client()
        assert get_osdu_client() is None
