"""Integration tests — public API access (Zero Trust network security).

JWT auth endpoints were removed; API is protected at the network layer
(VPN + Kerio Control). These tests assert the current public API contract.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


pytestmark = pytest.mark.integration


@pytest.fixture
def client() -> TestClient:
    from main import app

    return TestClient(app, raise_server_exceptions=False)


def test_auth_login_endpoint_removed(client: TestClient) -> None:
    """Legacy JWT login route is no longer registered."""
    response = client.post("/api/v1/auth/login", json={})
    assert response.status_code == 404


def test_users_me_not_a_valid_route(client: TestClient) -> None:
    """`/users/me` is not supported — user_id must be an integer."""
    response = client.get("/api/v1/users/me")
    assert response.status_code == 422


def test_users_me_rejects_invalid_token_header(client: TestClient) -> None:
    """Bearer tokens are ignored; invalid path param still yields 422."""
    response = client.get(
        "/api/v1/users/me",
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert response.status_code == 422


def test_attendance_today_is_public(client: TestClient) -> None:
    """Today's attendance is readable without JWT (network-level protection)."""
    response = client.get("/api/v1/attendance/today")
    assert response.status_code == 200
    body = response.json()
    assert "date" in body
    assert "items" in body
    assert "total_present" in body


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json().get("status") == "ok"
