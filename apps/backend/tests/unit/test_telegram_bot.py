"""Unit tests: bot service — admin-only commands, alert buttons, daily report, watchdog (RPT-6 §11)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from datetime import UTC, date, datetime

import pytest

from config.settings import get_settings
from tests.unit.tg_fakes import FakeApi
from workers import bot_report, telegram_bot
from workers.alert_book import AlertBook

ADMIN, STRANGER = 1, 99


def _db(tmp):
    return sqlite3.connect(tmp / "attendance-in.db")


def _seed(tmp) -> None:
    """Two visits on 2026-12-17 (Tashkent); the second was re-assigned by the frame vote."""
    c = _db(tmp)
    for uid, name in ((10, "Aziz Karimov"), (11, "Bobur Toirov")):
        c.execute(
            "INSERT INTO users (id, full_name, role, is_active) VALUES (?, ?, 'teacher', 1)",
            (uid, name),
        )
    for eid, uid, name, seen in (
        ("e1", 10, "Aziz Karimov", "2026-12-17T03:10:00Z"),
        ("e2", 11, "Bobur Toirov", "2026-12-17T04:20:00Z"),
    ):
        c.execute(
            "INSERT INTO recognition_events (id, user_id, full_name, role, seen_at, camera_id, confidence)"
            " VALUES (?, ?, ?, 'teacher', ?, 1, 0.7)",
            (eid, uid, name, seen),
        )
    c.execute(
        "INSERT INTO event_metrics (event_id, votes, vote_users, first_user_id) VALUES ('e1', 5, 1, 10)"
    )
    c.execute(
        "INSERT INTO event_metrics (event_id, votes, vote_users, first_user_id) VALUES ('e2', 4, 2, 10)"
    )
    c.commit()


def _bot(api, monkeypatch, unit_state=None):
    monkeypatch.setenv("TELEGRAM_REPORT_TIME", "19:00")
    get_settings.cache_clear()
    bot = telegram_bot.Bot(api, [ADMIN], "in")

    async def fake_state():
        return dict(unit_state or {"ActiveState": "active", "NRestarts": "0"})

    monkeypatch.setattr(bot, "unit_state", fake_state)
    return bot


def _msg(uid, text):
    return {"message": {"chat": {"id": uid, "type": "private"}, "from": {"id": uid}, "text": text}}


def _html(api, i=-1):
    return api.of("sendRichMessage")[i]["rich_message"]["html"]


class TestCommands:
    def test_stranger_gets_one_polite_refusal_and_nothing_else(self, tgdb, monkeypatch) -> None:
        api = FakeApi()
        bot = _bot(api, monkeypatch)
        asyncio.run(bot.handle(_msg(STRANGER, "/start")))
        asyncio.run(bot.handle(_msg(STRANGER, "/holat")))
        asyncio.run(bot.handle(_msg(STRANGER, "/bugun")))
        assert len(api.of("sendRichMessage")) == 1 and "faqat" in _html(api)

    def test_help_holat_privacy_and_unknown(self, tgdb, monkeypatch) -> None:
        api = FakeApi()
        bot = _bot(api, monkeypatch)
        asyncio.run(bot.handle(_msg(ADMIN, "/start")))
        assert "/holat" in _html(api) and "19:00" in _html(api)
        asyncio.run(bot.handle(_msg(ADMIN, "/holat@TassWorkerBot")))
        assert "Tizim holati" in _html(api) and "🟢 active" in _html(api)
        asyncio.run(bot.handle(_msg(ADMIN, "/privacy")))
        assert "Yuz rasmlari" in _html(api)
        asyncio.run(bot.handle(_msg(ADMIN, "/nimadir")))
        assert "Noma'lum buyruq" in _html(api)
        asyncio.run(bot.handle(_msg(ADMIN, "salom")))  # plain text is ignored
        assert len(api.of("sendRichMessage")) == 4

    def test_group_messages_are_ignored(self, tgdb, monkeypatch) -> None:
        api = FakeApi()
        bot = _bot(api, monkeypatch)
        upd = {
            "message": {
                "chat": {"id": -5, "type": "group"},
                "from": {"id": ADMIN},
                "text": "/holat",
            }
        }
        asyncio.run(bot.handle(upd))
        assert api.calls == []

    def test_profile_sets_commands_and_descriptions(self, tgdb, monkeypatch) -> None:
        api = FakeApi()
        asyncio.run(_bot(api, monkeypatch).setup_profile())
        assert [m for m, _ in api.calls] == [
            "setMyCommands",
            "setMyDescription",
            "setMyShortDescription",
        ]
        assert [c["command"] for c in api.of("setMyCommands")[0]["commands"]] == [
            "holat",
            "bugun",
            "help",
            "privacy",
        ]


class TestButtons:
    def test_ack_and_mute_update_every_copy(self, tgdb, monkeypatch) -> None:
        api = FakeApi()
        bot = _bot(api, monkeypatch)
        worker_book = AlertBook(api, [ADMIN, 2], "in", owner="worker")
        rid = asyncio.run(worker_book.open("camera_1", "Kamera 1"))
        cq = {"id": "q1", "from": {"id": ADMIN, "first_name": "Ali"}, "data": f"mute:{rid}"}
        asyncio.run(bot.handle({"callback_query": cq}))
        edits = api.of("editMessageText")
        assert sorted(p["chat_id"] for p in edits) == [ADMIN, 2]
        assert (
            "Ali" in edits[0]["rich_message"]["html"] and "🔕" in edits[0]["rich_message"]["html"]
        )
        assert api.of("answerCallbackQuery")[0]["text"] == "1 soatga ovozsiz qilindi."
        assert worker_book.muted("camera_1")

    def test_stranger_button_press_changes_nothing(self, tgdb, monkeypatch) -> None:
        api = FakeApi()
        bot = _bot(api, monkeypatch)
        rid = asyncio.run(AlertBook(api, [ADMIN], "in", owner="worker").open("disk", "Disk"))
        asyncio.run(
            bot.handle(
                {"callback_query": {"id": "q", "from": {"id": STRANGER}, "data": f"ack:{rid}"}}
            )
        )
        assert api.of("editMessageText") == []
        assert api.of("answerCallbackQuery")[0]["text"] == "Faqat administratorlar uchun."


class TestDailyReport:
    def test_report_due(self) -> None:
        at = lambda h, m: datetime(2026, 12, 17, h - 5, m, tzinfo=UTC)  # noqa: E731  (Tashkent = UTC+5)
        assert bot_report.report_due(at(18, 59), "19:00", None) is None
        assert bot_report.report_due(at(19, 0), "19:00", None) == date(2026, 12, 17)
        assert bot_report.report_due(at(23, 30), "19:00", "2026-12-16") == date(
            2026, 12, 17
        )  # catch-up
        assert bot_report.report_due(at(19, 5), "19:00", "2026-12-17") is None

    def test_report_content_with_names(self, tgdb) -> None:
        _seed(tgdb)
        book = AlertBook(FakeApi(), [ADMIN], "in", owner="worker")
        html = bot_report.daily_report(date(2026, 12, 17), book, final=True)
        assert "Kunlik hisobot — 17 dekabr" in html
        assert "<b>2</b>" in html and "O'qituvchilar" in html
        assert "Ovoz berish eski usuldan farq qildi: 1" in html
        assert "Aziz Karimov → <b>Bobur Toirov</b> (4 ovoz)" in html

    def test_accuracy_section_from_nightly_db(self, tgdb, monkeypatch) -> None:
        _seed(tgdb)
        rd = tgdb / "review"
        rd.mkdir()
        a = sqlite3.connect(rd / "analysis.db")
        a.executescript(
            "CREATE TABLE meta (key TEXT, value TEXT); CREATE TABLE frames (event_id TEXT, day TEXT);"
            "CREATE TABLE suspicious (kind TEXT, day TEXT, event_id TEXT, detail TEXT);"
        )
        a.execute(
            "INSERT INTO meta VALUES ('report', ?)",
            (json.dumps({"generated_at": "2026-12-17 22:38:00"}),),
        )
        a.execute("INSERT INTO frames VALUES ('e1', '2026-12-16')")
        a.execute(
            "INSERT INTO suspicious VALUES ('likely_wrong_person', '2026-12-16', 'e1', ?)",
            (json.dumps({"user_id": 10, "offline_uid": 11}),),
        )
        a.execute("INSERT INTO suspicious VALUES ('low_margin', '2026-12-16', 'e2', '{}')")
        a.commit()
        _db(tgdb).execute(
            "INSERT INTO review_verdicts (id, event_id, verdict, reviewer) VALUES ('v1', 'e2', 'correct', 'r')"
        ).connection.commit()
        monkeypatch.setenv("REVIEW_DATA_DIR", str(rd))
        get_settings.cache_clear()
        html = bot_report.accuracy_section()
        assert "Ehtimol boshqa odam: <b>1</b>" in html
        assert "Aziz Karimov → ehtimol Bobur Toirov" in html
        assert "Tekshirilmagan shubhali holatlar: <b>1</b>" in html

    def test_accuracy_section_absent_without_review_dir(self, tgdb) -> None:
        assert bot_report.accuracy_section() == ""

    def test_tick_sends_report_once_per_day(self, tgdb, monkeypatch) -> None:
        api = FakeApi()
        bot = _bot(api, monkeypatch)
        monkeypatch.setattr(
            telegram_bot, "report_due", lambda now, t, last: None if last else date(2026, 12, 17)
        )
        asyncio.run(bot.tick())
        asyncio.run(bot.tick())
        reports = [
            p for p in api.of("sendRichMessage") if "Kunlik hisobot" in p["rich_message"]["html"]
        ]
        assert len(reports) == 1

    def test_report_retried_only_for_chats_that_missed_it(self, tgdb, monkeypatch) -> None:
        api = FakeApi()
        bot = _bot(api, monkeypatch)
        bot.admins = {ADMIN, 2}
        monkeypatch.setattr(
            telegram_bot, "report_due", lambda now, t, last: None if last else date(2026, 12, 17)
        )
        api.down = True
        asyncio.run(bot.tick())
        api.down = False
        asyncio.run(bot.tick())
        asyncio.run(bot.tick())
        got = [
            p["chat_id"]
            for p in api.of("sendRichMessage")
            if "Kunlik hisobot" in p["rich_message"]["html"]
        ]
        assert sorted(got) == [ADMIN, 2]


class TestWatchdog:
    @pytest.mark.parametrize("grace_passed", [False, True])
    def test_worker_down_alert_after_grace_and_recovery(
        self, tgdb, monkeypatch, grace_passed
    ) -> None:
        api = FakeApi()
        state = {"ActiveState": "failed"}
        bot = _bot(api, monkeypatch, unit_state=state)

        async def fake_state():
            return dict(state)

        monkeypatch.setattr(bot, "unit_state", fake_state)
        monkeypatch.setattr(telegram_bot, "report_due", lambda *a: None)
        asyncio.run(bot.tick())
        assert api.of("sendRichMessage") == []  # inside the grace period
        if grace_passed:
            bot._down_since = time.time() - 200
            asyncio.run(bot.tick())
            assert "Worker ishlamayapti (attendance@in)" in _html(api)
            state["ActiveState"] = "active"
            asyncio.run(bot.tick())
            assert "Worker yana ishlayapti." in api.of("editMessageText")[0]["rich_message"]["html"]


def test_poll_advances_offset(tgdb, monkeypatch) -> None:
    api = FakeApi()
    bot = _bot(api, monkeypatch)
    shutdown = asyncio.Event()
    calls = []

    async def fake_call(method, **params):
        calls.append(params.get("offset"))
        if len(calls) == 1:
            return [{"update_id": 41, **_msg(ADMIN, "/help")}]
        shutdown.set()
        return []

    sent = []

    async def fake_reply(chat, html):
        sent.append(chat)
        return True

    monkeypatch.setattr(api, "call", fake_call)
    monkeypatch.setattr(bot, "reply", fake_reply)
    asyncio.run(bot.poll(shutdown))
    assert calls == [None, 42] and sent == [ADMIN]
