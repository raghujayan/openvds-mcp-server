"""
VDS Client - OpenVDS integration layer for REAL data access

Enhanced with:
- Mount health checking (VPN/NFS awareness)
- Elasticsearch metadata integration (fast queries without opening VDS files)
- Graceful fallback when ES or mounts unavailable
"""

import logging
import time
from typing import Optional, Dict, List, Any, Tuple
import asyncio
from pathlib import Path
import os
import numpy as np

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    openvds = None
    HAS_OPENVDS = False

# Import our new modules
# Use try/except to handle both module and script execution contexts
try:
    from src.mount_health import MountHealthChecker, MountHealthStatus
    from src.es_metadata_client import ESMetadataClient
    from src.query_cache import get_cache
    from src.seismic_viz import get_visualizer
    from src.data_integrity import get_integrity_agent
    from src.vds_connection import VDSConnectionResolver, parse_vds_source
    from src.survey_resolver import SurveyResolver
    from src.z_window import resolve_z_window_for_axis
except ImportError:
    # Fallback for when running as script (python src/file.py)
    from mount_health import MountHealthChecker, MountHealthStatus
    from es_metadata_client import ESMetadataClient
    from query_cache import get_cache
    from seismic_viz import get_visualizer
    from data_integrity import get_integrity_agent
    from vds_connection import VDSConnectionResolver, parse_vds_source
    from survey_resolver import SurveyResolver
    from z_window import resolve_z_window_for_axis

logger = logging.getLogger("vds-client")


class VDSExtractionError(Exception):
    """Raised when a VDS data extraction request fails."""
    pass


