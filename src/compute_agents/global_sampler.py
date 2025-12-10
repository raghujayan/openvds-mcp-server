"""
Global Sampler Agent - Fast Statistical Overview

Prevents hallucination: "The amplitude ranges from X to Y" without data access

Strategy:
- Sample every Nth inline/crossline (decimation)
- Compute global statistics in 5-10 seconds
- Returns: histogram, percentiles, RMS profile by time
- CACHING: Results cached per (survey_id, parameters) to avoid recomputation
- Uses BaseComputeAgent for proper VDS null value handling

NO interpretation - just numbers.
"""

import logging
import time
from typing import Dict, Any, Optional
import numpy as np

from .base import BaseComputeAgent

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    HAS_OPENVDS = False

logger = logging.getLogger("global-sampler-agent")


class GlobalSamplerAgent(BaseComputeAgent):
    """Fast global sampling for amplitude distribution analysis.
    
    Inherits from BaseComputeAgent for proper VDS null value handling.
    """

    def __init__(self, vds_client=None):
        """
        Initialize global sampler.

        Args:
            vds_client: VDSClient instance for data access
        """
        super().__init__(vds_client)

    def sample_volume(
        self,
        survey_id: str,
        decimation_factor: int = 10,
        max_samples: int = 1_000_000,
        compute_histogram: bool = True,
        num_bins: int = 100
    ) -> Dict[str, Any]:
        """
        Sample seismic volume and compute global statistics.

        Args:
            survey_id: Survey identifier
            decimation_factor: Sample every Nth inline/crossline
            max_samples: Maximum number of samples to collect
            compute_histogram: Whether to compute histogram
            num_bins: Number of histogram bins

        Returns:
            Dict with statistics, histogram, sampling info, and data_quality
        """
        start_time = time.time()

        if not self.vds_client:
            raise ValueError("VDS client not initialized")

        # Check cache first
        cache_key = (survey_id, decimation_factor, compute_histogram, num_bins)
        if cache_key in self._cache:
            self._cache_hits += 1
            cached_result = self._cache[cache_key].copy()
            cached_result['from_cache'] = True
            cached_result['cache_stats'] = self.get_cache_stats()
            logger.info(f"✓ CACHE HIT for {survey_id} (decimation={decimation_factor})")
            return cached_result

        self._cache_misses += 1
        logger.info(f"Starting global sampling for {survey_id}")
        logger.info("=" * 60)
        logger.info("PARAMETERS:")
        logger.info(f"  decimation_factor={decimation_factor}")
        logger.info(f"  max_samples={max_samples:,}")
        logger.info(f"  compute_histogram={compute_histogram}")
        logger.info(f"  num_bins={num_bins}")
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
        num_inlines = layout.getDimensionNumSamples(2)
        num_crosslines = layout.getDimensionNumSamples(1)
        num_samples = layout.getDimensionNumSamples(0)

        # Determine sampling pattern
        inline_indices = list(range(0, num_inlines, decimation_factor))
        crossline_indices = list(range(0, num_crosslines, decimation_factor))

        logger.info(f"Will sample {len(inline_indices)} inlines x {len(crossline_indices)} crosslines")

        # Collect samples
        samples_list = []
        total_requested = len(inline_indices) * len(crossline_indices) * num_samples

        # Limit total samples
        if total_requested > max_samples:
            reduce_factor = int(np.sqrt(total_requested / max_samples)) + 1
            inline_indices = inline_indices[::reduce_factor]
            crossline_indices = crossline_indices[::reduce_factor]
            logger.info(f"Reduced sampling to {len(inline_indices)} x {len(crossline_indices)}")

        # Sample data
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
                    samples_list.extend(trace.tolist())

        # Convert to numpy array
        raw_samples = np.array(samples_list, dtype=np.float32)
        logger.info(f"Collected {len(raw_samples)} raw samples")

        # Use BaseComputeAgent's clean_samples for proper null/artifact handling
        clean_samples, quality_info = self.clean_samples(
            raw_samples, 
            no_value=no_value,
            filter_extreme=True
        )
        
        logger.info(f"After cleaning: {len(clean_samples)} valid samples ({quality_info['clean_ratio']*100:.1f}%)")

        # Compute statistics on clean data
        if len(clean_samples) > 0:
            statistics = {
                'raw_min': quality_info.get('raw_min', float(np.min(raw_samples[np.isfinite(raw_samples)]))),
                'raw_max': quality_info.get('raw_max', float(np.max(raw_samples[np.isfinite(raw_samples)]))),
                'min': float(np.min(clean_samples)),
                'max': float(np.max(clean_samples)),
                'mean': float(np.mean(clean_samples)),
                'std': float(np.std(clean_samples)),
                'median': float(np.median(clean_samples)),
                'p01': float(np.percentile(clean_samples, 1)),
                'p05': float(np.percentile(clean_samples, 5)),
                'p25': float(np.percentile(clean_samples, 25)),
                'p75': float(np.percentile(clean_samples, 75)),
                'p95': float(np.percentile(clean_samples, 95)),
                'p99': float(np.percentile(clean_samples, 99)),
                'rms': float(np.sqrt(np.mean(clean_samples**2)))
            }
        else:
            statistics = {k: 0.0 for k in ['raw_min', 'raw_max', 'min', 'max', 'mean', 'std', 
                                            'median', 'p01', 'p05', 'p25', 'p75', 'p95', 'p99', 'rms']}

        # Compute histogram on clean samples
        histogram = None
        if compute_histogram and len(clean_samples) > 0:
            counts, bin_edges = np.histogram(clean_samples, bins=num_bins)
            bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2

            histogram = {
                'bins': bin_edges.tolist(),
                'counts': counts.tolist(),
                'bin_centers': bin_centers.tolist()
            }

        # Data quality metrics (from clean_samples utility)
        data_quality = {
            'has_nan': quality_info['nan_count'] > 0,
            'has_inf': quality_info['inf_count'] > 0,
            'has_sentinel_values': quality_info['sentinel_count'] > 0,
            'has_extreme_outliers': quality_info['has_extreme_outliers'],
            'no_value_sentinel': no_value,
            'nan_count': quality_info['nan_count'],
            'inf_count': quality_info['inf_count'],
            'sentinel_count': quality_info['sentinel_count'],
            'extreme_count': quality_info['extreme_count'],
            'finite_ratio': (quality_info['total_samples'] - quality_info['nan_count'] - quality_info['inf_count']) / quality_info['total_samples'] if quality_info['total_samples'] > 0 else 0.0,
            'clean_ratio': quality_info['clean_ratio']
        }

        execution_time_ms = (time.time() - start_time) * 1000

        result = {
            'statistics': statistics,
            'histogram': histogram,
            'sampling': {
                'decimation_factor': decimation_factor,
                'samples_collected': len(raw_samples),
                'clean_samples': len(clean_samples),
                'inlines_sampled': len(inline_indices),
                'crosslines_sampled': len(crossline_indices),
                'execution_time_ms': execution_time_ms
            },
            'data_quality': data_quality
        }

        # Cache result
        self._cache[cache_key] = result.copy()
        logger.info(f"✓ Result cached (cache size: {len(self._cache)})")

        result['from_cache'] = False
        result['cache_stats'] = self.get_cache_stats()

        logger.info(f"Global sampling complete in {execution_time_ms:.1f}ms")
        logger.info(f"Clean amplitude range: [{statistics['min']:.2f}, {statistics['max']:.2f}]")
        logger.info(f"Mean: {statistics['mean']:.2f}, Std: {statistics['std']:.2f}")

        return result
