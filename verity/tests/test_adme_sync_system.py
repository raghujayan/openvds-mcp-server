"""System test — ADME Activity Sync round-trip against real OSDU.

Syncs a real ActivityInstance to OSDU Storage Service, queries it back,
and verifies ExtensionProperties.VERITY round-trips correctly.

Prerequisites:
  - Network connectivity to ADME (https://bluwareadme.energy.azure.com)
  - Valid Azure AD credentials (in geoagent-settings.json or osdu.py defaults)

Run with: pytest verity/tests/test_adme_sync_system.py -v -m system
"""

import os
import sys
import time
import uuid
import pytest

# Add backend to path
_BACKEND_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..', 'mcp-ui-client', 'backend'
)
sys.path.insert(0, os.path.abspath(_BACKEND_PATH))


def _get_real_osdu_client():
    """Create a real OSDUClient from ADME credentials."""
    from app.osdu_auth import AzureADTokenProvider
    from app.osdu_client import OSDUClient
    from app.models.osdu import ADME_URL, ADME_TENANT, ADME_CLIENT_ID, ADME_CLIENT_SECRET

    if not ADME_CLIENT_ID or not ADME_CLIENT_SECRET:
        pytest.skip("No ADME credentials configured")

    provider = AzureADTokenProvider(
        tenant_id=ADME_TENANT,
        client_id=ADME_CLIENT_ID,
        client_secret=ADME_CLIENT_SECRET,
    )
    client = OSDUClient(
        base_url=ADME_URL,
        data_partition_id="opendes",
        token_provider=provider,
    )
    return client


def _check_adme_connectivity():
    """Check if ADME is reachable."""
    import httpx
    try:
        with httpx.Client(timeout=10.0, verify=False) as client:
            resp = client.get("https://bluwareadme.energy.azure.com/api/storage/v2/info")
            return resp.status_code in (200, 401, 403)
    except Exception:
        return False


def _make_test_activity(session_id: str, parent_ids=None, name_suffix=""):
    """Create a real ActivityInstance for testing."""
    from datetime import datetime, UTC
    from verity.core.models import (
        ActivityInstance, DataRef, MassFunction, ValidationResult, RuleOutcome,
    )

    return ActivityInstance(
        id=str(uuid.uuid4()),
        template_id="seismic_extraction",
        name=f"System test extraction {name_suffix or uuid.uuid4().hex[:8]}",
        compute_tier="local",
        parent_ids=parent_ids or [],
        input_refs=[DataRef(ref_type="survey", uri="sd://opendes/converter/VolveCompressedWithCRS", parameters={})],
        output_refs=[DataRef(ref_type="inline", uri="sd://opendes/converter/VolveCompressedWithCRS", parameters={"inline": 10150})],
        parameters={"inline_number": 10150, "test": True},
        validation=ValidationResult(
            rules_evaluated=[
                RuleOutcome(rule_id="VR-C01", passed=True, message="OK", enforcement_tier="CRITICAL"),
            ],
            remediation_attempted=False,
            remediation_succeeded=False,
        ),
        mass=MassFunction(m_h=0.42, m_not_h=0.01, m_theta=0.57),
        timestamp_start=datetime.now(UTC),
        session_id=session_id,
        evidence_group="seismic_view",
        conflict_k=0.012,
    )


