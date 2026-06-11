"""Unit tests — main.py lifespan and DomainError handler."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient


def _instant_async_worker(*args, **kwargs):  # type: ignore[no-untyped-def]
    """Async coroutine that blocks until cancelled — for camera/enrollment workers."""

    async def _inner(*_args, **_kwargs) -> None:  # type: ignore[no-untyped-def]
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            pass

    return _inner(*args, **kwargs)


def _instant_ai_worker(*_args, **_kwargs) -> None:  # type: ignore[no-untyped-def]
    """Sync no-op — ai_worker_loop runs as a thread, returns immediately in tests."""


class TestLifespan:
    def test_lifespan_starts_and_stops(self) -> None:
        """TestClient with/without context triggers lifespan."""
        with (
            patch("infrastructure.migrate.run_migrations"),
            patch("main.ai_worker_loop", side_effect=_instant_ai_worker),
            patch("main.camera_loop", side_effect=_instant_async_worker),
            patch("main.enrollment_worker_loop", side_effect=_instant_async_worker),
        ):
            from main import create_app

            test_app = create_app()
            with TestClient(test_app) as client:
                response = client.get("/api/v1/health")
                assert response.status_code == 200

    def test_lifespan_with_camera2_enabled(self, monkeypatch) -> None:
        monkeypatch.setenv("CAMERA_2_ENABLED", "true")
        monkeypatch.setenv("CAMERA_2_SOURCE", "rtsp://cam2")
        from config.settings import get_settings

        get_settings.cache_clear()

        with (
            patch("infrastructure.migrate.run_migrations"),
            patch("main.ai_worker_loop", side_effect=_instant_ai_worker),
            patch("main.camera_loop", side_effect=_instant_async_worker),
            patch("main.enrollment_worker_loop", side_effect=_instant_async_worker),
        ):
            from main import create_app

            test_app = create_app()
            with TestClient(test_app) as client:
                response = client.get("/api/v1/health")
                assert response.status_code == 200
        get_settings.cache_clear()


class TestDomainErrorHandler:
    def test_domain_error_returns_400(self) -> None:
        from domain.exceptions import DomainError
        from fastapi import FastAPI

        with (
            patch("infrastructure.migrate.run_migrations"),
            patch("main.ai_worker_loop", side_effect=_instant_ai_worker),
            patch("main.camera_loop", side_effect=_instant_async_worker),
            patch("main.enrollment_worker_loop", side_effect=_instant_async_worker),
        ):
            from main import create_app

            test_app = create_app()

            @test_app.get("/test-domain-error")
            def _trigger() -> None:
                raise DomainError("bad input")

            with TestClient(test_app) as client:
                response = client.get("/test-domain-error")
                assert response.status_code == 400
                data = response.json()
                assert data["detail"] == "bad input"
                assert data["code"] == "DomainError"