class VDSClient:
    """Client for interacting with OpenVDS datasets"""
    
    # Standard seismic dimension conventions
    SAMPLE_DIM = 0      # Time/Depth
    CROSSLINE_DIM = 1   
    INLINE_DIM = 2
    
    # Cloud VDS handles embed the auth token at open time.  Evict them
    # before the token's 80%-of-TTL refresh point (Azure AD TTL = 3600s,
    # so 80% = 2880s).  45 minutes keeps a comfortable margin.
    CLOUD_HANDLE_TTL_SECONDS = 45 * 60  # 2700s

    def __init__(self):
        self.is_connected = False
        self.available_surveys: List[Dict[str, Any]] = []
        self.vds_handles: Dict[str, Any] = {}  # Cache of open VDS handles
        self._handle_opened_at: Dict[str, float] = {}  # Timestamp per cached handle
        self.demo_mode = False
        self.connection_resolver: Optional[VDSConnectionResolver] = None
        self.survey_resolver = SurveyResolver()

        # Path configuration for translating ES paths to host paths
        # ACTIVE_VDS_SOURCE selects which mount to use: "fatso" or "hue"
        # This enables fast profile switching without container restart
        self.active_vds_source = os.getenv("ACTIVE_VDS_SOURCE", "fatso")
        # Legacy support: VDS_DATA_PATH for backward compatibility
        self.vds_data_path = os.getenv("VDS_DATA_PATH", "").split(":")[0]

        # Mount health checking
        self.mount_health_enabled = os.getenv("MOUNT_HEALTH_CHECK_ENABLED", "true").lower() == "true"
        self.mount_health_checker = MountHealthChecker(
            timeout_seconds=float(os.getenv("MOUNT_HEALTH_CHECK_TIMEOUT", "10")),
            max_retries=int(os.getenv("MOUNT_HEALTH_CHECK_RETRIES", "3"))
        )
        self.mount_health_results: Dict[str, Any] = {}

        # Elasticsearch integration
        self.es_enabled = os.getenv("ES_ENABLED", "true").lower() == "true"
        self.es_client: Optional[ESMetadataClient] = None
        self.use_elasticsearch = False  # Will be set during initialization

        # Query cache for performance
        self.cache = get_cache()

        # API response size limits (prevent huge payloads)
        self.max_data_elements = int(os.getenv("MAX_DATA_ELEMENTS", "100000"))  # ~400KB for float32

    def configure_cloud_access(
        self,
        osdu_url: str = "",
        osdu_token: str = "",
        osdu_client_id: str = "",
        osdu_client_secret: str = "",
        osdu_tenant_id: str = "",
        aws_access_key: str = "",
        aws_secret_key: str = "",
        aws_session_token: str = "",
        aws_region: str = "us-east-1",
    ) -> None:
        """Configure credentials for cloud and SDMS VDS access.

        Called by the backend after OSDU authentication to enable
        sd://, s3://, and azure:// URLs in extraction tools.
        """
        # Create a sync token provider for auto-refresh inside OpenVDS calls
        token_provider = None
        if osdu_client_id and osdu_client_secret and osdu_tenant_id:
            from vds_connection import SyncTokenProvider
            token_provider = SyncTokenProvider(
                tenant_id=osdu_tenant_id,
                client_id=osdu_client_id,
                client_secret=osdu_client_secret,
            )

        self.connection_resolver = VDSConnectionResolver(
            osdu_url=osdu_url,
            osdu_token=osdu_token,
            osdu_client_id=osdu_client_id,
            osdu_client_secret=osdu_client_secret,
            osdu_tenant_id=osdu_tenant_id,
            token_provider=token_provider,
            aws_access_key=aws_access_key,
            aws_secret_key=aws_secret_key,
            aws_session_token=aws_session_token,
            aws_region=aws_region,
        )
        logger.info(f"Cloud access configured (OSDU: {'yes' if osdu_url else 'no'}, AWS: {'yes' if aws_access_key else 'no'}, auto-refresh: {'yes' if token_provider else 'no'})")

    def _safe_coordinate_to_index(
        self,
        axis,
        coordinate: float,
        max_index: int
    ) -> int:
        """
        Safely convert coordinate to sample index with rounding and clamping.

        Args:
            axis: OpenVDS axis descriptor
            coordinate: Coordinate value to convert
            max_index: Maximum valid index (dimension size - 1)

        Returns:
            Clamped index in range [0, max_index]
        """
        # Round to nearest sample (not truncate)
        index = round(axis.coordinateToSampleIndex(float(coordinate)))

        # Clamp to valid range
        return max(0, min(index, max_index))

    def _get_no_value_sentinel(self, layout, channel: int = 0) -> Optional[float]:
        """
        Get the no-value sentinel from VDS channel descriptor.

        VDS may use a specific value (not NaN) to represent missing data.

        Args:
            layout: OpenVDS layout
            channel: Channel number (default 0)

        Returns:
            No-value sentinel, or None if not set
        """
        try:
            channel_descriptor = layout.getChannelDescriptor(channel)
            no_value = channel_descriptor.getNoValue()
            return no_value
        except Exception as e:
            logger.debug(f"Could not get no-value sentinel: {e}")
            return None

    def _count_null_traces(
        self,
        buffer: np.ndarray,
        no_value: Optional[float] = None,
        axis: int = 1
    ) -> int:
        """
        Count null/bad traces in extracted data.

        A trace is null if ALL samples are either NaN or equal to no-value sentinel.

        Args:
            buffer: Data buffer (2D or 3D array)
            no_value: No-value sentinel (if None, only check NaN)
            axis: Axis along which to check (default 1 = samples)

        Returns:
            Count of null traces
        """
        # Check for NaN traces
        nan_mask = np.isnan(buffer).all(axis=axis)

        # Check for no-value traces (if sentinel is set and not NaN)
        if no_value is not None and not np.isnan(no_value):
            # For float no-value, use tolerance
            no_value_mask = np.isclose(buffer, no_value, rtol=1e-5).all(axis=axis)
            null_mask = nan_mask | no_value_mask
        else:
            null_mask = nan_mask

        return int(null_mask.sum())

    def _compute_extraction_stats(
        self,
        buffer: np.ndarray,
        no_value: Optional[float] = None,
        trace_axis: int = 1,
    ) -> dict:
        """
        Compute data quality statistics from an extracted 2D buffer.

        All values are computed directly from the buffer — no estimation.

        Args:
            buffer: 2D array (traces x samples or inlines x crosslines)
            no_value: No-value sentinel from VDS layout
            trace_axis: Axis along which traces run (1 for inline/crossline, 0 for timeslice)

        Returns:
            Dict with amplitude_range, mean_amplitude, std_amplitude,
            null_traces, null_trace_ratio, dynamic_range_db
        """
        # Mask out NaN and no-value sentinels for clean statistics
        mask = np.isnan(buffer)
        if no_value is not None and not np.isnan(no_value):
            mask = mask | np.isclose(buffer, no_value, rtol=1e-5)
        clean = buffer[~mask]

        null_traces = self._count_null_traces(buffer, no_value, axis=trace_axis)
        total_traces = buffer.shape[0] if trace_axis == 1 else buffer.shape[1]
        null_trace_ratio = float(null_traces) / float(total_traces) if total_traces > 0 else 0.0

        stats = {
            "null_traces": null_traces,
            "null_trace_ratio": round(null_trace_ratio, 6),
        }

        if len(clean) > 0:
            stats["amplitude_range"] = [float(clean.min()), float(clean.max())]
            stats["mean_amplitude"] = float(clean.mean())
            stats["std_amplitude"] = float(clean.std())

            # Dynamic range: 20 * log10(peak_abs / rms) from clean samples.
            rms = float(np.sqrt(np.mean(clean ** 2)))
            peak_abs = float(np.abs(clean).max())
            if rms > 0 and peak_abs > 0:
                stats["dynamic_range_db"] = round(
                    float(20 * np.log10(peak_abs / rms)), 2
                )
        else:
            stats["amplitude_range"] = None
            stats["mean_amplitude"] = None
            stats["std_amplitude"] = None

        return stats

    async def _safe_wait_for_completion(self, request):
        """
        Safely wait for OpenVDS request completion without blocking event loop.

        OpenVDS waitForCompletion() is a blocking call. We run it in a thread pool
        to avoid blocking the async event loop. Raises on failure.

        Args:
            request: OpenVDS request object

        Raises:
            VDSExtractionError: If the VDS request fails
        """
        success = await asyncio.to_thread(request.waitForCompletion)
        if not success:
            error_msg = "Unknown VDS error"
            try:
                error_msg = request.getErrorMessage()
            except Exception:
                pass
            raise VDSExtractionError(f"VDS extraction failed: {error_msg}")

    def _translate_path(self, es_path: str) -> str:
        """
        Translate Elasticsearch path to actual container mount path

        ES paths are stored as /vds-data/... (canonical path in catalog)
        Container may have:
        - Direct mount: /data (default docker-compose setup)
        - Direct mount: /vds-data (simple setup)
        - Multi-mount: /mnt/fatso, /mnt/hue (profile-based setup)

        ACTIVE_VDS_SOURCE env var selects which mount to use for multi-mount.

        Args:
            es_path: Path from Elasticsearch metadata

        Returns:
            Translated path pointing to the active VDS source mount
        """
        if not es_path:
            return es_path

        # If path starts with /vds-data/, check which mount strategy to use
        if es_path.startswith("/vds-data/"):
            from pathlib import Path
            
            # Strategy 1: Check if /data exists (default docker-compose mount)
            if Path("/data").exists():
                translated = es_path.replace("/vds-data/", "/data/", 1)
                logger.debug(f"Path translation (/data mount): {es_path} -> {translated}")
                return translated
            
            # Strategy 2: Check if /mnt/{source} exists (multi-mount setup)
            multi_mount_path = f"/mnt/{self.active_vds_source}"
            if Path(multi_mount_path).exists():
                translated = es_path.replace("/vds-data/", f"{multi_mount_path}/", 1)
                logger.debug(f"Path translation (multi-mount): {es_path} -> {translated}")
                return translated
            
            # Strategy 3: Check if /vds-data exists directly (simple mount)
            if Path("/vds-data").exists():
                logger.debug(f"Path translation (direct): {es_path} (unchanged)")
                return es_path  # Path is already correct
            
            # Strategy 4: Legacy VDS_DATA_PATH support
            if self.vds_data_path:
                translated = es_path.replace("/vds-data/", self.vds_data_path.rstrip("/") + "/", 1)
                logger.debug(f"Path translation (legacy): {es_path} -> {translated}")
                return translated

        # Path doesn't need translation
        return es_path

    async def initialize(self):
        """
        Initialize the VDS client with mount health checking and Elasticsearch

        Initialization flow:
        1. Check mount health
        2. Try Elasticsearch for metadata
        3. Fall back to direct VDS scanning if ES unavailable
        4. Fall back to demo mode if all else fails
        """
        logger.info("Initializing VDS Client...")

        # Step 1: Check mount health
        await self._check_mount_health()

        # Step 2: Try Elasticsearch connection
        if self.es_enabled:
            logger.info("Elasticsearch enabled, attempting connection...")
            self.es_client = ESMetadataClient(
                es_url=os.getenv("ES_URL", "http://elasticsearch:9200"),
                index_name=os.getenv("ES_INDEX", "vds-metadata")
            )
            self.use_elasticsearch = await self.es_client.initialize()

            if self.use_elasticsearch:
                logger.info("✓ Elasticsearch connected - using fast metadata queries")
                # Load surveys from Elasticsearch
                await self._load_surveys_from_es()
                # NOTE: VDS files will be opened on-demand when data extraction is requested
                # Opening all 2858+ files at startup would take too long for MCP protocol
                logger.info("VDS files will be opened on-demand for data extraction")
            else:
                logger.warning("✗ Elasticsearch unavailable - falling back to direct VDS scanning")

        # Step 3: Fall back to direct scanning if ES not available
        if not self.use_elasticsearch:
            if not HAS_OPENVDS:
                logger.warning("OpenVDS library not available, running in demo mode")
                self.demo_mode = True
                self._setup_demo_data()
            else:
                # Check if we're using the mock module
                if hasattr(openvds, '__MOCK_MODULE__'):
                    logger.warning("OpenVDS mock module detected - real OpenVDS not installed, running in demo mode")
                    self.demo_mode = True
                    self._setup_demo_data()
                else:
                    logger.info("OpenVDS library loaded successfully")
                    await self._scan_for_surveys()

                if not self.available_surveys:
                    logger.info("No VDS files found, using demo data")
                    self.demo_mode = True
                    self._setup_demo_data()

        self.is_connected = True
        logger.info(
            f"VDS Client initialized:\n"
            f"  - Demo mode: {self.demo_mode}\n"
            f"  - Elasticsearch: {self.use_elasticsearch}\n"
            f"  - Mount health: {self.mount_health_enabled}\n"
            f"  - Surveys available: {len(self.available_surveys)}"
        )

    async def _check_mount_health(self):
        """Check health of all VDS data mounts"""
        if not self.mount_health_enabled:
            logger.info("Mount health checking disabled")
            return

        vds_paths = os.environ.get("VDS_DATA_PATH", "").split(":")
        if not vds_paths or not vds_paths[0]:
            logger.warning("No VDS_DATA_PATH configured")
            return

        logger.info(f"Checking health of {len(vds_paths)} mount(s)...")

        self.mount_health_results = await self.mount_health_checker.check_multiple_mounts(vds_paths)

        # Log results
        healthy_count = 0
        for path, result in self.mount_health_results.items():
            if result.is_healthy:
                healthy_count += 1
                logger.info(f"✓ {result}")
            else:
                logger.error(f"✗ {result}")
                logger.error(f"  Remediation: {self.mount_health_checker.get_remediation_advice(result)}")

        if healthy_count == 0:
            logger.error("WARNING: No healthy mounts detected! VDS data may be inaccessible.")
        elif healthy_count < len(vds_paths):
            logger.warning(f"WARNING: Only {healthy_count}/{len(vds_paths)} mounts are healthy")

    async def _load_surveys_from_es(self):
        """Load survey metadata from Elasticsearch"""
        if not self.es_client or not self.use_elasticsearch:
            return

        try:
            # Load ALL surveys from ES for caching
            # This ensures all operations work correctly without partial cache issues
            # NOTE: File existence checking is done lazily when accessing files,
            # not at startup (too slow for 2,858 surveys over network)
            surveys = await self.es_client.list_surveys(max_results=10000)
            self.available_surveys = surveys
            logger.info(f"Loaded {len(surveys)} surveys from Elasticsearch (complete cache)")
        except Exception as e:
            logger.error(f"Failed to load surveys from Elasticsearch: {e}")
            self.use_elasticsearch = False

    async def _open_vds_handles_from_metadata(self):
        """
        Open VDS files and cache handles based on metadata from Elasticsearch

        This ensures that even when using ES for metadata, we can still
        extract data from VDS files by having open handles cached.
        """
        if not HAS_OPENVDS or not self.available_surveys:
            return

        opened_count = 0
        failed_count = 0

        for survey in self.available_surveys:
            survey_id = survey.get("id")
            file_path = survey.get("file_path")

            if not file_path or file_path.startswith("demo://"):
                continue

            # Check if file exists and is accessible
            path = Path(file_path)
            if not path.exists():
                logger.warning(f"VDS file not found: {file_path}")
                failed_count += 1
                continue

            try:
                # Open VDS file and cache the handle
                vds_handle = openvds.open(str(file_path))
                if vds_handle:
                    self.vds_handles[survey_id] = vds_handle
                    opened_count += 1
                    logger.debug(f"Opened VDS handle for: {survey_id}")
                else:
                    logger.warning(f"openvds.open returned None for: {file_path}")
                    failed_count += 1

            except Exception as e:
                logger.error(f"Failed to open VDS file {file_path}: {e}")
                failed_count += 1

        logger.info(f"VDS handles opened: {opened_count} successful, {failed_count} failed")
    
    def _setup_demo_data(self):
        """Set up demo survey data for testing without real VDS files"""
        self.available_surveys = [
            {
                "id": "demo_gulf_mexico_2023",
                "name": "Gulf of Mexico 3D Survey 2023",
                "region": "Gulf of Mexico",
                "acquisition_date": "2023-06-15",
                "inline_range": [1000, 2500],
                "crossline_range": [500, 1800],
                "sample_range": [0, 4000],
                "sample_interval_ms": 4,
                "data_type": "3D Seismic",
                "file_path": "demo://gulf_mexico_2023.vds"
            },
            {
                "id": "demo_north_sea_2024",
                "name": "North Sea Prospect 4D Monitor",
                "region": "North Sea",
                "acquisition_date": "2024-03-20",
                "inline_range": [800, 1900],
                "crossline_range": [400, 1500],
                "sample_range": [0, 3500],
                "sample_interval_ms": 2,
                "data_type": "4D Seismic",
                "file_path": "demo://north_sea_2024.vds"
            },
            {
                "id": "demo_permian_basin_2022",
                "name": "Permian Basin Survey 2022",
                "region": "Permian Basin",
                "acquisition_date": "2022-11-10",
                "inline_range": [1200, 3000],
                "crossline_range": [600, 2200],
                "sample_range": [0, 5000],
                "sample_interval_ms": 4,
                "data_type": "3D Seismic",
                "file_path": "demo://permian_basin_2022.vds"
            }
        ]
    
    async def _scan_for_surveys(self):
        """Scan for available VDS files and extract real metadata"""
        vds_paths = os.environ.get("VDS_DATA_PATH", "").split(":")
        
        for path_str in vds_paths:
            if not path_str:
                continue
            
            path = Path(path_str)
            if path.exists() and path.is_dir():
                for vds_file in path.glob("**/*.vds"):
                    try:
                        survey_info = await self._extract_survey_info(vds_file)
                        if survey_info:
                            self.available_surveys.append(survey_info)
                    except Exception as e:
                        logger.error(f"Error processing {vds_file}: {e}")
    
    async def _extract_survey_info(self, vds_file: Path) -> Optional[Dict[str, Any]]:
        """Extract REAL metadata from a VDS file using OpenVDS"""
        if not HAS_OPENVDS:
            return None
            
        try:
            # Open the VDS file
            vds_handle = openvds.open(str(vds_file))
            if not vds_handle:
                logger.warning(f"openvds.open returned None for {vds_file}")
                return None

            # Get layout using module-level function
            layout = openvds.getLayout(vds_handle)

            # Check dimensionality
            dimensionality = layout.getDimensionality()
            if dimensionality < 3:
                # Skip 2D files for now - MCP server is designed for 3D+ data
                logger.debug(f"Skipping 2D VDS file: {vds_file}")
                if vds_handle:
                    try:
                        openvds.close(vds_handle)
                    except:
                        pass
                return None

            # Get axis descriptors
            inline_axis = layout.getAxisDescriptor(self.INLINE_DIM)
            crossline_axis = layout.getAxisDescriptor(self.CROSSLINE_DIM)
            sample_axis = layout.getAxisDescriptor(self.SAMPLE_DIM)

            # Extract coordinate ranges
            inline_range = [
                int(inline_axis.getCoordinateMin()),
                int(inline_axis.getCoordinateMax())
            ]
            crossline_range = [
                int(crossline_axis.getCoordinateMin()),
                int(crossline_axis.getCoordinateMax())
            ]
            sample_range = [
                int(sample_axis.getCoordinateMin()),
                int(sample_axis.getCoordinateMax())
            ]
            
            # Create survey name from filename
            survey_name = vds_file.stem.replace("_", " ").title()
            
            survey_info = {
                "id": vds_file.stem,
                "name": survey_name,
                "file_path": str(vds_file),
                "inline_range": inline_range,
                "crossline_range": crossline_range,
                "sample_range": sample_range,
                "inline_axis": inline_axis.getName(),
                "crossline_axis": crossline_axis.getName(),
                "sample_axis": sample_axis.getName(),
                "sample_unit": sample_axis.getUnit(),
                "dimensionality": layout.getDimensionality(),
                "channel_count": layout.getChannelCount(),
                "data_type": "3D Seismic" if layout.getDimensionality() == 3 else f"{layout.getDimensionality()}D Data"
            }
            
            # Store the handle for later use
            self.vds_handles[vds_file.stem] = vds_handle

            logger.info(f"Successfully loaded VDS: {survey_name}")
            return survey_info

        except Exception as e:
            logger.error(f"Failed to extract metadata from {vds_file}: {e}")
            # Close handle if it was opened
            if 'vds_handle' in locals() and vds_handle:
                try:
                    openvds.close(vds_handle)
                except:
                    pass
            return None
    
    async def _get_cloud_survey_metadata(self, survey_id: str) -> Dict[str, Any]:
        """Get survey metadata by opening a cloud/SDMS VDS handle directly.

        Used when the survey_id is an sd://, s3://, or azure:// URL
        that won't exist in the ES cache.
        """
        try:
            vds_handle = self._get_vds_handle(survey_id)
            if not vds_handle:
                return {"error": f"Failed to open cloud VDS: {survey_id}"}

            layout = openvds.getLayout(vds_handle)
            inline_axis = layout.getAxisDescriptor(self.INLINE_DIM)
            crossline_axis = layout.getAxisDescriptor(self.CROSSLINE_DIM)
            sample_axis = layout.getAxisDescriptor(self.SAMPLE_DIM)

            return {
                "id": survey_id,
                "name": survey_id.split("/")[-1],
                "file_path": survey_id,
                "inline_range": [int(inline_axis.getCoordinateMin()), int(inline_axis.getCoordinateMax())],
                "crossline_range": [int(crossline_axis.getCoordinateMin()), int(crossline_axis.getCoordinateMax())],
                "sample_range": [int(sample_axis.getCoordinateMin()), int(sample_axis.getCoordinateMax())],
                "dimensionality": layout.getDimensionality(),
                "channel_count": layout.getChannelCount(),
                "source": "cloud",
            }
        except Exception as e:
            logger.error(f"Failed to get cloud survey metadata: {e}", exc_info=True)
            return {"error": f"Failed to open cloud VDS: {e}"}

    def _open_vds(self, identifier: str) -> Optional[Any]:
        """Open a VDS from any source: local path, sd://, s3://, azure://.

        Uses VDSConnectionResolver to build the correct openvds.open() params.
        Falls back to simple openvds.open(path) for local files.
        """
        if not HAS_OPENVDS:
            return None

        source = parse_vds_source(identifier)

        # Local files — direct open
        if source.source_type == "local":
            return openvds.open(identifier)

        # Cloud/SDMS — need resolver with credentials
        if self.connection_resolver is None:
            logger.error(f"No connection resolver configured for {source.source_type} source: {identifier}")
            return None

        params = self.connection_resolver.resolve(identifier)

        if params["method"] == "url":
            return openvds.open(params["url"])

        if params["method"] == "url_conn":
            logger.info(f"Opening VDS via url+connectionString: {identifier}")
            return openvds.open(params["url"], params["connectionString"])

        # Build OpenOptions object (fallback for AWS/Azure)
        opts_class_name = params.get("options_class", "")
        opts_dict = params.get("options", {})
        opts_class = getattr(openvds, opts_class_name, None)
        if opts_class is None:
            logger.error(f"OpenVDS does not have {opts_class_name}")
            return None

        opts = opts_class()
        for key, value in opts_dict.items():
            if value and hasattr(opts, key):
                setattr(opts, key, value)

        logger.info(f"Opening VDS via {opts_class_name}: {identifier}")
        return openvds.open(opts)

    def _get_vds_handle(self, survey_id: str) -> Optional[Any]:
        """
        Get or open a VDS handle for the survey

        Resolution strategies:
        0. Cloud/SDMS URLs (sd://, s3://, azure://) → _open_vds with resolver
        1. Check handle cache first (fastest)
        2. Search in-memory survey list (all surveys from ES)
        3. Translate path and open VDS file

        NOTE: For surveys not in the cache, callers should pass
        the file_path from get_survey_metadata() result, not the survey_id.
        get_survey_metadata() queries ES for all 2858+ surveys.

        Supports both dict (Elasticsearch) and list (direct scanning) structures
        """
        logger.info(f"_get_vds_handle called with survey_id: '{survey_id}'")

        # Strategy 0: Cloud/SDMS URLs — resolve via connection resolver
        if self.survey_resolver.is_cloud(survey_id):
            cached = self.vds_handles.get(survey_id)
            if cached is not None:
                age = time.time() - self._handle_opened_at.get(survey_id, 0)
                if age < self.CLOUD_HANDLE_TTL_SECONDS:
                    return cached
                # Stale handle — evict and re-open with fresh token
                logger.info(f"  Cloud handle expired ({age:.0f}s > {self.CLOUD_HANDLE_TTL_SECONDS}s), re-opening: {survey_id}")
                try:
                    openvds.close(cached)
                except Exception:
                    pass
                del self.vds_handles[survey_id]
                self._handle_opened_at.pop(survey_id, None)

            logger.info(f"  Cloud/SDMS URL detected, using _open_vds")
            vds_handle = self._open_vds(survey_id)
            if vds_handle:
                self.vds_handles[survey_id] = vds_handle
                self._handle_opened_at[survey_id] = time.time()
            return vds_handle
        logger.info(f"  available_surveys type: {type(self.available_surveys)}")
        logger.info(f"  available_surveys length: {len(self.available_surveys)}")

        # Check handle cache first
        if survey_id in self.vds_handles:
            logger.info(f"  Found in handle cache!")
            return self.vds_handles[survey_id]

        # Determine if available_surveys is a dict or list
        is_dict = isinstance(self.available_surveys, dict)
        logger.info(f"  is_dict: {is_dict}")

        # Get iterable of survey objects
        if is_dict:
            # Elasticsearch mode: available_surveys is {survey_id: {metadata}}
            # Try direct key lookup first
            survey = self.available_surveys.get(survey_id)

            if not survey:
                # Try file_path match
                survey = next((s for s in self.available_surveys.values() if s.get("file_path") == survey_id), None)

            # Strategy 3: Try partial path match
            if not survey and "/" in survey_id:
                basename = survey_id.split("/")[-1].replace(".vds", "")
                survey = self.available_surveys.get(basename)
                if survey:
                    logger.info(f"Resolved survey_id via basename extraction: {survey_id} -> {basename}")
        else:
            # Direct scanning mode: available_surveys is [{id: survey_id, ...}, ...]
            # Strategy 1: Try exact file_path match first
            logger.info(f"  Strategy 1: Trying file_path match...")
            survey = next((s for s in self.available_surveys if s.get("file_path") == survey_id), None)
            logger.info(f"  Strategy 1 result: {'FOUND' if survey else 'NOT FOUND'}")

            # Strategy 2: Fall back to ID-based match
            if not survey:
                logger.info(f"  Strategy 2: Trying id match...")
                survey = next((s for s in self.available_surveys if s.get("id") == survey_id), None)
                logger.info(f"  Strategy 2 result: {'FOUND' if survey else 'NOT FOUND'}")
                if survey:
                    logger.info(f"  Matched survey: id='{survey.get('id')}', file_path='{survey.get('file_path')}'")

            # Strategy 2.5: Try ID match with .vds extension stripped
            if not survey and survey_id.endswith(".vds"):
                stripped_id = survey_id[:-4]  # Remove .vds
                logger.info(f"  Strategy 2.5: Trying id match without .vds extension: '{stripped_id}'")
                survey = next((s for s in self.available_surveys if s.get("id") == stripped_id), None)
                logger.info(f"  Strategy 2.5 result: {'FOUND' if survey else 'NOT FOUND'}")
                if survey:
                    logger.info(f"  Matched survey: id='{survey.get('id')}', file_path='{survey.get('file_path')}'")

            # Strategy 3: Try partial path match
            if not survey and "/" in survey_id:
                logger.info(f"  Strategy 3: Trying basename extraction...")
                basename = survey_id.split("/")[-1].replace(".vds", "")
                logger.info(f"  Extracted basename: '{basename}'")
                survey = next((s for s in self.available_surveys if s.get("id") == basename), None)
                logger.info(f"  Strategy 3 result: {'FOUND' if survey else 'NOT FOUND'}")
                if survey:
                    logger.info(f"Resolved survey_id via basename extraction: {survey_id} -> {basename}")

        if not survey:
            # Last resort: If survey_id looks like a file path and file exists, open it directly
            # This handles surveys that aren't in the ES cache (e.g., newly added files)
            if "/" in survey_id or "\\" in survey_id:
                logger.info(f"  Survey not in cache, but survey_id looks like file path")
                logger.info(f"  Attempting direct file open...")

                # Translate path (in case it's an ES path like /vds-data/...)
                file_path = self._translate_path(survey_id)

                # Check if file exists
                from pathlib import Path
                if Path(file_path).exists():
                    logger.info(f"  File exists! Opening directly: {file_path}")
                    try:
                        vds_handle = self._open_vds(file_path)
                        if vds_handle:
                            self.vds_handles[survey_id] = vds_handle
                        return vds_handle
                    except Exception as e:
                        logger.error(f"  Failed to open file: {e}")
                        return None
                else:
                    logger.error(f"  File does not exist: {file_path}")
                    logger.error(f"  NOTE: Survey exists in Elasticsearch but VDS file not found on currently mounted volume")
                    logger.error(f"  Mounted VDS paths: {self.vds_data_path}")
                    logger.error(f"  This can happen when switching between data sources (e.g., FATSO vs NAS with different file sets)")

            logger.error(f"Survey not found in available_surveys: {survey_id}")
            logger.error(f"  Available survey count: {len(self.available_surveys)}")
            if self.available_surveys:
                sample_ids = [s.get('id', 'NO_ID') for s in list(self.available_surveys)[:5]]
                logger.error(f"  Sample survey IDs: {sample_ids}")
            logger.error(f"  NOTE: Only {len(self.available_surveys)} surveys cached. Survey may exist in ES but not in cache.")
            return None

        if survey.get("file_path", "").startswith("demo://"):
            logger.debug(f"Skipping demo survey: {survey_id}")
            return None

        try:
            # Translate ES path to host path
            file_path = self._translate_path(survey["file_path"])
            logger.info(f"Opening VDS file: {file_path}")
            logger.info(f"  Survey ID: {survey_id}")
            logger.info(f"  Matched survey: {survey.get('id')}")
            logger.info(f"  Original ES path: {survey['file_path']}")

            vds_handle = self._open_vds(file_path)

            # Cache using the original survey_id (whatever was requested)
            self.vds_handles[survey_id] = vds_handle

            # Also cache using the survey's official ID (for consistency)
            if survey.get("id") != survey_id:
                self.vds_handles[survey["id"]] = vds_handle

            return vds_handle

        except Exception as e:
            logger.error(f"Failed to open VDS file for survey_id '{survey_id}': {e}")
            logger.error(f"  Matched survey ID: {survey.get('id')}")
            logger.error(f"  Original ES path: {survey.get('file_path')}")
            logger.error(f"  Translated host path: {file_path if 'file_path' in locals() else 'N/A'}")
            return None
    
    async def search_surveys(
        self,
        search_query: Optional[str] = None,
        filter_region: Optional[str] = None,
        filter_year: Optional[int] = None,
        max_results: int = 1000
    ) -> List[Dict[str, Any]]:
        """
        Search surveys with free-text query and filters

        Args:
            search_query: Free-text search (searches file paths and names)
            filter_region: Region filter
            filter_year: Year filter
            max_results: Maximum results (internal limit)
        """
        # Check cache first
        cached = self.cache.get_search_results(
            search_query=search_query,
            filter_region=filter_region,
            filter_year=filter_year,
            max_results=max_results
        )
        if cached is not None:
            logger.info(f"Cache HIT: Returning {len(cached)} cached results")
            return cached

        # Use Elasticsearch for search if available
        if self.use_elasticsearch and self.es_client:
            try:
                results = await self.es_client.search_surveys(
                    search_query=search_query,
                    filter_region=filter_region,
                    filter_year=filter_year,
                    max_results=max_results
                )
                # Cache the results
                self.cache.set_search_results(
                    results,
                    search_query=search_query,
                    filter_region=filter_region,
                    filter_year=filter_year,
                    max_results=max_results
                )
                return results
            except Exception as e:
                logger.error(f"Error searching Elasticsearch: {e}")

        # Fall back to in-memory search
        surveys = self.available_surveys.copy()

        # Apply free-text search
        if search_query:
            search_lower = search_query.lower()
            surveys = [
                s for s in surveys
                if search_lower in s.get("name", "").lower() or
                   search_lower in s.get("file_path", "").lower() or
                   search_lower in s.get("region", "").lower() or
                   search_lower in s.get("data_type", "").lower()
            ]

        # Apply region filter
        if filter_region:
            surveys = [
                s for s in surveys
                if filter_region.lower() in s.get("region", "").lower() or
                   filter_region.lower() in s.get("name", "").lower() or
                   filter_region.lower() in s.get("file_path", "").lower()
            ]

        # Apply year filter
        if filter_year:
            surveys = [
                s for s in surveys
                if str(filter_year) in s.get("acquisition_date", "") or
                   str(filter_year) in s.get("file_path", "")
            ]

        return surveys[:max_results]

    async def list_surveys(
        self,
        filter_region: Optional[str] = None,
        filter_year: Optional[int] = None,
        max_results: int = 50  # Default to 50 to keep response under 1MB
    ) -> List[Dict[str, Any]]:
        """
        List available surveys with optional filtering

        Uses Elasticsearch if available for fast queries,
        otherwise filters in-memory cached surveys

        Args:
            filter_region: Optional region filter
            filter_year: Optional year filter
            max_results: Maximum number of results (default 50, max 200)
        """
        # Cap max_results to prevent MCP message size issues (>1MB)
        max_results = min(max_results, 200)

        # Use Elasticsearch for filtering if available
        if self.use_elasticsearch and self.es_client:
            try:
                return await self.es_client.list_surveys(
                    filter_region=filter_region,
                    filter_year=filter_year,
                    max_results=max_results
                )
            except Exception as e:
                logger.error(f"Error querying Elasticsearch, falling back to cached data: {e}")

        # Fall back to in-memory filtering
        surveys = self.available_surveys.copy()

        if filter_region:
            surveys = [
                s for s in surveys
                if filter_region.lower() in s.get("region", "").lower() or
                   filter_region.lower() in s.get("name", "").lower() or
                   filter_region.lower() in s.get("file_path", "").lower()
            ]

        if filter_year:
            surveys = [
                s for s in surveys
                if str(filter_year) in s.get("acquisition_date", "") or
                   str(filter_year) in s.get("file_path", "")
            ]

        # Apply max_results limit
        return surveys[:max_results]

    async def get_survey_statistics(
        self,
        filter_region: Optional[str] = None,
        filter_year: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Get aggregate statistics about available surveys

        Returns counts, distribution, and sample surveys without loading all data
        """
        # Use Elasticsearch aggregations if available
        if self.use_elasticsearch and self.es_client:
            try:
                return await self.es_client.get_index_stats()
            except Exception as e:
                logger.error(f"Error getting ES stats: {e}")

        # Fall back to in-memory analysis
        surveys = await self.search_surveys(
            filter_region=filter_region,
            filter_year=filter_year,
            max_results=10000
        )

        # Calculate statistics
        total_count = len(surveys)

        # Group by data type
        type_distribution = {}
        for survey in surveys:
            dtype = survey.get("data_type", "Unknown")
            type_distribution[dtype] = type_distribution.get(dtype, 0) + 1

        # Extract unique regions from file paths
        regions = {}
        for survey in surveys:
            path = survey.get("file_path", "")
            # Simple heuristic: extract meaningful path segments
            parts = path.split("/")
            for part in parts:
                if len(part) > 3 and not part.endswith(".vds"):
                    regions[part] = regions.get(part, 0) + 1

        # Get top regions
        top_regions = sorted(regions.items(), key=lambda x: x[1], reverse=True)[:10]

        return {
            "total_surveys": total_count,
            "filters_applied": {
                "region": filter_region,
                "year": filter_year
            },
            "type_distribution": type_distribution,
            "top_regions": {k: v for k, v in top_regions},
            "sample_surveys": surveys[:5],
            "recommendations": {
                "total_surveys": total_count,
                "suggestion": (
                    "Use search_surveys with filters to narrow down results"
                    if total_count > 100
                    else f"Found {total_count} surveys - use search_surveys to list them"
                )
            }
        }

    async def get_survey_metadata(
        self,
        survey_id: str,
        include_stats: bool = True
    ) -> Dict[str, Any]:
        """
        Get detailed metadata for a specific survey

        Uses Elasticsearch if available for rich metadata,
        otherwise uses cached survey data
        """
        # Use SurveyResolver for clean classification — no fuzzy matching
        source_type = self.survey_resolver.classify(survey_id)

        if source_type == "cloud":
            return await self._get_cloud_survey_metadata(survey_id)

        # Local paths skip ES (ES query parser fails on file paths)
        looks_like_file_path = source_type == "local_path"

        # Try Elasticsearch first for detailed metadata (only if not a file path)
        if self.use_elasticsearch and self.es_client and not looks_like_file_path:
            try:
                logger.info(f"Searching Elasticsearch for survey_id: '{survey_id}'")
                metadata = await self.es_client.get_survey_metadata(
                    survey_id=survey_id,
                    include_stats=include_stats
                )
                if "error" not in metadata:
                    logger.info(f"✓ Found survey in Elasticsearch: {survey_id}")
                    return metadata
                else:
                    logger.warning(f"✗ Elasticsearch returned error: {metadata.get('error')}")
                # Fall through to cached data if ES returned error
            except Exception as e:
                logger.error(f"Error getting metadata from Elasticsearch: {e}", exc_info=True)

        # Fall back to cached survey data
        # Try multiple matching strategies: ID match, file_path match, or basename match
        logger.info(f"Searching cached surveys (count: {len(self.available_surveys)}) for: '{survey_id}'")
        survey = None

        # Strategy 1: Exact ID match
        survey = next(
            (s for s in self.available_surveys if s.get("id") == survey_id),
            None
        )
        if survey:
            logger.info(f"✓ Found survey in cache (exact ID match): {survey.get('id')}")

        # Strategy 2: Exact file_path match
        if not survey:
            survey = next(
                (s for s in self.available_surveys if s.get("file_path") == survey_id),
                None
            )
            if survey:
                logger.info(f"✓ Found survey in cache (file_path match): {survey.get('file_path')}")

        # Strategy 3: Basename match (for paths like /vds-data/folder/file.vds)
        if not survey and "/" in survey_id:
            basename = survey_id.split("/")[-1].replace(".vds", "")
            survey = next(
                (s for s in self.available_surveys if s.get("id") == basename),
                None
            )
            if survey:
                logger.info(f"✓ Found survey in cache (basename match): {basename}")

        # Strategy 4: Partial match (survey_id contains or is contained in cached ID)
        if not survey:
            # Try case-insensitive partial match
            survey_id_lower = survey_id.lower()
            for s in self.available_surveys:
                cached_id = s.get("id", "").lower()
                cached_path = s.get("file_path", "").lower()
                if survey_id_lower in cached_id or survey_id_lower in cached_path or cached_id in survey_id_lower:
                    survey = s
                    logger.info(f"✓ Found survey in cache (partial match): '{s.get('id')}' matches '{survey_id}'")
                    break

        if not survey:
            # Log sample of available survey IDs for debugging
            sample_ids = [s.get("id", "NO_ID")[:50] for s in list(self.available_surveys)[:5]]
            logger.error(f"✗ Survey not found: '{survey_id}'")
            logger.error(f"  Sample of available survey IDs: {sample_ids}")
            logger.error(f"  Total cached surveys: {len(self.available_surveys)}")
            return {"error": f"Survey not found: {survey_id}"}

        metadata = survey.copy()

        # For demo mode surveys, add simulated stats
        if self.demo_mode and include_stats:
            metadata["statistics"] = {
                "amplitude_range": [-1000, 1000],
                "mean_amplitude": 0.5,
                "rms_amplitude": 250.3,
                "total_traces": (
                    (survey["inline_range"][1] - survey["inline_range"][0]) *
                    (survey["crossline_range"][1] - survey["crossline_range"][0])
                ),
                "data_size_gb": 12.5,
                "quality_indicators": {
                    "signal_to_noise_ratio": 8.5,
                    "coverage_percentage": 98.7,
                    "null_trace_percentage": 0.3
                }
            }
            metadata["note"] = "Demo mode - simulated statistics"

        return metadata
    
    async def extract_inline(
        self,
        survey_id: str,
        inline_number: int,
        sample_range: Optional[List[int]] = None,
        return_data: bool = False,
        return_array: bool = False
    ) -> Dict[str, Any]:
        """
        Extract an inline slice from a survey using REAL OpenVDS data access

        Args:
            survey_id: Survey identifier
            inline_number: Inline number to extract
            sample_range: Optional [start, end] sample range
            return_data: If True, include raw data array in response (for validation)
        """
        survey = await self.get_survey_metadata(survey_id, include_stats=False)

        if "error" in survey:
            return survey

        inline_min, inline_max = survey["inline_range"]
        if not (inline_min <= inline_number <= inline_max):
            return {
                "error": f"Inline {inline_number} out of range [{inline_min}, {inline_max}]"
            }

        # If demo mode, return simulated response
        if self.demo_mode or survey.get("file_path", "").startswith("demo://"):
            sample_start, sample_end = sample_range or survey["sample_range"]
            return {
                "survey_id": survey_id,
                "extraction_type": "inline",
                "inline_number": inline_number,
                "sample_range": [sample_start, sample_end],
                "crossline_range": survey["crossline_range"],
                "dimensions": {
                    "crosslines": survey["crossline_range"][1] - survey["crossline_range"][0],
                    "samples": sample_end - sample_start
                },
                "data_summary": {
                    "amplitude_range": [-850, 920],
                    "mean_amplitude": 12.3,
                    "null_traces": 0
                },
                "note": "Demo mode - simulated data"
            }

        # REAL DATA EXTRACTION using OpenVDS
        try:
            vds_handle = self._get_vds_handle(survey_id)
            if not vds_handle:
                return {
                    "error": "Failed to open VDS file",
                    "details": f"Survey exists in Elasticsearch but VDS file not found on currently mounted volume: {self.vds_data_path}",
                    "suggestion": "This survey may be on a different data source. Try switching VDS profiles in the UI."
                }
            
            # Get layout and access manager using module-level functions
            layout = openvds.getLayout(vds_handle)
            manager = openvds.getAccessManager(vds_handle)

            # Get dimension sizes for clamping
            num_samples_total = layout.getDimensionNumSamples(self.SAMPLE_DIM)
            num_crosslines = layout.getDimensionNumSamples(self.CROSSLINE_DIM)
            num_inlines = layout.getDimensionNumSamples(self.INLINE_DIM)

            # Convert inline number to index with proper rounding and clamping
            inline_axis = layout.getAxisDescriptor(self.INLINE_DIM)
            inline_index = self._safe_coordinate_to_index(
                inline_axis, inline_number, num_inlines - 1
            )

            # Define sample range with proper index conversion and clamping
            # User ranges are INCLUSIVE, voxelMax is EXCLUSIVE, so add +1
            sample_axis = layout.getAxisDescriptor(self.SAMPLE_DIM)
            if sample_range:
                sample_start_idx = self._safe_coordinate_to_index(
                    sample_axis, sample_range[0], num_samples_total - 1
                )
                sample_end_idx = self._safe_coordinate_to_index(
                    sample_axis, sample_range[1], num_samples_total - 1
                ) + 1  # Exclusive upper bound
            else:
                sample_start_idx = 0
                sample_end_idx = num_samples_total

            # Validate sample range
            if sample_start_idx >= sample_end_idx:
                return {
                    "error": f"Invalid sample range: start {sample_start_idx} >= end {sample_end_idx}"
                }
            
            # Define voxel range for inline slice (voxelMax is exclusive)
            voxel_min = (sample_start_idx, 0, inline_index)
            voxel_max = (
                sample_end_idx,
                layout.getDimensionNumSamples(self.CROSSLINE_DIM),
                inline_index + 1
            )
            
            # Pre-allocate buffer with REVERSED dimensions for NumPy
            # voxel order is (sample, crossline, inline) but NumPy needs (crossline, sample)
            num_samples = sample_end_idx - sample_start_idx
            buffer = np.empty((num_crosslines, num_samples), dtype=np.float32)

            # Request data extraction
            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0
            )

            # Wait for completion (async-safe - runs in thread pool)
            await self._safe_wait_for_completion(request)

            # Get no-value sentinel for proper null detection
            no_value = self._get_no_value_sentinel(layout, channel=0)
            
            # Calculate statistics from real data
            result = {
                "survey_id": survey_id,
                "extraction_type": "inline",
                "inline_number": inline_number,
                # Include ALL ranges for 3D positioning
                "inline_range": survey["inline_range"],
                "crossline_range": survey["crossline_range"],
                "sample_range": [sample_range[0] if sample_range else survey["sample_range"][0],
                                sample_range[1] if sample_range else survey["sample_range"][1]],
                "dimensions": {
                    "crosslines": num_crosslines,
                    "samples": num_samples
                },
                "data_summary": self._compute_extraction_stats(buffer, no_value, trace_axis=1),
                "note": "Real data extracted from VDS file"
            }

            # Optionally include raw data and provenance for validation
            # Check payload size to prevent huge responses
            if return_data:
                total_elements = buffer.size
                if total_elements > self.max_data_elements:
                    logger.warning(
                        f"Data too large for survey={survey_id}, inline={inline_number}: "
                        f"{total_elements} elements (max: {self.max_data_elements}). "
                        f"Not returning raw data."
                    )
                    result["data_warning"] = (
                        f"Data too large ({total_elements} elements, "
                        f"max {self.max_data_elements}). Raw data not included."
                    )
                else:
                    result["data"] = buffer.tolist()  # Convert to list for JSON serialization

                    # Add provenance tracking (only when data is returned)
                    integrity_agent = get_integrity_agent()
                    source_info = {
                        "vds_file": survey.get("file_path", "unknown"),
                        "survey_id": survey_id,
                        "survey_name": survey.get("name", "unknown")
                    }
                    extraction_params = {
                        "section_type": "inline",
                        "section_number": inline_number,
                        "sample_range": result["sample_range"],
                        "crossline_range": result["crossline_range"]
                    }
                    result["provenance"] = integrity_agent.create_provenance_record(
                        buffer, source_info, extraction_params
                    )

            # Internal compute callers (e.g. horizon tracking) need the FULL-resolution
            # [crosslines, samples] array regardless of the JSON payload cap above — they
            # process it in-process and never serialize it back to the model. Hand over the
            # raw ndarray, not a JSON list.
            if return_array:
                result["data_array"] = buffer

            return result

        except Exception as e:
            logger.error(
                f"Error extracting inline for survey={survey_id}, inline={inline_number}: {e}",
                exc_info=True
            )
            return {"error": f"Data extraction failed: {str(e)}"}
    
    async def extract_crossline(
        self,
        survey_id: str,
        crossline_number: int,
        sample_range: Optional[List[int]] = None,
        return_data: bool = False
    ) -> Dict[str, Any]:
        """
        Extract a crossline slice from a survey using REAL OpenVDS data access

        Args:
            survey_id: Survey identifier
            crossline_number: Crossline number to extract
            sample_range: Optional [start, end] sample range
            return_data: If True, include raw data array in response (for validation)
        """
        survey = await self.get_survey_metadata(survey_id, include_stats=False)
        
        if "error" in survey:
            return survey
        
        crossline_min, crossline_max = survey["crossline_range"]
        if not (crossline_min <= crossline_number <= crossline_max):
            return {
                "error": f"Crossline {crossline_number} out of range [{crossline_min}, {crossline_max}]"
            }
        
        # If demo mode, return simulated response
        if self.demo_mode or survey.get("file_path", "").startswith("demo://"):
            sample_start, sample_end = sample_range or survey["sample_range"]
            return {
                "survey_id": survey_id,
                "extraction_type": "crossline",
                "crossline_number": crossline_number,
                "sample_range": [sample_start, sample_end],
                "inline_range": survey["inline_range"],
                "dimensions": {
                    "inlines": survey["inline_range"][1] - survey["inline_range"][0],
                    "samples": sample_end - sample_start
                },
                "data_summary": {
                    "amplitude_range": [-780, 890],
                    "mean_amplitude": 8.7,
                    "null_traces": 0
                },
                "note": "Demo mode - simulated data"
            }
        
        # REAL DATA EXTRACTION using OpenVDS
        try:
            vds_handle = self._get_vds_handle(survey_id)
            if not vds_handle:
                return {
                    "error": "Failed to open VDS file",
                    "details": f"Survey exists in Elasticsearch but VDS file not found on currently mounted volume: {self.vds_data_path}",
                    "suggestion": "This survey may be on a different data source. Try switching VDS profiles in the UI."
                }

            # Get layout and access manager using module-level functions
            layout = openvds.getLayout(vds_handle)
            manager = openvds.getAccessManager(vds_handle)

            # Get dimension sizes for clamping
            num_samples_total = layout.getDimensionNumSamples(self.SAMPLE_DIM)
            num_crosslines = layout.getDimensionNumSamples(self.CROSSLINE_DIM)
            num_inlines = layout.getDimensionNumSamples(self.INLINE_DIM)

            # Convert crossline number to index with proper rounding and clamping
            crossline_axis = layout.getAxisDescriptor(self.CROSSLINE_DIM)
            crossline_index = self._safe_coordinate_to_index(
                crossline_axis, crossline_number, num_crosslines - 1
            )

            # Define sample range with proper index conversion and clamping
            # User ranges are INCLUSIVE, voxelMax is EXCLUSIVE, so add +1
            sample_axis = layout.getAxisDescriptor(self.SAMPLE_DIM)
            if sample_range:
                sample_start_idx = self._safe_coordinate_to_index(
                    sample_axis, sample_range[0], num_samples_total - 1
                )
                sample_end_idx = self._safe_coordinate_to_index(
                    sample_axis, sample_range[1], num_samples_total - 1
                ) + 1  # Exclusive upper bound
            else:
                sample_start_idx = 0
                sample_end_idx = num_samples_total

            # Validate sample range
            if sample_start_idx >= sample_end_idx:
                return {
                    "error": f"Invalid sample range: start {sample_start_idx} >= end {sample_end_idx}"
                }
            
            # Define voxel range for crossline slice (voxelMax is exclusive)
            voxel_min = (sample_start_idx, crossline_index, 0)
            voxel_max = (
                sample_end_idx,
                crossline_index + 1,
                layout.getDimensionNumSamples(self.INLINE_DIM)
            )
            
            # Pre-allocate buffer with REVERSED dimensions for NumPy
            # voxel order is (sample, crossline, inline) but NumPy needs (inline, sample)
            num_samples = sample_end_idx - sample_start_idx
            buffer = np.empty((num_inlines, num_samples), dtype=np.float32)

            # Request data extraction
            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0
            )

            # Wait for completion (async-safe - runs in thread pool)
            await self._safe_wait_for_completion(request)

            # Get no-value sentinel for proper null detection
            no_value = self._get_no_value_sentinel(layout, channel=0)

            # Calculate statistics from real data
            result = {
                "survey_id": survey_id,
                "extraction_type": "crossline",
                "crossline_number": crossline_number,
                # Include ALL ranges for 3D positioning
                "inline_range": survey["inline_range"],
                "crossline_range": survey["crossline_range"],
                "sample_range": [sample_range[0] if sample_range else survey["sample_range"][0],
                                sample_range[1] if sample_range else survey["sample_range"][1]],
                "dimensions": {
                    "inlines": num_inlines,
                    "samples": num_samples
                },
                "data_summary": self._compute_extraction_stats(buffer, no_value, trace_axis=1),
                "note": "Real data extracted from VDS file"
            }

            # Optionally include raw data and provenance for validation
            # Check payload size to prevent huge responses
            if return_data:
                total_elements = buffer.size
                if total_elements > self.max_data_elements:
                    logger.warning(
                        f"Data too large for survey={survey_id}, crossline={crossline_number}: "
                        f"{total_elements} elements (max: {self.max_data_elements}). "
                        f"Not returning raw data."
                    )
                    result["data_warning"] = (
                        f"Data too large ({total_elements} elements, "
                        f"max {self.max_data_elements}). Raw data not included."
                    )
                else:
                    result["data"] = buffer.tolist()  # Convert to list for JSON serialization

                    # Add provenance tracking (only when data is returned)
                    integrity_agent = get_integrity_agent()
                    source_info = {
                        "vds_file": survey.get("file_path", "unknown"),
                        "survey_id": survey_id,
                        "survey_name": survey.get("name", "unknown")
                    }
                    extraction_params = {
                        "section_type": "crossline",
                        "section_number": crossline_number,
                        "sample_range": result["sample_range"],
                        "inline_range": result["inline_range"]
                    }
                    result["provenance"] = integrity_agent.create_provenance_record(
                        buffer, source_info, extraction_params
                    )

            return result

        except Exception as e:
            logger.error(
                f"Error extracting crossline for survey={survey_id}, crossline={crossline_number}: {e}",
                exc_info=True
            )
            return {"error": f"Data extraction failed: {str(e)}"}
    
    async def extract_volume_subset(
        self,
        survey_id: str,
        inline_range: List[int],
        crossline_range: List[int],
        sample_range: Optional[List[int]] = None
    ) -> Dict[str, Any]:
        """Extract a volumetric subset from a survey using REAL OpenVDS data access"""
        survey = await self.get_survey_metadata(survey_id, include_stats=False)
        
        if "error" in survey:
            return survey
        
        # If demo mode, return simulated response
        if self.demo_mode or survey.get("file_path", "").startswith("demo://"):
            sample_start, sample_end = sample_range or survey["sample_range"]
            inline_count = inline_range[1] - inline_range[0]
            crossline_count = crossline_range[1] - crossline_range[0]
            sample_count = sample_end - sample_start
            volume_size_mb = (inline_count * crossline_count * sample_count * 4) / (1024 * 1024)
            
            return {
                "survey_id": survey_id,
                "extraction_type": "volume_subset",
                "inline_range": inline_range,
                "crossline_range": crossline_range,
                "sample_range": [sample_start, sample_end],
                "dimensions": {
                    "inlines": inline_count,
                    "crosslines": crossline_count,
                    "samples": sample_count
                },
                "volume_statistics": {
                    "total_traces": inline_count * crossline_count,
                    "estimated_size_mb": round(volume_size_mb, 2),
                    "amplitude_range": [-920, 1050],
                    "mean_amplitude": 15.2
                },
                "note": "Demo mode - simulated data"
            }
        
        # REAL DATA EXTRACTION using OpenVDS
        try:
            vds_handle = self._get_vds_handle(survey_id)
            if not vds_handle:
                return {
                    "error": "Failed to open VDS file",
                    "details": f"Survey exists in Elasticsearch but VDS file not found on currently mounted volume: {self.vds_data_path}",
                    "suggestion": "This survey may be on a different data source. Try switching VDS profiles in the UI."
                }

            # Get layout and access manager using module-level functions
            layout = openvds.getLayout(vds_handle)
            manager = openvds.getAccessManager(vds_handle)

            # Get dimension sizes for clamping
            num_samples_total = layout.getDimensionNumSamples(self.SAMPLE_DIM)
            num_crosslines_total = layout.getDimensionNumSamples(self.CROSSLINE_DIM)
            num_inlines_total = layout.getDimensionNumSamples(self.INLINE_DIM)

            # Convert ranges to indices with proper rounding and clamping
            # User ranges are INCLUSIVE, voxelMax is EXCLUSIVE, so add +1
            inline_axis = layout.getAxisDescriptor(self.INLINE_DIM)
            crossline_axis = layout.getAxisDescriptor(self.CROSSLINE_DIM)
            sample_axis = layout.getAxisDescriptor(self.SAMPLE_DIM)

            inline_start_idx = self._safe_coordinate_to_index(
                inline_axis, inline_range[0], num_inlines_total - 1
            )
            inline_end_idx = self._safe_coordinate_to_index(
                inline_axis, inline_range[1], num_inlines_total - 1
            ) + 1  # Exclusive upper bound

            crossline_start_idx = self._safe_coordinate_to_index(
                crossline_axis, crossline_range[0], num_crosslines_total - 1
            )
            crossline_end_idx = self._safe_coordinate_to_index(
                crossline_axis, crossline_range[1], num_crosslines_total - 1
            ) + 1  # Exclusive upper bound

            if sample_range:
                sample_start_idx = self._safe_coordinate_to_index(
                    sample_axis, sample_range[0], num_samples_total - 1
                )
                sample_end_idx = self._safe_coordinate_to_index(
                    sample_axis, sample_range[1], num_samples_total - 1
                ) + 1  # Exclusive upper bound
            else:
                sample_start_idx = 0
                sample_end_idx = num_samples_total

            # Validate ranges
            if inline_start_idx >= inline_end_idx:
                return {
                    "error": f"Invalid inline range: start {inline_start_idx} >= end {inline_end_idx}"
                }
            if crossline_start_idx >= crossline_end_idx:
                return {
                    "error": f"Invalid crossline range: start {crossline_start_idx} >= end {crossline_end_idx}"
                }
            if sample_start_idx >= sample_end_idx:
                return {
                    "error": f"Invalid sample range: start {sample_start_idx} >= end {sample_end_idx}"
                }
            
            # Define voxel range (voxelMax is exclusive)
            voxel_min = (sample_start_idx, crossline_start_idx, inline_start_idx)
            voxel_max = (sample_end_idx, crossline_end_idx, inline_end_idx)
            
            # Calculate dimensions
            num_samples = sample_end_idx - sample_start_idx
            num_crosslines = crossline_end_idx - crossline_start_idx
            num_inlines = inline_end_idx - inline_start_idx
            
            # Pre-allocate buffer with REVERSED dimensions for NumPy
            # voxel order is (sample, crossline, inline) but NumPy needs (inline, crossline, sample)
            buffer = np.empty((num_inlines, num_crosslines, num_samples), dtype=np.float32)
            
            # Request data extraction
            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0
            )
            
            # Wait for completion (async-safe - runs in thread pool)
            await self._safe_wait_for_completion(request)
            
            # Calculate statistics
            volume_size_mb = buffer.nbytes / (1024 * 1024)
            
            return {
                "survey_id": survey_id,
                "extraction_type": "volume_subset",
                "inline_range": inline_range,
                "crossline_range": crossline_range,
                "sample_range": [sample_range[0] if sample_range else survey["sample_range"][0],
                                sample_range[1] if sample_range else survey["sample_range"][1]],
                "dimensions": {
                    "inlines": num_inlines,
                    "crosslines": num_crosslines,
                    "samples": num_samples
                },
                "volume_statistics": {
                    "total_traces": num_inlines * num_crosslines,
                    "actual_size_mb": round(volume_size_mb, 2),
                    "amplitude_range": [float(buffer.min()), float(buffer.max())],
                    "mean_amplitude": float(buffer.mean()),
                    "std_amplitude": float(buffer.std())
                },
                "note": "Real data extracted from VDS file"
            }
            
        except Exception as e:
            logger.error(
                f"Error extracting volume subset for survey={survey_id}, "
                f"inline_range={inline_range}, crossline_range={crossline_range}: {e}",
                exc_info=True
            )
            return {"error": f"Data extraction failed: {str(e)}"}

    async def extract_interval_volume(
        self,
        survey_id: str,
        twt_bounds: Optional[List[float]] = None,
        tvdss_bounds: Optional[List[float]] = None,
        inline_range: Optional[List[int]] = None,
        crossline_range: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        """Crop a VDS to a formation interval's Z-window.

        Auto-selects time (TWT) vs depth (TVDSS) and the depth-sign convention from the
        VDS's OWN sample axis (read from metadata, never hardcoded), and refuses to crop
        on a domain mismatch (e.g. depth metres into a time-domain volume) rather than
        producing a wrong-but-plausible result. Inline/crossline default to the full
        survey extent so the crop is purely in Z.

        Args:
            survey_id: Survey identifier or VDS path / sd:// URL.
            twt_bounds: [top, base] two-way time in ms (from the checkshot bridge).
            tvdss_bounds: [top, base] TVD sub-sea in m (negative below datum).
            inline_range / crossline_range: optional world-coordinate ranges; default full.
        """
        survey = await self.get_survey_metadata(survey_id, include_stats=False)
        if "error" in survey:
            return survey

        # Read the Z-axis descriptor directly from the VDS layout — the authoritative
        # source for name/unit/coordinate-range. (ES-backed metadata for sd:// surveys
        # often returns sample_unit/sample_axis as null, so we cannot rely on the dict.)
        if not HAS_OPENVDS:
            return {"error": "OpenVDS not available — cannot read VDS Z-axis for interval crop."}
        try:
            vds_handle = self._get_vds_handle(survey_id)
            if not vds_handle:
                return {"error": "Failed to open VDS file for interval crop."}
            layout = openvds.getLayout(vds_handle)
            sample_axis = layout.getAxisDescriptor(self.SAMPLE_DIM)
            axis_name = sample_axis.getName()
            axis_unit = sample_axis.getUnit()
            axis_min = sample_axis.getCoordinateMin()
            axis_max = sample_axis.getCoordinateMax()
        except Exception as e:
            logger.error(f"Failed to read VDS Z-axis for {survey_id}: {e}", exc_info=True)
            return {"error": f"Failed to read VDS Z-axis: {str(e)}"}

        resolved = resolve_z_window_for_axis(
            axis_name,
            axis_unit,
            axis_min,
            axis_max,
            twt_bounds=tuple(twt_bounds) if twt_bounds else None,
            tvdss_bounds=tuple(tvdss_bounds) if tvdss_bounds else None,
        )
        if "error" in resolved:
            return resolved

        il = inline_range or survey["inline_range"]
        xl = crossline_range or survey["crossline_range"]

        result = await self.extract_volume_subset(
            survey_id, il, xl, sample_range=[resolved["z_min"], resolved["z_max"]],
        )
        if "error" in result:
            return result

        result["extraction_type"] = "formation_interval_volume"
        result["z_window"] = resolved  # domain, z_min/z_max, unit, convention, clamped — provenance
        return result

    async def extract_inline_image(
        self,
        survey_id: str,
        inline_number: int,
        sample_range: Optional[List[int]] = None,
        colormap: str = 'seismic',
        clip_percentile: float = 99.0,
        formation_tops: Optional[List[Dict[str, Any]]] = None,
        log_curve: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Extract inline and generate seismic image

        Args:
            survey_id: Survey identifier
            inline_number: Inline number to extract
            sample_range: Optional [start, end] sample range
            formation_tops: Optional list of {"name": str, "twt_ms": float} for overlay
            log_curve: Optional dict with name, twt_values, curve_values, well_crossline
            colormap: 'seismic' (red-white-blue), 'gray', or 'petrel'
            clip_percentile: Amplitude clipping percentile (default 99%)

        Returns:
            Dict with image_data (PNG bytes) and metadata
        """
        # First extract the data
        extraction_result = await self.extract_inline(survey_id, inline_number, sample_range)

        if "error" in extraction_result:
            return extraction_result

        # If demo mode, return simulated image info
        if extraction_result.get("note") == "Demo mode - simulated data":
            return {
                **extraction_result,
                "visualization": "Image generation not available in demo mode",
                "suggestion": "Connect to real VDS data to generate seismic images"
            }

        # Extract the data again to get the NumPy buffer (we need to refactor this)
        # For now, let's get the data by re-extracting
        try:
            vds_handle = self._get_vds_handle(survey_id)
            if not vds_handle:
                return {
                    "error": "Failed to open VDS file",
                    "details": f"Survey exists in Elasticsearch but VDS file not found on currently mounted volume: {self.vds_data_path}",
                    "suggestion": "This survey may be on a different data source. Try switching VDS profiles in the UI."
                }

            layout = openvds.getLayout(vds_handle)
            manager = openvds.getAccessManager(vds_handle)

            # Get the survey metadata for ranges
            survey = await self.get_survey_metadata(survey_id, include_stats=False)

            # Get dimension sizes for clamping
            num_samples_total = layout.getDimensionNumSamples(self.SAMPLE_DIM)
            num_crosslines_total = layout.getDimensionNumSamples(self.CROSSLINE_DIM)
            num_inlines_total = layout.getDimensionNumSamples(self.INLINE_DIM)

            # Convert inline number to index with proper rounding and clamping
            inline_axis = layout.getAxisDescriptor(self.INLINE_DIM)
            inline_index = self._safe_coordinate_to_index(
                inline_axis, inline_number, num_inlines_total - 1
            )

            # Define sample range with proper conversion and clamping
            if sample_range:
                sample_axis = layout.getAxisDescriptor(self.SAMPLE_DIM)
                sample_start_idx = self._safe_coordinate_to_index(
                    sample_axis, sample_range[0], num_samples_total - 1
                )
                sample_end_idx = self._safe_coordinate_to_index(
                    sample_axis, sample_range[1], num_samples_total - 1
                ) + 1  # Exclusive upper bound
            else:
                sample_start_idx = 0
                sample_end_idx = num_samples_total
                sample_range = survey["sample_range"]

            # Validate sample range
            if sample_start_idx >= sample_end_idx:
                return {
                    "error": f"Invalid sample range: start {sample_start_idx} >= end {sample_end_idx}"
                }

            # Define voxel range
            voxel_min = (sample_start_idx, 0, inline_index)
            voxel_max = (
                sample_end_idx,
                layout.getDimensionNumSamples(self.CROSSLINE_DIM),
                inline_index + 1
            )

            # Extract data
            num_crosslines = num_crosslines_total
            num_samples = sample_end_idx - sample_start_idx
            buffer = np.empty((num_crosslines, num_samples), dtype=np.float32)

            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0
            )

            # Wait for completion (async-safe - runs in thread pool)
            await self._safe_wait_for_completion(request)

            # Generate visualization (with formation top overlays if provided)
            visualizer = get_visualizer()
            if formation_tops or log_curve:
                img_bytes = visualizer.create_inline_image_with_overlays(
                    data=buffer,
                    inline_number=inline_number,
                    crossline_range=tuple(survey["crossline_range"]),
                    sample_range=tuple(sample_range),
                    formation_tops=formation_tops,
                    log_curve=log_curve,
                    colormap=colormap,
                    clip_percentile=clip_percentile,
                )
            else:
                img_bytes = visualizer.create_inline_image(
                    data=buffer,
                    inline_number=inline_number,
                    crossline_range=tuple(survey["crossline_range"]),
                    sample_range=tuple(sample_range),
                    colormap=colormap,
                    clip_percentile=clip_percentile,
                )

            # Compress if needed
            img_bytes = visualizer.compress_image(img_bytes, max_size_kb=800)

            result = {
                **extraction_result,
                "image_data": img_bytes,
                "image_format": "PNG",
                "image_size_kb": len(img_bytes) / 1024,
                "colormap": colormap,
                "clip_percentile": clip_percentile,
            }
            if formation_tops:
                result["formation_tops_count"] = len(formation_tops)
            return result

        except Exception as e:
            logger.error(
                f"Error generating inline image for survey={survey_id}, inline={inline_number}: {e}",
                exc_info=True
            )
            return {"error": f"Image generation failed: {str(e)}"}

    async def extract_crossline_image(
        self,
        survey_id: str,
        crossline_number: int,
        sample_range: Optional[List[int]] = None,
        colormap: str = 'seismic',
        clip_percentile: float = 99.0
    ) -> Dict[str, Any]:
        """Extract crossline and generate seismic image"""
        # Similar implementation to inline
        extraction_result = await self.extract_crossline(survey_id, crossline_number, sample_range)

        if "error" in extraction_result:
            return extraction_result

        if extraction_result.get("note") == "Demo mode - simulated data":
            return {
                **extraction_result,
                "visualization": "Image generation not available in demo mode"
            }

        try:
            vds_handle = self._get_vds_handle(survey_id)
            if not vds_handle:
                return {
                    "error": "Failed to open VDS file",
                    "details": f"Survey exists in Elasticsearch but VDS file not found on currently mounted volume: {self.vds_data_path}",
                    "suggestion": "This survey may be on a different data source. Try switching VDS profiles in the UI."
                }

            layout = openvds.getLayout(vds_handle)
            manager = openvds.getAccessManager(vds_handle)
            survey = await self.get_survey_metadata(survey_id, include_stats=False)

            # Get dimension sizes for clamping
            num_samples_total = layout.getDimensionNumSamples(self.SAMPLE_DIM)
            num_crosslines_total = layout.getDimensionNumSamples(self.CROSSLINE_DIM)
            num_inlines_total = layout.getDimensionNumSamples(self.INLINE_DIM)

            # Convert crossline number to index with proper rounding and clamping
            crossline_axis = layout.getAxisDescriptor(self.CROSSLINE_DIM)
            crossline_index = self._safe_coordinate_to_index(
                crossline_axis, crossline_number, num_crosslines_total - 1
            )

            # Define sample range with proper conversion and clamping
            if sample_range:
                sample_axis = layout.getAxisDescriptor(self.SAMPLE_DIM)
                sample_start_idx = self._safe_coordinate_to_index(
                    sample_axis, sample_range[0], num_samples_total - 1
                )
                sample_end_idx = self._safe_coordinate_to_index(
                    sample_axis, sample_range[1], num_samples_total - 1
                ) + 1  # Exclusive upper bound
            else:
                sample_start_idx = 0
                sample_end_idx = num_samples_total
                sample_range = survey["sample_range"]

            # Validate sample range
            if sample_start_idx >= sample_end_idx:
                return {
                    "error": f"Invalid sample range: start {sample_start_idx} >= end {sample_end_idx}"
                }

            # Define voxel range
            voxel_min = (sample_start_idx, crossline_index, 0)
            voxel_max = (
                sample_end_idx,
                crossline_index + 1,
                layout.getDimensionNumSamples(self.INLINE_DIM)
            )

            # Extract data
            num_inlines = num_inlines_total
            num_samples = sample_end_idx - sample_start_idx
            buffer = np.empty((num_inlines, num_samples), dtype=np.float32)

            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0
            )

            # Wait for completion (async-safe - runs in thread pool)
            await self._safe_wait_for_completion(request)

            # Generate visualization
            visualizer = get_visualizer()
            img_bytes = visualizer.create_crossline_image(
                data=buffer,
                crossline_number=crossline_number,
                inline_range=tuple(survey["inline_range"]),
                sample_range=tuple(sample_range),
                colormap=colormap,
                clip_percentile=clip_percentile
            )

            img_bytes = visualizer.compress_image(img_bytes, max_size_kb=800)

            return {
                **extraction_result,
                "image_data": img_bytes,
                "image_format": "PNG",
                "image_size_kb": len(img_bytes) / 1024,
                "colormap": colormap,
                "clip_percentile": clip_percentile
            }

        except Exception as e:
            logger.error(
                f"Error generating crossline image for survey={survey_id}, crossline={crossline_number}: {e}",
                exc_info=True
            )
            return {"error": f"Image generation failed: {str(e)}"}

    async def extract_timeslice(
        self,
        survey_id: str,
        time_value: int,
        inline_range: Optional[List[int]] = None,
        crossline_range: Optional[List[int]] = None,
        return_data: bool = False
    ) -> Dict[str, Any]:
        """
        Extract a time/depth slice from a survey

        Args:
            survey_id: Survey identifier
            time_value: Time/depth value to extract
            inline_range: Optional [start, end] inline range
            crossline_range: Optional [start, end] crossline range
            return_data: If True, include raw data array in response (for validation)
        """
        survey = await self.get_survey_metadata(survey_id, include_stats=False)

        if "error" in survey:
            return survey

        # Validate time value
        time_min, time_max = survey["sample_range"]
        if not (time_min <= time_value <= time_max):
            return {
                "error": f"Time value {time_value} out of range [{time_min}, {time_max}]"
            }

        # If demo mode, return simulated response
        if self.demo_mode or survey.get("file_path", "").startswith("demo://"):
            return {
                "survey_id": survey_id,
                "extraction_type": "timeslice",
                "time_value": time_value,
                "inline_range": inline_range or survey["inline_range"],
                "crossline_range": crossline_range or survey["crossline_range"],
                "note": "Demo mode - simulated data"
            }

        # REAL DATA EXTRACTION
        try:
            vds_handle = self._get_vds_handle(survey_id)
            if not vds_handle:
                return {
                    "error": "Failed to open VDS file",
                    "details": f"Survey exists in Elasticsearch but VDS file not found on currently mounted volume: {self.vds_data_path}",
                    "suggestion": "This survey may be on a different data source. Try switching VDS profiles in the UI."
                }

            layout = openvds.getLayout(vds_handle)
            manager = openvds.getAccessManager(vds_handle)

            # Get dimension sizes for clamping
            num_samples_total = layout.getDimensionNumSamples(self.SAMPLE_DIM)
            num_crosslines_total = layout.getDimensionNumSamples(self.CROSSLINE_DIM)
            num_inlines_total = layout.getDimensionNumSamples(self.INLINE_DIM)

            # Convert time value to sample index with proper rounding and clamping
            sample_axis = layout.getAxisDescriptor(self.SAMPLE_DIM)
            sample_index = self._safe_coordinate_to_index(
                sample_axis, time_value, num_samples_total - 1
            )

            # Define inline and crossline ranges with proper conversion and clamping
            inline_axis = layout.getAxisDescriptor(self.INLINE_DIM)
            if inline_range:
                inline_start_idx = self._safe_coordinate_to_index(
                    inline_axis, inline_range[0], num_inlines_total - 1
                )
                inline_end_idx = self._safe_coordinate_to_index(
                    inline_axis, inline_range[1], num_inlines_total - 1
                ) + 1  # Exclusive upper bound
            else:
                inline_start_idx = 0
                inline_end_idx = num_inlines_total
                inline_range = survey["inline_range"]

            crossline_axis = layout.getAxisDescriptor(self.CROSSLINE_DIM)
            if crossline_range:
                crossline_start_idx = self._safe_coordinate_to_index(
                    crossline_axis, crossline_range[0], num_crosslines_total - 1
                )
                crossline_end_idx = self._safe_coordinate_to_index(
                    crossline_axis, crossline_range[1], num_crosslines_total - 1
                ) + 1  # Exclusive upper bound
            else:
                crossline_start_idx = 0
                crossline_end_idx = num_crosslines_total
                crossline_range = survey["crossline_range"]

            # Validate ranges
            if inline_start_idx >= inline_end_idx:
                return {
                    "error": f"Invalid inline range: start {inline_start_idx} >= end {inline_end_idx}"
                }
            if crossline_start_idx >= crossline_end_idx:
                return {
                    "error": f"Invalid crossline range: start {crossline_start_idx} >= end {crossline_end_idx}"
                }

            # Define voxel range
            voxel_min = (sample_index, crossline_start_idx, inline_start_idx)
            voxel_max = (sample_index + 1, crossline_end_idx, inline_end_idx)

            # Extract data
            num_inlines = inline_end_idx - inline_start_idx
            num_crosslines = crossline_end_idx - crossline_start_idx
            buffer = np.empty((num_inlines, num_crosslines), dtype=np.float32)

            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0
            )

            # Wait for completion (async-safe - runs in thread pool)
            await self._safe_wait_for_completion(request)

            # Get no-value sentinel for proper null detection
            no_value = self._get_no_value_sentinel(layout, channel=0)

            # Calculate statistics
            result = {
                "survey_id": survey_id,
                "extraction_type": "timeslice",
                "time_value": time_value,
                "inline_range": list(inline_range),
                "crossline_range": list(crossline_range),
                "dimensions": {
                    "inlines": num_inlines,
                    "crosslines": num_crosslines
                },
                "data_summary": self._compute_extraction_stats(buffer, no_value, trace_axis=0),
                "note": "Real data extracted from VDS file"
            }

            # Optionally include raw data and provenance for validation
            # Check payload size to prevent huge responses
            if return_data:
                total_elements = buffer.size
                if total_elements > self.max_data_elements:
                    logger.warning(
                        f"Data too large for survey={survey_id}, time={time_value}: "
                        f"{total_elements} elements (max: {self.max_data_elements}). "
                        f"Not returning raw data."
                    )
                    result["data_warning"] = (
                        f"Data too large ({total_elements} elements, "
                        f"max {self.max_data_elements}). Raw data not included."
                    )
                else:
                    result["data"] = buffer.tolist()

                    # Add provenance tracking (only when data is returned)
                    integrity_agent = get_integrity_agent()
                    source_info = {
                        "vds_file": survey.get("file_path", "unknown"),
                        "survey_id": survey_id,
                        "survey_name": survey.get("name", "unknown")
                    }
                    extraction_params = {
                        "section_type": "timeslice",
                        "section_number": time_value,
                        "inline_range": result["inline_range"],
                        "crossline_range": result["crossline_range"]
                    }
                    result["provenance"] = integrity_agent.create_provenance_record(
                        buffer, source_info, extraction_params
                    )

            return result

        except Exception as e:
            logger.error(
                f"Error extracting timeslice for survey={survey_id}, time={time_value}: {e}",
                exc_info=True
            )
            return {"error": f"Data extraction failed: {str(e)}"}

    async def extract_timeslice_image(
        self,
        survey_id: str,
        time_value: int,
        inline_range: Optional[List[int]] = None,
        crossline_range: Optional[List[int]] = None,
        colormap: str = 'seismic',
        clip_percentile: float = 99.0
    ) -> Dict[str, Any]:
        """
        Extract time/depth slice and generate seismic image (map view)

        Args:
            survey_id: Survey identifier
            time_value: Time/depth value to extract
            inline_range: Optional [start, end] inline range
            crossline_range: Optional [start, end] crossline range
            colormap: 'seismic' (red-white-blue), 'gray', or 'petrel'
            clip_percentile: Amplitude clipping percentile (default 99%)

        Returns:
            Dict with image_data (PNG bytes) and metadata
        """
        # Get survey metadata
        survey = await self.get_survey_metadata(survey_id, include_stats=False)

        if "error" in survey:
            return survey

        # Validate time value is in range
        time_min, time_max = survey["sample_range"]
        if not (time_min <= time_value <= time_max):
            return {
                "error": f"Time value {time_value} out of range [{time_min}, {time_max}]"
            }

        # If demo mode, return simulated response
        if self.demo_mode or survey.get("file_path", "").startswith("demo://"):
            return {
                "survey_id": survey_id,
                "extraction_type": "timeslice",
                "time_value": time_value,
                "inline_range": inline_range or survey["inline_range"],
                "crossline_range": crossline_range or survey["crossline_range"],
                "visualization": "Image generation not available in demo mode",
                "note": "Demo mode - simulated data"
            }

        # REAL DATA EXTRACTION
        try:
            vds_handle = self._get_vds_handle(survey_id)
            if not vds_handle:
                return {
                    "error": "Failed to open VDS file",
                    "details": f"Survey exists in Elasticsearch but VDS file not found on currently mounted volume: {self.vds_data_path}",
                    "suggestion": "This survey may be on a different data source. Try switching VDS profiles in the UI."
                }

            layout = openvds.getLayout(vds_handle)
            manager = openvds.getAccessManager(vds_handle)

            # Get dimension sizes for clamping
            num_samples_total = layout.getDimensionNumSamples(self.SAMPLE_DIM)
            num_crosslines_total = layout.getDimensionNumSamples(self.CROSSLINE_DIM)
            num_inlines_total = layout.getDimensionNumSamples(self.INLINE_DIM)

            # Convert time value to sample index with proper rounding and clamping
            sample_axis = layout.getAxisDescriptor(self.SAMPLE_DIM)
            sample_index = self._safe_coordinate_to_index(
                sample_axis, time_value, num_samples_total - 1
            )

            # Define inline range with proper conversion and clamping
            if inline_range:
                inline_axis = layout.getAxisDescriptor(self.INLINE_DIM)
                inline_start_idx = self._safe_coordinate_to_index(
                    inline_axis, inline_range[0], num_inlines_total - 1
                )
                inline_end_idx = self._safe_coordinate_to_index(
                    inline_axis, inline_range[1], num_inlines_total - 1
                ) + 1  # Exclusive upper bound
            else:
                inline_start_idx = 0
                inline_end_idx = num_inlines_total
                inline_range = survey["inline_range"]

            # Define crossline range with proper conversion and clamping
            if crossline_range:
                crossline_axis = layout.getAxisDescriptor(self.CROSSLINE_DIM)
                crossline_start_idx = self._safe_coordinate_to_index(
                    crossline_axis, crossline_range[0], num_crosslines_total - 1
                )
                crossline_end_idx = self._safe_coordinate_to_index(
                    crossline_axis, crossline_range[1], num_crosslines_total - 1
                ) + 1  # Exclusive upper bound
            else:
                crossline_start_idx = 0
                crossline_end_idx = num_crosslines_total
                crossline_range = survey["crossline_range"]

            # Validate ranges
            if inline_start_idx >= inline_end_idx:
                return {
                    "error": f"Invalid inline range: start {inline_start_idx} >= end {inline_end_idx}"
                }
            if crossline_start_idx >= crossline_end_idx:
                return {
                    "error": f"Invalid crossline range: start {crossline_start_idx} >= end {crossline_end_idx}"
                }

            # Define voxel range for time slice (single sample plane)
            voxel_min = (sample_index, crossline_start_idx, inline_start_idx)
            voxel_max = (sample_index + 1, crossline_end_idx, inline_end_idx)

            # Extract data
            num_inlines = inline_end_idx - inline_start_idx
            num_crosslines = crossline_end_idx - crossline_start_idx
            buffer = np.empty((num_inlines, num_crosslines), dtype=np.float32)

            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0
            )

            # Wait for completion (async-safe - runs in thread pool)
            await self._safe_wait_for_completion(request)

            # Generate visualization
            visualizer = get_visualizer()
            img_bytes = visualizer.create_timeslice_image(
                data=buffer,
                time_value=time_value,
                inline_range=tuple(inline_range),
                crossline_range=tuple(crossline_range),
                colormap=colormap,
                clip_percentile=clip_percentile
            )

            # More aggressive compression for timeslices (they tend to be larger)
            img_bytes = visualizer.compress_image(img_bytes, max_size_kb=600)

            # Calculate statistics from actual buffer
            no_value = self._get_no_value_sentinel(layout, channel=0)

            return {
                "survey_id": survey_id,
                "extraction_type": "timeslice",
                "time_value": time_value,
                "inline_range": inline_range,
                "crossline_range": crossline_range,
                "sample_range": survey["sample_range"],  # Include time/depth range for 3D positioning
                "dimensions": {
                    "inlines": num_inlines,
                    "crosslines": num_crosslines
                },
                "statistics": self._compute_extraction_stats(buffer, no_value, trace_axis=0),
                "image_data": img_bytes,
                "image_format": "PNG",
                "image_size_kb": len(img_bytes) / 1024,
                "colormap": colormap,
                "clip_percentile": clip_percentile,
                "note": "Real data extracted from VDS file"
            }

        except Exception as e:
            logger.error(
                f"Error generating timeslice image for survey={survey_id}, time={time_value}: {e}",
                exc_info=True
            )
            return {"error": f"Image generation failed: {str(e)}"}

    async def get_facets(
        self,
        filter_region: Optional[str] = None,
        filter_year: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Get pre-computed facets for fast filtering

        Returns available regions, years, data types with counts
        """
        # Check cache first
        cached = self.cache.get_facets(
            filter_region=filter_region,
            filter_year=filter_year
        )
        if cached is not None:
            logger.info("Cache HIT: Returning cached facets")
            return cached

        # Use Elasticsearch aggregations if available
        if self.use_elasticsearch and self.es_client:
            try:
                # Get all matching surveys first
                surveys = await self.search_surveys(
                    filter_region=filter_region,
                    filter_year=filter_year,
                    max_results=10000
                )

                # Compute facets from results
                facets = self._compute_facets(surveys)

                # Cache for 15 minutes
                self.cache.set_facets(
                    facets,
                    filter_region=filter_region,
                    filter_year=filter_year
                )

                return facets

            except Exception as e:
                logger.error(f"Error computing facets: {e}")

        # Fall back to in-memory computation
        surveys = await self.search_surveys(
            filter_region=filter_region,
            filter_year=filter_year,
            max_results=10000
        )
        return self._compute_facets(surveys)

    def _compute_facets(self, surveys: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Compute facets from survey list

        NOTE: Returns count from Elasticsearch. Some surveys may not have VDS files
        on the currently mounted volume. File existence is checked lazily when accessing files.
        """
        from pathlib import Path

        regions = {}
        years = {}
        data_types = {}

        # Sample a small subset to estimate availability on current mount
        sample_size = min(50, len(surveys))
        available_in_sample = 0

        for i, survey in enumerate(surveys):
            # For first 50 surveys, check if file exists to estimate availability
            if i < sample_size:
                file_path = survey.get("file_path", "")
                if file_path and not file_path.startswith("demo://"):
                    translated_path = self._translate_path(file_path)
                    if Path(translated_path).exists():
                        available_in_sample += 1

            # Extract region from path
            file_path = survey.get("file_path", "")
            path_parts = [p for p in file_path.split("/") if p and len(p) > 2 and not p.endswith(".vds")]
            for part in path_parts[:3]:  # Use top-level path segments
                regions[part] = regions.get(part, 0) + 1

            # Extract year from path or metadata
            for part in file_path.split("/"):
                if part.isdigit() and len(part) == 4 and 2000 <= int(part) <= 2030:
                    years[int(part)] = years.get(int(part), 0) + 1

            # Data type
            dtype = survey.get("data_type", "Unknown")
            data_types[dtype] = data_types.get(dtype, 0) + 1

        # Estimate total available based on sample
        availability_ratio = available_in_sample / sample_size if sample_size > 0 else 1.0
        estimated_available = int(len(surveys) * availability_ratio)

        # Sort and limit
        top_regions = sorted(regions.items(), key=lambda x: x[1], reverse=True)[:20]
        all_years = sorted(years.items(), key=lambda x: x[0], reverse=True)
        top_types = sorted(data_types.items(), key=lambda x: x[1], reverse=True)

        return {
            "total_surveys": len(surveys),  # Total in Elasticsearch
            "estimated_available": estimated_available,  # Estimated available on current mount
            "availability_note": f"Based on {sample_size} sample, ~{int(availability_ratio*100)}% of surveys have files on current mount",
            "regions": {k: v for k, v in top_regions},
            "years": {k: v for k, v in all_years},
            "data_types": {k: v for k, v in top_types},
            "facet_counts": {
                "regions": len(regions),
                "years": len(years),
                "data_types": len(data_types)
            },
            "cache_info": "Cached for 15 minutes"
        }

    async def validate_vds_metadata(
        self,
        survey_id: str,
        claimed_metadata: Optional[Dict[str, Any]] = None,
        validation_type: str = "all",
        smart_matching: bool = True,
        parse_wkt: bool = True,
        discovery_mode: bool = False
    ) -> Dict[str, Any]:
        """
        Enhanced VDS metadata validation with intelligent field matching

        Features:
        - Multi-location field search with aliases
        - WKT parsing for CRS data
        - Semantic value matching (fuzzy, unit equivalence)
        - Enhanced responses with confidence scores and suggestions
        - Discovery mode for metadata exploration
        - Batch validation with overall scoring

        Args:
            survey_id: Survey identifier
            claimed_metadata: Dict with metadata claims (optional for discovery mode)
            validation_type: "crs", "dimensions", "import_info", "discover", or "all"
            smart_matching: Enable intelligent field matching (default: True)
            parse_wkt: Enable WKT parsing for CRS data (default: True)
            discovery_mode: Explore metadata without validation (default: False)

        Returns (validation mode):
            {
                "overall_status": "PASS" | "MOSTLY_VALID" | "PARTIALLY_VALID" | "FAIL",
                "validation_score": 0.0-1.0,
                "weighted_score": 0.0-1.0,
                "total_claims": int,
                "passed": int,
                "partial": int,
                "failed": int,
                "not_found": int,
                "details": {field_name: {status, claimed, actual, source, confidence, ...}, ...}
            }

        Returns (discovery mode):
            {
                "mode": "discovery",
                "category": str,
                "available_fields": {...},
                "suggested_claims": {...}
            }
        """
        from metadata_validator_enhanced import EnhancedMetadataValidator

        # Get survey metadata (might fail if survey not in ES cache)
        survey = await self.get_survey_metadata(survey_id, include_stats=False)

        # Determine file_path to use for opening VDS file
        # Priority: 1) file_path from survey metadata, 2) survey_id itself (might be a path)
        if "error" not in survey:
            file_path = survey.get("file_path") or survey_id
        else:
            # Survey metadata not available, but we can still try to open the file
            # if survey_id looks like it could be a path or ID
            file_path = survey_id
            logger.warning(f"Survey metadata not available for {survey_id}, attempting direct file open")

        # Open VDS file - _get_vds_handle will try:
        # 1. Cache lookup, 2. Search in survey list, 3. Direct file open if path exists
        vds_handle = self._get_vds_handle(file_path)
        if not vds_handle:
            return {
                "overall_status": "ERROR",
                "validation_type": validation_type,
                "survey_id": survey_id,
                "details": "Failed to open VDS file"
            }

        try:
            layout = openvds.getLayout(vds_handle)

            # Create enhanced validator
            validator = EnhancedMetadataValidator(
                vds_handle,
                layout,
                smart_matching=smart_matching,
                parse_wkt=parse_wkt
            )

            # Discovery mode - explore metadata without validation
            if discovery_mode or validation_type == "discover":
                category = validation_type if validation_type != "discover" else "all"
                result = validator.discover_metadata(category=category)
                result["survey_id"] = survey_id
                return result

            # Validation mode - validate claimed metadata
            if not claimed_metadata:
                return {
                    "overall_status": "ERROR",
                    "survey_id": survey_id,
                    "details": "claimed_metadata required for validation mode"
                }

            # Get all available metadata for validation
            all_metadata = validator._get_all_metadata()

            # Flatten claimed_metadata for batch validation
            flat_claims = {}

            if validation_type in ["crs", "all"] and "crs" in claimed_metadata:
                for field, value in claimed_metadata["crs"].items():
                    flat_claims[f"crs.{field}"] = value

            if validation_type in ["dimensions", "all"] and "dimensions" in claimed_metadata:
                # For dimensions, add each dimension's fields
                for dim_name, dim_data in claimed_metadata["dimensions"].items():
                    if isinstance(dim_data, dict):
                        for field, value in dim_data.items():
                            flat_claims[f"dimensions.{dim_name}.{field}"] = value

            if validation_type in ["import_info", "all"] and "import_info" in claimed_metadata:
                for field, value in claimed_metadata["import_info"].items():
                    flat_claims[f"import_info.{field}"] = value

            # Use batch validation with scoring
            result = validator.validate_batch(
                claims=flat_claims,
                metadata=all_metadata
            )

            # Add survey context
            result["survey_id"] = survey_id
            result["validation_type"] = validation_type
            result["smart_matching"] = smart_matching
            result["parse_wkt"] = parse_wkt

            return result

        except Exception as e:
            logger.error(f"Error validating metadata for survey {survey_id}: {e}", exc_info=True)
            return {
                "overall_status": "ERROR",
                "validation_type": validation_type,
                "survey_id": survey_id,
                "details": f"Validation failed: {str(e)}"
            }

    def get_cache_stats(self) -> Dict[str, Any]:
        """Get cache performance statistics"""
        return self.cache.get_stats()

    def extract_crs_from_vds(self, vds_handle) -> Optional[Dict[str, Any]]:
        """
        Extract CRS (Coordinate Reference System) metadata from VDS file internal structure

        This is the SOURCE OF TRUTH for CRS validation - data comes from VDS file itself,
        not from external metadata sources.

        Args:
            vds_handle: Open VDS handle

        Returns:
            Dict with CRS metadata:
            {
                'crs_wkt': str,           # Well-Known Text representation
                'crs_id': int,            # Shell CRS ID
                'crs_units': str,         # Map units (e.g., 'ft', 'm')
                'origin': tuple,          # Survey origin (x, y)
                'inline_spacing': tuple,  # Inline vector (dx, dy)
                'crossline_spacing': tuple, # Crossline vector (dx, dy)
                'source': 'vds_internal'  # Source identifier
            }

            Returns None if CRS metadata not available
        """
        if not HAS_OPENVDS or not vds_handle:
            return None

        try:
            layout = openvds.getLayout(vds_handle)
            crs_data = {}

            # Extract CRSWkt (Well-Known Text)
            try:
                crs_wkt = layout.getMetadataString("SurveyCoordinateSystem", "CRSWkt")
                crs_data['crs_wkt'] = crs_wkt
            except:
                pass

            # Extract Shell CRS ID
            try:
                crs_id = layout.getMetadataInt("ShellCRS", "CRSID")
                crs_data['crs_id'] = crs_id
            except:
                pass

            # Extract CRS map units
            try:
                crs_units = layout.getMetadataString("ShellCRS", "CRSMapUnits")
                crs_data['crs_units'] = crs_units
            except:
                pass

            # Extract survey origin
            try:
                origin = layout.getMetadataDoubleVector2("SurveyCoordinateSystem", "Origin")
                crs_data['origin'] = tuple(origin)
            except:
                pass

            # Extract inline spacing (grid vectors)
            try:
                inline_spacing = layout.getMetadataDoubleVector2("SurveyCoordinateSystem", "InlineSpacing")
                crs_data['inline_spacing'] = tuple(inline_spacing)
            except:
                pass

            # Extract crossline spacing (grid vectors)
            try:
                crossline_spacing = layout.getMetadataDoubleVector2("SurveyCoordinateSystem", "CrosslineSpacing")
                crs_data['crossline_spacing'] = tuple(crossline_spacing)
            except:
                pass

            # Mark source
            crs_data['source'] = 'vds_internal'

            # Return None if no CRS metadata found
            if not any(k in crs_data for k in ['crs_wkt', 'crs_id', 'crs_units']):
                return None

            return crs_data

        except Exception as e:
            logger.error(f"Error extracting CRS from VDS: {e}")
            return None

    async def extract_trace(
        self,
        survey_id: str,
        inline: float,
        crossline: float,
    ) -> Dict[str, Any]:
        """Extract a single seismic trace at the given IL/XL position.

        Snaps to nearest valid grid point using axis descriptors.
        Returns all samples along the sample axis.

        Args:
            survey_id: Survey identifier (path or sd:// URL)
            inline: Requested inline number (snapped to nearest valid)
            crossline: Requested crossline number (snapped to nearest valid)

        Returns:
            Dict with amplitudes, sample metadata, and actual IL/XL.
        """
        try:
            vds_handle = self._get_vds_handle(survey_id)
            layout = openvds.getLayout(vds_handle)
            access_manager = openvds.getAccessManager(vds_handle)

            # Dimension sizes
            num_samples = layout.getDimensionNumSamples(self.SAMPLE_DIM)
            num_crosslines = layout.getDimensionNumSamples(self.CROSSLINE_DIM)
            num_inlines = layout.getDimensionNumSamples(self.INLINE_DIM)

            # Axis descriptors — all metadata derived, never hardcoded
            sample_axis = layout.getAxisDescriptor(self.SAMPLE_DIM)
            crossline_axis = layout.getAxisDescriptor(self.CROSSLINE_DIM)
            inline_axis = layout.getAxisDescriptor(self.INLINE_DIM)

            # Snap to nearest valid grid point
            il_idx = self._safe_coordinate_to_index(inline_axis, inline, num_inlines - 1)
            xl_idx = self._safe_coordinate_to_index(crossline_axis, crossline, num_crosslines - 1)

            # Convert back to actual coordinate (snapped)
            il_actual = inline_axis.getCoordinateMin() + il_idx * inline_axis.getCoordinateStep()
            xl_actual = crossline_axis.getCoordinateMin() + xl_idx * crossline_axis.getCoordinateStep()

            # Validate bounds
            if il_idx < 0 or il_idx >= num_inlines:
                return {"error": f"Inline {inline} (index {il_idx}) outside survey bounds [0, {num_inlines - 1}]"}
            if xl_idx < 0 or xl_idx >= num_crosslines:
                return {"error": f"Crossline {crossline} (index {xl_idx}) outside survey bounds [0, {num_crosslines - 1}]"}

            # Extract a single trace: 1x1 column at (il_idx, xl_idx), all samples
            voxel_min = (0, xl_idx, il_idx)
            voxel_max = (num_samples, xl_idx + 1, il_idx + 1)

            request = access_manager.requestVolumeSubset(
                voxel_min, voxel_max,
                format=openvds.VolumeDataChannelDescriptor.Format.Format_R32,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
            )

            # Wait for data
            await self._safe_wait_for_completion(request)

            # Get the data as a 1D array
            data = np.array(request.data, dtype=np.float32).flatten()

            # Sample axis metadata — derived from VDS, never hardcoded
            sample_start = float(sample_axis.getCoordinateMin())
            sample_end = float(sample_axis.getCoordinateMax())
            sample_interval = float(sample_axis.getCoordinateStep())

            # Determine sample unit from axis name and unit string
            sample_name = sample_axis.getName().lower() if hasattr(sample_axis, 'getName') else ""
            sample_unit_str = sample_axis.getUnit().lower() if hasattr(sample_axis, 'getUnit') else ""
            combined = f"{sample_name} {sample_unit_str}"
            if "time" in combined or "twt" in combined or "millisecond" in combined or sample_unit_str == "ms":
                sample_unit = "ms"
            elif "depth" in combined or "meter" in combined or sample_unit_str in ("m", "ft"):
                sample_unit = "m"
            else:
                # Fallback: check survey metadata for vertical domain
                survey = await self.get_survey_metadata(survey_id, include_stats=False)
                vd = survey.get("vertical_domain", "").lower()
                sample_unit = "m" if vd == "depth" else "ms"

            return {
                "amplitudes": data.tolist(),
                "sample_start": sample_start,
                "sample_end": sample_end,
                "sample_interval": sample_interval,
                "sample_count": len(data),
                "sample_unit": sample_unit,
                "inline_actual": int(il_actual),
                "crossline_actual": int(xl_actual),
                "inline_requested": float(inline),
                "crossline_requested": float(crossline),
            }

        except Exception as e:
            logger.error(f"Error extracting trace at IL={inline}, XL={crossline} for {survey_id}: {e}", exc_info=True)
            return {"error": f"Trace extraction failed: {str(e)}"}

    def __del__(self):
        """Clean up VDS handles on deletion"""
        for handle in self.vds_handles.values():
            try:
                if handle:
                    pass  # OpenVDS handles cleanup automatically with context manager
            except Exception:
                pass
