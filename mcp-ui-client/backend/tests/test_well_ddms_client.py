"""
Tests for Well DDMS Client — RED PHASE

Tests the async client for OSDU Wellbore DDMS v3 API.
Uses respx mocks for unit tests.
"""

import pytest
import httpx
import respx
import json

from app.well_ddms_client import (
    WellDDMSClient,
    WellRecord,
    WellboreRecord,
    WellLogRecord,
    MarkerSetRecord,
    TrajectoryRecord,
)
from app.osdu_auth import ManualTokenProvider

OSDU_BASE_URL = "https://bluwareadme.energy.azure.com"
DDMS_BASE = f"{OSDU_BASE_URL}/api/os-wellbore-ddms/ddms/v3"
PARTITION = "opendes"


def make_client() -> WellDDMSClient:
    return WellDDMSClient(
        base_url=OSDU_BASE_URL,
        data_partition_id=PARTITION,
        token_provider=ManualTokenProvider(token="test-token"),
    )


# =============================================================================
# Well CRUD
# =============================================================================

class TestWellOperations:
    @respx.mock
    @pytest.mark.asyncio
    async def test_create_well(self):
        """POST /ddms/v3/wells should create a well record."""
        route = respx.post(f"{DDMS_BASE}/wells").mock(
            return_value=httpx.Response(200, json=[
                {"id": f"{PARTITION}:master-data--Well:volve-f11"}
            ])
        )

        client = make_client()
        record = WellRecord(
            name="15/9-F-11 B",
            field_name="VOLVE",
            operator="Statoil",
            latitude=58.441,
            longitude=1.888,
        )
        result = await client.create_well(record)
        assert route.called
        assert "Well" in result["id"]

    @respx.mock
    @pytest.mark.asyncio
    async def test_create_wellbore(self):
        """POST /ddms/v3/wellbores should create a wellbore record."""
        route = respx.post(f"{DDMS_BASE}/wellbores").mock(
            return_value=httpx.Response(200, json=[
                {"id": f"{PARTITION}:master-data--Wellbore:volve-f11-b"}
            ])
        )

        client = make_client()
        record = WellboreRecord(
            name="15/9-F-11 B",
            well_id=f"{PARTITION}:master-data--Well:volve-f11",
            total_md=4732.0,
            total_tvd=3226.96,
        )
        result = await client.create_wellbore(record)
        assert route.called

    @respx.mock
    @pytest.mark.asyncio
    async def test_create_marker_set(self):
        """POST /ddms/v3/wellboremarkersets should create markers."""
        route = respx.post(f"{DDMS_BASE}/wellboremarkersets").mock(
            return_value=httpx.Response(200, json=[
                {"id": f"{PARTITION}:work-product-component--WellboreMarkerSet:f11-markers"}
            ])
        )

        client = make_client()
        record = MarkerSetRecord(
            name="F-11 B Formation Tops",
            wellbore_id=f"{PARTITION}:master-data--Wellbore:volve-f11-b",
            markers=[
                {"MarkerName": "Utsira Fm. Top", "MarkerMeasuredDepth": 884.84, "MarkerTrueVerticalDepth": 882.08},
            ],
        )
        result = await client.create_marker_set(record)
        assert route.called


# =============================================================================
# Record Building
# =============================================================================

class TestRecordBuilding:
    def test_well_record_to_osdu(self):
        """WellRecord should produce valid OSDU JSON."""
        record = WellRecord(
            name="15/9-F-11 B",
            field_name="VOLVE",
            operator="Statoil",
            latitude=58.441,
            longitude=1.888,
        )
        osdu = record.to_osdu_record(PARTITION)
        assert osdu["kind"] == "osdu:wks:master-data--Well:1.0.0"
        assert "id" in osdu
        assert osdu["data"]["FacilityName"] == "15/9-F-11 B"
        assert "acl" in osdu
        assert "legal" in osdu

    def test_well_record_deterministic_id(self):
        """Same input should produce same ID."""
        r1 = WellRecord(name="15/9-F-11 B", latitude=58.441, longitude=1.888)
        r2 = WellRecord(name="15/9-F-11 B", latitude=58.441, longitude=1.888)
        assert r1.to_osdu_record(PARTITION)["id"] == r2.to_osdu_record(PARTITION)["id"]

    def test_wellbore_references_well(self):
        """Wellbore OSDU record must reference parent well."""
        record = WellboreRecord(
            name="15/9-F-11 B",
            well_id=f"{PARTITION}:master-data--Well:volve-f11",
            total_md=4732.0,
        )
        osdu = record.to_osdu_record(PARTITION)
        assert osdu["data"]["WellID"] == f"{PARTITION}:master-data--Well:volve-f11"

    def test_marker_set_contains_formations(self):
        """MarkerSet OSDU record must contain marker entries."""
        record = MarkerSetRecord(
            name="F-11 Tops",
            wellbore_id="wb-id",
            markers=[
                {"MarkerName": "Utsira Fm. Top", "MarkerMeasuredDepth": 884.84},
                {"MarkerName": "Draupne Fm. Top", "MarkerMeasuredDepth": 3350.98},
            ],
        )
        osdu = record.to_osdu_record(PARTITION)
        markers = osdu["data"]["Markers"]
        assert len(markers) == 2
        assert markers[0]["MarkerName"] == "Utsira Fm. Top"
