"""
Background Job Tracker

Tracks long-running jobs like VDSCopy uploads.
Uses in-memory storage (could be extended to Redis for persistence).
"""

import asyncio
import logging
import uuid
from datetime import datetime
from dataclasses import dataclass, field
from typing import Dict, Optional, Any, List
from enum import Enum

logger = logging.getLogger("job-tracker")


class JobStatusEnum(str, Enum):
    """Job status values"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class JobStatus:
    """Status of a background job"""
    job_id: str
    job_type: str
    status: str = JobStatusEnum.PENDING
    progress: float = 0.0
    message: str = ""
    params: Dict[str, Any] = field(default_factory=dict)
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime = field(default_factory=datetime.now)


class JobTracker:
    """
    Tracks background jobs in memory.

    For production, this could be backed by Redis or a database.
    """

    def __init__(self):
        self._jobs: Dict[str, JobStatus] = {}
        self._lock = asyncio.Lock()

    async def create_job(
        self,
        job_type: str,
        params: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Create a new job.

        Args:
            job_type: Type of job (e.g., "vdscopy", "extraction")
            params: Job parameters

        Returns:
            Job ID
        """
        job_id = str(uuid.uuid4())[:8]  # Short ID for readability

        job = JobStatus(
            job_id=job_id,
            job_type=job_type,
            params=params or {}
        )

        async with self._lock:
            self._jobs[job_id] = job

        logger.info(f"Created job {job_id} of type {job_type}")
        return job_id

    async def start_job(self, job_id: str) -> None:
        """
        Mark a job as started.

        Args:
            job_id: Job identifier
        """
        async with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].status = JobStatusEnum.RUNNING
                self._jobs[job_id].started_at = datetime.now()
                self._jobs[job_id].message = "Job started"
                logger.info(f"Job {job_id} started")

    async def update_progress(
        self,
        job_id: str,
        progress: float,
        message: str = ""
    ) -> None:
        """
        Update job progress.

        Args:
            job_id: Job identifier
            progress: Progress percentage (0.0 to 1.0)
            message: Optional status message
        """
        async with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].progress = min(max(progress, 0.0), 1.0)
                if message:
                    self._jobs[job_id].message = message
                logger.debug(f"Job {job_id} progress: {progress:.1%} - {message}")

    async def complete_job(
        self,
        job_id: str,
        result: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Mark a job as completed.

        Args:
            job_id: Job identifier
            result: Job result data
        """
        async with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].status = JobStatusEnum.COMPLETED
                self._jobs[job_id].progress = 1.0
                self._jobs[job_id].completed_at = datetime.now()
                self._jobs[job_id].result = result
                self._jobs[job_id].message = "Job completed"
                logger.info(f"Job {job_id} completed")

    async def fail_job(
        self,
        job_id: str,
        error: str
    ) -> None:
        """
        Mark a job as failed.

        Args:
            job_id: Job identifier
            error: Error message
        """
        async with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].status = JobStatusEnum.FAILED
                self._jobs[job_id].completed_at = datetime.now()
                self._jobs[job_id].error = error
                self._jobs[job_id].message = f"Job failed: {error}"
                logger.error(f"Job {job_id} failed: {error}")

    async def cancel_job(self, job_id: str) -> None:
        """
        Mark a job as cancelled.

        Args:
            job_id: Job identifier
        """
        async with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].status = JobStatusEnum.CANCELLED
                self._jobs[job_id].completed_at = datetime.now()
                self._jobs[job_id].message = "Job cancelled"
                logger.info(f"Job {job_id} cancelled")

    async def get_status(self, job_id: str) -> Optional[JobStatus]:
        """
        Get status of a job.

        Args:
            job_id: Job identifier

        Returns:
            JobStatus or None if not found
        """
        async with self._lock:
            return self._jobs.get(job_id)

    async def list_jobs(
        self,
        status: Optional[str] = None,
        job_type: Optional[str] = None,
        limit: int = 100
    ) -> List[JobStatus]:
        """
        List jobs with optional filtering.

        Args:
            status: Filter by status
            job_type: Filter by job type
            limit: Maximum number of jobs to return

        Returns:
            List of JobStatus objects
        """
        async with self._lock:
            jobs = list(self._jobs.values())

        # Apply filters
        if status:
            jobs = [j for j in jobs if j.status == status]
        if job_type:
            jobs = [j for j in jobs if j.job_type == job_type]

        # Sort by creation time (newest first) and limit
        jobs.sort(key=lambda j: j.created_at, reverse=True)
        return jobs[:limit]

    async def cleanup_old_jobs(self, max_age_hours: int = 24) -> int:
        """
        Remove jobs older than max_age_hours.

        Args:
            max_age_hours: Maximum job age in hours

        Returns:
            Number of jobs removed
        """
        cutoff = datetime.now()
        removed = 0

        async with self._lock:
            to_remove = []
            for job_id, job in self._jobs.items():
                age = (cutoff - job.created_at).total_seconds() / 3600
                if age > max_age_hours:
                    to_remove.append(job_id)

            for job_id in to_remove:
                del self._jobs[job_id]
                removed += 1

        if removed > 0:
            logger.info(f"Cleaned up {removed} old jobs")

        return removed


# Singleton instance
_job_tracker: Optional[JobTracker] = None


def get_job_tracker() -> JobTracker:
    """Get or create the job tracker singleton"""
    global _job_tracker
    if _job_tracker is None:
        _job_tracker = JobTracker()
    return _job_tracker
