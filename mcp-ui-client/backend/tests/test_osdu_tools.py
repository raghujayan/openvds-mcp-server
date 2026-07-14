"""
Tests for OSDU Tools API — RED PHASE

Tests Claude tool endpoints for OSDU platform operations:
Search, Storage, SDMS, Activity logging, Lineage queries.
All tests should FAIL until implementation is complete.
"""

import json
import pytest
import httpx
import respx

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.osdu_tools import router
from app.osdu_client import OSDUClient, set_osdu_client, reset_osdu_client
from app.osdu_activity import (
    ActivityManager,
    set_activity_manager,
    reset_activity_manager,
)
from app.osdu_auth import ManualTokenProvider
from app.models.osdu import ActivityGranularity

from tests.conftest import (
    OSDU_BASE_URL,
    OSDU_PARTITION,
    FAKE_ACCESS_TOKEN,
)


# =============================================================================
# Helpers
# =============================================================================

def make_client() -> OSDUClient:
    return OSDUClient(
        base_url=OSDU_BASE_URL,
        data_partition_id=OSDU_PARTITION,
        token_provider=ManualTokenProvider(token=FAKE_ACCESS_TOKEN),
    )


def make_manager(client: OSDUClient) -> ActivityManager:
    return ActivityManager(
        client=client,
        data_partition_id=OSDU_PARTITION,
        granularity=ActivityGranularity.SUMMARY,
    )


@pytest.fixture
def app_client():
    """Create a FastAPI test client with OSDU tools router and mocked singletons."""
    app = FastAPI()
    app.include_router(router)

    client = make_client()
    manager = make_manager(client)

    set_osdu_client(client)
    set_activity_manager(manager)

    yield TestClient(app)

    reset_osdu_client()
    reset_activity_manager()


# =============================================================================
# Search Tools
# =============================================================================

class TestOSDUSearchSurveysTool:
    @respx.mock
    def test_search_surveys_returns_results(self, app_client, sample_search_response):
        """POST /api/tools/osdu/search-surveys should return survey list."""
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json=sample_search_response)
        )

        resp = app_client.post("/api/tools/osdu/search-surveys", json={
            "name_filter": "Volve",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "surveys" in data
        assert len(data["surveys"]) >= 1

    @respx.mock
    def test_search_surveys_empty(self, app_client):
        """Should return empty list when no surveys match."""
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )

        resp = app_client.post("/api/tools/osdu/search-surveys", json={})
        assert resp.status_code == 200
        assert resp.json()["surveys"] == []

    @respx.mock
    def test_search_surveys_with_limit(self, app_client):
        """Should respect limit parameter."""
        route = respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )

        resp = app_client.post("/api/tools/osdu/search-surveys", json={
            "limit": 10,
        })
        assert resp.status_code == 200


