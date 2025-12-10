"""
Slice Cache - Brick-aware caching for VDS slice extraction

VDS stores data in 3D bricks (typically 64x64x64 voxels). When extracting a slice,
OpenVDS fetches all bricks that intersect that plane. These same bricks contain
data for adjacent slices, making sequential slice navigation very efficient.

This cache stores extracted slice images to avoid redundant VDS reads when
navigating through slices interactively.
"""

import logging
import time
import hashlib
from typing import Dict, Optional, Any, Tuple
from collections import OrderedDict
import threading

logger = logging.getLogger("slice-cache")


class SliceImageCache:
    """
    LRU cache for extracted slice images.
    
    Optimized for interactive slice navigation where users typically:
    1. Move through adjacent slices (inline 100 -> 101 -> 102)
    2. Switch between slice types (inline -> crossline -> time)
    3. Return to previously viewed slices
    
    The cache stores the rendered image (PNG bytes) rather than raw data,
    since rendering is also expensive.
    """
    
    def __init__(
        self, 
        max_entries: int = 100,  # ~100 slices * ~500KB = ~50MB
        ttl_seconds: int = 600   # 10 minutes
    ):
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self.cache: OrderedDict[str, Dict[str, Any]] = OrderedDict()
        self.lock = threading.Lock()
        
        # Statistics
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        
    def _make_key(
        self, 
        survey_id: str, 
        slice_type: str, 
        slice_value: int,
        colormap: str = "seismic"
    ) -> str:
        """Create cache key from slice parameters"""
        key_str = f"{survey_id}:{slice_type}:{slice_value}:{colormap}"
        return hashlib.md5(key_str.encode()).hexdigest()
    
    def get(
        self, 
        survey_id: str, 
        slice_type: str, 
        slice_value: int,
        colormap: str = "seismic"
    ) -> Optional[Dict[str, Any]]:
        """
        Get cached slice image.
        
        Returns:
            Dict with 'image' (base64), 'metadata', 'cached_at' if found
            None if not in cache or expired
        """
        key = self._make_key(survey_id, slice_type, slice_value, colormap)
        
        with self.lock:
            if key not in self.cache:
                self.misses += 1
                logger.debug(f"Cache MISS: {slice_type} {slice_value} ({survey_id[:20]}...)")
                return None
            
            entry = self.cache[key]
            age = time.time() - entry['cached_at']
            
            if age > self.ttl_seconds:
                # Expired
                del self.cache[key]
                self.misses += 1
                logger.debug(f"Cache EXPIRED: {slice_type} {slice_value} (age: {age:.1f}s)")
                return None
            
            # Move to end (most recently used)
            self.cache.move_to_end(key)
            self.hits += 1
            logger.info(f"Cache HIT: {slice_type} {slice_value} (age: {age:.1f}s)")
            
            return {
                'image': entry['image'],
                'media_type': entry.get('media_type', 'image/png'),
                'metadata': entry.get('metadata'),
                'cached_at': entry['cached_at'],
                'cache_age_seconds': age
            }
    
    def put(
        self, 
        survey_id: str, 
        slice_type: str, 
        slice_value: int,
        image_base64: str,
        metadata: Optional[Dict] = None,
        colormap: str = "seismic",
        media_type: str = "image/png"
    ):
        """
        Cache a slice image.
        
        Args:
            survey_id: Survey identifier
            slice_type: 'inline', 'crossline', or 'time'
            slice_value: The slice number/value
            image_base64: Base64 encoded image data
            metadata: Optional metadata dict
            colormap: Colormap used for rendering
            media_type: Image MIME type
        """
        key = self._make_key(survey_id, slice_type, slice_value, colormap)
        
        with self.lock:
            # Evict oldest if at capacity
            while len(self.cache) >= self.max_entries:
                oldest_key = next(iter(self.cache))
                del self.cache[oldest_key]
                self.evictions += 1
                logger.debug(f"Cache EVICT: oldest entry")
            
            self.cache[key] = {
                'image': image_base64,
                'media_type': media_type,
                'metadata': metadata,
                'cached_at': time.time(),
                'survey_id': survey_id,
                'slice_type': slice_type,
                'slice_value': slice_value
            }
            
            # Move to end
            self.cache.move_to_end(key)
            logger.debug(f"Cache PUT: {slice_type} {slice_value}")
    
    def prefetch_hint(
        self, 
        survey_id: str, 
        slice_type: str, 
        current_value: int,
        direction: int = 0  # -1 = going backward, 0 = unknown, 1 = going forward
    ) -> list:
        """
        Get list of slice values that should be prefetched.
        
        Based on current position and movement direction, returns
        the slice values most likely to be requested next.
        
        Returns:
            List of (slice_type, slice_value) tuples to prefetch
        """
        prefetch = []
        
        # Always prefetch immediate neighbors
        neighbors = [current_value - 1, current_value + 1]
        
        # If we know direction, prioritize that direction
        if direction > 0:
            # Going forward - prefetch more ahead
            neighbors = [current_value + 1, current_value + 2, current_value - 1]
        elif direction < 0:
            # Going backward - prefetch more behind
            neighbors = [current_value - 1, current_value - 2, current_value + 1]
        
        for val in neighbors:
            key = self._make_key(survey_id, slice_type, val, "seismic")
            if key not in self.cache:
                prefetch.append((slice_type, val))
        
        return prefetch[:3]  # Max 3 prefetch
    
    def invalidate_survey(self, survey_id: str):
        """Invalidate all cached slices for a survey"""
        with self.lock:
            keys_to_remove = [
                k for k, v in self.cache.items() 
                if v.get('survey_id') == survey_id
            ]
            for key in keys_to_remove:
                del self.cache[key]
            logger.info(f"Invalidated {len(keys_to_remove)} cached slices for {survey_id}")
    
    def clear(self):
        """Clear entire cache"""
        with self.lock:
            self.cache.clear()
            logger.info("Slice cache cleared")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics"""
        with self.lock:
            total_requests = self.hits + self.misses
            hit_rate = (self.hits / total_requests * 100) if total_requests > 0 else 0
            
            # Calculate approximate memory usage
            total_size = sum(
                len(entry.get('image', '')) 
                for entry in self.cache.values()
            )
            
            return {
                'entries': len(self.cache),
                'max_entries': self.max_entries,
                'hits': self.hits,
                'misses': self.misses,
                'evictions': self.evictions,
                'hit_rate_percent': round(hit_rate, 2),
                'ttl_seconds': self.ttl_seconds,
                'approx_size_mb': round(total_size / 1024 / 1024, 2)
            }
    
    def get_cached_slices(self, survey_id: str) -> list:
        """Get list of cached slice values for a survey"""
        with self.lock:
            return [
                {
                    'type': v['slice_type'],
                    'value': v['slice_value'],
                    'age_seconds': int(time.time() - v['cached_at'])
                }
                for v in self.cache.values()
                if v.get('survey_id') == survey_id
            ]


# Global cache instance
_slice_cache: Optional[SliceImageCache] = None


def get_slice_cache() -> SliceImageCache:
    """Get global slice cache instance"""
    global _slice_cache
    if _slice_cache is None:
        _slice_cache = SliceImageCache(
            max_entries=100,  # ~50MB at 500KB per slice
            ttl_seconds=600   # 10 minutes
        )
        logger.info("Slice cache initialized")
    return _slice_cache


