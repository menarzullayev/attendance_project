"""Redis async client (singleton)."""

from __future__ import annotations

from functools import lru_cache

from redis.asyncio import Redis, from_url

from config.settings import get_settings


@lru_cache(maxsize=1)
def get_redis() -> Redis:
    """Singleton async Redis client."""
    return from_url(
        get_settings().redis_url,
        encoding="utf-8",
        decode_responses=False,  # we handle bytes for pub/sub
        max_connections=20,
    )


async def close_redis() -> None:
    """Cleanup on shutdown."""
    client = get_redis()
    await client.aclose()


__all__ = ["close_redis", "get_redis"]
