"""Unit tests: Telegram alert worker (0001.A9, 0002.B7)."""

from __future__ import annotations

import asyncio
import json
from collections import namedtuple
from unittest.mock import patch

import pytest

from config.settings import get_settings
from infrastructure import health
from tests.unit.tg_fakes import FakeApi
from workers import alert_worker as aw
from workers.alert_book import AlertBook

_DU = namedtuple("_DU", "total used free")


@pytest.fixture
def env(tmp_path, monkeypatch):
    from infrastructure.migrate import run_migrations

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
    run_migrations()
    health.last_frame.clear()
    health.inference_failures_in_row = 0
    yield tmp_path
    get_settings.cache_clear()
    health.last_frame.clear()
    health.inference_failures_in_row = 0


def _book(api: FakeApi) -> AlertBook:
    return AlertBook(api, [1], "in", owner="worker")


def _titles(api: FakeApi) -> list[str]:
    """The heading of every message as it was sent or last edited, in order."""
    out = []
    for method, p in api.calls:
        if method in ("sendRichMessage", "editMessageText"):
            html = p["rich_message"]["html"]
            out.append(html[html.index("<h3>") + 4 : html.index("</h3>")])
    return out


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
        texts = {k: (title, detail) for k, _, title, detail, _ in checks}
        assert texts["camera_1"][0] == "Kamera 1: kadr kelmayapti"
        assert "5 daqiqadan beri" in texts["camera_1"][1]
        assert "CUDA failure 2" in texts["inference"][1]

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
        api = FakeApi()

        async def run() -> None:
            shutdown = asyncio.Event()
            task = asyncio.create_task(aw.alert_worker_loop(shutdown, book=_book(api)))
            await asyncio.sleep(0.05)
            shutdown.set()
            await asyncio.wait_for(task, 2)

        asyncio.run(run())
        assert _titles(api) == ["ℹ️ Worker ishga tushdi"]
        assert "attendance in @" in api.of("sendRichMessage")[0]["rich_message"]["html"]


class TestRounds:
    def _run(self, env, monkeypatch, api, rounds):
        monkeypatch.setenv("ALERT_CHECK_INTERVAL_SECONDS", "5")
        get_settings.cache_clear()
        script = iter(rounds)

        async def fast_wait(aw_, timeout):  # every check interval elapses at once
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
                api.down = step["down"]
                return step["checks"]

            with (
                patch("workers.alert_worker.collect_checks", side_effect=checks),
                patch("workers.alert_worker.asyncio.wait_for", side_effect=fast_wait),
            ):
                await aw.alert_worker_loop(shutdown, book=_book(api))

        asyncio.run(run())

    def test_sends_fail_then_edits_it_on_recovery(self, env, monkeypatch) -> None:
        api = FakeApi()
        fail = [("disk", True, "Disk to'lib qolyapti", "91%", "Disk yana past")]
        ok = [("disk", False, "Disk to'lib qolyapti", "91%", "Disk yana past")]
        self._run(
            env, monkeypatch, api, [{"down": False, "checks": fail}, {"down": False, "checks": ok}]
        )
        assert _titles(api) == [
            "ℹ️ Worker ishga tushdi",
            "⚠️ Disk to'lib qolyapti",
            "✅ Disk to'lib qolyapti",
        ]
        edit = api.of("editMessageText")[0]
        assert edit["message_id"] == 101  # the alert's own message (100 was the start notice)
        assert "Disk yana past" in edit["rich_message"]["html"]

    def test_alerts_raised_during_an_outage_arrive_later(self, env, monkeypatch) -> None:
        api = FakeApi()
        api.down = True  # the start message is lost too
        cam_down = [
            ("camera_1", True, "Kamera 1: kadr kelmayapti", "uzildi", "Kadrlar yana kelyapti.")
        ]
        cam_up = [
            ("camera_1", False, "Kamera 1: kadr kelmayapti", "uzildi", "Kadrlar yana kelyapti.")
        ]
        self._run(
            env,
            monkeypatch,
            api,
            [
                {"down": True, "checks": cam_down},  # alert raised, network down: kept
                {"down": True, "checks": cam_up},  # recovery raised, still down: kept
                {"down": False, "checks": []},  # network back: delivered once, already resolved
                {"down": False, "checks": []},  # nothing left to resend
            ],
        )
        assert _titles(api) == ["ℹ️ Worker ishga tushdi", "✅ Kamera 1: kadr kelmayapti"]
        assert all(
            "kechikib yetkazildi" in p["rich_message"]["html"] for p in api.of("sendRichMessage")
        )
        state = json.loads((env / "alert-state-in.json").read_text(encoding="utf-8"))
        assert state["camera_1"]["active"] is False
