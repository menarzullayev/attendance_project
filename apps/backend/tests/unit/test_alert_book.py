"""Unit tests: shared alert records — send, recover by editing, ack/mute, retries (RPT-6 §11)."""

from __future__ import annotations

import asyncio
import time

from infrastructure import ai_db
from tests.unit.tg_fakes import FakeApi
from workers.alert_book import KEEP_DAYS, RETRY_MAX_AGE_S, AlertBook

ADMIN = {"id": 1, "first_name": "Ali", "last_name": "Valiyev"}


def _book(api, chats=(1, 2), owner="worker"):
    return AlertBook(api, list(chats), "in", owner=owner)


def test_open_sends_rich_alert_with_buttons_to_every_admin(tgdb) -> None:
    api = FakeApi()
    book = _book(api)
    rid = asyncio.run(
        book.open("camera_1", "Kamera 1: kadr kelmayapti", "5 daqiqadan beri <stream>")
    )
    sends = api.of("sendRichMessage")
    assert [p["chat_id"] for p in sends] == [1, 2]
    html = sends[0]["rich_message"]["html"]
    assert "<h3>⚠️ Kamera 1: kadr kelmayapti</h3>" in html and "&lt;stream&gt;" in html
    buttons = sends[0]["reply_markup"]["inline_keyboard"][0]
    assert [b["callback_data"] for b in buttons] == [f"ack:{rid}", f"mute:{rid}"]
    assert book.record(rid)["messages"] == {"1": 100, "2": 101}
    assert book.is_open("camera_1")


def test_resolve_edits_the_same_messages_and_drops_buttons(tgdb) -> None:
    api = FakeApi()
    book = _book(api)
    rid = asyncio.run(book.open("disk", "Disk to'lib qolyapti"))
    asyncio.run(book.resolve("disk", "Disk yana chegaradan past."))
    edits = api.of("editMessageText")
    assert sorted((p["chat_id"], p["message_id"]) for p in edits) == [(1, 100), (2, 101)]
    assert all(p.get("reply_markup") is None for p in edits)
    assert (
        "✅" in edits[0]["rich_message"]["html"]
        and "Disk yana chegaradan past." in edits[0]["rich_message"]["html"]
    )
    assert not book.is_open("disk")
    asyncio.run(book.resolve("disk", "again"))  # nothing open: no-op
    assert len(api.of("editMessageText")) == 2
    assert book.record(rid)["resolved_at"]


def test_ack_and_mute_show_in_the_alert_and_mute_silences_the_key(tgdb) -> None:
    api = FakeApi()
    book = _book(api)
    rid = asyncio.run(book.open("inference", "AI/GPU"))
    book.set_ack(rid, ADMIN, mute=True)
    html, markup = book.render(book.record(rid))
    assert 'tg://user?id=1">Ali Valiyev</a>' in html["html"] and "🔕" in html["html"]
    assert markup is not None
    asyncio.run(book.resolve("inference", "ok"))
    assert asyncio.run(book.open("inference", "AI/GPU again")) is None  # muted for an hour
    other = _book(FakeApi())
    assert ai_db.get_app_state("tg:last:in:inference") == rid
    assert other.muted("inference", now=time.time() + 3601) is False


def test_network_outage_is_retried_and_marked_late(tgdb) -> None:
    api = FakeApi()
    book = _book(api, chats=(1,))
    api.down = True
    rid = asyncio.run(book.open("camera_1", "Kamera"))
    assert book.record(rid)["pending"] == [1]
    asyncio.run(
        book.resolve("camera_1", "tiklandi")
    )  # recovery while still down: nothing to edit yet
    api.down = False
    asyncio.run(book.flush())
    sends = api.of("sendRichMessage")
    assert len(sends) == 1  # one message, already showing the recovery
    html = sends[0]["rich_message"]["html"]
    assert "tiklandi" in html and "kechikib yetkazildi" in html
    assert sends[0].get("reply_markup") is None
    asyncio.run(book.flush())
    assert len(api.of("sendRichMessage")) == 1


def test_unreachable_admin_is_not_retried(tgdb) -> None:
    api = FakeApi()
    api.unreachable = {2}
    book = _book(api)
    rid = asyncio.run(book.open("disk", "Disk"))
    rec = book.record(rid)
    assert rec["pending"] == [] and rec["unreachable"] == [2]


def test_flush_retries_only_own_incidents_and_prunes_old_ones(tgdb) -> None:
    api = FakeApi()
    bot_book, worker_book = _book(api, owner="bot"), _book(api, owner="worker")
    api.down = True
    asyncio.run(bot_book.open("worker_down", "Worker"))
    api.down = False
    asyncio.run(worker_book.flush())
    assert api.of("sendRichMessage") == []
    asyncio.run(bot_book.flush())
    assert len(api.of("sendRichMessage")) == 2
    old = {
        "id": "disk-1",
        "key": "disk",
        "kind": "alert",
        "title": "x",
        "body": "",
        "owner": "worker",
        "since": time.time() - KEEP_DAYS * 86400 - 10,
        "messages": {},
    }
    worker_book._put(old)
    asyncio.run(worker_book.flush())
    assert worker_book.record("disk-1") is None


def test_gives_up_after_a_day(tgdb) -> None:
    api = FakeApi()
    book = _book(api, chats=(1,))
    stale = {
        "id": "disk-2",
        "key": "disk",
        "kind": "alert",
        "title": "x",
        "body": "",
        "owner": "worker",
        "since": time.time() - RETRY_MAX_AGE_S - 10,
        "messages": {},
        "pending": [1],
    }
    book._put(stale)
    asyncio.run(book.flush())
    assert api.of("sendRichMessage") == [] and book.record("disk-2")["pending"] == []


def test_info_has_no_buttons_and_is_silent(tgdb) -> None:
    api = FakeApi()
    asyncio.run(_book(api, chats=(1,)).info("Worker ishga tushdi"))
    p = api.of("sendRichMessage")[0]
    assert p.get("reply_markup") is None and p["disable_notification"] is True
    assert "ℹ️ Worker ishga tushdi" in p["rich_message"]["html"]
