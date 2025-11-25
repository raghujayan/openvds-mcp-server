"""
Global Sampler Agent - Fast Statistical Overview

Prevents hallucination: "The amplitude ranges from X to Y" without data access

Strategy:
- Sample every Nth inline/crossline (decimation)
- Compute global statistics in 5-10 seconds
- Returns: histogram, percentiles, RMS profile by time
- CACHING: Results cached per (survey_id, parameters) to avoid recomputation

NO interpretation - just numbers.
"""

import logging
import time
from typing import Dict, Any, Optional
import numpy as np
from functools import lru_cache

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    HAS_OPENVDS = False

logger = logging.getLogger("global-sampler-agent")


class GlobalSamplerAgent:
    """Fast global sampling for amplitude distribution analysis"""

    def __init__(self, vds_client=None):
        """
        Initialize global sampler

        Args:
            vds_client: VDSClient instance for data access
        """
        self.vds_client = vds_client
        # Cache for computation results: (survey_id, decimation, histogram, bins) -> result
        self._cache = {}
        self._cache_hits = 0
        self._cache_misses = 0

    def sample_volume(
        self,
        survey_id: str,
        decimation_factor: int = 10,
        max_samples: int = 1_000_000,
        compute_histogram: bool = True,
        num_bins: int = 100
    ) -> Dict[str, Any]:
        """
        Sample seismic volume and compute global statistics

        Args:
            survey_id: Survey identifier
            decimation_factor: Sample every Nth inline/crossline
            max_samples: Maximum number of samples to collect
            compute_histogram: Whether to compute histogram
            num_bins: Number of histogram bins

        Returns:
            Dict with:
            {
                'statistics': {
                    'min': float,
                    'max': float,
                    'mean': float,
                    'std': float,
                    'median': float,
                    'p01': float,  # 1st percentile
                    'p05': float,
                    'p25': float,
                    'p75': float,
                    'p95': float,
                    'p99': float,
                    'rms': float
                },
                'histogram': {
                    'bins': list,      # Bin edges
                    'counts': list,    # Counts per bin
                    'bin_centers': list
                },
                'sampling': {
                    'decimation_factor': int,
                    'samples_collected': int,
                    'inlines_sampled': int,
                    'crosslines_sampled': int,
                    'execution_time_ms': float
                },
                'data_quality': {
                    'has_nan': bool,
                    'has_inf': bool,
                    'finite_ratio': float
                }
            }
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
            cached_result['cache_stats'] = {
                'cache_hits': self._cache_hits,
                'cache_misses': self._cache_misses,
                'cache_size': len(self._cache)
            }
            logger.info(f"✓ CACHE HIT for {survey_id} (decimation={decimation_factor})")
            logger.info(f"  Cache stats: {self._cache_hits} hits, {self._cache_misses} misses, {len(self._cache)} entries")
            return cached_result

        self._cache_misses += 1
        logger.info(f"Starting global sampling for {survey_id}")
        logger.info("=" * 60)
        logger.info("PARAMETERS:")
        logger.info(f"  decimation_factor={decimation_factor}")
        logger.info(f"    → Sample every {decimation_factor}th inline/crossline")
        logger.info(f"    → Lower = more thorough but slower, higher = faster but coarser")
        logger.info(f"  max_samples={max_samples:,}")
        logger.info(f"    → Maximum samples to collect (prevents OOM)")
        logger.info(f"  compute_histogram={compute_histogram}")
        logger.info(f"    → Include amplitude distribution histogram in results")
        logger.info(f"  num_bins={num_bins}")
        logger.info(f"    → Number of histogram bins (if enabled)")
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

        # Determine sampling pattern
        inline_indices = list(range(0, num_inlines, decimation_factor))
        crossline_indices = list(range(0, num_crosslines, decimation_factor))

        logger.info(f"Will sample {len(inline_indices)} inlines x {len(crossline_indices)} crosslines")

        # Collect samples
        samples = []
        total_requested = len(inline_indices) * len(crossline_indices) * num_samples

        # Limit total samples
        if total_requested > max_samples:
            # Further reduce sampling
            reduce_factor = int(np.sqrt(total_requested / max_samples)) + 1
            inline_indices = inline_indices[::reduce_factor]
            crossline_indices = crossline_indices[::reduce_factor]
            logger.info(f"Reduced sampling to {len(inline_indices)} x {len(crossline_indices)} to stay under {max_samples} samples")

        # Sample data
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

            # Sample from this inline at specified crosslines
            for xl_idx in crossline_indices:
                if xl_idx < num_crosslines:
                    trace = buffer[xl_idx, :]
                    samples.extend(trace.tolist())

        # Convert to numpy array
        samples = np.array(samples, dtype=np.float32)

        logger.info(f"Collected {len(samples)} samples")

        # Compute statistics
        finite_mask = np.isfinite(samples)
        finite_samples = samples[finite_mask]

        statistics = {
            'min': float(np.min(finite_samples)) if len(finite_samples) > 0 else 0.0,
            'max': float(np.max(finite_samples)) if len(finite_samples) > 0 else 0.0,
            'mean': float(np.mean(finite_samples)) if len(finite_samples) > 0 else 0.0,
            'std': float(np.std(finite_samples)) if len(finite_samples) > 0 else 0.0,
            'median': float(np.median(finite_samples)) if len(finite_samples) > 0 else 0.0,
            'p01': float(np.percentile(finite_samples, 1)) if len(finite_samples) > 0 else 0.0,
            'p05': float(np.percentile(finite_samples, 5)) if len(finite_samples) > 0 else 0.0,
            'p25': float(np.percentile(finite_samples, 25)) if len(finite_samples) > 0 else 0.0,
            'p75': float(np.percentile(finite_samples, 75)) if len(finite_samples) > 0 else 0.0,
            'p95': float(np.percentile(finite_samples, 95)) if len(finite_samples) > 0 else 0.0,
            'p99': float(np.percentile(finite_samples, 99)) if len(finite_samples) > 0 else 0.0,
            'rms': float(np.sqrt(np.mean(finite_samples**2))) if len(finite_samples) > 0 else 0.0
        }

        # Compute histogram
        histogram = None
        if compute_histogram and len(finite_samples) > 0:
            counts, bin_edges = np.histogram(finite_samples, bins=num_bins)
            bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2

            histogram = {
                'bins': bin_edges.tolist(),
                'counts': counts.tolist(),
                'bin_centers': bin_centers.tolist()
            }

        # Data quality metrics
        data_quality = {
            'has_nan': bool(np.isnan(samples).any()),
            'has_inf': bool(np.isinf(samples).any()),
            'finite_ratio': float(len(finite_samples) / len(samples)) if len(samples) > 0 else 0.0
        }

        # Execution time
        execution_time_ms = (time.time() - start_time) * 1000

        result = {
            'statistics': statistics,
            'histogram': histogram,
            'sampling': {
                'decimation_factor': decimation_factor,
                'samples_collected': len(samples),
                'inlines_sampled': len(inline_indices),
                'crosslines_sampled': len(crossline_indices),
                'execution_time_ms': execution_time_ms
            },
            'data_quality': data_quality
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

        logger.info(f"Global sampling complete in {execution_time_ms:.1f}ms")
        logger.info(f"Amplitude range: [{statistics['min']:.2f}, {statistics['max']:.2f}]")
        logger.info(f"Mean: {statistics['mean']:.2f}, Std: {statistics['std']:.2f}")

        return result
