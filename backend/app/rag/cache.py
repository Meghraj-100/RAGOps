"""Simple Redis-free TTL LRU query cache with Prometheus hit/miss metrics."""

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from app.core.config import get_settings
from app.observability.metrics import QUERY_CACHE_EVENTS_TOTAL


@dataclass
class _CacheEntry:
    value: dict[str, Any]
    expires_at: float


class TTLLRUCache:
    """Thread-safe bounded LRU cache with per-entry TTL."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._store: OrderedDict[tuple[str, str, int], _CacheEntry] = OrderedDict()

    @staticmethod
    def _make_key(question: str, strategy: str, top_k: int) -> tuple[str, str, int]:
        normalized = " ".join(question.strip().lower().split())
        return (normalized, strategy, top_k)

    def get(self, question: str, strategy: str, top_k: int) -> dict[str, Any] | None:
        settings = get_settings()
        if not settings.query_cache_enabled:
            return None

        key = self._make_key(question, strategy, top_k)
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                QUERY_CACHE_EVENTS_TOTAL.labels(outcome="miss").inc()
                return None
            if entry.expires_at <= now:
                del self._store[key]
                QUERY_CACHE_EVENTS_TOTAL.labels(outcome="miss").inc()
                return None
            self._store.move_to_end(key)
            QUERY_CACHE_EVENTS_TOTAL.labels(outcome="hit").inc()
            return dict(entry.value)

    def set(self, question: str, strategy: str, top_k: int, value: dict[str, Any]) -> None:
        settings = get_settings()
        if not settings.query_cache_enabled:
            return

        key = self._make_key(question, strategy, top_k)
        expires_at = time.monotonic() + settings.query_cache_ttl_seconds
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = _CacheEntry(value=dict(value), expires_at=expires_at)
            while len(self._store) > settings.query_cache_max_size:
                self._store.popitem(last=False)

    def invalidate_all(self) -> None:
        """Clear cached responses when the underlying corpus changes."""
        with self._lock:
            self._store.clear()

    def size(self) -> int:
        with self._lock:
            return len(self._store)


query_cache = TTLLRUCache()
