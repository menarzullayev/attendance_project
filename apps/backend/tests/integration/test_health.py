"""Integration test — /health and /ready endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client() -> TestClient:
    from main import app

    return TestClient(app)


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "service" in data
    assert "version" in data
    assert "environment" in data
    assert "timestamp" in data


def test_health_does_not_require_auth(client: TestClient) -> None:
    """Health should be public for monitoring."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200


def test_openapi_spec_available(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    spec = response.json()
    assert spec["info"]["title"] == "Sammu Attendance System"
    assert "/api/v1/health" in spec["paths"]


def test_docs_available_in_dev(client: TestClient) -> None:
    """Swagger UI accessible (non-production)."""
    response = client.get("/docs")
    assert response.status_code == 200
