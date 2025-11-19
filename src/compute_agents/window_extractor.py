"""
Window Extractor Agent - Detailed Sub-Volume Analysis

Prevents hallucination: "This zone has higher amplitudes" without comparison

Strategy:
- Extract sub-volume around coordinates
- Compute detailed stats for that window
- Compare to global background statistics

Returns: local stats + comparison metrics
NO interpretation - just numerical comparisons.
"""

import logging
import time
from typing import Dict, Any, Optional, Tuple
import numpy as np

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    HAS_OPENVDS = False

logger = logging.getLogger("window-extractor-agent")


class WindowExtractorAgent:
    """Extract and analyze sub-volumes with background comparison"""

    def __init__(self, vds_client=None):
        """
        Initialize window extractor

        Args:
            vds_client: VDSClient instance for data access
        """
        self.vds_client = vds_client

    def extract_window(
        self,
        survey_id: str,
        inline_range: Tuple[int, int],
        crossline_range: Tuple[int, int],
        sample_range: Optional[Tuple[int, int]] = None,
        compute_background: bool = True,
        background_decimation: int = 10
    ) -> Dict[str, Any]:
        """
        Extract and analyze a window of seismic data

        Args:
            survey_id: Survey identifier
            inline_range: (min_inline, max_inline) in world coordinates
            crossline_range: (min_crossline, max_crossline) in world coordinates
            sample_range: (min_sample, max_sample) indices (None = full depth)
            compute_background: Whether to compute background statistics for comparison
            background_decimation: Decimation for background sampling

        Returns:
            Dict with:
            {
                'window_stats': {
                    'min': float,
                    'max': float,
                    'mean': float,
                    'std': float,
                    'median': float,
                    'rms': float,
                    'p25': float,
                    'p75': float,
                    'sample_count': int
                },
                'background_stats': {
                    'min': float,
                    'max': float,
                    'mean': float,
                    'std': float,
                    'median': float,
                    'rms': float
                },
                'comparison': {
                    'mean_difference': float,
                    'mean_ratio': float,
                    'std_ratio': float,
                    'z_score': float,  # How many std devs is window mean from background
                    'percentile_rank': float  # Where window mean falls in background distribution
                },
                'window_definition': {
                    'inline_range': [int, int],
                    'crossline_range': [int, int],
                    'sample_range': [int, int],
                    'inline_count': int,
                    'crossline_count': int,
                    'sample_count': int,
                    'total_voxels': int
                },
                'execution_time_ms': float
            }
        """
        start_time = time.time()

        if not self.vds_client:
            raise ValueError("VDS client not initialized")

        logger.info(f"Extracting window for {survey_id}: "
                   f"IL {inline_range}, XL {crossline_range}")

        # Get VDS handle
        handle = self.vds_client._get_vds_handle(survey_id)
        layout = openvds.getLayout(handle)
        manager = openvds.getAccessManager(handle)

        # Get axis descriptors
        inline_axis = layout.getAxisDescriptor(2)
        crossline_axis = layout.getAxisDescriptor(1)
        sample_axis = layout.getAxisDescriptor(0)

        num_samples = layout.getDimensionNumSamples(0)

        # Convert world coordinates to indices
        inline_min_idx = round(inline_axis.coordinateToSampleIndex(inline_range[0]))
        inline_max_idx = round(inline_axis.coordinateToSampleIndex(inline_range[1]))

        crossline_min_idx = round(crossline_axis.coordinateToSampleIndex(crossline_range[0]))
        crossline_max_idx = round(crossline_axis.coordinateToSampleIndex(crossline_range[1]))

        if sample_range:
            sample_min_idx = sample_range[0]
            sample_max_idx = sample_range[1]
        else:
            sample_min_idx = 0
            sample_max_idx = num_samples

        # Ensure indices are within bounds
        inline_min_idx = max(0, min(inline_min_idx, layout.getDimensionNumSamples(2) - 1))
        inline_max_idx = max(0, min(inline_max_idx, layout.getDimensionNumSamples(2)))
        crossline_min_idx = max(0, min(crossline_min_idx, layout.getDimensionNumSamples(1) - 1))
        crossline_max_idx = max(0, min(crossline_max_idx, layout.getDimensionNumSamples(1)))
        sample_min_idx = max(0, min(sample_min_idx, num_samples - 1))
        sample_max_idx = max(0, min(sample_max_idx, num_samples))

        logger.info(f"Index ranges: IL[{inline_min_idx}:{inline_max_idx}], "
                   f"XL[{crossline_min_idx}:{crossline_max_idx}], "
                   f"S[{sample_min_idx}:{sample_max_idx}]")

        # Extract window
        num_inlines = inline_max_idx - inline_min_idx
        num_crosslines = crossline_max_idx - crossline_min_idx
        num_samp = sample_max_idx - sample_min_idx

        window_data = np.empty((num_inlines, num_crosslines, num_samp), dtype=np.float32)

        for il_offset in range(num_inlines):
            il_idx = inline_min_idx + il_offset

            # Extract inline slice
            buffer = np.empty((crossline_max_idx - crossline_min_idx, num_samp), dtype=np.float32)

            voxel_min = (sample_min_idx, crossline_min_idx, il_idx)
            voxel_max = (sample_max_idx, crossline_max_idx, il_idx + 1)

            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0
            )
            request.waitForCompletion()

            window_data[il_offset, :, :] = buffer

        # Flatten and compute statistics
        window_samples = window_data.flatten()
        finite_window = window_samples[np.isfinite(window_samples)]

        window_stats = {
            'min': float(np.min(finite_window)) if len(finite_window) > 0 else 0.0,
            'max': float(np.max(finite_window)) if len(finite_window) > 0 else 0.0,
            'mean': float(np.mean(finite_window)) if len(finite_window) > 0 else 0.0,
            'std': float(np.std(finite_window)) if len(finite_window) > 0 else 0.0,
            'median': float(np.median(finite_window)) if len(finite_window) > 0 else 0.0,
            'rms': float(np.sqrt(np.mean(finite_window**2))) if len(finite_window) > 0 else 0.0,
            'p25': float(np.percentile(finite_window, 25)) if len(finite_window) > 0 else 0.0,
            'p75': float(np.percentile(finite_window, 75)) if len(finite_window) > 0 else 0.0,
            'sample_count': len(finite_window)
        }

        logger.info(f"Window stats - Mean: {window_stats['mean']:.2f}, "
                   f"Std: {window_stats['std']:.2f}, "
                   f"Samples: {window_stats['sample_count']}")

        # Compute background statistics if requested
        background_stats = None
        comparison = None

        if compute_background:
            logger.info(f"Computing background statistics (decimation={background_decimation})")

            # Sample full volume for background
            num_total_inlines = layout.getDimensionNumSamples(2)
            num_total_crosslines = layout.getDimensionNumSamples(1)

            inline_indices = list(range(0, num_total_inlines, background_decimation))
            crossline_indices = list(range(0, num_total_crosslines, background_decimation))

            background_samples = []

            for il_idx in inline_indices:
                buffer = np.empty((num_total_crosslines, num_samples), dtype=np.float32)

                voxel_min = (0, 0, il_idx)
                voxel_max = (num_samples, num_total_crosslines, il_idx + 1)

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
                    if xl_idx < num_total_crosslines:
                        trace = buffer[xl_idx, :]
                        background_samples.extend(trace.tolist())

            background_samples = np.array(background_samples, dtype=np.float32)
            finite_background = background_samples[np.isfinite(background_samples)]

            background_stats = {
                'min': float(np.min(finite_background)) if len(finite_background) > 0 else 0.0,
                'max': float(np.max(finite_background)) if len(finite_background) > 0 else 0.0,
                'mean': float(np.mean(finite_background)) if len(finite_background) > 0 else 0.0,
                'std': float(np.std(finite_background)) if len(finite_background) > 0 else 0.0,
                'median': float(np.median(finite_background)) if len(finite_background) > 0 else 0.0,
                'rms': float(np.sqrt(np.mean(finite_background**2))) if len(finite_background) > 0 else 0.0
            }

            # Compute comparison metrics
            mean_diff = window_stats['mean'] - background_stats['mean']
            mean_ratio = window_stats['mean'] / background_stats['mean'] if background_stats['mean'] != 0 else 0.0
            std_ratio = window_stats['std'] / background_stats['std'] if background_stats['std'] != 0 else 0.0
            z_score = mean_diff / background_stats['std'] if background_stats['std'] != 0 else 0.0

            # Percentile rank: what percentile is window mean in background distribution
            percentile_rank = float(np.sum(finite_background < window_stats['mean']) / len(finite_background) * 100) if len(finite_background) > 0 else 0.0

            comparison = {
                'mean_difference': float(mean_diff),
                'mean_ratio': float(mean_ratio),
                'std_ratio': float(std_ratio),
                'z_score': float(z_score),
                'percentile_rank': float(percentile_rank)
            }

            logger.info(f"Background stats - Mean: {background_stats['mean']:.2f}, "
                       f"Std: {background_stats['std']:.2f}")
            logger.info(f"Window is {z_score:.2f}σ from background mean "
                       f"(percentile rank: {percentile_rank:.1f}%)")

        # Window definition
        window_definition = {
            'inline_range': [int(inline_range[0]), int(inline_range[1])],
            'crossline_range': [int(crossline_range[0]), int(crossline_range[1])],
            'sample_range': [int(sample_min_idx), int(sample_max_idx)],
            'inline_count': int(num_inlines),
            'crossline_count': int(num_crosslines),
            'sample_count': int(num_samp),
            'total_voxels': int(num_inlines * num_crosslines * num_samp)
        }

        execution_time_ms = (time.time() - start_time) * 1000

        result = {
            'window_stats': window_stats,
            'background_stats': background_stats,
            'comparison': comparison,
            'window_definition': window_definition,
            'execution_time_ms': execution_time_ms
        }

        logger.info(f"Window extraction complete in {execution_time_ms:.1f}ms")

        return result
