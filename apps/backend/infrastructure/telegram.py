"""Thin async Telegram Bot API client (httpx) and rich-message helpers (decision 11.4: no bot framework).

Every method is a JSON POST to https://api.telegram.org/bot<token>/<method>. The URL holds the
token, so it is never logged; errors carry only the method name, status and Telegram's description.
"""

from __future__ import annotations

import asyncio
import html
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import httpx
from loguru import logger

TASHKENT = timezone(timedelta(hours=5))  # no DST in Uzbekistan
_API = "https://api.telegram.org"
# A 429 asks us to wait retry_after seconds; waits longer than this are not slept through here,
# the caller's retry queue takes over instead.
MAX_RETRY_AFTER_S = 30


class TelegramError(Exception):
    """A Bot API call that did not succeed. `retry` says whether trying again later can help."""

    def __init__(self, method: str, status: int, description: str, retry: bool) -> None:
        super().__init__(f"{method}: {status} {description}")
        self.method = method
        self.status = status
        self.description = description
        self.retry = retry

    @property
    def unreachable(self) -> bool:
        """The chat cannot get messages until the user acts (never pressed Start, or blocked the bot)."""
        d = self.description.lower()
        return self.status == 403 or "chat not found" in d

    @property
    def not_modified(self) -> bool:
        return "message is not modified" in self.description.lower()


class TelegramApi:
    def __init__(self, token: str, client: httpx.AsyncClient | None = None) -> None:
        self._base = f"{_API}/bot{token}/"
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(10.0, read=40.0))
        self._warned: set[int] = set()

    async def close(self) -> None:
        await self._client.aclose()

    async def call(self, method: str, **params: Any) -> Any:
        """Call a Bot API method and return its `result`. Raises TelegramError on failure."""
        payload = {k: v for k, v in params.items() if v is not None}
        for attempt in range(2):
            try:
                r = await self._client.post(self._base + method, json=payload)
            except httpx.HTTPError as exc:  # never log the URL: it holds the token
                raise TelegramError(method, 0, type(exc).__name__, retry=True) from None
            try:
                body = r.json()
            except ValueError:  # a proxy's HTML error page
                body = {"ok": False, "description": r.text[:100]}
            if r.status_code == 200 and body.get("ok"):
                return body.get("result")
            wait = (body.get("parameters") or {}).get("retry_after")
            if (
                r.status_code == 429
                and attempt == 0
                and wait is not None
                and wait <= MAX_RETRY_AFTER_S
            ):
                logger.bind(method=method, retry_after=wait).info("telegram rate limit, waiting")
                await asyncio.sleep(float(wait))
                continue
            retry = r.status_code == 429 or r.status_code >= 500
            raise TelegramError(method, r.status_code, str(body.get("description", "")), retry)
        raise AssertionError("unreachable")  # pragma: no cover

    def log_failure(self, chat_id: int, err: TelegramError) -> None:
        """Log a failed delivery; a chat that needs the user to act is reported once per process."""
        if err.unreachable:
            if chat_id in self._warned:
                return
            self._warned.add(chat_id)
            logger.bind(chat_id=chat_id, status=err.status).warning(
                f"telegram chat unreachable until the user presses Start in the bot: {err.description}"
            )
            return
        logger.bind(chat_id=chat_id, status=err.status).warning(
            f"telegram {err.method} failed: {err.description}"
        )

    def reached(self, chat_id: int) -> None:
        self._warned.discard(chat_id)


# ── Rich-message (HTML style) helpers ──────────────────────────────────────────


def esc(text: object) -> str:
    """Escape text content. Quotes stay as they are: attributes we build only ever hold numbers."""
    return html.escape(str(text), quote=False)


def tg_time(epoch: float, fmt: str = "t") -> str:
    """A date-time entity: each reader sees it in their own locale; the fallback text is Tashkent time."""
    dt = datetime.fromtimestamp(epoch, UTC).astimezone(TASHKENT)
    fallback = {"t": "%H:%M", "dt": "%d.%m %H:%M", "d": "%d.%m.%Y"}.get(fmt, "%d.%m %H:%M")
    return f'<tg-time unix="{int(epoch)}" format="{fmt}">{dt.strftime(fallback)}</tg-time>'


def rich(html_text: str) -> dict[str, Any]:
    return {"html": html_text, "skip_entity_detection": True}


def link_keyboard(*rows: list[tuple[str, str]]) -> dict[str, Any]:
    """Inline keyboard of URL buttons from rows of (text, url)."""
    return {"inline_keyboard": [[{"text": t, "url": u} for t, u in row] for row in rows]}


def keyboard(*rows: list[tuple[str, str, str | None]]) -> dict[str, Any]:
    """Inline keyboard from rows of (text, callback_data, style)."""
    return {
        "inline_keyboard": [
            [{"text": t, "callback_data": d, **({"style": s} if s else {})} for t, d, s in row]
            for row in rows
        ]
    }
