"""
Outlier Detector Agent - Find Amplitude Anomalies

Prevents hallucination: "There are bright spots at inline 10350" without analysis

Strategy:
- Z-score analysis across volume (mean ± 3σ thresholds)
- Returns coordinates of outlier voxels
- Clusters nearby outliers into "zones of interest"
- CACHING: Results cached per (survey_id, parameters) to avoid recomputation
- Uses BaseComputeAgent for proper VDS null value handling

Output: List of (inline, xline, time, amplitude, z-score)
NO interpretation - just numerical coordinates and amplitudes.
"""

import logging
import time
from typing import Dict, Any, List, Optional
import numpy as np
from scipy.cluster.hierarchy import linkage, fcluster
from scipy.spatial.distance import pdist

from .base import BaseComputeAgent

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    HAS_OPENVDS = False

logger = logging.getLogger("outlier-detector-agent")


class OutlierDetectorAgent(BaseComputeAgent):
    """Systematic amplitude anomaly detection.
    
    Inherits from BaseComputeAgent for proper VDS null value handling.
    """

    def __init__(self, vds_client=None):
        """
        Initialize outlier detector.

        Args:
            vds_client: VDSClient instance for data access
        """
        super().__init__(vds_client)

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
        Detect amplitude outliers using z-score analysis.

        Args:
            survey_id: Survey identifier
            z_threshold: Z-score threshold for outlier detection
            decimation_factor: Sample every Nth inline/crossline
            max_outliers: Maximum outliers to report
            cluster_distance: Distance threshold for clustering (in samples)
            min_cluster_size: Minimum cluster size to report

        Returns:
            Dict with outliers, clusters, and statistics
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
            cached_result['cache_stats'] = self.get_cache_stats()
            logger.info(f"✓ CACHE HIT for {survey_id} (z_threshold={z_threshold})")
            return cached_result

        self._cache_misses += 1
        logger.info(f"Starting outlier detection for {survey_id}")
        logger.info("=" * 60)
        logger.info("PARAMETERS:")
        logger.info(f"  z_threshold={z_threshold} (outlier threshold: mean ± {z_threshold}σ)")
        logger.info(f"  decimation_factor={decimation_factor}")
        logger.info(f"  max_outliers={max_outliers:,}")
        logger.info(f"  cluster_distance={cluster_distance}")
        logger.info(f"  min_cluster_size={min_cluster_size}")
        logger.info("=" * 60)

        # Get VDS handle
        handle = self.vds_client._get_vds_handle(survey_id)
        layout = openvds.getLayout(handle)
        manager = openvds.getAccessManager(handle)

        # Get VDS no-value sentinel for proper null detection
        no_value = self.get_vds_no_value(survey_id)
        if no_value is not None:
            logger.info(f"VDS no-value sentinel: {no_value}")

        # Get dimension info
        inline_axis = layout.getAxisDescriptor(2)
        crossline_axis = layout.getAxisDescriptor(1)
        sample_axis = layout.getAxisDescriptor(0)

        num_inlines = layout.getDimensionNumSamples(2)
        num_crosslines = layout.getDimensionNumSamples(1)
        num_samples = layout.getDimensionNumSamples(0)

        # Sample interval for time conversion
        sample_interval_ms = sample_axis.getCoordinateStep()

        # Sample data for statistics
        inline_indices = list(range(0, num_inlines, decimation_factor))
        crossline_indices = list(range(0, num_crosslines, decimation_factor))

        logger.info(f"Sampling {len(inline_indices)} x {len(crossline_indices)} for statistics")

        # Collect samples for global statistics
        all_samples = []

        for il_idx in inline_indices:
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

            for xl_idx in crossline_indices:
                if xl_idx < num_crosslines:
                    trace = buffer[xl_idx, :]
                    all_samples.extend(trace.tolist())

        raw_samples = np.array(all_samples, dtype=np.float32)
        
        # Use BaseComputeAgent's clean_samples for proper null/artifact handling
        clean_samples, quality_info = self.clean_samples(
            raw_samples,
            no_value=no_value,
            filter_extreme=True
        )
        
        logger.info(f"Collected {len(raw_samples)} raw samples, {len(clean_samples)} clean samples")
        if quality_info['sentinel_count'] > 0:
            logger.info(f"Filtered {quality_info['sentinel_count']} VDS sentinel values")
        if quality_info['has_extreme_outliers']:
            logger.warning(f"Extreme outliers filtered: {quality_info['extreme_count']} samples")

        # Compute global statistics on clean data
        volume_mean = float(np.mean(clean_samples)) if len(clean_samples) > 0 else 0.0
        volume_std = float(np.std(clean_samples)) if len(clean_samples) > 0 else 1.0
        threshold_value = volume_mean + z_threshold * volume_std

        logger.info(f"Global stats - Mean: {volume_mean:.2f}, Std: {volume_std:.2f}")
        logger.info(f"Outlier threshold: >{threshold_value:.2f} (>{z_threshold}σ above mean)")

        # Now scan for outliers (using clean statistics but checking raw data)
        outliers = []

        for il_idx in inline_indices:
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

            for xl_idx in crossline_indices:
                if xl_idx < num_crosslines:
                    trace = buffer[xl_idx, :]

                    # Skip null traces (VDS sentinel or NaN)
                    if no_value is not None and not np.isnan(no_value):
                        if np.allclose(trace, no_value, rtol=1e-5):
                            continue
                    if np.all(np.isnan(trace)):
                        continue

                    # Find samples exceeding threshold
                    outlier_mask = np.abs(trace - volume_mean) > z_threshold * volume_std

                    for s_idx in np.where(outlier_mask)[0]:
                        amplitude = float(trace[s_idx])
                        
                        # Skip if this is a sentinel/artifact value
                        if no_value is not None and np.isclose(amplitude, no_value, rtol=1e-5):
                            continue
                        if not np.isfinite(amplitude):
                            continue
                        if abs(amplitude) > self.EXTREME_VALUE_THRESHOLD:
                            continue
                            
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
                            'cluster_id': -1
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
        if len(outliers) >= 2:
            try:
                coords = np.array([
                    [o['inline'], o['crossline'], o['sample']] for o in outliers
                ])

                distances = pdist(coords)
                linkage_matrix = linkage(distances, method='complete')
                cluster_labels = fcluster(linkage_matrix, t=cluster_distance, criterion='distance')

                for i, outlier in enumerate(outliers):
                    outlier['cluster_id'] = int(cluster_labels[i])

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

                clusters.sort(key=lambda c: c['size'], reverse=True)
                logger.info(f"Formed {len(clusters)} clusters (>={min_cluster_size} outliers)")

            except Exception as e:
                logger.warning(f"Clustering failed: {e}")

        # Compute contrast_ratio for VERITY amplitude_analysis_mass integration.
        # Use the strongest cluster's mean_z_score (sigma units), or the max
        # individual outlier z_score if no clusters formed.
        contrast_ratio = None
        if clusters:
            contrast_ratio = max(abs(c['mean_z_score']) for c in clusters)
        elif outliers:
            contrast_ratio = max(abs(o['z_score']) for o in outliers)

        execution_time_ms = (time.time() - start_time) * 1000

        result = {
            'outliers': outliers[:max_outliers],
            'clusters': clusters,
            'contrast_ratio': contrast_ratio,
            'statistics': {
                'total_outliers': len(outliers),
                'total_clusters': len(clusters),
                'volume_mean': volume_mean,
                'volume_std': volume_std,
                'threshold_value': threshold_value,
                'execution_time_ms': execution_time_ms
            },
            'data_quality': {
                'no_value_sentinel': no_value,
                'sentinel_count': quality_info['sentinel_count'],
                'has_extreme_outliers': quality_info['has_extreme_outliers'],
                'clean_sample_ratio': quality_info['clean_ratio']
            }
        }

        # Cache result
        self._cache[cache_key] = result.copy()
        logger.info(f"✓ Result cached (cache size: {len(self._cache)})")

        result['from_cache'] = False
        result['cache_stats'] = self.get_cache_stats()

        logger.info(f"Outlier detection complete in {execution_time_ms:.1f}ms")

        return result
