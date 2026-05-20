"""Redis-backed refresh token store with revocation."""

from __future__ import annotations

import hashlib

from loguru import logger
from redis.asyncio import Redis

from config.settings import get_settings


class RefreshTokenStore:
    """Tracks valid refresh tokens in Redis for revocation."""

    PREFIX = "sas:refresh:"

    def __init__(self, redis: Redis) -> None:
        self.redis = redis
        self.ttl = get_settings().JWT_REFRESH_TOKEN_TTL_SECONDS

    @staticmethod
    def _hash_token(token: str) -> str:
        """Store hash, not raw token (defense in depth)."""
        return hashlib.sha256(token.encode()).hexdigest()

    def _key(self, user_id: int, token_hash: str) -> str:
        return f"{self.PREFIX}{user_id}:{token_hash}"

    async def save(self, user_id: int, token: str) -> None:
        """Save with TTL."""
        key = self._key(user_id, self._hash_token(token))
        await self.redis.set(key, "1", ex=self.ttl)
        logger.bind(user_id=user_id).debug("refresh token saved")

    async def is_valid(self, user_id: int, token: str) -> bool:
        key = self._key(user_id, self._hash_token(token))
        return bool(await self.redis.exists(key))

    async def revoke(self, user_id: int, token: str) -> None:
        key = self._key(user_id, self._hash_token(token))
        await self.redis.delete(key)
        logger.bind(user_id=user_id).info("refresh token revoked")

    async def revoke_all(self, user_id: int) -> int:
        """Revoke all sessions for a user (e.g., password change)."""
        pattern = f"{self.PREFIX}{user_id}:*"
        deleted = 0
        async for key in self.redis.scan_iter(match=pattern):
            await self.redis.delete(key)
            deleted += 1
        logger.bind(user_id=user_id, count=deleted).info("revoked all sessions")
        return deleted
