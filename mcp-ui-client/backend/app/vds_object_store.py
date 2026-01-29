"""
VDS Object Store Manager

Manages VDS availability in cloud object stores (Azure Blob, S3).
Handles checking existence, generating URLs, and triggering uploads.
"""

import os
import asyncio
import logging
from typing import Dict, Optional, Any
from pathlib import Path

from .job_tracker import get_job_tracker
from .vdscopy_runner import get_vdscopy_runner

logger = logging.getLogger("vds-object-store")


class VDSObjectStoreConfig:
    """Configuration for object store access"""

    def __init__(self):
        # Azure Blob Storage configuration
        self.azure_storage_account = os.getenv("AZURE_STORAGE_ACCOUNT", "bluwareseismic")
        self.azure_storage_container = os.getenv("AZURE_STORAGE_CONTAINER", "vds-data")
        self.azure_storage_sas_token = os.getenv("AZURE_STORAGE_SAS_TOKEN", "")

        # AWS S3 configuration (alternative)
        self.aws_access_key_id = os.getenv("AWS_ACCESS_KEY_ID", "")
        self.aws_secret_access_key = os.getenv("AWS_SECRET_ACCESS_KEY", "")
        self.aws_region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
        self.s3_bucket = os.getenv("S3_BUCKET", "bluware-vds")

        # Preferred storage backend
        self.storage_backend = os.getenv("VDS_STORAGE_BACKEND", "azure")

        # Local VDS paths (mounted in GeoAgent)
        self.local_vds_paths = [
            "/Volumes/FATSO/VDS",
            "/Volumes/Hue/Datasets/VDS",
            "/mnt/fatso",
            "/mnt/hue"
        ]

    @property
    def is_azure_configured(self) -> bool:
        return bool(self.azure_storage_account and self.azure_storage_sas_token)

    @property
    def is_s3_configured(self) -> bool:
        return bool(self.aws_access_key_id and self.aws_secret_access_key)


