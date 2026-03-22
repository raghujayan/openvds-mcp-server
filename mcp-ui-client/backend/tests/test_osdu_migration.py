"""
Tests for OSDU SDMS-to-Search Migration — RED PHASE

Tests the migration script that:
1. Reads SDMS datasets across subprojects
2. Creates SeismicAcquisitionSurvey records in OSDU Storage
3. Creates SeismicTraceData work-product-component records
4. Links them so Search Service indexes them
5. Reports migration results (created, skipped, failed)
"""

import pytest
import httpx
import respx
import json

from app.osdu_migration import (
    SDMSMigrator,
    MigrationResult,
    build_survey_record,
    build_trace_data_record,
)
from app.osdu_client import OSDUClient
from app.osdu_auth import ManualTokenProvider

from tests.conftest import OSDU_BASE_URL, OSDU_PARTITION, FAKE_ACCESS_TOKEN


def make_client() -> OSDUClient:
    return OSDUClient(
        base_url=OSDU_BASE_URL,
        data_partition_id=OSDU_PARTITION,
        token_provider=ManualTokenProvider(token=FAKE_ACCESS_TOKEN),
    )


# =============================================================================
# Record Builders
# =============================================================================

class TestBuildSurveyRecord:
    def test_builds_correct_kind(self):
        """Survey record must use SeismicAcquisitionSurvey kind."""
        record = build_survey_record(
            name="Volve3D",
            subproject="converter",
            partition="opendes",
        )
        assert record["kind"] == "osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0"

    def test_sets_name_in_virtual_properties(self):
        """Survey name must appear in VirtualProperties.DefaultName (OSDU indexed)."""
        record = build_survey_record(
            name="Volve3D",
            subproject="converter",
            partition="opendes",
        )
        assert record["data"]["VirtualProperties.DefaultName"] == "Volve3D"

    def test_sets_source_subproject(self):
        """data.Source should reference SDMS subproject."""
        record = build_survey_record(
            name="Volve3D",
            subproject="converter",
            partition="opendes",
        )
        assert "converter" in record["data"].get("Source", "")

    def test_has_acl(self):
        """Record must have valid ACL."""
        record = build_survey_record(
            name="Volve3D",
            subproject="converter",
            partition="opendes",
        )
        assert "viewers" in record["acl"]
        assert "owners" in record["acl"]
        assert any("opendes" in v for v in record["acl"]["viewers"])

    def test_has_legal(self):
        """Record must have legal tags."""
        record = build_survey_record(
            name="Volve3D",
            subproject="converter",
            partition="opendes",
        )
        assert "legaltags" in record["legal"]
        assert len(record["legal"]["legaltags"]) > 0

    def test_includes_sdms_metadata(self):
        """Record data should include SDMS origin info."""
        record = build_survey_record(
            name="Volve3D",
            subproject="converter",
            partition="opendes",
            sdms_metadata={"created_date": "2025-03-12", "path": "/"},
        )
        assert record["data"].get("ExtensionProperties", {}).get("SDMSSubproject") == "converter"


class TestBuildTraceDataRecord:
    def test_builds_correct_kind(self):
        """Trace data must use SeismicTraceData kind."""
        record = build_trace_data_record(
            name="Volve3D",
            sd_url="sd://opendes/converter/Volve3D",
            survey_id="opendes:master-data--SeismicAcquisitionSurvey:volve3d",
            partition="opendes",
        )
        assert "SeismicTraceData" in record["kind"]

    def test_references_survey(self):
        """Trace data must reference its parent survey via ExtensionProperties."""
        record = build_trace_data_record(
            name="Volve3D",
            sd_url="sd://opendes/converter/Volve3D",
            survey_id="opendes:master-data--SeismicAcquisitionSurvey:volve3d",
            partition="opendes",
        )
        ext = record["data"]["ExtensionProperties"]
        assert ext["SDMSSurveyID"] == "opendes:master-data--SeismicAcquisitionSurvey:volve3d"

    def test_includes_sd_url(self):
        """Trace data must include the sd:// connection URL."""
        record = build_trace_data_record(
            name="Volve3D",
            sd_url="sd://opendes/converter/Volve3D",
            survey_id="opendes:survey:1",
            partition="opendes",
        )
        assert "sd://opendes/converter/Volve3D" in json.dumps(record["data"])

    def test_has_datasets_array(self):
        """Trace data must have Datasets array with FileCollection reference."""
        record = build_trace_data_record(
            name="Volve3D",
            sd_url="sd://opendes/converter/Volve3D",
            survey_id="opendes:survey:1",
            partition="opendes",
        )
        assert "Datasets" in record["data"]
        assert len(record["data"]["Datasets"]) == 1
        assert "FileCollection.Bluware.OpenVDS" in record["data"]["Datasets"][0]


