"""Unit tests: Telegram alert worker (0001.A9, 0002.B7)."""

from __future__ import annotations

import asyncio
import json
import time
from collections import namedtuple
from unittest.mock import patch

import httpx
import pytest

from config.settings import get_settings
from infrastructure import health
from workers import alert_worker as aw

_DU = namedtuple("_DU", "total used free")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "attendance-in.db"))
    monkeypatch.setenv("INSTANCE_NAME", "in")
    for k in (
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_ADMIN_IDS",
        "ALERT_OUTBOX_ENABLED",
        "CAMERA_2_ENABLED",
    ):
        monkeypatch.delenv(k, raising=False)
    get_settings.cache_clear()
    health.last_frame.clear()
    health.inference_failures_in_row = 0
    yield tmp_path
    get_settings.cache_clear()
    health.last_frame.clear()
    health.inference_failures_in_row = 0


class FakeSender:
    """Delivers to chat 1; while `down` is set nothing gets through and every chat is retried."""

    def __init__(self) -> None:
        self.chat_ids = [1]
        self.sent: list[str] = []
        self.down = False

    async def send(self, text: str, chat_ids: list[int] | None = None) -> list[int]:
        chats = self.chat_ids if chat_ids is None else chat_ids
        if self.down:
            return list(chats)
        self.sent.append(text)
        return []


def test_admin_ids_parses_comma_list() -> None:
    assert aw.admin_ids("1808327630, 1396503733,892127216") == [1808327630, 1396503733, 892127216]
    assert aw.admin_ids("") == []


class TestAlertState:
    def test_fail_once_then_recover(self, tmp_path) -> None:
        st = aw.AlertState(tmp_path / "s.json", cooldown_s=1800)
        assert st.update("camera_1", True, now=10_000) == "fail"
        assert st.update("camera_1", True, now=10_030) is None  # still failing: no repeat
        assert st.update("camera_1", False, now=10_060) == "ok"
        assert st.update("camera_1", False, now=10_090) is None

    def test_flapping_inside_cooldown_is_silent(self, tmp_path) -> None:
        st = aw.AlertState(tmp_path / "s.json", cooldown_s=1800)
        assert st.update("disk", True, now=10_000) == "fail"
        assert st.update("disk", False, now=10_100) == "ok"
        assert st.update("disk", True, now=10_200) is None  # inside 30 min of the last alert
        assert st.update("disk", False, now=10_300) is None  # its recovery is silent too
        assert st.update("disk", True, now=10_000 + 1800) == "fail"

    def test_state_survives_restart(self, tmp_path) -> None:
        path = tmp_path / "s.json"
        assert aw.AlertState(path, 1800).update("camera_1", True, now=10_000) == "fail"
        st2 = aw.AlertState(path, 1800)
        assert st2.update("camera_1", True, now=10_050) is None  # no duplicate after a restart
        assert st2.update("camera_1", False, now=10_100) == "ok"

    def test_corrupt_state_file_starts_clean(self, tmp_path) -> None:
        path = tmp_path / "s.json"
        path.write_text("{not json", encoding="utf-8")
        assert aw.AlertState(path, 1800).update("inference", True, now=10_000) == "fail"
        assert json.loads(path.read_text(encoding="utf-8"))["inference"]["active"] is True

    def test_worker_starts_are_folded_inside_cooldown(self, tmp_path) -> None:
        st = aw.AlertState(tmp_path / "s.json", cooldown_s=1800)
        assert st.started(10_000) == 1
        assert st.started(10_010) is None  # crash loop: counted, not sent
        assert st.started(10_020) is None
        assert st.started(10_000 + 1800) == 3  # next message reports all 3 starts