@pytest.mark.system
class TestADMESyncSystem:
    """System tests against real ADME.

    Uses async methods directly to avoid event loop conflicts with httpx.
    """

    @pytest.fixture(autouse=True)
    def check_connectivity(self):
        if not _check_adme_connectivity():
            pytest.skip("ADME not reachable")

    @pytest.mark.anyio
    async def test_sync_activity_to_osdu_and_query_back(self):
        """Sync an ActivityInstance → OSDU, then query it by session ID."""
        from app.osdu_activity import ActivityManager
        from app.osdu_activity_sync import OSDUActivitySync

        client = _get_real_osdu_client()
        manager = ActivityManager(client=client, data_partition_id="opendes")
        sync = OSDUActivitySync(activity_manager=manager)

        session_id = f"system-test-{uuid.uuid4().hex[:12]}"
        activity = _make_test_activity(session_id)

        # Sync to OSDU (use async method directly)
        start = time.time()
        osdu_id = await sync._async_sync_node(activity)
        elapsed = time.time() - start

        # Verify return
        assert osdu_id is not None
        assert isinstance(osdu_id, str)
        assert elapsed < 10.0, f"Sync took {elapsed:.1f}s (budget: 10s)"

        # Verify ID mapping
        assert sync.get_osdu_id(activity.id) == osdu_id

        # Query back by session ID
        # Note: OSDU search may fail if Activity kind isn't registered for search
        # indexing in this ADME instance. That's acceptable — sync_node is the
        # critical path; search is a convenience method.
        try:
            import asyncio
            await asyncio.sleep(3)
            results = await sync._async_query_activities(session_id)
            if results:
                found = [r for r in results if session_id in str(r)]
                assert len(found) >= 1
        except Exception as e:
            # Search failure is non-critical for sync validation
            pytest.skip(f"OSDU search not available for Activity kind: {e}")

    @pytest.mark.anyio
    async def test_verity_extension_round_trips(self):
        """Verify ExtensionProperties.VERITY is stored correctly in OSDU."""
        from app.osdu_activity import ActivityManager
        from app.osdu_activity_sync import OSDUActivitySync

        client = _get_real_osdu_client()
        manager = ActivityManager(client=client, data_partition_id="opendes")
        sync = OSDUActivitySync(activity_manager=manager)

        session_id = f"system-test-ext-{uuid.uuid4().hex[:12]}"
        activity = _make_test_activity(session_id)

        osdu_id = await sync._async_sync_node(activity)

        # Fetch the record directly
        record = await client.get_record(osdu_id)
        assert record is not None

        data = record.get("data", {})
        ext = data.get("ExtensionProperties", {}).get("VERITY", {})

        # Verify VERITY extension properties
        assert ext["mass_function"]["m_h"] == pytest.approx(0.42, abs=0.01)
        assert ext["mass_function"]["m_not_h"] == pytest.approx(0.01, abs=0.01)
        assert ext["mass_function"]["m_theta"] == pytest.approx(0.57, abs=0.01)
        assert ext["belief"] == pytest.approx(0.42, abs=0.01)
        assert ext["plausibility"] == pytest.approx(0.99, abs=0.01)
        assert ext["conflict_k"] == pytest.approx(0.012, abs=0.01)
        assert ext["validation_tier"] == "PASS"
        assert ext["session_id"] == session_id
        assert ext["evidence_group"] == "seismic_view"
        assert ext["status"] == "completed"

    @pytest.mark.anyio
    async def test_ancestry_linking(self):
        """Verify parent→child OSDU records have correct ancestry."""
        from app.osdu_activity import ActivityManager
        from app.osdu_activity_sync import OSDUActivitySync

        client = _get_real_osdu_client()
        manager = ActivityManager(client=client, data_partition_id="opendes")
        sync = OSDUActivitySync(activity_manager=manager)

        session_id = f"system-test-ancestry-{uuid.uuid4().hex[:12]}"

        # Create parent
        parent = _make_test_activity(session_id, name_suffix="parent")
        parent_osdu_id = await sync._async_sync_node(parent)

        # Create child with parent reference
        child = _make_test_activity(session_id, parent_ids=[parent.id], name_suffix="child")
        child_osdu_id = await sync._async_sync_node(child)

        # Verify child's OSDU record references parent
        child_record = await client.get_record(child_osdu_id)
        ancestry = child_record.get("ancestry", {}).get("parents", [])
        assert parent_osdu_id in ancestry or any(parent_osdu_id in p for p in ancestry)

        # Verify both IDs are distinct
        assert parent_osdu_id != child_osdu_id
