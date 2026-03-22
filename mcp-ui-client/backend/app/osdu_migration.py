"""
OSDU SDMS-to-Search Migration

Discovers seismic datasets in Seismic DDMS (SDMS) subprojects and registers
them as proper OSDU records in Storage Service so they become searchable:

1. SeismicAcquisitionSurvey (master-data) — the survey record
2. SeismicTraceData (work-product-component) — the dataset with sd:// URL

This makes SDMS datasets discoverable via OSDU Search Service.

Usage:
    migrator = SDMSMigrator(client=osdu_client, partition="opendes")
    summary = await migrator.run()                    # full migration
    summary = await migrator.run(dry_run=True)        # preview only
    summary = await migrator.run(subprojects=["demo"]) # specific subprojects
"""

import asyncio
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field

from .osdu_client import OSDUClient

# Manifest file for rollback — stored alongside geoagent-settings.json
MANIFEST_DIR = Path(__file__).parent.parent / "migration-manifests"

logger = logging.getLogger("osdu-migration")


# =============================================================================
# Record Builders
# =============================================================================

def _default_acl(partition: str) -> Dict[str, Any]:
    return {
        "viewers": [f"data.default.viewers@{partition}.dataservices.energy"],
        "owners": [f"data.default.owners@{partition}.dataservices.energy"],
    }


def _default_legal(partition: str) -> Dict[str, Any]:
    return {
        "legaltags": [f"{partition}-test"],
        "otherRelevantDataCountries": ["US"],
    }


def _slugify(name: str) -> str:
    """Convert a dataset name to a URL-safe slug for record IDs."""
    return re.sub(r'[^a-zA-Z0-9_.-]', '-', name).lower()


