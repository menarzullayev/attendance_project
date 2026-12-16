"""Shared fakes for the Telegram tests: a recording Bot API and a migrated temp database."""

from __future__ import annotations

import itertools
from typing import Any

import pytest

from config.settings import get_settings
from infrastructure.telegram import TelegramApi, TelegramError


class FakeApi(TelegramApi):
    """Records every call. `down` makes every call a retryable network error; `unreachable` chats get 400."""

    def __init__(self) -> None:
        self._warned: set[int] = set()
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.down = False
        self.unreachable: set[int] = set()
        self._ids = itertools.count(100)

    async def call(self, method: str, **params: Any) -> Any:
        if self.down:
            raise TelegramError(method, 0, "ConnectError", retry=True)
        if params.get("chat_id") in self.unreachable:
            raise TelegramError(method, 400, "Bad Request: chat not found", retry=False)
        self.calls.append((method, params))
        if method == "sendRichMessage":
            return {"message_id": next(self._ids)}
        if method == "getUpdates":
            return []
        return True

    def of(self, method: str) -> list[dict[str, Any]]:
        return [p for m, p in self.calls if m == method]


@pytest.fixture
def tgdb(tmp_path, monkeypatch):
    """A migrated attendance DB in tmp_path with Telegram settings cleared."""
    from infrastructure.migrate import run_migrations

    monkeypatch.setenv("DB_PATH", str(tmp_path / "attendance-in.db"))
    monkeypatch.setenv("INSTANCE_NAME", "in")
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_ADMIN_IDS", "REVIEW_DATA_DIR", "TELEGRAM_WATCH_UNIT"):
        monkeypatch.delenv(k, raising=False)
    get_settings.cache_clear()
    run_migrations()
    yield tmp_path
    get_settings.cache_clear()
