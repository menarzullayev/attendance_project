"""Alert worker: Telegram messages to the admins when the worker degrades (0001.A9, 0002.B7).

Checks every ALERT_CHECK_INTERVAL_SECONDS: camera stream lost, inference failing,
disk almost full, outbox growing (off by default). A failure is announced once when
it starts and once when it recovers; a new failure of the same kind inside
ALERT_COOLDOWN_SECONDS of the last one is not announced again (flapping). A worker
start is announced too, at most once per cooldown, with the number of starts folded
into it, so a crash loop shows up without flooding the chat.

State lives in a JSON file next to the database so restarts keep the cooldowns.
Sending is best effort: a failed send is logged and never breaks the worker.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
import time
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from loguru import logger

from config.settings import get_settings
from infrastructure import health
from infrastructure.ai_db import count_outbox_pending

_TASHKENT = timezone(timedelta(hours=5))  # no DST in Uzbekistan
_TELEGRAM_API = "https://api.telegram.org"
# A message that could not be delivered (no network, Telegram 5xx/429) is retried on every
# check for this long; outages are exactly when alerts fire (2026-12-08 02:29: camera and
# recovery alerts were both lost while the server's network was down).
PENDING_MAX_AGE_S = 24 * 3600
PENDING_MAX = 50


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

    def pending(self) -> list[dict[str, Any]]:
        return list(self.data.get("_pending", []))

    def set_pending(self, items: list[dict[str, Any]]) -> None:
        if items or self.data.get("_pending"):
            self.data["_pending"] = items[-PENDING_MAX:]
            self._save()

    def started(self, now: float) -> int | None:
        """Count a worker start; return the number of starts to announce, or None inside the cooldown."""
        st = self.data.setdefault("worker_start", {"last_sent": 0.0, "count": 0})
        st["count"] += 1
        n = None
        if now - st["last_sent"] >= self.cooldown_s:
            n, st["count"], st["last_sent"] = st["count"], 0, now
        self._save()
        return n


class TelegramSender:
    def __init__(
        self, token: str, chat_ids: list[int], client: httpx.AsyncClient | None = None
    ) -> None:
        self._url = f"{_TELEGRAM_API}/bot{token}/sendMessage"
        self.chat_ids = chat_ids
        self._client = client

    async def send(self, text: str, chat_ids: list[int] | None = None) -> list[int]:
        """Send to the admins (all by default). Never raises.

        Returns the chat ids worth retrying: network errors, Telegram 5xx and 429.
        A 400/403 (the admin never pressed /start, or blocked the bot) is final.
        """
        retry: list[int] = []
        client = self._client or httpx.AsyncClient(timeout=10.0)
        try:
            for chat_id in self.chat_ids if chat_ids is None else chat_ids:
                try:
                    r = await client.post(
                        self._url,
                        json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
                    )
                    if r.status_code == 200:
                        continue
                    if r.status_code == 429 or r.status_code >= 500:
                        retry.append(chat_id)
                    # 403 / 400 "chat not found": the admin has not pressed /start yet
                    try:
                        desc = r.json().get("description", "")
                    except ValueError:  # a proxy's HTML error page
                        desc = r.text[:100]
                    logger.bind(chat_id=chat_id, status=r.status_code).warning(
                        f"telegram send refused: {desc}"
                    )
                except httpx.HTTPError as exc:  # never log the URL: it holds the token
                    retry.append(chat_id)
                    logger.bind(chat_id=chat_id).warning(
                        f"telegram send failed: {type(exc).__name__}"
                    )
        finally:
            if self._client is None:
                await client.aclose()
        return retry


def _cameras() -> list[int]:
    s = get_settings()
    ids = [s.CAMERA_ID]
    if s.CAMERA_2_ENABLED and s.CAMERA_2_SOURCE:
        ids.append(s.CAMERA_2_ID)
    return ids


def collect_checks(started_at: float, now: float) -> list[tuple[str, bool, str, str]]:
    """(key, failing, fail text, recovery text) for every enabled check."""
    s = get_settings()
    checks: list[tuple[str, bool, str, str]] = []
    for cam in _cameras():
        seen = health.last_frame.get(cam, started_at)
        idle = now - seen
        checks.append(
            (
                f"camera_{cam}",
                idle > s.ALERT_CAMERA_STALE_SECONDS,
                f"Kamera {cam}: {int(idle // 60)} daqiqadan beri kadr kelmayapti (stream uzilgan).",
                f"Kamera {cam}: kadrlar yana kelyapti.",
            )
        )
    n = health.inference_failures_in_row
    checks.append(
        (
            "inference",
            n >= s.ALERT_INFERENCE_ERRORS,
            f"AI/GPU: ketma-ket {n} ta kadr qayta ishlanmadi. Oxirgi xato: {health.last_inference_error}",
            "AI/GPU: kadrlar yana qayta ishlanyapti.",
        )
    )
    home = Path(s.DB_PATH).parent
    du = shutil.disk_usage(home)
    pct = 100.0 * du.used / du.total
    checks.append(
        (
            "disk",
            pct > s.ALERT_DISK_PERCENT,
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
                f"Outbox: sammu.uz ga {pending} ta tashrif yuborilmay turibdi (chegara {s.ALERT_OUTBOX_THRESHOLD}).",
                f"Outbox: navbat kamaydi ({pending}).",
            )
        )
    return checks


def _header() -> str:
    s = get_settings()
    stamp = datetime.now(UTC).astimezone(_TASHKENT).strftime("%Y-%m-%d %H:%M")
    return f"[attendance {s.INSTANCE_NAME} @ {socket.gethostname()}] {stamp}\n"


async def alert_worker_loop(shutdown: asyncio.Event, sender: TelegramSender | None = None) -> None:
    s = get_settings()
    token = s.TELEGRAM_BOT_TOKEN.get_secret_value()
    ids = admin_ids(s.TELEGRAM_ADMIN_IDS)
    if sender is None:
        if not token or not ids:
            logger.info("telegram alerts disabled (no token or admin ids)")
            return
        sender = TelegramSender(token, ids)
    state = AlertState(
        Path(s.DB_PATH).parent / f"alert-state-{s.INSTANCE_NAME}.json", s.ALERT_COOLDOWN_SECONDS
    )
    started_at = time.monotonic()
    logger.bind(admins=len(sender.chat_ids)).info("telegram alerts enabled")

    async def notify(text: str) -> None:
        retry = await sender.send(text)
        if retry:
            state.set_pending(
                [*state.pending(), {"text": text, "chats": retry, "created": time.time()}]
            )

    async def flush_pending() -> None:
        items, keep = state.pending(), []
        for item in items:
            if time.time() - item["created"] > PENDING_MAX_AGE_S:
                logger.warning("dropping an undelivered alert older than 24 h")
                continue
            left = await sender.send("⏱ Kechikkan xabar\n" + item["text"], item["chats"])
            if left:
                keep.append({**item, "chats": left})
        if items:
            state.set_pending(keep)

    starts = state.started(time.time())
    if starts is not None:
        extra = f" (oxirgi xabardan beri {starts} marta)" if starts > 1 else ""
        await notify(_header() + f"Worker ishga tushdi{extra}.")

    while not shutdown.is_set():
        try:
            await asyncio.wait_for(shutdown.wait(), timeout=s.ALERT_CHECK_INTERVAL_SECONDS)
            break
        except TimeoutError:
            pass
        try:
            await flush_pending()
            now_m, now_t = time.monotonic(), time.time()
            for key, failing, fail_text, ok_text in collect_checks(started_at, now_m):
                verdict = state.update(key, failing, now_t)
                if verdict == "fail":
                    await notify(_header() + "⚠️ " + fail_text)
                elif verdict == "ok":
                    await notify(_header() + "✅ " + ok_text)
        except Exception:
            logger.exception("alert check failed")
