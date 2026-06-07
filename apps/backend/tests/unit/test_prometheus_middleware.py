"""Unit tests — Prometheus request counter middleware."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from infrastructure.metrics import api_requests_total
from presentation.middleware import PrometheusMiddleware


def test_prometheus_middleware_increments_counter() -> None:
    app = FastAPI()
    app.add_middleware(PrometheusMiddleware)

    @app.get("/ping")
    def ping() -> dict[str, str]:
        return {"ok": "true"}

    before = api_requests_total.labels(method="GET", path="/ping", status="200")._value.get()
    client = TestClient(app)
    response = client.get("/ping")
    assert response.status_code == 200
    after = api_requests_total.labels(method="GET", path="/ping", status="200")._value.get()
    assert after == before + 1
