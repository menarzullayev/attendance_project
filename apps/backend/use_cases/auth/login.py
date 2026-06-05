"""Login use case — verify credentials + issue tokens."""

from __future__ import annotations

from dataclasses import dataclass

from domain.exceptions import DomainError
from infrastructure.db import AuthUserModel
from infrastructure.security import (
    JWTService,
    RefreshTokenStore,
    TokenPair,
    verify_password,
)
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class InvalidCredentialsError(DomainError):
    """Email/password mismatch or user inactive."""


@dataclass
class LoginUseCase:
    session: AsyncSession
    jwt_service: JWTService
    refresh_store: RefreshTokenStore

    async def execute(self, email: str, password: str) -> TokenPair:
        """Verify credentials and issue tokens."""
        stmt = select(AuthUserModel).where(AuthUserModel.email == email)
        user = (await self.session.execute(stmt)).scalar_one_or_none()

        # Constant-time: always run bcrypt even if user missing
        dummy_hash = "$2b$12$dummyhashtopreventimingattackXXXXXXXXXXXXXXXXXXXXXXX"
        stored_hash = user.password_hash if user else dummy_hash

        if not verify_password(password, stored_hash) or user is None:
            logger.bind(email=email).warning("login failed")
            raise InvalidCredentialsError("invalid email or password")

        if not user.is_active:
            raise InvalidCredentialsError("account inactive")

        pair = self.jwt_service.issue_pair(
            user_id=user.id, email=user.email, role=user.role
        )
        refresh_claims = self.jwt_service.verify(pair.refresh_token, expected_type="refresh")
        await self.refresh_store.save(str(refresh_claims["jti"]), user.id)

        # Update last_login
        from datetime import datetime

        user.last_login_at = datetime.utcnow()
        await self.session.commit()

        logger.bind(user_id=user.id, email=email).info("login successful")
        return pair
