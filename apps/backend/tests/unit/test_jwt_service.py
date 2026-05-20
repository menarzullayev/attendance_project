"""JWT service unit tests."""

from __future__ import annotations

import os
from datetime import datetime, timedelta

import pytest

# Ensure dev secret fallback before import
os.environ.setdefault("JWT_PRIVATE_KEY_PATH", "")
os.environ.setdefault("JWT_PUBLIC_KEY_PATH", "")

from infrastructure.security import JWTService, TokenInvalidError


@pytest.fixture
def svc() -> JWTService:
    return JWTService()


class TestJWTService:
    def test_issue_pair_returns_tokens(self, svc: JWTService) -> None:
        pair = svc.issue_pair(user_id=42, email="a@b.com", role="admin")
        assert pair.access_token
        assert pair.refresh_token
        assert pair.access_token != pair.refresh_token

    def test_verify_access_token(self, svc: JWTService) -> None:
        pair = svc.issue_pair(user_id=42, email="a@b.com", role="admin")
        claims = svc.verify(pair.access_token, expected_type="access")
        assert claims["sub"] == "42"
        assert claims["email"] == "a@b.com"
        assert claims["role"] == "admin"
        assert claims["type"] == "access"

    def test_verify_refresh_token(self, svc: JWTService) -> None:
        pair = svc.issue_pair(user_id=42, email="a@b.com", role="admin")
        claims = svc.verify(pair.refresh_token, expected_type="refresh")
        assert claims["type"] == "refresh"

    def test_verify_wrong_type_rejected(self, svc: JWTService) -> None:
        pair = svc.issue_pair(user_id=42, email="a@b.com", role="admin")
        with pytest.raises(TokenInvalidError, match="expected"):
            svc.verify(pair.access_token, expected_type="refresh")

    def test_verify_invalid_signature_rejected(self, svc: JWTService) -> None:
        with pytest.raises(TokenInvalidError):
            svc.verify("not.a.valid.jwt", expected_type="access")

    def test_each_pair_has_unique_jti(self, svc: JWTService) -> None:
        p1 = svc.issue_pair(user_id=1, email="x@y.com", role="student")
        p2 = svc.issue_pair(user_id=1, email="x@y.com", role="student")
        c1 = svc.verify(p1.access_token)
        c2 = svc.verify(p2.access_token)
        assert c1["jti"] != c2["jti"]

    def test_access_ttl_shorter_than_refresh(self, svc: JWTService) -> None:
        pair = svc.issue_pair(user_id=42, email="a@b.com", role="admin")
        assert pair.access_expires_at < pair.refresh_expires_at
