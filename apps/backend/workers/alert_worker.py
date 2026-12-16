"""Alert worker: Telegram messages to the admins when the worker degrades (0001.A9, 0002.B7).

Checks every ALERT_CHECK_INTERVAL_SECONDS: camera stream lost, inference failing,
disk almost full, outbox growing (off by default). A failure is announced once when
it starts and once when it recovers; a new failure of the same kind inside
ALERT_COOLDOWN_SECONDS of the last one is not announced again (flapping). A worker
start is announced too, at most once per cooldown, with the number of starts folded
into it, so a crash loop shows up without flooding the chat.

State lives in a JSON file next to the database so restarts keep the cooldowns.
Messages are rich alerts with buttons (workers.alert_book): a recovery edits the alert it
resolves, and an admin can acknowledge or mute it from the bot service. Sending is best
effort: a failed send is retried for 24 h and never breaks the worker.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from pathlib import Path
from typing import Any

from loguru import logger

from config.settings import get_settings
from infrastructure import health
from infrastructure.ai_db import count_outbox_pending
from infrastructure.telegram import TelegramApi
from workers.alert_book import AlertBook


def admin_ids(raw: str) -> list[int]:
    return [int(x) for x in raw.replace(" ", "").split(",") if x]


class AlertState:
    """Per-key alert state persisted as JSON: {"key": {"active": bool, "last_sent": epoch, ...}}."""

    def __init__(self, path: Path, cooldown_s: float) -> None:
        self.path = path
        self.cooldown_s = cooldown_s
        try:
            self.data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(self.data), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:  # pragma: no cover
            logger.exception("cannot save alert state", path=str(self.path))  # pragma: no cover

    def update(self, key: str, failing: bool, now: float) -> str | None:
        """Return "fail", "ok" or None (nothing to send) for this observation."""
        st = self.data.setdefault(key, {"active": False, "announced": False, "last_sent": 0.0})
        if failing == st["active"]:
            return None
        st["active"] = failing
        if failing:
            # flapping: a new failure inside the cooldown is tracked but not announced
            st["announced"] = now - st["last_sent"] >= self.cooldown_s
            if st["announced"]:
                st["last_sent"] = now
            result = "fail" if st["announced"] else None
        else:
            result = "ok" if st["announced"] else None
            st["announced"] = False
        self._save()
        return result

    def started(self, now: float) -> int | None:
        """Count a worker start; return the number of starts to announce, or None inside the cooldown."""
        st = self.data.setdefault("worker_start", {"last_sent": 0.0, "count": 0})
        st["count"] += 1
        n = None
        if now - st["last_sent"] >= self.cooldown_s:
            n, st["count"], st["last_sent"] = st["count"], 0, now
        self._save()
        return n


def _cameras() -> list[int]:
    s = get_settings()
    ids = [s.CAMERA_ID]
    if s.CAMERA_2_ENABLED and s.CAMERA_2_SOURCE:
        ids.append(s.CAMERA_2_ID)
    return ids


Check = tuple[str, bool, str, str, str]  # key, failing, title, detail, recovery text


def collect_checks(started_at: float, now: float) -> list[Check]:
    """(key, failing, title, detail, recovery text) for every enabled check."""
    s = get_settings()
    checks: list[Check] = []
    for cam in _cameras():
        seen = health.last_frame.get(cam, started_at)
        idle = now - seen
        checks.append(
            (
                f"camera_{cam}",
                idle > s.ALERT_CAMERA_STALE_SECONDS,
                f"Kamera {cam}: kadr kelmayapti",
                f"{int(idle // 60)} daqiqadan beri kadr kelmayapti (stream uzilgan).",
                "Kadrlar yana kelyapti.",
            )
        )
    n = health.inference_failures_in_row
    checks.append(
        (
            "inference",
            n >= s.ALERT_INFERENCE_ERRORS,
            "AI/GPU: kadrlar qayta ishlanmayapti",
            f"Ketma-ket {n} ta kadr qayta ishlanmadi. Oxirgi xato: {health.last_inference_error}",
            "Kadrlar yana qayta ishlanyapti.",
        )
    )
    home = Path(s.DB_PATH).parent
    du = shutil.disk_usage(home)
    pct = 100.0 * du.used / du.total
    checks.append(
        (
            "disk",
            pct > s.ALERT_DISK_PERCENT,
            "Disk to'lib qolyapti",
            f"Disk {pct:.1f}% to'lgan ({du.free // 2**30} GB bo'sh), chegara {s.ALERT_DISK_PERCENT:.0f}%.",
            f"Disk yana chegaradan past: {pct:.1f}%.",
        )
    )
    if s.ALERT_OUTBOX_ENABLED:
        pending = count_outbox_pending()
        checks.append(
            (
                "outbox",
                pending > s.ALERT_OUTBOX_THRESHOLD,
                "sammu.uz ga yuborish navbati o'syapti",
                f"{pending} ta tashrif yuborilmay turibdi (chegara {s.ALERT_OUTBOX_THRESHOLD}).",
                f"Navbat kamaydi ({pending}).",
            )
        )
    return checks


async def alert_worker_loop(shutdown: asyncio.Event, book: AlertBook | None = None) -> None:
    s = get_settings()
    if book is None:
        token = s.TELEGRAM_BOT_TOKEN.get_secret_value()
        ids = admin_ids(s.TELEGRAM_ADMIN_IDS)
        if not token or not ids:
            logger.info("telegram alerts disabled (no token or admin ids)")
            return
        book = AlertBook(TelegramApi(token), ids, s.INSTANCE_NAME, owner="worker")
    state = AlertState(
        Path(s.DB_PATH).parent / f"alert-state-{s.INSTANCE_NAME}.json", s.ALERT_COOLDOWN_SECONDS
    )
    started_at = time.monotonic()
    logger.bind(admins=len(book.chats)).info("telegram alerts enabled")

    starts = state.started(time.time())
    if starts is not None:
        extra = f" (oxirgi xabardan beri {starts} marta)" if starts > 1 else ""
        await book.info(f"Worker ishga tushdi{extra}")

    while not shutdown.is_set():
        try:
            await asyncio.wait_for(shutdown.wait(), timeout=s.ALERT_CHECK_INTERVAL_SECONDS)
            break
        except TimeoutError:
            pass
        try:
            await book.flush()
            now_m, now_t = time.monotonic(), time.time()
            for key, failing, title, detail, ok_text in collect_checks(started_at, now_m):
                verdict = state.update(key, failing, now_t)
                if verdict == "fail":
                    await book.open(key, title, detail)
                elif verdict == "ok":
                    await book.resolve(key, ok_text)
        except Exception:
            logger.exception("alert check failed")
