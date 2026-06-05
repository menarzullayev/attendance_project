"""Redis stub — Redis removed, replaced by in-memory stores."""
from __future__ import annotations


class _NoopRedis:
    async def ping(self) -> None:
        raise RuntimeError("Redis is not available")

    async def close(self) -> None:
        pass


_client = _NoopRedis()


def get_redis() -> _NoopRedis:
    return _client  # type: ignore[return-value]


async def close_redis() -> None:
    pass


__all__ = ["close_redis", "get_redis"]
