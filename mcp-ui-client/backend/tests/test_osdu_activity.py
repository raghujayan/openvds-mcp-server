"""
Tests for OSDU Activity Manager — RED PHASE

Tests Activity record creation, lineage linking, DAG traversal, and granularity.
All tests should FAIL until implementation is complete.
"""

import pytest
import httpx
import respx

from app.osdu_activity import (
    ActivityManager,
    get_activity_manager,
    set_activity_manager,
    reset_activity_manager,
)
from app.osdu_client import OSDUClient
from app.osdu_auth import ManualTokenProvider
from app.models.osdu import (
    ActivityRecord,
    ActivityParameter,
    ActivityGranularity,
    LineageDAG,
)

from tests.conftest import OSDU_BASE_URL, OSDU_PARTITION, FAKE_ACCESS_TOKEN


def make_manager(
    granularity: ActivityGranularity = ActivityGranularity.SUMMARY,
) -> ActivityManager:
    """Create an ActivityManager with a mock client for testing."""
    client = OSDUClient(
        base_url=OSDU_BASE_URL,
        data_partition_id=OSDU_PARTITION,
        token_provider=ManualTokenProvider(token=FAKE_ACCESS_TOKEN),
    )
    return ActivityManager(
        client=client,
        data_partition_id=OSDU_PARTITION,
        granularity=granularity,
    )


# =============================================================================
# Granularity Control
# =============================================================================

class TestActivityGranularity:
    def test_should_log_off(self):
        manager = make_manager(ActivityGranularity.OFF)
        assert manager.should_log() is False

    def test_should_log_summary(self):
        manager = make_manager(ActivityGranularity.SUMMARY)
        assert manager.should_log() is True

    def test_should_log_full(self):
        manager = make_manager(ActivityGranularity.FULL)
        assert manager.should_log() is True


# =============================================================================
# ACL / Legal Defaults
# =============================================================================

class TestActivityDefaults:
    def test_build_acl(self):
        manager = make_manager()
        acl = manager._build_acl()
        assert f"data.default.viewers@{OSDU_PARTITION}.dataservices.energy" in acl.viewers
        assert f"data.default.owners@{OSDU_PARTITION}.dataservices.energy" in acl.owners

    def test_build_legal(self):
        manager = make_manager()
        legal = manager._build_legal()
        assert f"{OSDU_PARTITION}-public-usa-dataset" in legal.legaltags


# =============================================================================
# Activity Creation
# =============================================================================

class TestActivityCreation:
    @respx.mock
    @pytest.mark.asyncio
    async def test_create_activity_returns_id(self):
        """create_activity should return the OSDU record ID."""
        record_id = f"{OSDU_PARTITION}:work-product-component--Activity:new-001"
        respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": [record_id],
            })
        )

        manager = make_manager()
        activity = ActivityRecord(
            name="Test Operation",
            description="Testing activity creation",
        )
        result_id = await manager.create_activity(activity)

        assert result_id == record_id

    @respx.mock
    @pytest.mark.asyncio
    async def test_create_activity_sends_correct_kind(self):
        """Activity records must use kind work-product-component--Activity:1.2.0."""
        route = respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": ["opendes:activity:1"],
            })
        )

        manager = make_manager()
        await manager.create_activity(ActivityRecord(name="Test"))

        import json
        body = json.loads(route.calls[0].request.content)
        assert len(body) == 1
        assert body[0]["kind"] == "osdu:wks:work-product-component--Activity:1.2.0"

    @respx.mock
    @pytest.mark.asyncio
    async def test_create_activity_with_parent_sets_ancestry(self):
        """When parent_activity_id is set, ancestry.parents should include it."""
        route = respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": ["opendes:activity:child"],
            })
        )

        manager = make_manager()
        await manager.create_activity(
            ActivityRecord(name="Child Op"),
            parent_activity_id="opendes:activity:parent",
        )

        import json
        body = json.loads(route.calls[0].request.content)
        assert "opendes:activity:parent" in body[0]["ancestry"]["parents"]

    @respx.mock
    @pytest.mark.asyncio
    async def test_create_activity_includes_parameters(self):
        """Activity parameters should be serialized in the data block."""
        route = respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": ["opendes:activity:1"],
            })
        )

        manager = make_manager()
        activity = ActivityRecord(
            name="Query Op",
            parameters=[
                ActivityParameter(
                    Title="User Query",
                    Index=0,
                    StringParameter="Show Volve data",
                    ParameterKindID="osdu:reference-data--ParameterKind:input",
                ),
            ],
        )
        await manager.create_activity(activity)

        import json
        body = json.loads(route.calls[0].request.content)
        params = body[0]["data"]["Parameters"]
        assert len(params) == 1
        assert params[0]["Title"] == "User Query"


# =============================================================================
# Lineage
# =============================================================================

class TestLineageRetrieval:
    @respx.mock
    @pytest.mark.asyncio
    async def test_get_activity(self, sample_activity_record):
        """get_activity should retrieve a single Activity record."""
        record_id = sample_activity_record["id"]
        respx.get(f"{OSDU_BASE_URL}/api/storage/v2/records/{record_id}").mock(
            return_value=httpx.Response(200, json=sample_activity_record)
        )

        manager = make_manager()
        result = await manager.get_activity(record_id)

        assert result["data"]["Name"] == "Test AI Operation"

    @respx.mock
    @pytest.mark.asyncio
    async def test_get_lineage_chain_returns_dag(self):
        """get_lineage_chain should return a LineageDAG."""
        # Root activity
        root = {
            "id": f"{OSDU_PARTITION}:activity:root",
            "kind": "osdu:wks:work-product-component--Activity:1.2.0",
            "ancestry": {"parents": []},
            "data": {"Name": "Root"},
        }
        # Child activity
        child = {
            "id": f"{OSDU_PARTITION}:activity:child",
            "kind": "osdu:wks:work-product-component--Activity:1.2.0",
            "ancestry": {"parents": [f"{OSDU_PARTITION}:activity:root:1"]},
            "data": {"Name": "Child", "PriorActivityIDs": [f"{OSDU_PARTITION}:activity:root"]},
        }

        # Mock: get child first, then get root via ancestry
        respx.get(f"{OSDU_BASE_URL}/api/storage/v2/records/{child['id']}").mock(
            return_value=httpx.Response(200, json=child)
        )
        respx.get(f"{OSDU_BASE_URL}/api/storage/v2/records/{root['id']}").mock(
            return_value=httpx.Response(200, json=root)
        )

        manager = make_manager()
        dag = await manager.get_lineage_chain(child["id"])

        assert isinstance(dag, LineageDAG)
        assert len(dag.nodes) >= 2


# =============================================================================
# Singleton
# =============================================================================

class TestActivityManagerSingleton:
    def setup_method(self):
        reset_activity_manager()

    def teardown_method(self):
        reset_activity_manager()

    def test_initially_none(self):
        assert get_activity_manager() is None

    def test_set_and_get(self):
        manager = make_manager()
        set_activity_manager(manager)
        assert get_activity_manager() is manager

    def test_reset_clears(self):
        set_activity_manager(make_manager())
        reset_activity_manager()
        assert get_activity_manager() is None
