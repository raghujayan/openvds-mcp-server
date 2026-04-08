"""
Window Extractor Agent - Detailed Sub-Volume Analysis

Prevents hallucination: "This zone has higher amplitudes" without comparison

Strategy:
- Extract sub-volume around coordinates
- Compute detailed stats for that window
- Compare to global background statistics
- Uses BaseComputeAgent for proper VDS null value handling

Returns: local stats + comparison metrics
NO interpretation - just numerical comparisons.
"""

import logging
import time
from typing import Dict, Any, Optional, Tuple
import numpy as np

from .base import BaseComputeAgent

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    HAS_OPENVDS = False

logger = logging.getLogger("window-extractor-agent")


class WindowExtractorAgent(BaseComputeAgent):
    """Extract and analyze sub-volumes with background comparison.
    
    Inherits from BaseComputeAgent for proper VDS null value handling.
    """

    def __init__(self, vds_client=None):
        """
        Initialize window extractor.

        Args:
            vds_client: VDSClient instance for data access
        """
        super().__init__(vds_client)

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
        Extract and analyze a window of seismic data.

        Args:
            survey_id: Survey identifier
            inline_range: (min_inline, max_inline) in world coordinates
            crossline_range: (min_crossline, max_crossline) in world coordinates
            sample_range: (min_sample, max_sample) indices (None = full depth)
            compute_background: Whether to compute background statistics for comparison
            background_decimation: Decimation for background sampling

        Returns:
            Dict with window_stats, background_stats, comparison, and window_definition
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

        # Get VDS no-value sentinel for proper null detection
        no_value = self.get_vds_no_value(survey_id)
        if no_value is not None:
            logger.info(f"VDS no-value sentinel: {no_value}")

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

        # Flatten and clean samples using BaseComputeAgent utility
        window_samples = window_data.flatten()
        clean_window, window_quality = self.clean_samples(
            window_samples, 
            no_value=no_value, 
            filter_extreme=True
        )

        if len(clean_window) > 0:
            window_stats = {
                'min': float(np.min(clean_window)),
                'max': float(np.max(clean_window)),
                'mean': float(np.mean(clean_window)),
                'std': float(np.std(clean_window)),
                'median': float(np.median(clean_window)),
                'rms': float(np.sqrt(np.mean(clean_window**2))),
                'p25': float(np.percentile(clean_window, 25)),
                'p75': float(np.percentile(clean_window, 75)),
                'sample_count': len(clean_window),
                'raw_sample_count': len(window_samples)
            }
        else:
            window_stats = {k: 0.0 for k in ['min', 'max', 'mean', 'std', 'median', 'rms', 'p25', 'p75']}
            window_stats['sample_count'] = 0
            window_stats['raw_sample_count'] = len(window_samples)

        logger.info(f"Window stats - Mean: {window_stats['mean']:.2f}, "
                   f"Std: {window_stats['std']:.2f}, "
                   f"Samples: {window_stats['sample_count']}")

        # Compute background statistics if requested
        background_stats = None
        comparison = None

        if compute_background:
            logger.info(f"Computing background statistics (decimation={background_decimation})")

            num_total_inlines = layout.getDimensionNumSamples(2)
            num_total_crosslines = layout.getDimensionNumSamples(1)

            inline_indices = list(range(0, num_total_inlines, background_decimation))
            crossline_indices = list(range(0, num_total_crosslines, background_decimation))

            background_samples_list = []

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
                        background_samples_list.extend(trace.tolist())

            background_samples = np.array(background_samples_list, dtype=np.float32)
            
            # Clean background samples using BaseComputeAgent utility
            clean_background, bg_quality = self.clean_samples(
                background_samples,
                no_value=no_value,
                filter_extreme=True
            )

            if len(clean_background) > 0:
                background_stats = {
                    'min': float(np.min(clean_background)),
                    'max': float(np.max(clean_background)),
                    'mean': float(np.mean(clean_background)),
                    'std': float(np.std(clean_background)),
                    'median': float(np.median(clean_background)),
                    'rms': float(np.sqrt(np.mean(clean_background**2)))
                }

                # Compute comparison metrics
                mean_diff = window_stats['mean'] - background_stats['mean']
                mean_ratio = window_stats['mean'] / background_stats['mean'] if background_stats['mean'] != 0 else 0.0
                std_ratio = window_stats['std'] / background_stats['std'] if background_stats['std'] != 0 else 0.0
                z_score = mean_diff / background_stats['std'] if background_stats['std'] != 0 else 0.0

                percentile_rank = float(np.sum(clean_background < window_stats['mean']) / len(clean_background) * 100)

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
            else:
                background_stats = {k: 0.0 for k in ['min', 'max', 'mean', 'std', 'median', 'rms']}
                comparison = {k: 0.0 for k in ['mean_difference', 'mean_ratio', 'std_ratio', 'z_score', 'percentile_rank']}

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

        # Compute contrast_ratio for VERITY amplitude_analysis_mass integration.
        # contrast_ratio = abs(z_score) = |window_mean - bg_mean| / bg_std (sigma units).
        contrast_ratio = None
        if comparison is not None:
            z = comparison.get('z_score')
            if z is not None:
                contrast_ratio = abs(z)

        execution_time_ms = (time.time() - start_time) * 1000

        result = {
            'window_stats': window_stats,
            'background_stats': background_stats,
            'comparison': comparison,
            'contrast_ratio': contrast_ratio,
            'window_definition': window_definition,
            'data_quality': {
                'window': {
                    'no_value_sentinel': no_value,
                    'sentinel_count': window_quality['sentinel_count'],
                    'has_extreme_outliers': window_quality['has_extreme_outliers'],
                    'clean_ratio': window_quality['clean_ratio']
                }
            },
            'execution_time_ms': execution_time_ms
        }

        logger.info(f"Window extraction complete in {execution_time_ms:.1f}ms")

        return result
