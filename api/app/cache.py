"""Tiny cache + rate-limit primitives.

Redis is used when ``REDIS_URL`` is set (multi-worker deploys); otherwise an
in-process TTL cache keeps local development dependency-free.
"""

from __future__ import annotations

import threading
import time
from typing import Protocol

from .config import settings


class Cache(Protocol):
    def get(self, key: str) -> str | None: ...

    def set(self, key: str, value: str, ttl_seconds: int) -> None: ...

    def delete(self, key: str) -> None: ...

    def incr(self, key: str, ttl_seconds: int) -> int: ...


class MemoryCache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> str | None:
        now = time.time()
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            value, expires_at = entry
            if expires_at <= now:
                self._data.pop(key, None)
                return None
            return value

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        with self._lock:
            self._data[key] = (value, time.time() + max(1, ttl_seconds))

    def delete(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)

    def incr(self, key: str, ttl_seconds: int) -> int:
        now = time.time()
        with self._lock:
            entry = self._data.get(key)
            if entry is None or entry[1] <= now:
                self._data[key] = ("1", now + max(1, ttl_seconds))
                return 1
            value = str(int(entry[0]) + 1)
            self._data[key] = (value, entry[1])
            return int(value)


class RedisCache:
    def __init__(self, url: str) -> None:
        import redis  # imported lazily so Redis stays optional

        self._client = redis.Redis.from_url(url, decode_responses=True)

    def get(self, key: str) -> str | None:
        return self._client.get(key)

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._client.set(key, value, ex=max(1, ttl_seconds))

    def delete(self, key: str) -> None:
        self._client.delete(key)

    def incr(self, key: str, ttl_seconds: int) -> int:
        pipe = self._client.pipeline()
        pipe.incr(key)
        pipe.expire(key, max(1, ttl_seconds), nx=True)
        count, _ = pipe.execute()
        return int(count)


_cache: Cache | None = None


def get_cache() -> Cache:
    global _cache
    if _cache is None:
        if settings.redis_url:
            try:
                _cache = RedisCache(settings.redis_url)
            except Exception:  # pragma: no cover - fall back to local memory
                _cache = MemoryCache()
        else:
            _cache = MemoryCache()
    return _cache


def reset_cache() -> None:
    """Test helper."""
    global _cache
    _cache = None
