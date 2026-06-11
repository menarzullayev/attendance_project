"""Integration tests — Yii2HttpClient with httpx.MockTransport."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

import httpx
import pytest


# ── Mock transport helpers ─────────────────────────────────────────────────────


def _batch_response(users: list[dict]) -> httpx.Response:
    return httpx.Response(200, json={"ok": True, "result": users})


def _error_response(status: int = 500) -> httpx.Response:
    return httpx.Response(status)


def _not_ok_response() -> httpx.Response:
    return httpx.Response(200, json={"ok": False})


_SAMPLE_USERS = [
    {"user_id": "1", "full_name": "Alice Smith", "photo_url": "http://x.com/1.jpg"},
    {"user_id": "2", "full_name": "Bob Jones", "photo_url": None},
]


# ── list_all_users ─────────────────────────────────────────────────────────────


class TestListAllUsers:
    def test_returns_users(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from infrastructure.yii2 import Yii2HttpClient

        def handler(req: httpx.Request) -> httpx.Response:
            return _batch_response(_SAMPLE_USERS)

        async def _run() -> list:
            client = Yii2HttpClient()
            transport = httpx.MockTransport(handler=handler)
            with patch.object(
                client,
                "_client",
                return_value=httpx.AsyncClient(transport=transport, follow_redirects=True),
            ):
                return list(await client.list_all_users())

        users = asyncio.run(_run())
        assert len(users) == 2
        assert users[0].full_name == "Alice Smith"
        assert users[0].photo_url == "http://x.com/1.jpg"
        get_settings.cache_clear()

    def test_returns_empty_when_ok_false(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from infrastructure.yii2 import Yii2HttpClient

        def handler(req: httpx.Request) -> httpx.Response:
            return _not_ok_response()

        async def _run() -> list:
            client = Yii2HttpClient()
            transport = httpx.MockTransport(handler=handler)
            with patch.object(
                client,
                "_client",
                return_value=httpx.AsyncClient(transport=transport, follow_redirects=True),
            ):
                return list(await client.list_all_users())

        users = asyncio.run(_run())
        assert users == []
        get_settings.cache_clear()


# ── list_users (pagination) ────────────────────────────────────────────────────


class TestListUsers:
    def test_pagination(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from infrastructure.yii2 import Yii2HttpClient

        def handler(req: httpx.Request) -> httpx.Response:
            return _batch_response(_SAMPLE_USERS)

        async def _run() -> list:
            client = Yii2HttpClient()
            transport = httpx.MockTransport(handler=handler)
            with patch.object(
                client,
                "_client",
                return_value=httpx.AsyncClient(transport=transport, follow_redirects=True),
            ):
                return list(await client.list_users(limit=1, offset=0))

        users = asyncio.run(_run())
        assert len(users) == 1
        get_settings.cache_clear()


# ── get_user ───────────────────────────────────────────────────────────────────


class TestGetUser:
    def test_found(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from infrastructure.yii2 import Yii2HttpClient

        def handler(req: httpx.Request) -> httpx.Response:
            return _batch_response(_SAMPLE_USERS)

        async def _run():  # type: ignore[no-untyped-def]
            client = Yii2HttpClient()
            transport = httpx.MockTransport(handler=handler)
            with patch.object(
                client,
                "_client",
                return_value=httpx.AsyncClient(transport=transport, follow_redirects=True),
            ):
                return await client.get_user(1)

        user = asyncio.run(_run())
        assert user is not None
        assert user.id == 1
        get_settings.cache_clear()

    def test_not_found_returns_none(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from infrastructure.yii2 import Yii2HttpClient

        def handler(req: httpx.Request) -> httpx.Response:
            return _batch_response(_SAMPLE_USERS)

        async def _run():  # type: ignore[no-untyped-def]
            client = Yii2HttpClient()
            transport = httpx.MockTransport(handler=handler)
            with patch.object(
                client,
                "_client",
                return_value=httpx.AsyncClient(transport=transport, follow_redirects=True),
            ):
                return await client.get_user(9999)

        user = asyncio.run(_run())
        assert user is None
        get_settings.cache_clear()


# ── download_photo ─────────────────────────────────────────────────────────────


class TestDownloadPhoto:
    def test_success(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from infrastructure.yii2 import Yii2HttpClient
        from unittest.mock import MagicMock

        import cv2
        import numpy as np

        img = np.zeros((50, 50, 3), dtype=np.uint8)
        _, enc = cv2.imencode(".jpg", img)
        photo_bytes = bytes(enc)

        async def _run() -> bytes:
            client = Yii2HttpClient()
            with patch("infrastructure.yii2.httpx.AsyncClient") as mock_cls:
                mock_client = mock_cls.return_value.__aenter__.return_value
                mock_response = MagicMock()
                mock_response.status_code = 200
                mock_response.content = photo_bytes
                mock_response.raise_for_status = MagicMock()
                mock_client.get.return_value = mock_response
                mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
                return await client.download_photo("http://x.com/photo.jpg")

        from unittest.mock import AsyncMock

        data = asyncio.run(_run())
        assert data == photo_bytes
        get_settings.cache_clear()

    def test_html_response_raises(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from infrastructure.yii2 import Yii2HttpClient
        from unittest.mock import AsyncMock, MagicMock

        html = b"<html>error page</html>"

        async def _run() -> None:
            client = Yii2HttpClient()
            with (
                patch("infrastructure.yii2.httpx.AsyncClient") as mock_cls,
                patch("infrastructure.yii2.asyncio.sleep"),
            ):
                mock_client = mock_cls.return_value.__aenter__.return_value
                mock_response = MagicMock()
                mock_response.status_code = 200
                mock_response.content = html
                mock_response.raise_for_status = MagicMock()
                mock_client.get.return_value = mock_response
                mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
                await client.download_photo("http://x.com/photo.jpg")

        with pytest.raises(Exception):
            asyncio.run(_run())
        get_settings.cache_clear()

    def test_retries_on_network_error(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from infrastructure.yii2 import Yii2HttpClient
        from unittest.mock import AsyncMock

        async def _run() -> None:
            client = Yii2HttpClient()
            with (
                patch("infrastructure.yii2.httpx.AsyncClient") as mock_cls,
                patch("infrastructure.yii2.asyncio.sleep"),
            ):
                mock_client = mock_cls.return_value.__aenter__.return_value
                mock_client.get.side_effect = httpx.ConnectError("refused")
                mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
                await client.download_photo("http://x.com/photo.jpg")

        with pytest.raises(Exception):
            asyncio.run(_run())
        get_settings.cache_clear()


# ── push_visit ─────────────────────────────────────────────────────────────────


class TestPushVisit:
    def test_success(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from infrastructure.yii2 import Yii2HttpClient

        async def _run() -> bool:
            client = Yii2HttpClient()
            with patch(
                "infrastructure.yii2.visit_sync.push_visit_async",
                return_value=(True, "", 200, None),
            ):
                return await client.push_visit(user_id=1, camera_id=1, visit_type=1)

        ok = asyncio.run(_run())
        assert ok is True
        get_settings.cache_clear()

    def test_failure_logs_warning(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from infrastructure.yii2 import Yii2HttpClient

        async def _run() -> bool:
            client = Yii2HttpClient()
            with patch(
                "infrastructure.yii2.visit_sync.push_visit_async",
                return_value=(False, "HTTP 500", 500, None),
            ):
                return await client.push_visit(user_id=1, camera_id=1)

        ok = asyncio.run(_run())
        assert ok is False
        get_settings.cache_clear()


# ── visit_sync async push ──────────────────────────────────────────────────────


class TestPushVisitAsync:
    def test_success(self) -> None:
        from infrastructure.yii2.visit_sync import push_visit_async

        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"ok": True})

        async def _run() -> tuple:
            transport = httpx.MockTransport(handler=handler)
            with patch("infrastructure.yii2.visit_sync.httpx.AsyncClient") as mock_cls:
                mock_client = mock_cls.return_value.__aenter__.return_value
                mock_client.post.return_value = httpx.Response(200, json={"ok": True})
                mock_cls.return_value.__aexit__.return_value = False
                return await push_visit_async(
                    url="http://example.com/api",
                    params={"type": "visit-api", "token": "tok"},
                    form={
                        "user_id": "1",
                        "camera_id": "1",
                        "type": "1",
                        "threshold": "0.9000",
                        "time": "0",
                    },
                )

        ok, msg, status, _visit_id = asyncio.run(_run())
        assert ok is True

    def test_http_error(self) -> None:
        from infrastructure.yii2.visit_sync import push_visit_async

        async def _run() -> tuple:
            with patch("infrastructure.yii2.visit_sync.httpx.AsyncClient") as mock_cls:
                mock_client = mock_cls.return_value.__aenter__.return_value
                mock_client.post.return_value = httpx.Response(500, text="error")
                mock_cls.return_value.__aexit__.return_value = False
                return await push_visit_async(
                    url="http://example.com/api",
                    params={"type": "visit-api", "token": "tok"},
                    form={
                        "user_id": "1",
                        "camera_id": "1",
                        "type": "1",
                        "threshold": "0.9000",
                        "time": "0",
                    },
                )

        ok, msg, status, _visit_id = asyncio.run(_run())
        assert ok is False
        assert "500" in msg

    def test_network_error(self) -> None:
        from infrastructure.yii2.visit_sync import push_visit_async

        async def _run() -> tuple:
            with patch("infrastructure.yii2.visit_sync.httpx.AsyncClient") as mock_cls:
                mock_client = mock_cls.return_value.__aenter__.return_value
                mock_client.post.side_effect = httpx.ConnectError("refused")
                mock_cls.return_value.__aexit__.return_value = False
                return await push_visit_async(
                    url="http://example.com/api",
                    params={"type": "visit-api", "token": "tok"},
                    form={
                        "user_id": "1",
                        "camera_id": "1",
                        "type": "1",
                        "threshold": "0.9000",
                        "time": "0",
                    },
                )

        ok, msg, status, _visit_id = asyncio.run(_run())
        assert ok is False
        assert "network" in msg

    def test_with_idempotency_key(self) -> None:
        from infrastructure.yii2.visit_sync import push_visit_async, visit_api_params

        async def _run() -> tuple:
            with patch("infrastructure.yii2.visit_sync.httpx.AsyncClient") as mock_cls:
                mock_client = mock_cls.return_value.__aenter__.return_value
                mock_client.post.return_value = httpx.Response(201)
                mock_cls.return_value.__aexit__.return_value = False
                return await push_visit_async(
                    url="http://example.com/api",
                    params=visit_api_params("tok"),
                    form={
                        "user_id": "1",
                        "camera_id": "1",
                        "type": "1",
                        "threshold": "0.9000",
                        "time": "0",
                    },
                    idempotency_key="abc-123",
                )

        ok, msg, status, _visit_id = asyncio.run(_run())
        assert ok is True


# ── visit_sync sync push ───────────────────────────────────────────────────────


class TestYii2ClientInternals:
    def test_client_returns_async_client(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        import httpx
        from infrastructure.yii2 import Yii2HttpClient

        client = Yii2HttpClient()
        result = client._client()
        assert isinstance(result, httpx.AsyncClient)
        get_settings.cache_clear()

    def test_params_with_extra(self, monkeypatch) -> None:
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from infrastructure.yii2 import Yii2HttpClient

        client = Yii2HttpClient()
        params = client._params("visit-api", extra={"user_id": "42"})
        assert params["type"] == "visit-api"
        assert params["user_id"] == "42"
        assert "token" in params
        get_settings.cache_clear()


class TestPushVisitSync:
    def test_success(self) -> None:
        from infrastructure.yii2.visit_sync import push_visit_sync

        mock_client = httpx.Client(
            transport=httpx.MockTransport(handler=lambda req: httpx.Response(200))
        )
        ok, msg, status = push_visit_sync(
            mock_client,
            url="http://example.com/api",
            params={"type": "visit-api", "token": "tok"},
            form={"user_id": "1"},
        )
        assert ok is True

    def test_http_error(self) -> None:
        from infrastructure.yii2.visit_sync import push_visit_sync

        mock_client = httpx.Client(
            transport=httpx.MockTransport(
                handler=lambda req: httpx.Response(400, text="bad request")
            )
        )
        ok, msg, status = push_visit_sync(
            mock_client,
            url="http://example.com/api",
            params={"type": "visit-api", "token": "tok"},
            form={"user_id": "1"},
        )
        assert ok is False
        assert "400" in msg

    def test_network_error(self) -> None:
        from infrastructure.yii2.visit_sync import push_visit_sync
        import httpx

        def _raise(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused")

        mock_client = httpx.Client(transport=httpx.MockTransport(handler=_raise))
        ok, msg, status = push_visit_sync(
            mock_client,
            url="http://example.com/api",
            params={"type": "visit-api", "token": "tok"},
            form={"user_id": "1"},
        )
        assert ok is False
        assert "network" in msg
