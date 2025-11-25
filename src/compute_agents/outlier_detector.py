"""
Outlier Detector Agent - Find Amplitude Anomalies

Prevents hallucination: "There are bright spots at inline 10350" without analysis

Strategy:
- Z-score analysis across volume (mean ± 3σ thresholds)
- Returns coordinates of outlier voxels
- Clusters nearby outliers into "zones of interest"
- CACHING: Results cached per (survey_id, parameters) to avoid recomputation

Output: List of (inline, xline, time, amplitude, z-score)
NO interpretation - just numerical coordinates and amplitudes.
"""

import logging
import time
from typing import Dict, Any, List, Tuple, Optional
import numpy as np
from scipy.cluster.hierarchy import linkage, fcluster
from scipy.spatial.distance import pdist

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    HAS_OPENVDS = False

logger = logging.getLogger("outlier-detector-agent")


class OutlierDetectorAgent:
    """Systematic amplitude anomaly detection"""

    def __init__(self, vds_client=None):
        """
        Initialize outlier detector

        Args:
            vds_client: VDSClient instance for data access
        """
        self.vds_client = vds_client
        # Cache for computation results: (survey_id, z_threshold, decimation, cluster_params) -> result
        self._cache = {}
        self._cache_hits = 0
        self._cache_misses = 0

    def detect_outliers(
        self,
        survey_id: str,
        z_threshold: float = 3.0,
        decimation_factor: int = 5,
        max_outliers: int = 1000,
        cluster_distance: float = 50.0,
        min_cluster_size: int = 5
    ) -> Dict[str, Any]:
        """
        Detect amplitude outliers using z-score analysis

        Args:
            survey_id: Survey identifier
            z_threshold: Z-score threshold for outlier detection
            decimation_factor: Sample every Nth inline/crossline
            max_outliers: Maximum outliers to report
            cluster_distance: Distance threshold for clustering (in samples)
            min_cluster_size: Minimum cluster size to report

        Returns:
            Dict with:
            {
                'outliers': [
                    {
                        'inline': int,
                        'crossline': int,
                        'sample': int,
                        'time_ms': float,
                        'amplitude': float,
                        'z_score': float,
                        'cluster_id': int
                    },
                    ...
                ],
                'clusters': [
                    {
                        'cluster_id': int,
                        'size': int,
                        'inline_range': [min, max],
                        'crossline_range': [min, max],
                        'sample_range': [min, max],
                        'time_range_ms': [min, max],
                        'mean_amplitude': float,
                        'mean_z_score': float
                    },
                    ...
                ],
                'statistics': {
                    'total_outliers': int,
                    'total_clusters': int,
                    'volume_mean': float,
                    'volume_std': float,
                    'threshold_value': float,
                    'execution_time_ms': float
                }
            }
        """
        start_time = time.time()

        if not self.vds_client:
            raise ValueError("VDS client not initialized")

        # Check cache first
        cache_key = (survey_id, z_threshold, decimation_factor, max_outliers, cluster_distance, min_cluster_size)
        if cache_key in self._cache:
            self._cache_hits += 1
            cached_result = self._cache[cache_key].copy()
            cached_result['from_cache'] = True
            cached_result['cache_stats'] = {
                'cache_hits': self._cache_hits,
                'cache_misses': self._cache_misses,
                'cache_size': len(self._cache)
            }
            logger.info(f"✓ CACHE HIT for {survey_id} (z_threshold={z_threshold}, decimation={decimation_factor})")
            logger.info(f"  Cache stats: {self._cache_hits} hits, {self._cache_misses} misses, {len(self._cache)} entries")
            return cached_result

        self._cache_misses += 1
        logger.info(f"Starting outlier detection for {survey_id}")
        logger.info("=" * 60)
        logger.info("PARAMETERS:")
        logger.info(f"  z_threshold={z_threshold}")
        logger.info(f"    → Outlier threshold: mean ± {z_threshold}σ")
        logger.info(f"    → Higher = fewer, stronger outliers; lower = more outliers")
        logger.info(f"  decimation_factor={decimation_factor}")
        logger.info(f"    → Sample every {decimation_factor}th inline/crossline")
        logger.info(f"    → Lower = more thorough but slower, higher = faster")
        logger.info(f"  max_outliers={max_outliers:,}")
        logger.info(f"    → Maximum outliers to return")
        logger.info(f"  cluster_distance={cluster_distance}")
        logger.info(f"    → Distance threshold for spatial clustering (samples)")
        logger.info(f"    → Outliers within this distance are grouped together")
        logger.info(f"  min_cluster_size={min_cluster_size}")
        logger.info(f"    → Minimum outliers needed to form a cluster")
        logger.info(f"    → Smaller clusters are ignored as noise")
        logger.info("=" * 60)
        logger.info(f"  Cache: MISS (computing from scratch)")
        logger.info(f"  Cache stats: {self._cache_hits} hits, {self._cache_misses} misses, {len(self._cache)} entries")

        # Get VDS handle
        handle = self.vds_client._get_vds_handle(survey_id)
        layout = openvds.getLayout(handle)
        manager = openvds.getAccessManager(handle)

        # Get dimension info
        inline_axis = layout.getAxisDescriptor(2)
        crossline_axis = layout.getAxisDescriptor(1)
        sample_axis = layout.getAxisDescriptor(0)

        num_inlines = layout.getDimensionNumSamples(2)
        num_crosslines = layout.getDimensionNumSamples(1)
        num_samples = layout.getDimensionNumSamples(0)

        # Get sample interval for time conversion
        sample_interval_ms = sample_axis.getCoordinateStep()

        # Sample data for statistics
        inline_indices = list(range(0, num_inlines, decimation_factor))
        crossline_indices = list(range(0, num_crosslines, decimation_factor))

        logger.info(f"Sampling {len(inline_indices)} x {len(crossline_indices)} for statistics")

        # Collect samples for global statistics
        all_samples = []

        for il_idx in inline_indices:
            # Extract inline slice
            buffer = np.empty((num_crosslines, num_samples), dtype=np.float32)

            voxel_min = (0, 0, il_idx)
            voxel_max = (num_samples, num_crosslines, il_idx + 1)

            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0
            )
            request.waitForCompletion()

            # Sample from this inline
            for xl_idx in crossline_indices:
                if xl_idx < num_crosslines:
                    trace = buffer[xl_idx, :]
                    all_samples.extend(trace.tolist())

        all_samples = np.array(all_samples, dtype=np.float32)
        finite_samples = all_samples[np.isfinite(all_samples)]

        # Compute global statistics
        volume_mean = float(np.mean(finite_samples))
        volume_std = float(np.std(finite_samples))
        threshold_value = volume_mean + z_threshold * volume_std

        logger.info(f"Global stats - Mean: {volume_mean:.2f}, Std: {volume_std:.2f}")
        logger.info(f"Outlier threshold: {threshold_value:.2f} (>{z_threshold}σ above mean)")

        # Now scan for outliers
        outliers = []

        for il_idx in inline_indices:
            # Extract inline slice
            buffer = np.empty((num_crosslines, num_samples), dtype=np.float32)

            voxel_min = (0, 0, il_idx)
            voxel_max = (num_samples, num_crosslines, il_idx + 1)

            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0
            )
            request.waitForCompletion()

            # Find outliers in this slice
            for xl_idx in crossline_indices:
                if xl_idx < num_crosslines:
                    trace = buffer[xl_idx, :]

                    # Find samples exceeding threshold
                    outlier_mask = np.abs(trace - volume_mean) > z_threshold * volume_std

                    for s_idx in np.where(outlier_mask)[0]:
                        amplitude = float(trace[s_idx])
                        z_score = float((amplitude - volume_mean) / volume_std)

                        # Convert to world coordinates
                        inline_coord = inline_axis.sampleIndexToCoordinate(il_idx)
                        crossline_coord = crossline_axis.sampleIndexToCoordinate(xl_idx)
                        time_ms = sample_axis.sampleIndexToCoordinate(s_idx)

                        outliers.append({
                            'inline': int(inline_coord),
                            'crossline': int(crossline_coord),
                            'sample': int(s_idx),
                            'time_ms': float(time_ms),
                            'amplitude': amplitude,
                            'z_score': z_score,
                            'cluster_id': -1  # Will be assigned during clustering
                        })

                        if len(outliers) >= max_outliers:
                            break

                if len(outliers) >= max_outliers:
                    break

            if len(outliers) >= max_outliers:
                logger.info(f"Reached max outliers limit ({max_outliers})")
                break

        logger.info(f"Found {len(outliers)} outliers")

        # Cluster outliers
        clusters = []
        if len(outliers) > 0:
            # Create coordinate matrix for clustering
            coords = np.array([
                [o['inline'], o['crossline'], o['sample']] for o in outliers
            ])

            if len(outliers) >= 2:
                # Hierarchical clustering
                try:
                    distances = pdist(coords)
                    linkage_matrix = linkage(distances, method='complete')
                    cluster_labels = fcluster(linkage_matrix, t=cluster_distance, criterion='distance')

                    # Assign cluster IDs
                    for i, outlier in enumerate(outliers):
                        outlier['cluster_id'] = int(cluster_labels[i])

                    # Compute cluster statistics
                    unique_clusters = np.unique(cluster_labels)

                    for cluster_id in unique_clusters:
                        cluster_outliers = [o for o in outliers if o['cluster_id'] == cluster_id]

                        if len(cluster_outliers) >= min_cluster_size:
                            inlines = [o['inline'] for o in cluster_outliers]
                            crosslines = [o['crossline'] for o in cluster_outliers]
                            samples = [o['sample'] for o in cluster_outliers]
                            times = [o['time_ms'] for o in cluster_outliers]
                            amplitudes = [o['amplitude'] for o in cluster_outliers]
                            z_scores = [o['z_score'] for o in cluster_outliers]

                            clusters.append({
                                'cluster_id': int(cluster_id),
                                'size': len(cluster_outliers),
                                'inline_range': [int(min(inlines)), int(max(inlines))],
                                'crossline_range': [int(min(crosslines)), int(max(crosslines))],
                                'sample_range': [int(min(samples)), int(max(samples))],
                                'time_range_ms': [float(min(times)), float(max(times))],
                                'mean_amplitude': float(np.mean(amplitudes)),
                                'mean_z_score': float(np.mean(z_scores))
                            })

                    # Sort clusters by size
                    clusters.sort(key=lambda c: c['size'], reverse=True)

                    logger.info(f"Formed {len(clusters)} clusters (>={min_cluster_size} outliers)")

                except Exception as e:
                    logger.warning(f"Clustering failed: {e}")

        # Execution time
        execution_time_ms = (time.time() - start_time) * 1000

        result = {
            'outliers': outliers[:max_outliers],  # Limit output
            'clusters': clusters,
            'statistics': {
                'total_outliers': len(outliers),
                'total_clusters': len(clusters),
                'volume_mean': volume_mean,
                'volume_std': volume_std,
                'threshold_value': threshold_value,
                'execution_time_ms': execution_time_ms
            }
        }

        # Store result in cache for future requests
        self._cache[cache_key] = result.copy()
        logger.info(f"✓ Result cached for future requests (cache size: {len(self._cache)})")

        # Add cache metadata to result
        result['from_cache'] = False
        result['cache_stats'] = {
            'cache_hits': self._cache_hits,
            'cache_misses': self._cache_misses,
            'cache_size': len(self._cache)
        }

        logger.info(f"Outlier detection complete in {execution_time_ms:.1f}ms")

        return result