class TestOSDUSearchRecordsTool:
    @respx.mock
    def test_search_records_by_kind(self, app_client):
        """POST /api/tools/osdu/search-records should search by kind."""
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [{"id": "test:1"}], "totalCount": 1})
        )

        resp = app_client.post("/api/tools/osdu/search-records", json={
            "kind": "osdu:wks:master-data--Well:1.0.0",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["totalCount"] == 1

    @respx.mock
    def test_search_records_with_query(self, app_client):
        """Should pass query string to OSDU search."""
        route = respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )

        resp = app_client.post("/api/tools/osdu/search-records", json={
            "kind": "osdu:wks:master-data--Well:1.0.0",
            "query": 'data.Name: "Volve"',
            "limit": 50,
            "offset": 10,
        })
        assert resp.status_code == 200

    def test_search_records_requires_kind(self, app_client):
        """Should reject request without kind field."""
        resp = app_client.post("/api/tools/osdu/search-records", json={})
        assert resp.status_code == 422  # validation error

    @respx.mock
    def test_search_records_by_verity_session_id(self, app_client):
        """VERITY demo: query by session_id via Parameters.StringParameter.

        Locks in the contract used by the in-app OSDU Search UI preset.
        If this breaks, the 'This session' preset button stops working.
        """
        captured = {}

        def capture(request):
            captured["body"] = json.loads(request.content)
            return httpx.Response(200, json={
                "results": [
                    {"id": "opendes:wpc--Activity:a:1", "data": {"Name": "Extract inline"}},
                    {"id": "opendes:wpc--Activity:b:1", "data": {"Name": "SNR compute"}},
                ],
                "totalCount": 2,
            })

        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(side_effect=capture)

        resp = app_client.post("/api/tools/osdu/search-records", json={
            "kind": "*:*:work-product-component--Activity:*",
            "query": 'data.Parameters.StringParameter:"sess-demo-001"',
            "limit": 100,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["totalCount"] == 2
        assert captured["body"]["query"] == 'data.Parameters.StringParameter:"sess-demo-001"'
        assert captured["body"]["kind"] == "*:*:work-product-component--Activity:*"

    @respx.mock
    def test_search_records_by_verity_source(self, app_client):
        """VERITY demo: 'All VERITY records' preset — query by data.Source."""
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )
        resp = app_client.post("/api/tools/osdu/search-records", json={
            "kind": "*:*:work-product-component--Activity:*",
            "query": 'data.Source:"GeoAgent/VERITY"',
            "limit": 50,
        })
        assert resp.status_code == 200


class TestOSDUGetRecordTool:
    @respx.mock
    def test_get_record_by_id(self, app_client, sample_seismic_survey):
        """POST /api/tools/osdu/get-record should return a single record."""
        record_id = sample_seismic_survey["id"]
        respx.get(f"{OSDU_BASE_URL}/api/storage/v2/records/{record_id}").mock(
            return_value=httpx.Response(200, json=sample_seismic_survey)
        )

        resp = app_client.post("/api/tools/osdu/get-record", json={
            "record_id": record_id,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["record"]["id"] == record_id

    def test_get_record_requires_id(self, app_client):
        """Should reject request without record_id."""
        resp = app_client.post("/api/tools/osdu/get-record", json={})
        assert resp.status_code == 422


# =============================================================================
# SDMS Tools
# =============================================================================

class TestOSDUSDMSTools:
    @respx.mock
    def test_list_subprojects(self, app_client):
        """POST /api/tools/osdu/list-subprojects should return subproject list."""
        respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/subproject/tenant/{OSDU_PARTITION}"
        ).mock(
            return_value=httpx.Response(200, json=[
                {"name": "seismic-surveys", "ltag": "legal-tag"},
            ])
        )

        resp = app_client.post("/api/tools/osdu/list-subprojects", json={})
        assert resp.status_code == 200
        data = resp.json()
        assert "subprojects" in data
        assert len(data["subprojects"]) == 1

    @respx.mock
    def test_list_datasets(self, app_client):
        """POST /api/tools/osdu/list-datasets should return dataset list."""
        respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/dataset/tenant/{OSDU_PARTITION}/subproject/surveys"
        ).mock(
            return_value=httpx.Response(200, json={
                "datasets": [{"name": "volve3d.vds", "path": "/surveys/volve3d.vds"}]
            })
        )

        resp = app_client.post("/api/tools/osdu/list-datasets", json={
            "subproject": "surveys",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "datasets" in data
        assert len(data["datasets"]) >= 1


# =============================================================================
# Activity / Lineage Tools
# =============================================================================

class TestOSDUActivityTools:
    @respx.mock
    def test_log_activity(self, app_client):
        """POST /api/tools/osdu/log-activity should create an activity record."""
        record_id = f"{OSDU_PARTITION}:work-product-component--Activity:new-001"
        respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": [record_id],
            })
        )

        resp = app_client.post("/api/tools/osdu/log-activity", json={
            "name": "Seismic Survey Search",
            "description": "User searched for Volve surveys",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["activity_id"] == record_id

    @respx.mock
    def test_log_activity_with_parent(self, app_client):
        """Should support parent_activity_id for lineage chaining."""
        record_id = f"{OSDU_PARTITION}:work-product-component--Activity:child-001"
        respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": [record_id],
            })
        )

        resp = app_client.post("/api/tools/osdu/log-activity", json={
            "name": "Seismic Data Retrieval",
            "parent_activity_id": f"{OSDU_PARTITION}:activity:parent-001",
        })
        assert resp.status_code == 200
        assert resp.json()["activity_id"] == record_id

    def test_log_activity_requires_name(self, app_client):
        """Should reject request without name field."""
        resp = app_client.post("/api/tools/osdu/log-activity", json={})
        assert resp.status_code == 422


