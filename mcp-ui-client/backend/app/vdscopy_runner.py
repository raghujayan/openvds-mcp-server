"""
VDSCopy Runner

Runs VDSCopy in the existing OpenVDS Docker container to copy VDS data
from local mounts to cloud object stores.
"""

import asyncio
import logging
import re
from typing import Optional, Callable, Dict, Any, List

logger = logging.getLogger("vdscopy-runner")


class VDSCopyRunner:
    """
    Runs VDSCopy commands in the OpenVDS container.

    VDSCopy is the OpenVDS utility for copying/converting VDS data.
    It's already available in the openvds-mcp-server container.
    """

    def __init__(
        self,
        container_name: str = "openvds-mcp-server",
        vdscopy_path: str = "VDSCopy"
    ):
        self.container_name = container_name
        self.vdscopy_path = vdscopy_path

    def get_vdscopy_command(
        self,
        source: str,
        dest: str,
        compression: Optional[str] = None,
        brick_size: Optional[str] = None
    ) -> List[str]:
        """
        Build VDSCopy command with proper arguments.

        Args:
            source: Source VDS path (inside container)
            dest: Destination URL (azureSAS://, s3://, etc.)
            compression: Optional compression (e.g., "ZipFast", "None")
            brick_size: Optional brick size

        Returns:
            Command list for subprocess
        """
        cmd = [self.vdscopy_path]

        # Source and destination
        cmd.extend(["--source", source])
        cmd.extend(["--dest", dest])

        # Optional compression
        if compression:
            cmd.extend(["--compression", compression])

        # Optional brick size
        if brick_size:
            cmd.extend(["--bricksize", brick_size])

        return cmd

    def _translate_path_to_container(self, host_path: str) -> str:
        """
        Translate host path to container mount path.

        The container has mounts at /mnt/fatso and /mnt/hue
        """
        translations = {
            "/Volumes/FATSO/VDS": "/mnt/fatso",
            "/Volumes/Hue/Datasets/VDS": "/mnt/hue",
        }

        for host_prefix, container_prefix in translations.items():
            if host_path.startswith(host_prefix):
                return host_path.replace(host_prefix, container_prefix)

        # If path already looks like a container path, return as-is
        if host_path.startswith("/mnt/"):
            return host_path

        logger.warning(f"Unknown path prefix, using as-is: {host_path}")
        return host_path

    async def copy_to_object_store(
        self,
        source_path: str,
        dest_url: str,
        progress_callback: Optional[Callable[[float, str], Any]] = None,
        compression: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Copy VDS from local mount to object store.

        Args:
            source_path: Host path to source VDS
            dest_url: Object store URL (azureSAS://, s3://)
            progress_callback: Async callback for progress updates (progress, message)
            compression: Optional compression setting

        Returns:
            Result dict with status and output
        """
        # Translate path for container
        container_source = self._translate_path_to_container(source_path)

        # Build VDSCopy command
        vdscopy_cmd = self.get_vdscopy_command(
            source=container_source,
            dest=dest_url,
            compression=compression
        )

        # Build docker exec command
        docker_cmd = [
            "docker", "exec",
            "-e", "HUE_LICENSE_FILE=5053@license.cloud.bluware.com",
            self.container_name
        ] + vdscopy_cmd

        logger.info(f"Running VDSCopy: {' '.join(docker_cmd[:10])}...")  # Don't log full URL with credentials

        try:
            # Run with streaming output
            process = await asyncio.create_subprocess_exec(
                *docker_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT
            )

            output_lines = []
            total_bricks = 0
            processed_bricks = 0

            async for line in process.stdout:
                line_text = line.decode("utf-8", errors="replace").strip()
                output_lines.append(line_text)

                if line_text:
                    logger.debug(f"VDSCopy: {line_text}")

                # Parse progress from VDSCopy output
                progress, message = self._parse_progress(line_text, total_bricks, processed_bricks)

                # Update total bricks if found
                if "Total bricks:" in line_text:
                    match = re.search(r"Total bricks:\s*(\d+)", line_text)
                    if match:
                        total_bricks = int(match.group(1))

                # Update processed bricks if found
                if "Processing brick" in line_text or "Copied brick" in line_text:
                    processed_bricks += 1

                # Call progress callback
                if progress_callback and progress > 0:
                    await progress_callback(progress, message)

            await process.wait()

            if process.returncode == 0:
                logger.info(f"VDSCopy completed successfully")
                return {
                    "status": "success",
                    "source": source_path,
                    "dest": dest_url,
                    "output": "\n".join(output_lines[-20:])  # Last 20 lines
                }
            else:
                error_output = "\n".join(output_lines[-10:])
                logger.error(f"VDSCopy failed with code {process.returncode}: {error_output}")
                raise Exception(f"VDSCopy failed: {error_output}")

        except asyncio.CancelledError:
            logger.warning("VDSCopy cancelled")
            raise
        except Exception as e:
            logger.error(f"VDSCopy error: {e}")
            raise

    def _parse_progress(
        self,
        line: str,
        total_bricks: int,
        processed_bricks: int
    ) -> tuple[float, str]:
        """
        Parse progress from VDSCopy output line.

        Returns:
            (progress, message) where progress is 0.0-1.0
        """
        # Try to extract percentage
        pct_match = re.search(r"(\d+(?:\.\d+)?)\s*%", line)
        if pct_match:
            pct = float(pct_match.group(1))
            return pct / 100.0, line

        # Calculate from brick counts
        if total_bricks > 0 and processed_bricks > 0:
            progress = min(processed_bricks / total_bricks, 1.0)
            return progress, f"Processed {processed_bricks}/{total_bricks} bricks"

        # Check for specific stages
        if "Initializing" in line or "Starting" in line:
            return 0.01, line
        elif "Scanning" in line:
            return 0.05, line
        elif "Copying" in line or "Uploading" in line:
            return 0.1, line
        elif "Finalizing" in line:
            return 0.95, line
        elif "Complete" in line or "Done" in line:
            return 1.0, line

        return 0.0, ""

    async def check_vdscopy_available(self) -> bool:
        """
        Check if VDSCopy is available in the container.

        Returns:
            True if VDSCopy is available
        """
        try:
            process = await asyncio.create_subprocess_exec(
                "docker", "exec", self.container_name,
                self.vdscopy_path, "--help",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            await process.wait()
            return process.returncode == 0
        except Exception as e:
            logger.error(f"Error checking VDSCopy: {e}")
            return False


# Singleton instance
_vdscopy_runner: Optional[VDSCopyRunner] = None


def get_vdscopy_runner() -> VDSCopyRunner:
    """Get or create the VDSCopy runner singleton"""
    global _vdscopy_runner
    if _vdscopy_runner is None:
        _vdscopy_runner = VDSCopyRunner()
    return _vdscopy_runner
