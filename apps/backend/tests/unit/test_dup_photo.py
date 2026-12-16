"""Unit tests: duplicate enrolment photos (RPT-6 14.1) and the bot's phase-2 features (14.5)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime

from config.settings import get_settings
from infrastructure import ai_db
from tests.unit.tg_fakes import FakeApi
from workers import bot_report, enrollment_worker, telegram_bot


def _matches(*pairs):
    return [{"user_id": u, "full_name": f"User {u}", "similarity": s} for u, s in pairs]


def test_duplicate_photo_is_flagged_kept_quiet_and_cleared(tgdb, monkeypatch) -> None:
    monkeypatch.setattr(enrollment_worker, "get_user_embedding", lambda uid: b"\x00" * 2048)
    monkeypatch.setattr(
        enrollment_worker, "search_face", lambda e, threshold, top_k: _matches((7, 1.0), (8, 0.97))
    )
    others = enrollment_worker.check_duplicate_photo(7)
    assert [o["user_id"] for o in others] == [8]  # never the person themself
    rec = json.loads(ai_db.get_app_state("photo_dup:7"))
    assert rec["notified"] is False and rec["others"][0]["sim"] == 0.97
    ai_db.set_app_state("photo_dup:7", json.dumps({**rec, "notified": True}))
    enrollment_worker.check_duplicate_photo(7)  # same people again: stays reported
    assert json.loads(ai_db.get_app_state("photo_dup:7"))["notified"] is True
    monkeypatch.setattr(
        enrollment_worker, "search_face", lambda e, threshold, top_k: _matches((7, 1.0))
    )
    assert enrollment_worker.check_duplicate_photo(7) == []
    assert ai_db.get_app_state("photo_dup:7") is None


def _bot(api, monkeypatch, url=""):
    monkeypatch.setenv("TELEGRAM_REVIEW_URL", url)
    get_settings.cache_clear()
    bot = telegram_bot.Bot(api, [1], "in")

    async def fake_state():
        return {"ActiveState": "active"}

    monkeypatch.setattr(bot, "unit_state", fake_state)
    return bot


def test_duplicate_alert_sent_once_with_person_link(tgdb, monkeypatch) -> None:
    api = FakeApi()
    bot = _bot(api, monkeypatch, url="https://review.example/")
    ai_db.set_app_state(
        "photo_dup:7",
        json.dumps(
            {"others": [{"user_id": 8, "name": "B", "sim": 0.97}], "at": 1, "notified": False}
        ),
    )
    asyncio.run(bot.notify_duplicates())
    asyncio.run(bot.notify_duplicates())
    sends = api.of("sendRichMessage")
    assert len(sends) == 1 and "Takroriy rasm" in sends[0]["rich_message"]["html"]
    assert (
        sends[0]["reply_markup"]["inline_keyboard"][0][0]["url"]
        == "https://review.example/#person=7"
    )
    assert json.loads(ai_db.get_app_state("photo_dup:7"))["notified"] is True


def test_report_buttons_only_with_review_url(tgdb, monkeypatch) -> None:
    assert _bot(FakeApi(), monkeypatch).report_links() is None
    links = _bot(FakeApi(), monkeypatch, url="https://review.example").report_links()
    assert [b["url"] for b in links["inline_keyboard"][0]] == [
        "https://review.example/#tab=quick",
        "https://review.example/#tab=susp",
        "https://review.example/#tab=gallery",
    ]


def test_weekly_due_once_per_week() -> None:
    mon_9 = datetime(2026, 12, 21, 4, 0, tzinfo=UTC)  # Monday 09:00 Tashkent
    assert bot_report.weekly_due(mon_9, 1, "09:00", None) == date(2026, 12, 20)
    assert bot_report.weekly_due(mon_9, 1, "09:00", "2026-W52") is None
    assert (
        bot_report.weekly_due(datetime(2026, 12, 21, 3, 59, tzinfo=UTC), 1, "09:00", None) is None
    )
    assert bot_report.weekly_due(datetime(2026, 12, 22, 4, 0, tzinfo=UTC), 1, "09:00", None) is None


def test_weekly_report_and_daily_photo_section(tgdb) -> None:
    from workers.alert_book import AlertBook

    ai_db.set_app_state("photo_dup:7", json.dumps({"others": [], "at": 1, "notified": True}))
    book = AlertBook(FakeApi(), [1], "in", owner="bot")
    html = bot_report.weekly_report(date(2026, 12, 20), book)
    assert (
        "Haftalik hisobot — 14 dekabr – 20 dekabr" in html and html.count("<tr>") == 9
    )  # header + 7 days + total
    assert "rasm muammolari: <b>1</b>" in html
    assert "Rasm muammolari: 1" in bot_report.daily_report(date(2026, 12, 20), book, final=True)


def test_failing_duplicate_check_never_fails_the_enrolment(monkeypatch) -> None:
    from unittest.mock import AsyncMock

    import cv2
    import numpy as np

    def boom(uid):
        raise RuntimeError("db gone")

    ok, enc = cv2.imencode(".jpg", np.full((120, 120, 3), 128, np.uint8))
    client = AsyncMock()
    client.download_photo.return_value = bytes(enc)
    monkeypatch.setattr(enrollment_worker, "is_sammu_placeholder_photo", lambda *a, **k: False)
    monkeypatch.setattr(
        enrollment_worker, "generate_embedding_for_user", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(enrollment_worker, "cache_reference_photo", lambda *a: True)
    monkeypatch.setattr(enrollment_worker, "check_duplicate_photo", boom)
    assert asyncio.run(enrollment_worker._enroll_user_photo(client, 42, "http://x/p.jpg")) is True


def test_gate_shadow_counts_and_daily_section(tgdb, monkeypatch) -> None:
    from types import SimpleNamespace

    from workers import ai_worker

    monkeypatch.setattr(ai_worker, "_gate_flushed", -1e9)
    for k in ai_worker._gate_hist:
        ai_worker._gate_hist[k][:] = [0] * ai_worker.GATE_BUCKETS
    tracks = [
        SimpleNamespace(det_max=s, recognized=r)
        for s, r in ((0.42, False), (0.55, False), (0.81, True), (1.0, True))
    ]
    ai_worker._gate_shadow(tracks)
    day = datetime.now(UTC).astimezone(ai_worker._TASHKENT_TZ).date()
    saved = json.loads(ai_db.get_app_state(f"track_gate:{day.isoformat()}"))
    assert sum(saved["empty"]) == 2 and saved["empty"][8] == 1 and saved["empty"][11] == 1
    assert (
        saved["recognized"][16] == 1 and saved["recognized"][19] == 1
    )  # 1.0 lands in the top bucket
    assert sum(ai_worker._gate_hist["empty"]) == 0  # flushed counters restart from zero
    html = bot_report.gate_section(day)
    # cut 0.5 avoids the 0.42 empty track; 0.6 also the 0.55 one
    assert '<td>0.5</td><td align="right">0</td><td align="right">1</td>' in html
    assert '<td>0.6</td><td align="right">0</td><td align="right">2</td>' in html


def test_review_metrics_carry_det_max() -> None:
    from types import SimpleNamespace

    from workers.ai_worker import _review_metrics

    t = SimpleNamespace(
        best_bbox=(1, 2, 60, 70),
        best_frontality=0.9,
        best_det_score=0.8,
        best_sim=0.7,
        best_margin=0.2,
        hits=5,
        last_update_ts=2.0,
        first_seen_ts=1.0,
        recognized_frames=4,
        sim_min=0.6,
        sim_max=0.7,
        sim_sum=2.6,
        best_faces_in_frame=1,
        best_frame_brightness=100.0,
        snapshot_url=None,
        votes={},
        user_id=1,
        first_user_id=1,
        det_max=0.8312,
    )
    assert _review_metrics(t, "e1")["det_max"] == 0.8312
