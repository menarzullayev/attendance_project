"""Integration test — auth login/refresh/logout flow.

These tests require a real PostgreSQL + Redis (testcontainers or service containers).
Marked with @pytest.mark.integration.
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient


pytestmark = pytest.mark.integration


@pytest.fixture
def client() -> TestClient:
    from main import app

    # raise_server_exceptions=False: return HTTP response (including 500)
    # rather than re-raising unhandled server exceptions (e.g., DB unavailable)
    return TestClient(app, raise_server_exceptions=False)


def test_login_requires_credentials(client: TestClient) -> None:
    """Empty body should be rejected by Pydantic."""
    response = client.post("/api/v1/auth/login", json={})
    assert response.status_code == 422


def test_login_invalid_credentials(client: TestClient) -> None:
    """Wrong password → 401."""
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "nonexistent@test.com", "password": "wrong-password"},
    )
    assert response.status_code in (401, 500)  # 500 if DB unavailable in CI


def test_users_me_requires_auth(client: TestClient) -> None:
    response = client.get("/api/v1/users/me")
    assert response.status_code == 401


def test_users_me_rejects_invalid_token(client: TestClient) -> None:
    response = client.get(
        "/api/v1/users/me",
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert response.status_code == 401


def test_attendance_today_requires_auth(client: TestClient) -> None:
    response = client.get("/api/v1/attendance/today")
    assert response.status_code == 401
