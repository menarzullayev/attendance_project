"""Auth endpoints — JWT login/refresh/logout (full implementation)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.db import get_db
from infrastructure.redis import get_redis
from infrastructure.security import JWTService, RefreshTokenStore
from presentation.ratelimit import limiter
from use_cases.auth.login import InvalidCredentialsError, LoginUseCase
from use_cases.auth.logout import LogoutUseCase
from use_cases.auth.refresh import RefreshFailedError, RefreshTokenUseCase

router = APIRouter()


# ─── DTOs ───────────────────────────────────────────────────


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int


# ─── Dependencies ───────────────────────────────────────────


def get_jwt_service() -> JWTService:
    return JWTService()


def get_refresh_store() -> RefreshTokenStore:
    return RefreshTokenStore(get_redis())


# ─── Endpoints ──────────────────────────────────────────────


@router.post("/login", response_model=TokenResponse)
@limiter.limit("10/minute")
async def login(
    request: Request,
    payload: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    jwt_service: Annotated[JWTService, Depends(get_jwt_service)],
    refresh_store: Annotated[RefreshTokenStore, Depends(get_refresh_store)],
) -> TokenResponse:
    """Authenticate with email/password; returns JWT pair."""
    use_case = LoginUseCase(db, jwt_service, refresh_store)
    try:
        pair = await use_case.execute(payload.email, payload.password)
    except InvalidCredentialsError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
        ) from e

    expires_in = int(
        (pair.access_expires_at - pair.access_expires_at.utcnow()).total_seconds()
    )
    if expires_in < 0:
        expires_in = 900  # fallback

    return TokenResponse(
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        expires_in=900,
    )


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit("20/minute")
async def refresh(
    request: Request,
    payload: RefreshRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    jwt_service: Annotated[JWTService, Depends(get_jwt_service)],
    refresh_store: Annotated[RefreshTokenStore, Depends(get_refresh_store)],
) -> TokenResponse:
    """Rotate tokens using a valid refresh token."""
    use_case = RefreshTokenUseCase(db, jwt_service, refresh_store)
    try:
        pair = await use_case.execute(payload.refresh_token)
    except RefreshFailedError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
        ) from e
    return TokenResponse(
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        expires_in=900,
    )


@router.post("/logout", status_code=status.HTTP_200_OK)
async def logout(
    payload: LogoutRequest,
    jwt_service: Annotated[JWTService, Depends(get_jwt_service)],
    refresh_store: Annotated[RefreshTokenStore, Depends(get_refresh_store)],
) -> dict:
    """Revoke refresh token (idempotent)."""
    use_case = LogoutUseCase(jwt_service, refresh_store)
    await use_case.execute(payload.refresh_token)
    return {"ok": True}