# =============================================================================
# Migrator — Discovery
# =============================================================================

class TestMigratorDiscovery:
    @respx.mock
    @pytest.mark.asyncio
    async def test_discover_datasets_across_subprojects(self):
        """Migrator should discover datasets from all SDMS subprojects."""
        # Mock subprojects
        respx.get(f"{OSDU_BASE_URL}/seistore-svc/api/v3/subproject/tenant/{OSDU_PARTITION}").mock(
            return_value=httpx.Response(200, json=[
                {"name": "surveys"},
                {"name": "demo"},
            ])
        )
        # Mock datasets in each
        respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/dataset/tenant/{OSDU_PARTITION}/subproject/surveys"
        ).mock(return_value=httpx.Response(200, json=[
            {"name": "Volve3D", "path": "/"},
        ]))
        respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/dataset/tenant/{OSDU_PARTITION}/subproject/demo"
        ).mock(return_value=httpx.Response(200, json=[
            {"name": "Parihaka", "path": "/"},
        ]))

        client = make_client()
        migrator = SDMSMigrator(client=client, partition=OSDU_PARTITION)
        datasets = await migrator.discover_datasets()

        assert len(datasets) == 2
        names = [d["name"] for d in datasets]
        assert "Volve3D" in names
        assert "Parihaka" in names

    @respx.mock
    @pytest.mark.asyncio
    async def test_discover_with_subproject_filter(self):
        """Migrator should filter to specific subprojects when requested."""
        respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/dataset/tenant/{OSDU_PARTITION}/subproject/converter"
        ).mock(return_value=httpx.Response(200, json=[
            {"name": "Volve3D", "path": "/"},
        ]))

        client = make_client()
        migrator = SDMSMigrator(client=client, partition=OSDU_PARTITION)
        datasets = await migrator.discover_datasets(subprojects=["converter"])

        assert len(datasets) == 1
        assert datasets[0]["name"] == "Volve3D"


# =============================================================================
# Migrator — Record Creation
# =============================================================================

class TestMigratorCreateRecords:
    @respx.mock
    @pytest.mark.asyncio
    async def test_migrate_creates_survey_record(self):
        """migrate_dataset should create a SeismicAcquisitionSurvey in Storage."""
        route = respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": [f"{OSDU_PARTITION}:master-data--SeismicAcquisitionSurvey:volve3d"],
            })
        )

        client = make_client()
        migrator = SDMSMigrator(client=client, partition=OSDU_PARTITION)
        result = await migrator.migrate_dataset(
            name="Volve3D",
            subproject="converter",
            sd_url="sd://opendes/converter/Volve3D",
        )

        assert result.success is True
        assert result.survey_id is not None
        assert route.called

    @respx.mock
    @pytest.mark.asyncio
    async def test_migrate_creates_trace_data_record(self):
        """migrate_dataset should also create a SeismicTraceData record."""
        # First call creates survey, second creates trace data
        respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": [f"{OSDU_PARTITION}:wpc--SeismicTraceData:volve3d"],
            })
        )

        client = make_client()
        migrator = SDMSMigrator(client=client, partition=OSDU_PARTITION)
        result = await migrator.migrate_dataset(
            name="Volve3D",
            subproject="converter",
            sd_url="sd://opendes/converter/Volve3D",
        )

        assert result.success is True
        assert result.trace_data_id is not None


# =============================================================================
# Migrator — Idempotency
# =============================================================================

class TestMigratorIdempotency:
    @pytest.mark.asyncio
    async def test_skip_already_migrated(self):
        """Should skip datasets that already have a survey record in the existing map."""
        client = make_client()
        migrator = SDMSMigrator(client=client, partition=OSDU_PARTITION)

        existing = {"Volve3D": f"{OSDU_PARTITION}:survey:existing"}
        result = await migrator.migrate_dataset(
            name="Volve3D",
            subproject="converter",
            sd_url="sd://opendes/converter/Volve3D",
            existing_surveys=existing,
        )

        assert result.skipped is True
        assert "already exists" in result.message.lower()


# =============================================================================
# Migrator — Full Run
# =============================================================================

