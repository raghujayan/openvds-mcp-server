"""
In-Memory TTL Cache for OSDU Client

Thread-safe cache with per-key TTL expiry and hit/miss statistics.
Used by OSDUClient to avoid redundant network calls for read operations.

Cache is invalidated on writes (create_records, delete_record) and
can be manually purged via API.
"""

import time
import threading
import logging
from typing import Any, Optional, Dict

logger = logging.getLogger("osdu-cache")


class TTLCache:
    """In-memory cache with per-key TTL expiry."""

    def __init__(self, default_ttl: float = 60.0):
        """
        Args:
            default_ttl: Time-to-live in seconds for cached entries.
        """
        self.default_ttl = default_ttl
        self._store: Dict[str, tuple] = {}  # key -> (value, expires_at)
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> Optional[Any]:
        """Get a cached value. Returns None on miss or expiry."""
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return None
            value, expires_at = entry
            if time.time() >= expires_at:
                del self._store[key]
                self._misses += 1
                return None
            self._hits += 1
            return value

    def set(self, key: str, value: Any, ttl: Optional[float] = None) -> None:
        """Cache a value with optional custom TTL."""
        with self._lock:
            expires_at = time.time() + (ttl if ttl is not None else self.default_ttl)
            self._store[key] = (value, expires_at)

    def invalidate(self, key: str) -> None:
        """Remove a specific key from cache."""
        with self._lock:
            self._store.pop(key, None)

    def clear(self) -> None:
        """Remove all cached entries."""
        with self._lock:
            self._store.clear()
            logger.info("Cache cleared")

    def stats(self) -> Dict[str, int]:
        """Return cache statistics."""
        with self._lock:
            # Count non-expired entries
            now = time.time()
            active = sum(1 for _, (_, exp) in self._store.items() if exp > now)
            return {
                "hits": self._hits,
                "misses": self._misses,
                "size": active,
            }
