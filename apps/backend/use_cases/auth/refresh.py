"""Token refresh use case."""

from __future__ import annotations

from dataclasses import dataclass

from domain.exceptions import DomainError
from infrastructure.db import AuthUserModel
from infrastructure.security import (
    JWTService,
    RefreshTokenStore,
    TokenInvalidError,
    TokenPair,
)
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class RefreshFailedError(DomainError):
    """Refresh token invalid, revoked, or user gone."""


@dataclass
class RefreshTokenUseCase:
    session: AsyncSession
    jwt_service: JWTService
    refresh_store: RefreshTokenStore

    async def execute(self, refresh_token: str) -> TokenPair:
        """Verify refresh token, rotate, issue new pair."""
        try:
            claims = self.jwt_service.verify(refresh_token, expected_type="refresh")
        except TokenInvalidError as e:
            raise RefreshFailedError(f"invalid refresh token: {e}") from e

        user_id = int(claims["sub"])
        jti = str(claims["jti"])

        if not await self.refresh_store.exists(jti):
            logger.bind(user_id=user_id).warning("refresh token not in store (revoked or never issued)")
            raise RefreshFailedError("refresh token revoked")

        stmt = select(AuthUserModel).where(AuthUserModel.id == user_id)
        user = (await self.session.execute(stmt)).scalar_one_or_none()
        if user is None or not user.is_active:
            raise RefreshFailedError("user not found or inactive")

        # Rotate: revoke old, issue new
        await self.refresh_store.revoke(jti)
        pair = self.jwt_service.issue_pair(
            user_id=user.id, email=user.email, role=user.role
        )
        new_claims = self.jwt_service.verify(pair.refresh_token, expected_type="refresh")
        await self.refresh_store.save(str(new_claims["jti"]), user.id)

        logger.bind(user_id=user_id).info("refresh token rotated")
        return pair
