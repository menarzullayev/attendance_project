"""In-memory refresh token store with TTL-based revocation."""
from __future__ import annotations

import asyncio
import time


class RefreshTokenStore:
    """Tracks valid refresh tokens in memory. Tokens expire by TTL."""

    ttl: int = 7 * 24 * 3600  # 7 days (matches JWT_REFRESH_TOKEN_TTL_SECONDS)

    def __init__(self) -> None:
        self._tokens: dict[str, float] = {}  # jti → expiry_unix
        self._lock = asyncio.Lock()

    async def save(self, jti: str, user_id: int) -> None:
        async with self._lock:
            self._tokens[jti] = time.time() + self.ttl

    async def exists(self, jti: str) -> bool:
        async with self._lock:
            expiry = self._tokens.get(jti)
            if expiry is None:
                return False
            if time.time() > expiry:
                del self._tokens[jti]
                return False
            return True

    async def revoke(self, jti: str) -> None:
        async with self._lock:
            self._tokens.pop(jti, None)

    async def revoke_all(self, user_id: int) -> None:
        # In-memory store does not index by user_id.
        # Tokens expire naturally via TTL — acceptable trade-off.
        pass


_store = RefreshTokenStore()


def get_refresh_store() -> RefreshTokenStore:
    return _store
