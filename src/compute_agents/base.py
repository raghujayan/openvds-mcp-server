"""
Base Compute Agent - Common utilities for all compute agents

Provides:
- VDS sentinel value detection
- Standard data cleaning (NaN, Inf, sentinel, extreme outliers)
- Consistent logging patterns

All compute agents should inherit from BaseComputeAgent to ensure
proper null/invalid value handling.
"""

import logging
import numpy as np
from typing import Dict, Any, Optional, Tuple
from abc import ABC

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    HAS_OPENVDS = False

logger = logging.getLogger("compute-agent-base")


class BaseComputeAgent(ABC):
    """
    Base class for compute agents with standard data cleaning utilities.
    
    All compute agents should inherit from this class to ensure consistent
    handling of VDS null values and data quality issues.
    """
    
    # Threshold for detecting extreme outliers (likely data artifacts)
    EXTREME_VALUE_THRESHOLD = 1e15
    
    def __init__(self, vds_client=None):
        """
        Initialize base compute agent.
        
        Args:
            vds_client: VDSClient instance for data access
        """
        self.vds_client = vds_client
        self._cache = {}
        self._cache_hits = 0
        self._cache_misses = 0
    
    def get_vds_no_value(self, survey_id: str, channel: int = 0) -> Optional[float]:
        """
        Get the no-value sentinel from VDS file.
        
        VDS files can define a specific value to represent missing/null data.
        This is NOT the same as NaN - it's a specific float value like -3.4e38.
        
        Args:
            survey_id: Survey identifier
            channel: Channel number (default 0)
            
        Returns:
            No-value sentinel, or None if not defined
        """
        if not self.vds_client:
            return None
            
        try:
            handle = self.vds_client._get_vds_handle(survey_id)
            layout = openvds.getLayout(handle)
            channel_descriptor = layout.getChannelDescriptor(channel)
            no_value = channel_descriptor.getNoValue()
            
            if no_value is not None:
                logger.info(f"VDS no-value sentinel for {survey_id}: {no_value}")
            
            return no_value
        except Exception as e:
            logger.debug(f"Could not get VDS no-value sentinel: {e}")
            return None
    
    def clean_samples(
        self,
        samples: np.ndarray,
        no_value: Optional[float] = None,
        filter_extreme: bool = True,
        extreme_threshold: float = None
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        """
        Clean sample data by removing invalid values.
        
        This is the STANDARD method all compute agents should use for data cleaning.
        It handles:
        1. NaN values
        2. Infinite values
        3. VDS no-value sentinel (if provided)
        4. Extreme outliers (optional, for artifact detection)
        
        Args:
            samples: Raw sample array
            no_value: VDS no-value sentinel (from get_vds_no_value)
            filter_extreme: Whether to filter extreme outliers
            extreme_threshold: Threshold for extreme values (default: EXTREME_VALUE_THRESHOLD)
            
        Returns:
            Tuple of (clean_samples, quality_info_dict)
        """
        if extreme_threshold is None:
            extreme_threshold = self.EXTREME_VALUE_THRESHOLD
            
        total_samples = len(samples)
        quality_info = {
            'total_samples': total_samples,
            'nan_count': 0,
            'inf_count': 0,
            'sentinel_count': 0,
            'extreme_count': 0,
            'clean_count': 0,
            'no_value_sentinel': no_value,
            'has_extreme_outliers': False
        }
        
        if total_samples == 0:
            return samples, quality_info
        
        # Start with all samples, build up mask of valid samples
        valid_mask = np.ones(len(samples), dtype=bool)
        
        # 1. Filter NaN
        nan_mask = np.isnan(samples)
        quality_info['nan_count'] = int(nan_mask.sum())
        valid_mask &= ~nan_mask
        
        # 2. Filter Inf
        inf_mask = np.isinf(samples)
        quality_info['inf_count'] = int(inf_mask.sum())
        valid_mask &= ~inf_mask
        
        # 3. Filter VDS no-value sentinel
        if no_value is not None and not np.isnan(no_value):
            # Use tolerance for float comparison
            sentinel_mask = np.isclose(samples, no_value, rtol=1e-5, equal_nan=False)
            quality_info['sentinel_count'] = int(sentinel_mask.sum())
            valid_mask &= ~sentinel_mask
            
            if quality_info['sentinel_count'] > 0:
                logger.info(f"Filtered {quality_info['sentinel_count']} samples matching VDS sentinel ({no_value})")
        
        # Apply mask so far
        clean_samples = samples[valid_mask]
        
        # 4. Filter extreme outliers (optional)
        if filter_extreme and len(clean_samples) > 100:
            raw_min = float(np.min(clean_samples))
            raw_max = float(np.max(clean_samples))
            
            if abs(raw_min) > extreme_threshold or abs(raw_max) > extreme_threshold:
                quality_info['has_extreme_outliers'] = True
                quality_info['raw_min'] = raw_min
                quality_info['raw_max'] = raw_max
                
                # Use percentile-based filtering
                p001 = float(np.percentile(clean_samples, 0.1))
                p999 = float(np.percentile(clean_samples, 99.9))
                
                extreme_mask = (clean_samples < p001) | (clean_samples > p999)
                quality_info['extreme_count'] = int(extreme_mask.sum())
                clean_samples = clean_samples[~extreme_mask]
                
                logger.warning(f"EXTREME OUTLIERS DETECTED!")
                logger.warning(f"  Raw range: [{raw_min:.2e}, {raw_max:.2e}]")
                logger.warning(f"  Clean range (P0.1-P99.9): [{p001:.2e}, {p999:.2e}]")
                logger.warning(f"  Filtered {quality_info['extreme_count']} extreme samples")
        
        quality_info['clean_count'] = len(clean_samples)
        quality_info['clean_ratio'] = len(clean_samples) / total_samples if total_samples > 0 else 0.0
        
        return clean_samples, quality_info
    
    def get_cache_stats(self) -> Dict[str, int]:
        """Get cache statistics."""
        return {
            'cache_hits': self._cache_hits,
            'cache_misses': self._cache_misses,
            'cache_size': len(self._cache)
        }
