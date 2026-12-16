"""Unit tests: thin Bot API client and rich-message helpers (RPT-6 §11)."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from infrastructure import telegram as tg


def _run(handler, method="sendMessage", **params):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await tg.TelegramApi("123:SECRET", client=c).call(method, **params)

    return asyncio.run(go())


def test_returns_result_and_drops_none_params() -> None:
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.url.path, json.loads(req.content)))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 7}})

    assert _run(handler, "sendRichMessage", chat_id=1, reply_markup=None) == {"message_id": 7}
    assert seen == [("/bot123:SECRET/sendRichMessage", {"chat_id": 1})]


def test_429_waits_retry_after_once(monkeypatch) -> None:
    slept, hits = [], []

    async def fake_sleep(s):
        slept.append(s)

    monkeypatch.setattr(tg.asyncio, "sleep", fake_sleep)

    def handler(req):
        hits.append(1)
        if len(hits) == 1:
            return httpx.Response(
                429,
                json={
                    "ok": False,
                    "description": "Too Many Requests",
                    "parameters": {"retry_after": 3},
                },
            )
        return httpx.Response(200, json={"ok": True, "result": True})

    assert _run(handler) is True
    assert slept == [3.0] and len(hits) == 2


def test_long_retry_after_is_left_to_the_caller(monkeypatch) -> None:
    def handler(req):
        return httpx.Response(
            429,
            json={
                "ok": False,
                "description": "Too Many Requests",
                "parameters": {"retry_after": 600},
            },
        )

    with pytest.raises(tg.TelegramError) as e:
        _run(handler)
    assert e.value.retry is True and e.value.status == 429


@pytest.mark.parametrize(
    ("resp", "retry", "unreachable"),
    [
        (
            httpx.Response(400, json={"ok": False, "description": "Bad Request: chat not found"}),
            False,
            True,
        ),
        (
            httpx.Response(
                403, json={"ok": False, "description": "Forbidden: bot was blocked by the user"}
            ),
            False,
            True,
        ),
        (httpx.Response(502, text="<html>bad gateway</html>"), True, False),
        (
            httpx.Response(
                400, json={"ok": False, "description": "Bad Request: message is not modified"}
            ),
            False,
            False,
        ),
    ],
)
def test_error_classification(resp, retry, unreachable) -> None:
    with pytest.raises(tg.TelegramError) as e:
        _run(lambda req: resp)
    assert (e.value.retry, e.value.unreachable) == (retry, unreachable)


def test_network_error_is_retryable_and_hides_the_token() -> None:
    def handler(req):
        raise httpx.ConnectError("down")

    with pytest.raises(tg.TelegramError) as e:
        _run(handler)
    assert e.value.retry is True
    assert "SECRET" not in str(e.value)


def test_unreachable_chat_warned_once() -> None:
    from loguru import logger

    sink = []
    hid = logger.add(sink.append, level="WARNING")
    api = tg.TelegramApi(
        "1:x",
        client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))),
    )
    err = tg.TelegramError("sendRichMessage", 400, "Bad Request: chat not found", retry=False)
    api.log_failure(5, err)
    api.log_failure(5, err)
    assert len(sink) == 1
    api.reached(5)
    api.log_failure(5, err)
    logger.remove(hid)
    assert len(sink) == 2


def test_helpers() -> None:
    assert tg.esc('<b>To\'lib & "x"</b>') == '&lt;b&gt;To\'lib &amp; "x"&lt;/b&gt;'
    # 2026-12-17 06:00 UTC = 11:00 Tashkent
    assert tg.tg_time(1797487200, "t") == '<tg-time unix="1797487200" format="t">11:00</tg-time>'
    assert tg.keyboard([("A", "a:1", "primary"), ("B", "b:1", None)]) == {
        "inline_keyboard": [
            [
                {"text": "A", "callback_data": "a:1", "style": "primary"},
                {"text": "B", "callback_data": "b:1"},
            ]
        ]
    }
    assert tg.rich("<p>x</p>") == {"html": "<p>x</p>", "skip_entity_detection": True}