def build_survey_record(
    name: str,
    subproject: str,
    partition: str,
    sdms_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build an OSDU SeismicAcquisitionSurvey record from SDMS dataset info.

    Uses deterministic ID (partition:type:slugified-name) so OSDU Storage
    upserts on re-run instead of creating duplicates.
    Uses VirtualProperties.DefaultName (OSDU-indexed) instead of Name.
    """
    slug = _slugify(f"{subproject}--{name}")
    record_id = f"{partition}:master-data--SeismicAcquisitionSurvey:{slug}"

    data: Dict[str, Any] = {
        "VirtualProperties.DefaultName": name,
        "Source": f"SDMS/{subproject}",
        "ExtensionProperties": {
            "SDMSSubproject": subproject,
            "SDMSDatasetName": name,
            "MigratedBy": "GeoAgent SDMS Migration",
        },
    }
    if sdms_metadata:
        data["ExtensionProperties"]["SDMSMetadata"] = sdms_metadata

    return {
        "id": record_id,
        "kind": "osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0",
        "acl": _default_acl(partition),
        "legal": _default_legal(partition),
        "data": data,
    }


def build_trace_data_record(
    name: str,
    sd_url: str,
    survey_id: str,
    partition: str,
    sdms_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build an OSDU SeismicTraceData work-product-component record.

    Matches the schema used by existing Bluware OSDU records:
    - kind 1.0.0 (not 1.2.0)
    - Datasets array referencing FileCollection.Bluware.OpenVDS
    - Description with SDMS origin
    """
    # Build a FileCollection reference ID for the VDS dataset
    file_collection_id = f"{partition}:dataset--FileCollection.Bluware.OpenVDS:{name}"

    slug = _slugify(name)
    record_id = f"{partition}:work-product-component--SeismicTraceData:{slug}"

    data: Dict[str, Any] = {
        "VirtualProperties.DefaultName": name,
        "Description": f"Seismic trace data from SDMS. sd_url: {sd_url}",
        "Datasets": [file_collection_id],
        "ExtensionProperties": {
            "SDMSConnectionString": sd_url,
            "SDMSSurveyID": survey_id,
            "MigratedBy": "GeoAgent SDMS Migration",
        },
    }
    if sdms_metadata:
        data["ExtensionProperties"]["SDMSMetadata"] = sdms_metadata

    return {
        "id": record_id,
        "kind": "osdu:wks:work-product-component--SeismicTraceData:1.0.0",
        "acl": _default_acl(partition),
        "legal": _default_legal(partition),
        "data": data,
    }


# =============================================================================
# Migration Result Types
# =============================================================================

@dataclass
class DatasetMigrationResult:
    """Result of migrating a single dataset."""
    name: str
    subproject: str
    success: bool = False
    skipped: bool = False
    message: str = ""
    survey_id: Optional[str] = None
    trace_data_id: Optional[str] = None


@dataclass
class MigrationResult:
    """Summary of a full migration run."""
    total_discovered: int = 0
    created: int = 0
    skipped: int = 0
    failed: int = 0
    dry_run: bool = False
    details: List[DatasetMigrationResult] = field(default_factory=list)

    manifest_file: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        result = {
            "total_discovered": self.total_discovered,
            "created": self.created,
            "skipped": self.skipped,
            "failed": self.failed,
            "dry_run": self.dry_run,
            "details": [
                {
                    "name": d.name,
                    "subproject": d.subproject,
                    "success": d.success,
                    "skipped": d.skipped,
                    "message": d.message,
                    "survey_id": d.survey_id,
                    "trace_data_id": d.trace_data_id,
                }
                for d in self.details
            ],
        }
        if self.manifest_file:
            result["manifest_file"] = self.manifest_file
            result["rollback_hint"] = (
                f"To undo: POST /api/tools/osdu/rollback-migration "
                f'with {{"manifest": "{self.manifest_file}"}}'
            )
        return result

    def get_created_ids(self) -> List[str]:
        """Get all record IDs created during migration."""
        ids = []
        for d in self.details:
            if d.success:
                if d.survey_id:
                    ids.append(d.survey_id)
                if d.trace_data_id:
                    ids.append(d.trace_data_id)
        return ids

    def save_manifest(self) -> str:
        """Save a manifest file for rollback. Returns the manifest path."""
        MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        manifest_path = MANIFEST_DIR / f"migration_{timestamp}.json"
        manifest = {
            "timestamp": datetime.now().isoformat(),
            "created_count": self.created,
            "record_ids": self.get_created_ids(),
            "details": [
                {
                    "name": d.name,
                    "subproject": d.subproject,
                    "survey_id": d.survey_id,
                    "trace_data_id": d.trace_data_id,
                }
                for d in self.details if d.success
            ],
        }
        manifest_path.write_text(json.dumps(manifest, indent=2))
        self.manifest_file = str(manifest_path)
        logger.info(f"Migration manifest saved: {manifest_path}")
        return str(manifest_path)


# =============================================================================
# Migrator
# =============================================================================

class _LiveManifest:
    """Writes created record IDs to disk as they're created.

    If the process crashes mid-migration, the manifest on disk
    still contains every ID that was successfully written to OSDU,
    so rollback can clean them all up.
    """

    def __init__(self, path: Path):
        self.path = path
        self._data: Dict[str, Any] = {
            "timestamp": datetime.now().isoformat(),
            "status": "in_progress",
            "created_count": 0,
            "record_ids": [],
            "details": [],
        }
        self._flush()

    def record_created(
        self, name: str, subproject: str,
        survey_id: Optional[str], trace_data_id: Optional[str],
    ) -> None:
        if survey_id:
            self._data["record_ids"].append(survey_id)
        if trace_data_id:
            self._data["record_ids"].append(trace_data_id)
        self._data["created_count"] = len([
            d for d in self._data["details"] if d.get("survey_id")
        ]) + 1
        self._data["details"].append({
            "name": name,
            "subproject": subproject,
            "survey_id": survey_id,
            "trace_data_id": trace_data_id,
        })
        self._flush()

    def finalize(self, success: bool = True) -> None:
        self._data["status"] = "completed" if success else "partial"
        self._data["finalized_at"] = datetime.now().isoformat()
        self._data["created_count"] = len(self._data["details"])
        self._flush()

    def _flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Write to temp file then rename — atomic and won't corrupt on crash
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2))
        tmp.rename(self.path)