class TestTelegramSender:
    def test_returns_only_chats_worth_retrying(self) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            chat = json.loads(req.content)["chat_id"]
            if chat == 1:
                return httpx.Response(200, json={"ok": True})
            if chat == 2:  # never pressed /start: final, not retried
                return httpx.Response(
                    400, json={"ok": False, "description": "Bad Request: chat not found"}
                )
            if chat == 4:
                return httpx.Response(502, text="bad gateway")
            if chat == 5:
                return httpx.Response(429, json={"ok": False, "description": "Too Many Requests"})
            raise httpx.ConnectError("down")

        async def run() -> list[int]:
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                sender = aw.TelegramSender("123:SECRET", [1, 2, 3, 4, 5], client=c)
                assert await sender.send("x", [1]) == []  # explicit chat list
                return await sender.send("hi")

        assert asyncio.run(run()) == [3, 4, 5]

    def test_posts_plain_text_to_send_message(self) -> None:
        seen = []

        def handler(req: httpx.Request) -> httpx.Response:
            seen.append((req.url.path, json.loads(req.content)))
            return httpx.Response(200, json={"ok": True})

        async def run() -> None:
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                await aw.TelegramSender("123:SECRET", [42], client=c).send("salom")

        asyncio.run(run())
        assert seen == [
            (
                "/bot123:SECRET/sendMessage",
                {"chat_id": 42, "text": "salom", "disable_web_page_preview": True},
            )
        ]


class TestChecks:
    def _keys(self, checks):
        return {k: failing for k, failing, *_ in checks}

    def test_healthy(self, env) -> None:
        health.frame_seen(1)
        with patch("workers.alert_worker.shutil.disk_usage", return_value=_DU(100, 50, 50)):
            checks = aw.collect_checks(started_at=0.0, now=health.last_frame[1] + 1)
        assert self._keys(checks) == {"camera_1": False, "inference": False, "disk": False}

    def test_camera_stale_inference_and_disk(self, env) -> None:
        health.last_frame[1] = 1000.0
        for _ in range(10):
            health.inference_failed(RuntimeError("CUDA failure 2"))
        with patch("workers.alert_worker.shutil.disk_usage", return_value=_DU(100, 90, 10)):
            checks = aw.collect_checks(started_at=0.0, now=1000.0 + 301)
        assert self._keys(checks) == {"camera_1": True, "inference": True, "disk": True}
        texts = {k: fail for k, _, fail, _ in checks}
        assert "5 daqiqadan beri" in texts["camera_1"]
        assert "CUDA failure 2" in texts["inference"]

    def test_camera_never_seen_counts_from_start(self, env) -> None:
        with patch("workers.alert_worker.shutil.disk_usage", return_value=_DU(100, 1, 99)):
            assert self._keys(aw.collect_checks(started_at=500.0, now=700.0))["camera_1"] is False
            assert self._keys(aw.collect_checks(started_at=500.0, now=900.0))["camera_1"] is True

    def test_inference_success_resets_counter(self, env) -> None:
        for _ in range(9):
            health.inference_failed(ValueError("x"))
        health.inference_ok()
        health.inference_failed(ValueError("x"))
        assert health.inference_failures_in_row == 1

    def test_outbox_only_when_enabled(self, env, monkeypatch) -> None:
        du = patch("workers.alert_worker.shutil.disk_usage", return_value=_DU(100, 1, 99))
        with du, patch("workers.alert_worker.count_outbox_pending", return_value=500):
            assert "outbox" not in self._keys(aw.collect_checks(0.0, 1.0))
            monkeypatch.setenv("ALERT_OUTBOX_ENABLED", "true")
            get_settings.cache_clear()
            assert self._keys(aw.collect_checks(0.0, 1.0))["outbox"] is True