class TestOSDULineageTools:
    @respx.mock
    def test_get_lineage(self, app_client):
        """POST /api/tools/osdu/get-lineage should return a lineage DAG."""
        activity_id = f"{OSDU_PARTITION}:activity:test-001"
        respx.get(f"{OSDU_BASE_URL}/api/storage/v2/records/{activity_id}").mock(
            return_value=httpx.Response(200, json={
                "id": activity_id,
                "kind": "osdu:wks:work-product-component--Activity:1.2.0",
                "ancestry": {"parents": []},
                "data": {"Name": "Root Operation"},
            })
        )

        resp = app_client.post("/api/tools/osdu/get-lineage", json={
            "activity_id": activity_id,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "nodes" in data
        assert len(data["nodes"]) >= 1

    def test_get_lineage_requires_activity_id(self, app_client):
        """Should reject request without activity_id."""
        resp = app_client.post("/api/tools/osdu/get-lineage", json={})
        assert resp.status_code == 422


# =============================================================================
# Tool Definitions
# =============================================================================

class TestOSDUToolDefinitions:
    def test_get_tool_definitions_returns_list(self):
        """get_osdu_tool_definitions should return a list of tool schemas."""
        from app.api.osdu_tools import get_osdu_tool_definitions
        tools = get_osdu_tool_definitions()
        assert isinstance(tools, list)
        assert len(tools) >= 5  # at least 5 tools

    def test_tool_definitions_have_required_fields(self):
        """Each tool should have name, description, input_schema."""
        from app.api.osdu_tools import get_osdu_tool_definitions
        tools = get_osdu_tool_definitions()
        for tool in tools:
            assert "name" in tool, f"Tool missing 'name': {tool}"
            assert "description" in tool, f"Tool missing 'description': {tool}"
            assert "input_schema" in tool, f"Tool missing 'input_schema': {tool}"

    def test_tool_names_are_prefixed(self):
        """All OSDU tool names should start with 'osdu_'."""
        from app.api.osdu_tools import get_osdu_tool_definitions
        tools = get_osdu_tool_definitions()
        for tool in tools:
            assert tool["name"].startswith("osdu_"), f"Tool name not prefixed: {tool['name']}"


# =============================================================================
# Well Log Curve Resilience (Scenario 2/6 Fix #1)
# =============================================================================

class TestGetWellLogsCurveResilience:
    """DDMS returns 404 when ANY requested curve doesn't exist.
    The endpoint must retry without the bad curves instead of failing."""

    @respx.mock
    def test_retries_without_bad_curves_on_ddms_404(self, app_client):
        """When DDMS 404s with a curves error, retry without the bad curves."""
        import io
        import pandas as pd

        ddms_url = f"{OSDU_BASE_URL}/api/os-wellbore-ddms/ddms/v3/welllogs/opendes:work-product-component--WellLog:volve-15-9-f-11-t2-log/data"

        # First call with DTCO -> 404 with error identifying bad curve
        first_call = respx.get(ddms_url).mock(side_effect=[
            httpx.Response(404, json={"detail": "Bulk error: curves=['DTCO']"}),
            httpx.Response(200, content=self._make_parquet({"DEPTH": [100.0, 200.0], "DT": [50.0, 60.0], "RHOB": [2.3, 2.5]})),
        ])

        resp = app_client.post("/api/tools/osdu/get-well-logs", json={
            "well_name": "15/9-F-11 T2",
            "curves": ["DT", "RHOB", "DTCO"],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "error" not in data
        assert "DT" in data["curves"]
        assert "RHOB" in data["curves"]
        # Should have made 2 requests: original + retry
        assert first_call.call_count == 2

    @respx.mock
    def test_retries_without_curve_filter_when_all_curves_bad(self, app_client):
        """When DDMS 404s and we can't parse specific bad curves, retry with no filter."""
        ddms_url = f"{OSDU_BASE_URL}/api/os-wellbore-ddms/ddms/v3/welllogs/opendes:work-product-component--WellLog:volve-15-9-f-11-t2-log/data"

        respx.get(ddms_url).mock(side_effect=[
            httpx.Response(404, json={"detail": "Bulk error: curves=['DT', 'RHOB']"}),
            httpx.Response(200, content=self._make_parquet({"DEPTH": [100.0, 200.0], "GR": [80.0, 90.0]})),
        ])

        resp = app_client.post("/api/tools/osdu/get-well-logs", json={
            "well_name": "15/9-F-11 T2",
            "curves": ["DT", "RHOB"],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "error" not in data
        assert "GR" in data["curves"]

    @respx.mock
    def test_returns_error_when_retry_also_fails(self, app_client):
        """If both original and retry fail, return error."""
        ddms_url = f"{OSDU_BASE_URL}/api/os-wellbore-ddms/ddms/v3/welllogs/opendes:work-product-component--WellLog:volve-15-9-f-11-t2-log/data"

        respx.get(ddms_url).mock(side_effect=[
            httpx.Response(404, json={"detail": "Bulk error: curves=['DTCO']"}),
            httpx.Response(404, json={"detail": "Not found"}),
        ])

        resp = app_client.post("/api/tools/osdu/get-well-logs", json={
            "well_name": "15/9-F-11 T2",
            "curves": ["DT", "RHOB", "DTCO"],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "error" in data

    @respx.mock
    def test_no_retry_when_no_curves_requested(self, app_client):
        """When no curve filter was specified, don't retry — just return the error."""
        ddms_url = f"{OSDU_BASE_URL}/api/os-wellbore-ddms/ddms/v3/welllogs/opendes:work-product-component--WellLog:volve-15-9-f-11-t2-log/data"

        route = respx.get(ddms_url).mock(
            return_value=httpx.Response(404, json={"detail": "Not found"})
        )

        resp = app_client.post("/api/tools/osdu/get-well-logs", json={
            "well_name": "15/9-F-11 T2",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "error" in data
        assert route.call_count == 1

    @staticmethod
    def _make_parquet(data: dict) -> bytes:
        import io
        import pandas as pd
        buf = io.BytesIO()
        pd.DataFrame(data).to_parquet(buf)
        return buf.getvalue()


class TestGetWellLogsPerCurveStats:
    """Per-curve statistics in osdu_get_well_logs response.

    The response must include curve_stats with valid_count and valid_depth_range
    per curve so that Claude can distinguish expected data gaps (e.g. petrophysical
    logs only covering the logged interval) from data quality failures.
    """

    @staticmethod
    def _make_parquet(data: dict) -> bytes:
        import io
        import pandas as pd
        buf = io.BytesIO()
        pd.DataFrame(data).to_parquet(buf)
        return buf.getvalue()

    @respx.mock
    def test_curve_stats_present_in_response(self, app_client):
        """Response must include curve_stats dict keyed by curve name."""
        import numpy as np
        depth = [100.0, 200.0, 300.0, 400.0]
        dt = [float("nan"), float("nan"), 120.0, 130.0]  # valid only in bottom half
        gr = [50.0, 60.0, 70.0, 80.0]  # all valid

        ddms_url = f"{OSDU_BASE_URL}/api/os-wellbore-ddms/ddms/v3/welllogs/opendes:work-product-component--WellLog:volve-15-9-f-11-t2-log/data"
        respx.get(ddms_url).mock(return_value=httpx.Response(
            200, content=self._make_parquet({"DEPTH": depth, "DT": dt, "GR": gr}),
        ))

        resp = app_client.post("/api/tools/osdu/get-well-logs", json={
            "well_name": "15/9-F-11 T2",
        })
        data = resp.json()
        assert "curve_stats" in data, "Response must include curve_stats"

        # DT: 2 valid out of 4
        dt_stats = data["curve_stats"]["DT"]
        assert dt_stats["valid_count"] == 2
        assert dt_stats["total_count"] == 4
        assert dt_stats["valid_depth_range"][0] == pytest.approx(300.0)
        assert dt_stats["valid_depth_range"][1] == pytest.approx(400.0)

        # GR: all 4 valid
        gr_stats = data["curve_stats"]["GR"]
        assert gr_stats["valid_count"] == 4
        assert gr_stats["total_count"] == 4
        assert gr_stats["valid_depth_range"][0] == pytest.approx(100.0)
        assert gr_stats["valid_depth_range"][1] == pytest.approx(400.0)

    @respx.mock
    def test_curve_stats_all_nan_shows_zero_valid(self, app_client):
        """A curve with all NaN should report valid_count=0 and null valid_depth_range."""
        depth = [100.0, 200.0, 300.0]
        bad_curve = [float("nan"), float("nan"), float("nan")]

        ddms_url = f"{OSDU_BASE_URL}/api/os-wellbore-ddms/ddms/v3/welllogs/opendes:work-product-component--WellLog:volve-15-9-f-11-t2-log/data"
        respx.get(ddms_url).mock(return_value=httpx.Response(
            200, content=self._make_parquet({"DEPTH": depth, "NPHI": bad_curve}),
        ))

        resp = app_client.post("/api/tools/osdu/get-well-logs", json={
            "well_name": "15/9-F-11 T2",
        })
        data = resp.json()
        stats = data["curve_stats"]["NPHI"]
        assert stats["valid_count"] == 0
        assert stats["valid_depth_range"] is None
