"""Logout use case — revoke refresh token."""

from __future__ import annotations

from dataclasses import dataclass

from loguru import logger

from infrastructure.security import (
    JWTService,
    RefreshTokenStore,
    TokenInvalidError,
)


@dataclass
class LogoutUseCase:
    jwt_service: JWTService
    refresh_store: RefreshTokenStore

    async def execute(self, refresh_token: str) -> bool:
        """Revoke refresh token; idempotent (returns False if already invalid)."""
        try:
            claims = self.jwt_service.verify(refresh_token, expected_type="refresh")
        except TokenInvalidError:
            return False

        user_id = int(claims["sub"])
        await self.refresh_store.revoke(user_id, refresh_token)
        logger.bind(user_id=user_id).info("logged out")
        return True