class TestMigratorFullRun:
    @respx.mock
    @pytest.mark.asyncio
    async def test_run_returns_migration_result(self):
        """Full migration run should return summary with counts."""
        # Mock subprojects
        respx.get(f"{OSDU_BASE_URL}/seistore-svc/api/v3/subproject/tenant/{OSDU_PARTITION}").mock(
            return_value=httpx.Response(200, json=[{"name": "demo"}])
        )
        # Mock datasets
        respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/dataset/tenant/{OSDU_PARTITION}/subproject/demo"
        ).mock(return_value=httpx.Response(200, json=[
            {"name": "Survey1", "path": "/"},
        ]))
        # Mock bulk search for existing surveys (none found)
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )
        # Mock storage creation
        respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": [f"{OSDU_PARTITION}:survey:1"],
            })
        )

        client = make_client()
        migrator = SDMSMigrator(client=client, partition=OSDU_PARTITION)
        summary = await migrator.run()

        assert summary.total_discovered >= 1
        assert summary.created >= 1
        assert summary.failed == 0

    @respx.mock
    @pytest.mark.asyncio
    async def test_run_with_dataset_names_filter(self):
        """Should only migrate datasets matching the name filter."""
        respx.get(f"{OSDU_BASE_URL}/seistore-svc/api/v3/subproject/tenant/{OSDU_PARTITION}").mock(
            return_value=httpx.Response(200, json=[{"name": "demo"}])
        )
        respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/dataset/tenant/{OSDU_PARTITION}/subproject/demo"
        ).mock(return_value=httpx.Response(200, json=[
            {"name": "Volve3D", "path": "/"},
            {"name": "Parihaka", "path": "/"},
            {"name": "Troll", "path": "/"},
        ]))
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )
        respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": [f"{OSDU_PARTITION}:survey:1"],
            })
        )

        client = make_client()
        migrator = SDMSMigrator(client=client, partition=OSDU_PARTITION)
        summary = await migrator.run(dataset_names=["Volve3D", "Troll"])

        assert summary.total_discovered == 2  # only Volve3D and Troll, not Parihaka
        assert summary.created == 2

    @respx.mock
    @pytest.mark.asyncio
    async def test_run_resume_skips_previously_migrated(self):
        """Resume should skip datasets already in the manifest."""
        import tempfile, json as _json
        # Create a manifest with one already-migrated dataset
        manifest_data = {
            "status": "partial",
            "record_ids": [f"{OSDU_PARTITION}:survey:1", f"{OSDU_PARTITION}:trace:1"],
            "details": [
                {"name": "Survey1", "subproject": "demo",
                 "survey_id": f"{OSDU_PARTITION}:survey:1",
                 "trace_data_id": f"{OSDU_PARTITION}:trace:1"},
            ],
        }
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            _json.dump(manifest_data, f)
            manifest_path = f.name

        # Mock subprojects + datasets (includes Survey1 which is already done)
        respx.get(f"{OSDU_BASE_URL}/seistore-svc/api/v3/subproject/tenant/{OSDU_PARTITION}").mock(
            return_value=httpx.Response(200, json=[{"name": "demo"}])
        )
        respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/dataset/tenant/{OSDU_PARTITION}/subproject/demo"
        ).mock(return_value=httpx.Response(200, json=[
            {"name": "Survey1", "path": "/"},
            {"name": "Survey2", "path": "/"},
        ]))
        # Mock bulk search (no existing in OSDU Search)
        respx.post(f"{OSDU_BASE_URL}/api/search/v2/query").mock(
            return_value=httpx.Response(200, json={"results": [], "totalCount": 0})
        )
        # Mock storage for Survey2 only
        respx.put(f"{OSDU_BASE_URL}/api/storage/v2/records").mock(
            return_value=httpx.Response(201, json={
                "recordCount": 1,
                "recordIds": [f"{OSDU_PARTITION}:survey:2"],
            })
        )

        client = make_client()
        migrator = SDMSMigrator(client=client, partition=OSDU_PARTITION)
        summary = await migrator.run(resume_from=manifest_path)

        assert summary.total_discovered == 2
        # Survey1 should be skipped (already in manifest), Survey2 created
        assert summary.skipped >= 1
        assert summary.created >= 1

        import os
        os.unlink(manifest_path)

    @respx.mock
    @pytest.mark.asyncio
    async def test_run_with_dry_run(self):
        """Dry run should discover but not create records."""
        respx.get(f"{OSDU_BASE_URL}/seistore-svc/api/v3/subproject/tenant/{OSDU_PARTITION}").mock(
            return_value=httpx.Response(200, json=[{"name": "demo"}])
        )
        respx.get(
            f"{OSDU_BASE_URL}/seistore-svc/api/v3/dataset/tenant/{OSDU_PARTITION}/subproject/demo"
        ).mock(return_value=httpx.Response(200, json=[
            {"name": "Survey1", "path": "/"},
        ]))

        client = make_client()
        migrator = SDMSMigrator(client=client, partition=OSDU_PARTITION, dry_run=True)
        summary = await migrator.run()

        assert summary.total_discovered >= 1
        assert summary.created == 0  # dry run — nothing created
        assert summary.dry_run is True
