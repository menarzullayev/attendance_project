"""JWT issuer/verifier using python-jose (RS256)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from jose import JWTError, jwt
from loguru import logger

from config.settings import get_settings


@dataclass(frozen=True)
class TokenPair:
    """Access + refresh tokens with metadata."""

    access_token: str
    refresh_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime


class TokenInvalidError(Exception):
    """Token signature/expiry/format invalid."""


class JWTService:
    """Issues and verifies JWT tokens.

    For dev: HS256 with shared secret.
    For prod: RS256 with private/public key pair (recommended).
    """

    def __init__(self) -> None:
        self.settings = get_settings()
        self._private_key, self._public_key = self._load_keys()

    def _load_keys(self) -> tuple[str, str]:
        """Load RS256 keys or fallback to HS256 dev secret."""
        priv_path = self.settings.JWT_PRIVATE_KEY_PATH
        pub_path = self.settings.JWT_PUBLIC_KEY_PATH

        if priv_path and pub_path and Path(priv_path).is_file() and Path(pub_path).is_file():
            return Path(priv_path).read_text(), Path(pub_path).read_text()

        if self.settings.is_production:
            raise RuntimeError(
                "JWT RS256 keys not configured "
                "(JWT_PRIVATE_KEY_PATH / JWT_PUBLIC_KEY_PATH); refusing to start "
                "in production with insecure HS256 fallback."
            )

        # Dev fallback — HS256
        logger.warning(
            "JWT keys not configured; using HS256 fallback (dev only)"
        )
        dev_secret = "dev-only-jwt-secret-CHANGE-IN-PRODUCTION"
        return dev_secret, dev_secret

    @property
    def _algorithm(self) -> str:
        """RS256 if keys are PEM, else HS256."""
        return "RS256" if "BEGIN" in self._private_key else "HS256"

    def issue_pair(
        self,
        user_id: int,
        email: str,
        role: str,
    ) -> TokenPair:
        """Issue access + refresh token pair."""
        now_ts = int(time.time())
        now = datetime.now(timezone.utc)
        access_exp = (now + timedelta(seconds=self.settings.JWT_ACCESS_TOKEN_TTL_SECONDS)).replace(tzinfo=None)
        refresh_exp = (now + timedelta(seconds=self.settings.JWT_REFRESH_TOKEN_TTL_SECONDS)).replace(tzinfo=None)

        access_claims: dict[str, Any] = {
            "sub": str(user_id),
            "email": email,
            "role": role,
            "type": "access",
            "iat": now_ts,
            "exp": now_ts + self.settings.JWT_ACCESS_TOKEN_TTL_SECONDS,
            "jti": str(uuid4()),
        }
        refresh_claims: dict[str, Any] = {
            "sub": str(user_id),
            "type": "refresh",
            "iat": now_ts,
            "exp": now_ts + self.settings.JWT_REFRESH_TOKEN_TTL_SECONDS,
            "jti": str(uuid4()),
        }

        access = jwt.encode(access_claims, self._private_key, algorithm=self._algorithm)
        refresh = jwt.encode(refresh_claims, self._private_key, algorithm=self._algorithm)

        return TokenPair(
            access_token=access,
            refresh_token=refresh,
            access_expires_at=access_exp,
            refresh_expires_at=refresh_exp,
        )

    def verify(self, token: str, expected_type: str = "access") -> dict[str, Any]:
        """Verify token and return claims.

        Raises:
            TokenInvalidError: bad signature, expiry, or wrong type.
        """
        try:
            claims = jwt.decode(token, self._public_key, algorithms=[self._algorithm])
        except JWTError as e:
            raise TokenInvalidError(str(e)) from e

        if claims.get("type") != expected_type:
            raise TokenInvalidError(
                f"expected '{expected_type}' token, got '{claims.get('type')}'"
            )
        return claims
