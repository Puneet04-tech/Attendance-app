"""Per-user / per-IP counters backed by the cache."""

from __future__ import annotations

from fastapi import HTTPException, status

from .cache import get_cache


def enforce(key: str, limit: int, window_seconds: int = 60, message: str | None = None) -> int:
    """Count a hit and raise 429 once the limit for the window is exceeded."""
    if limit <= 0:
        return 0
    count = get_cache().incr(f"rl:{key}", window_seconds)
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=message or "Too many requests. Wait a moment and try again.",
        )
    return count


def client_ip(request) -> str:
    forwarded = request.headers.get("x-forwarded-for") if request is not None else None
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    if request is not None and request.client is not None:
        return (request.client.host or "unknown")[:64]
    return "unknown"