class VDSObjectStoreManager:
    """
    Manages VDS data in cloud object stores.

    Handles:
    - Checking if a VDS exists in the object store
    - Generating signed URLs for existing VDS
    - Triggering VDSCopy uploads for missing VDS
    """

    def __init__(self, config: Optional[VDSObjectStoreConfig] = None):
        self.config = config or VDSObjectStoreConfig()
        self._vds_registry: Dict[str, str] = {}  # survey_id -> object_store_url
        self._upload_tasks: Dict[str, asyncio.Task] = {}  # job_id -> task

    async def check_exists(self, survey_id: str) -> bool:
        """
        Check if a VDS exists in the object store.

        Args:
            survey_id: Survey identifier (can be path or name)

        Returns:
            True if VDS exists in object store
        """
        # Check cache first
        if survey_id in self._vds_registry:
            return True

        # Normalize survey_id to get the VDS name
        vds_name = self._normalize_survey_id(survey_id)

        # For now, we'll use a simple heuristic:
        # - Check if we have a known URL mapping
        # - In production, this would query Azure/S3 API
        if self.config.storage_backend == "azure" and self.config.is_azure_configured:
            return await self._check_azure_exists(vds_name)
        elif self.config.storage_backend == "s3" and self.config.is_s3_configured:
            return await self._check_s3_exists(vds_name)

        # No backend configured - assume not in object store
        logger.warning("No object store backend configured")
        return False

    async def get_object_store_url(self, survey_id: str) -> str:
        """
        Get the object store URL for a VDS.

        Args:
            survey_id: Survey identifier

        Returns:
            Object store URL (azureSAS:// or s3://)

        Raises:
            ValueError: If VDS not found in object store
        """
        # Check cache
        if survey_id in self._vds_registry:
            return self._vds_registry[survey_id]

        vds_name = self._normalize_survey_id(survey_id)

        if self.config.storage_backend == "azure" and self.config.is_azure_configured:
            url = self._build_azure_url(vds_name)
            self._vds_registry[survey_id] = url
            return url
        elif self.config.storage_backend == "s3" and self.config.is_s3_configured:
            url = self._build_s3_url(vds_name)
            self._vds_registry[survey_id] = url
            return url

        raise ValueError(f"No object store backend configured for VDS {survey_id}")

    async def start_upload(
        self,
        survey_id: str,
        source_path: Optional[str] = None,
        destination_url: Optional[str] = None,
        credentials: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Start a VDSCopy upload job.

        Args:
            survey_id: Survey identifier
            source_path: Optional explicit source path (otherwise auto-detected)
            destination_url: Optional explicit destination URL (otherwise generated)
            credentials: Optional credentials dict from DataHub

        Returns:
            Job ID for tracking progress
        """
        vds_name = self._normalize_survey_id(survey_id)

        # Find local VDS path if not provided
        local_path = source_path
        if not local_path:
            local_path = await self._find_local_vds_path(survey_id)
        if not local_path:
            raise ValueError(f"Cannot find local VDS for {survey_id}")

        # Create destination URL if not provided
        dest_url = destination_url
        if not dest_url:
            if self.config.storage_backend == "azure":
                dest_url = self._build_azure_url(vds_name)
            else:
                dest_url = self._build_s3_url(vds_name)

        # Create job
        tracker = get_job_tracker()
        job_id = await tracker.create_job(
            job_type="vdscopy",
            params={
                "survey_id": survey_id,
                "source_path": local_path,
                "dest_url": dest_url,
                "credentials": credentials
            }
        )

        # Start upload task in background
        task = asyncio.create_task(
            self._run_upload(job_id, local_path, dest_url, credentials)
        )
        self._upload_tasks[job_id] = task

        return job_id

    async def get_upload_status(self, job_id: str) -> Dict[str, Any]:
        """
        Get status of an upload job.

        Args:
            job_id: Job identifier

        Returns:
            Job status dict
        """
        tracker = get_job_tracker()
        status = await tracker.get_status(job_id)

        if not status:
            return {"status": "not_found", "error": f"Job {job_id} not found"}

        return {
            "status": status.status,
            "progress": status.progress,
            "message": status.message,
            "error": status.error,
            "result": status.result
        }

    async def ensure_available(self, survey_id: str) -> str:
        """
        Ensure VDS is available in object store.

        If not available, starts upload and waits for completion.

        Args:
            survey_id: Survey identifier

        Returns:
            Object store URL
        """
        if await self.check_exists(survey_id):
            return await self.get_object_store_url(survey_id)

        # Start upload and wait
        job_id = await self.start_upload(survey_id)

        # Wait for completion (with timeout)
        max_wait = 600  # 10 minutes
        waited = 0
        interval = 5

        while waited < max_wait:
            status = await self.get_upload_status(job_id)

            if status["status"] == "completed":
                return await self.get_object_store_url(survey_id)
            elif status["status"] == "failed":
                raise Exception(f"VDSCopy failed: {status.get('error')}")

            await asyncio.sleep(interval)
            waited += interval

        raise TimeoutError(f"VDSCopy timed out after {max_wait}s")

    # =========================================================================
    # Private Methods
    # =========================================================================

    def _normalize_survey_id(self, survey_id: str) -> str:
        """Normalize survey ID to a VDS name"""
        # Remove path components and .vds extension
        name = Path(survey_id).stem
        # Handle paths like /vds-data/survey_name
        if "/" in name:
            name = name.split("/")[-1]
        return name

    async def _find_local_vds_path(self, survey_id: str) -> Optional[str]:
        """Find the local path for a VDS survey"""
        vds_name = self._normalize_survey_id(survey_id)

        # Check if survey_id is already a valid path
        if os.path.exists(survey_id):
            return survey_id

        # Search in known VDS directories
        for base_path in self.config.local_vds_paths:
            if not os.path.exists(base_path):
                continue

            # Try direct path
            direct_path = os.path.join(base_path, vds_name)
            if os.path.exists(direct_path):
                return direct_path

            # Try with .vds extension
            vds_path = os.path.join(base_path, f"{vds_name}.vds")
            if os.path.exists(vds_path):
                return vds_path

            # Search subdirectories (one level)
            try:
                for item in os.listdir(base_path):
                    item_path = os.path.join(base_path, item)
                    if os.path.isdir(item_path):
                        if item.lower() == vds_name.lower() or item.lower() == f"{vds_name.lower()}.vds":
                            return item_path
            except OSError:
                continue

        return None

    def _build_azure_url(self, vds_name: str) -> str:
        """Build Azure SAS URL for VDS"""
        account = self.config.azure_storage_account
        container = self.config.azure_storage_container
        sas = self.config.azure_storage_sas_token

        # Remove leading ? from SAS token if present
        if sas.startswith("?"):
            sas = sas[1:]

        return f"azureSAS://{account}.blob.core.windows.net/{container}/{vds_name}?{sas}"

    def _build_s3_url(self, vds_name: str) -> str:
        """Build S3 URL for VDS"""
        bucket = self.config.s3_bucket
        region = self.config.aws_region

        return f"s3://{bucket}/{vds_name}?region={region}"

    async def _check_azure_exists(self, vds_name: str) -> bool:
        """Check if VDS exists in Azure Blob Storage"""
        try:
            # Use httpx to check if the blob exists
            import httpx

            account = self.config.azure_storage_account
            container = self.config.azure_storage_container
            sas = self.config.azure_storage_sas_token

            if sas.startswith("?"):
                sas = sas[1:]

            # Check for VolumeDataLayout file (indicates valid VDS)
            url = f"https://{account}.blob.core.windows.net/{container}/{vds_name}/VolumeDataLayout?{sas}"

            async with httpx.AsyncClient(verify=False, timeout=10.0) as client:
                response = await client.head(url)
                return response.status_code == 200

        except Exception as e:
            logger.debug(f"Azure check failed for {vds_name}: {e}")
            return False

    async def _check_s3_exists(self, vds_name: str) -> bool:
        """Check if VDS exists in S3"""
        # Would use boto3 in production
        # For now, return False (requires actual implementation)
        logger.debug(f"S3 check not implemented for {vds_name}")
        return False

    async def _run_upload(
        self,
        job_id: str,
        source_path: str,
        dest_url: str,
        credentials: Optional[Dict[str, Any]] = None
    ) -> None:
        """Run VDSCopy upload in background"""
        tracker = get_job_tracker()
        runner = get_vdscopy_runner()

        try:
            await tracker.start_job(job_id)

            # Run VDSCopy with progress tracking
            async def progress_callback(progress: float, message: str):
                await tracker.update_progress(job_id, progress, message)

            result = await runner.copy_to_object_store(
                source_path=source_path,
                dest_url=dest_url,
                progress_callback=progress_callback
            )

            await tracker.complete_job(job_id, result={"dest_url": dest_url})

            # Update registry
            survey_id = Path(source_path).stem
            self._vds_registry[survey_id] = dest_url

        except Exception as e:
            logger.error(f"Upload failed for job {job_id}: {e}")
            await tracker.fail_job(job_id, str(e))

        finally:
            # Clean up task reference
            if job_id in self._upload_tasks:
                del self._upload_tasks[job_id]


# Singleton instance
_vds_manager: Optional[VDSObjectStoreManager] = None


def get_vds_object_store_manager() -> VDSObjectStoreManager:
    """Get or create the VDS object store manager singleton"""
    global _vds_manager
    if _vds_manager is None:
        _vds_manager = VDSObjectStoreManager()
    return _vds_manager