class TestLoop:
    def test_disabled_without_token(self, env) -> None:
        asyncio.run(aw.alert_worker_loop(asyncio.Event()))  # returns at once, no network

    def test_announces_start_then_stops_on_shutdown(self, env, monkeypatch) -> None:
        monkeypatch.setenv("ALERT_CHECK_INTERVAL_SECONDS", "5")
        get_settings.cache_clear()
        sender = FakeSender()

        async def run() -> None:
            shutdown = asyncio.Event()
            task = asyncio.create_task(aw.alert_worker_loop(shutdown, sender=sender))
            await asyncio.sleep(0.05)
            shutdown.set()
            await asyncio.wait_for(task, 2)

        asyncio.run(run())
        assert len(sender.sent) == 1
        assert "Worker ishga tushdi." in sender.sent[0]
        assert "[attendance in @" in sender.sent[0]

    def test_sends_fail_and_recovery(self, env, monkeypatch) -> None:
        monkeypatch.setenv("ALERT_CHECK_INTERVAL_SECONDS", "5")
        get_settings.cache_clear()
        sender = FakeSender()
        rounds = iter(
            [[("disk", True, "disk full", "disk ok")], [("disk", False, "disk full", "disk ok")]]
        )

        async def fast_wait(aw_, timeout):  # every check interval elapses at once
            aw_.close()
            raise TimeoutError

        async def run() -> None:
            shutdown = asyncio.Event()

            def checks(*_a):
                try:
                    return next(rounds)
                except StopIteration:
                    shutdown.set()
                    return []

            with (
                patch("workers.alert_worker.collect_checks", side_effect=checks),
                patch("workers.alert_worker.asyncio.wait_for", side_effect=fast_wait),
            ):
                await aw.alert_worker_loop(shutdown, sender=sender)

        asyncio.run(run())
        assert [m.split("\n", 1)[1] for m in sender.sent] == [
            "Worker ishga tushdi.",
            "⚠️ disk full",
            "✅ disk ok",
        ]


class TestRetryQueue:
    def _run(self, env, monkeypatch, sender, rounds, wait_calls=None):
        monkeypatch.setenv("ALERT_CHECK_INTERVAL_SECONDS", "5")
        get_settings.cache_clear()
        script = iter(rounds)

        async def fast_wait(aw_, timeout):
            aw_.close()
            raise TimeoutError

        async def run() -> None:
            shutdown = asyncio.Event()

            def checks(*_a):
                try:
                    step = next(script)
                except StopIteration:
                    shutdown.set()
                    return []
                sender.down = step["down"]
                return step["checks"]

            with (
                patch("workers.alert_worker.collect_checks", side_effect=checks),
                patch("workers.alert_worker.asyncio.wait_for", side_effect=fast_wait),
            ):
                await aw.alert_worker_loop(shutdown, sender=sender)

        asyncio.run(run())

    def test_alerts_raised_during_an_outage_arrive_later(self, env, monkeypatch) -> None:
        sender = FakeSender()
        sender.down = True  # the start message is lost too
        cam_down = [("camera_1", True, "kamera uzildi", "kamera tiklandi")]
        cam_up = [("camera_1", False, "kamera uzildi", "kamera tiklandi")]
        self._run(
            env,
            monkeypatch,
            sender,
            [
                {"down": True, "checks": cam_down},  # alert raised, network down: queued
                {"down": True, "checks": cam_up},  # recovery raised, still down: queued
                {"down": False, "checks": []},  # network back: both delivered, in order
                {"down": False, "checks": []},  # nothing left to resend
            ],
        )
        bodies = [m.split("\n") for m in sender.sent]
        assert [b[0] for b in bodies] == ["⏱ Kechikkan xabar"] * 3
        assert [b[-1] for b in bodies] == [
            "Worker ishga tushdi.",
            "⚠️ kamera uzildi",
            "✅ kamera tiklandi",
        ]
        state = json.loads((env / "alert-state-in.json").read_text(encoding="utf-8"))
        assert state["_pending"] == []

    def test_undelivered_alerts_expire_after_a_day(self, env, monkeypatch) -> None:
        state_file = env / "alert-state-in.json"
        old = {
            "text": "old alert",
            "chats": [1],
            "created": time.time() - aw.PENDING_MAX_AGE_S - 60,
        }
        fresh = {"text": "fresh alert", "chats": [1], "created": time.time() - 60}
        state_file.write_text(json.dumps({"_pending": [old, fresh]}), encoding="utf-8")
        sender = FakeSender()
        self._run(env, monkeypatch, sender, [{"down": False, "checks": []}])
        assert [m.split("\n")[-1] for m in sender.sent] == ["Worker ishga tushdi.", "fresh alert"]