class SDMSMigrator:
    """Migrates SDMS datasets to OSDU Search/Storage records."""

    def __init__(
        self,
        client: OSDUClient,
        partition: str = "opendes",
        dry_run: bool = False,
    ):
        self.client = client
        self.partition = partition
        self.dry_run = dry_run

    async def discover_datasets(
        self,
        subprojects: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """Discover all SDMS datasets, optionally filtered by subproject."""
        if subprojects:
            sp_list = [{"name": sp} for sp in subprojects]
        else:
            sp_list = await self.client.sdms_list_subprojects()

        async def _list_one(sp_name: str) -> List[Dict[str, Any]]:
            try:
                ds_list = await self.client.sdms_list_datasets(sp_name)
                return [
                    {"name": ds.name, "subproject": sp_name,
                     "sd_url": ds.sd_url, "metadata": ds.metadata}
                    for ds in ds_list
                ]
            except Exception as e:
                logger.warning(f"Failed to list datasets in {sp_name}: {e}")
                return []

        sp_names = [
            sp.get("name", "") if isinstance(sp, dict) else str(sp)
            for sp in sp_list
        ]
        # Parallel discovery across subprojects
        results = await asyncio.gather(*[_list_one(n) for n in sp_names])
        datasets = [ds for batch in results for ds in batch]

        logger.info(f"Discovered {len(datasets)} datasets across {len(sp_list)} subprojects")
        return datasets

    async def _load_existing_surveys(self) -> Dict[str, str]:
        """Bulk-load all existing survey names from Search. Returns name->id map."""
        existing: Dict[str, str] = {}
        try:
            result = await self.client.search(
                kind="osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0",
                query="*",
                limit=1000,
                returned_fields=["id", "data.Name"],
            )
            for r in result.results:
                name = r.get("data", {}).get("Name", "")
                if name:
                    existing[name] = r.get("id", "")
            logger.info(f"Found {len(existing)} existing survey records in Search")
        except Exception as e:
            logger.warning(f"Could not query existing surveys: {e}")
        return existing

    async def migrate_dataset(
        self,
        name: str,
        subproject: str,
        sd_url: str,
        sdms_metadata: Optional[Dict[str, Any]] = None,
        existing_surveys: Optional[Dict[str, str]] = None,
    ) -> DatasetMigrationResult:
        """Migrate a single SDMS dataset to OSDU records."""
        result = DatasetMigrationResult(name=name, subproject=subproject)

        # Check idempotency against pre-loaded map
        if existing_surveys and name in existing_surveys:
            result.skipped = True
            result.message = f"Already exists as {existing_surveys[name]}"
            return result

        if self.dry_run:
            result.skipped = True
            result.message = "Dry run — would create survey + trace data"
            return result

        try:
            # Build both records (deterministic IDs allow single batch)
            survey_record = build_survey_record(
                name=name,
                subproject=subproject,
                partition=self.partition,
                sdms_metadata=sdms_metadata,
            )
            survey_id = survey_record["id"]

            trace_record = build_trace_data_record(
                name=name,
                sd_url=sd_url,
                survey_id=survey_id,
                partition=self.partition,
                sdms_metadata=sdms_metadata,
            )

            # Single batch call for both records
            response = await self.client.create_records([survey_record, trace_record])
            result.survey_id = response.recordIds[0]
            result.trace_data_id = response.recordIds[1] if len(response.recordIds) > 1 else trace_record["id"]

            result.success = True
            result.message = f"Created survey {result.survey_id} + trace data {result.trace_data_id}"
            logger.info(f"Migrated '{name}' from {subproject}: {result.survey_id}")

        except Exception as e:
            result.message = f"Failed: {e}"
            logger.error(f"Migration failed for '{name}': {e}", exc_info=True)

        return result

    def _load_manifest_names(self, manifest_path: str) -> set:
        """Load dataset names already migrated from a previous manifest."""
        path = Path(manifest_path)
        if not path.exists():
            logger.warning(f"Resume manifest not found: {manifest_path}")
            return set()
        data = json.loads(path.read_text())
        names = {d.get("name") for d in data.get("details", []) if d.get("survey_id")}
        logger.info(f"Resuming: {len(names)} datasets already migrated in {manifest_path}")
        return names

    async def run(
        self,
        subprojects: Optional[List[str]] = None,
        dataset_names: Optional[List[str]] = None,
        resume_from: Optional[str] = None,
    ) -> MigrationResult:
        """Run the full migration.

        Args:
            subprojects: Only migrate these subprojects (all if None).
            dataset_names: Only migrate these specific dataset names (filters discovered list).
            resume_from: Path to a previous manifest — skips datasets already in it.
        """
        summary = MigrationResult(dry_run=self.dry_run)

        datasets = await self.discover_datasets(subprojects=subprojects)

        # Filter to specific dataset names if provided
        if dataset_names:
            name_set = set(dataset_names)
            datasets = [d for d in datasets if d["name"] in name_set]

        summary.total_discovered = len(datasets)

        # Bulk-load existing surveys to avoid per-dataset Search queries
        existing = await self._load_existing_surveys() if not self.dry_run else {}

        # Load previously-migrated names from manifest for resume
        already_migrated: set = set()
        if resume_from:
            already_migrated = self._load_manifest_names(resume_from)

        # Start live manifest (writes to disk after each record creation)
        manifest: Optional[_LiveManifest] = None
        if not self.dry_run:
            MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            manifest_path = MANIFEST_DIR / f"migration_{timestamp}.json"
            manifest = _LiveManifest(manifest_path)
            summary.manifest_file = str(manifest_path)

        for ds in datasets:
            # Skip if already migrated in a previous run (resume)
            if ds["name"] in already_migrated:
                result = DatasetMigrationResult(
                    name=ds["name"], subproject=ds["subproject"],
                    skipped=True, message="Already migrated (resume)",
                )
                summary.details.append(result)
                summary.skipped += 1
                continue

            result = await self.migrate_dataset(
                name=ds["name"],
                subproject=ds["subproject"],
                sd_url=ds["sd_url"],
                sdms_metadata=ds.get("metadata"),
                existing_surveys=existing,
            )
            summary.details.append(result)
            if result.success:
                summary.created += 1
                # Write to disk immediately — crash-safe
                if manifest:
                    manifest.record_created(
                        name=result.name,
                        subproject=result.subproject,
                        survey_id=result.survey_id,
                        trace_data_id=result.trace_data_id,
                    )
            elif result.skipped:
                summary.skipped += 1
            else:
                summary.failed += 1

        # Finalize manifest
        if manifest:
            manifest.finalize(success=summary.failed == 0)

        logger.info(
            f"Migration complete: {summary.created} created, "
            f"{summary.skipped} skipped, {summary.failed} failed "
            f"(of {summary.total_discovered} discovered, dry_run={self.dry_run})"
        )
        return summary

    async def rollback(self, manifest_path: str) -> Dict[str, Any]:
        """Delete all records created by a previous migration run.

        Args:
            manifest_path: Path to the migration manifest JSON file.

        Returns:
            Summary with deleted/failed counts.
        """
        manifest_file = Path(manifest_path)
        if not manifest_file.exists():
            return {"error": f"Manifest not found: {manifest_path}"}

        manifest = json.loads(manifest_file.read_text())
        record_ids = manifest.get("record_ids", [])

        if not record_ids:
            return {"error": "No record IDs in manifest", "deleted": 0}

        deleted = 0
        failed = 0
        errors = []

        logger.info(f"Rolling back {len(record_ids)} records from {manifest_path}")

        for record_id in record_ids:
            try:
                await self.client.delete_record(record_id)
                deleted += 1
            except Exception as e:
                failed += 1
                errors.append({"id": record_id, "error": str(e)})
                logger.warning(f"Failed to delete {record_id}: {e}")

        # Mark manifest as rolled back
        manifest["rolled_back"] = True
        manifest["rollback_timestamp"] = datetime.now().isoformat()
        manifest["rollback_deleted"] = deleted
        manifest["rollback_failed"] = failed
        manifest_file.write_text(json.dumps(manifest, indent=2))

        logger.info(f"Rollback complete: {deleted} deleted, {failed} failed")
        return {
            "deleted": deleted,
            "failed": failed,
            "total": len(record_ids),
            "errors": errors[:10],  # cap error details
        }
