"""Telegram bot service for the admins (RPT-6 §11): commands, alert buttons, daily report, worker watchdog.

Run as its own process (systemd unit attendance-bot@<instance>):  python -m workers.telegram_bot
It keeps answering when the worker is down, and says so. Camera/AI/disk alerts stay in the worker;
both share alert records through the app_state table (workers.alert_book). Only the user ids in
TELEGRAM_ADMIN_IDS are served. Messages may carry staff names (decision 11.3), never face images.
Logs go to stderr (journald), not to the worker's app.log, which the deploy health check reads.
"""

from __future__ import annotations

import asyncio
import json
import signal
import sys
import time
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from config.settings import get_settings
from infrastructure import ai_db
from infrastructure.telegram import TASHKENT, TelegramApi, TelegramError, esc, link_keyboard, rich
from workers.alert_book import AlertBook
from workers.alert_worker import admin_ids
from workers.bot_report import (
    DUP_PREFIX,
    daily_report,
    dup_alert,
    photo_problems,
    report_due,
    status_text,
    weekly_due,
    weekly_report,
)

POLL_TIMEOUT_S = 30
TICK_S = 30
COMMANDS = [
    ("holat", "Tizim holati"),
    ("bugun", "Bugungi hisobot (hozircha)"),
    ("help", "Yordam"),
    ("privacy", "Maxfiylik siyosati"),
]
DESCRIPTION = (
    "Sammu Attendance tizimining xizmat boti. Faqat tizim administratorlari uchun: "
    "ogohlantirishlar, tizim holati va kunlik hisobot."
)
SHORT_DESCRIPTION = "Sammu Attendance: ogohlantirishlar va hisobotlar (faqat administratorlar)"
HELP = (
    "<h2>🤖 Sammu Attendance boti</h2>"
    "<p>Ogohlantirishlar avtomatik keladi. Ogohlantirish ostidagi tugmalar:</p>"
    "<ul><li><b>✋ Qabul qildim</b> — boshqa administratorlar kim shug'ullanayotganini ko'radi;</li>"
    "<li><b>🔕 1 soat ovozsiz</b> — shu turdagi yangi ogohlantirish 1 soat yuborilmaydi.</li></ul>"
    "<p>Har kuni {report} da kunlik hisobot keladi.</p>"
    "<h3>Buyruqlar</h3>"
    "<ul><li>/holat — tizim holati</li><li>/bugun — bugungi hisobot (hozircha)</li>"
    "<li>/privacy — maxfiylik siyosati</li><li>/help — shu yordam</li></ul>"
)
# Draft for the owner to approve (decision 11.9); BotFather's privacy-policy field can link to /privacy.
PRIVACY = (
    "<h2>🔒 Maxfiylik siyosati</h2>"
    "<p>Bu bot Sammu Attendance (yuz orqali davomat) tizimining ichki xizmat boti va faqat "
    "tizim administratorlari ro'yxatidagi foydalanuvchilarga javob beradi.</p>"
    "<h3>Bot yuboradigan ma'lumot</h3>"
    "<ul><li>tizim holati va texnik ogohlantirishlar (kamera, server, disk);</li>"
    "<li>davomat sonlari;</li>"
    "<li>shubhali holatlarda xodimlarning ism-familiyasi.</li></ul>"
    "<h3>Yuborilmaydigan ma'lumot</h3>"
    "<p>Yuz rasmlari, kamera kadrlari, biometrik vektorlar va shaxsiy identifikatsiya raqamlari "
    "(JSHSHIR) bot orqali hech qachon yuborilmaydi; ular faqat tizim serverida qoladi.</p>"
    "<h3>Bot saqlaydigan ma'lumot</h3>"
    "<p>Ogohlantirish yozuvlari va ogohlantirishni kim qabul qilgani (Telegram ID va ism) tizim "
    "serverida 31 kun saqlanadi. Boshqa maqsadda ishlatilmaydi va uchinchi shaxslarga berilmaydi.</p>"
    "<p>Savollar bo'yicha tizim administratoriga murojaat qiling.</p>"
)


class Bot:
    def __init__(self, api: TelegramApi, admins: list[int], inst: str) -> None:
        s = get_settings()
        self.api = api
        self.admins = set(admins)
        self.book = AlertBook(api, admins, inst, owner="bot")
        self.unit = s.TELEGRAM_WATCH_UNIT or f"attendance@{inst}"
        self.state_key = f"tg:bot:{inst}"
        self._down_since: float | None = None

    # ── state ──
    def _state(self) -> dict[str, Any]:
        raw = ai_db.get_app_state(self.state_key)
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            return {}

    def _save_state(self, st: dict[str, Any]) -> None:
        ai_db.set_app_state(self.state_key, json.dumps(st))

    # ── output ──
    def links(self, *tabs: tuple[str, str]) -> dict[str, Any] | None:
        """URL buttons into the public review dashboard (RPT-6 14.5), if one is configured."""
        base = get_settings().TELEGRAM_REVIEW_URL.rstrip("/")
        return link_keyboard([(text, f"{base}/#{frag}") for text, frag in tabs]) if base else None

    def report_links(self) -> dict[str, Any] | None:
        return self.links(
            ("⚡ Tezkor belgilash", "tab=quick"),
            ("🔎 Shubhali", "tab=susp"),
            ("🖼 Galereya", "tab=gallery"),
        )

    async def reply(self, chat: int, html: str, markup: dict[str, Any] | None = None) -> bool:
        try:
            await self.api.call(
                "sendRichMessage", chat_id=chat, rich_message=rich(html), reply_markup=markup
            )
        except TelegramError as e:
            self.api.log_failure(chat, e)
            return not e.retry
        return True

    async def setup_profile(self) -> None:
        cmds = [{"command": c, "description": d} for c, d in COMMANDS]
        for method, params in (
            ("setMyCommands", {"commands": cmds, "scope": {"type": "all_private_chats"}}),
            ("setMyDescription", {"description": DESCRIPTION}),
            ("setMyShortDescription", {"short_description": SHORT_DESCRIPTION}),
        ):
            try:
                await self.api.call(method, **params)
            except TelegramError as e:
                logger.bind(method=method).warning(f"bot profile not updated: {e.description}")

    # ── unit status ──
    async def unit_state(self) -> dict[str, str]:
        props = ("ActiveState", "SubState", "NRestarts", "ActiveEnterTimestampMonotonic")
        try:
            proc = await asyncio.create_subprocess_exec(
                "systemctl",
                "--user",
                "show",
                self.unit,
                *(f"-p{p}" for p in props),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
        except (OSError, TimeoutError):
            return {}
        return dict(line.split("=", 1) for line in out.decode().splitlines() if "=" in line)

    # ── updates ──
    async def handle(self, upd: dict[str, Any]) -> None:
        if "message" in upd:
            await self.on_message(upd["message"])
        elif "callback_query" in upd:
            await self.on_callback(upd["callback_query"])
        elif "my_chat_member" in upd:
            m = upd["my_chat_member"]
            status = m.get("new_chat_member", {}).get("status")
            uid = m.get("from", {}).get("id")
            if uid in self.admins:
                if status == "member":
                    self.api.reached(uid)
                logger.bind(chat_id=uid, status=status).info("admin changed the bot chat status")

    async def on_message(self, msg: dict[str, Any]) -> None:
        chat, user = msg.get("chat", {}), msg.get("from", {})
        text = (msg.get("text") or "").strip()
        if chat.get("type") != "private" or not text.startswith("/"):
            return
        cmd = text.split()[0][1:].split("@")[0].lower()
        if user.get("id") not in self.admins:
            if cmd == "start":
                await self.reply(
                    chat["id"],
                    "<p>Bu bot faqat Sammu Attendance tizimi administratorlari uchun.</p>",
                )
            logger.bind(user_id=user.get("id"), cmd=cmd).info("command from a non-admin ignored")
            return
        if cmd in ("start", "help"):
            await self.reply(
                chat["id"], HELP.format(report=esc(get_settings().TELEGRAM_REPORT_TIME))
            )
        elif cmd == "holat":
            await self.reply(chat["id"], status_text(self.book, self.unit, await self.unit_state()))
        elif cmd == "bugun":
            today = datetime.now(TASHKENT).date()
            await self.reply(
                chat["id"], daily_report(today, self.book, final=False), self.report_links()
            )
        elif cmd == "privacy":
            await self.reply(chat["id"], PRIVACY)
        else:
            await self.reply(chat["id"], "<p>Noma'lum buyruq. /help</p>")

    async def on_callback(self, cq: dict[str, Any]) -> None:
        user = cq.get("from", {})
        action, _, rid = (cq.get("data") or "").partition(":")
        note = "Faqat administratorlar uchun."
        if user.get("id") in self.admins and action in ("ack", "mute") and self.book.record(rid):
            self.book.set_ack(rid, user, mute=action == "mute")
            await self.book.refresh(rid)
            note = "1 soatga ovozsiz qilindi." if action == "mute" else "Qabul qilindi."
            logger.bind(alert=rid, action=action, user_id=user.get("id")).info(
                "alert button pressed"
            )
        try:
            await self.api.call("answerCallbackQuery", callback_query_id=cq["id"], text=note)
        except TelegramError as e:
            logger.bind(method="answerCallbackQuery").warning(
                f"callback not answered: {e.description}"
            )

    async def poll(self, shutdown: asyncio.Event) -> None:
        while not shutdown.is_set():
            st = self._state()
            try:
                updates = await self.api.call(
                    "getUpdates",
                    offset=st.get("offset"),
                    timeout=POLL_TIMEOUT_S,
                    allowed_updates=["message", "callback_query", "my_chat_member"],
                )
            except TelegramError as e:
                # 409: another getUpdates consumer or a webhook holds the bot
                logger.bind(status=e.status).warning(f"getUpdates failed: {e.description}")
                await _sleep(shutdown, 30 if e.status == 409 else 5)
                continue
            except Exception:
                logger.exception("getUpdates loop error")
                await _sleep(shutdown, 5)
                continue
            for upd in updates or []:
                try:
                    await self.handle(upd)
                except Exception:
                    logger.exception("update handling failed")
                st["offset"] = upd["update_id"] + 1
                self._save_state(st)

    # ── periodic: daily report, watchdog, retries ──
    async def tick(self) -> None:
        s = get_settings()
        st = self._state()
        day = report_due(datetime.now(UTC), s.TELEGRAM_REPORT_TIME, st.get("report_day"))
        if day is not None:
            html = daily_report(day, self.book, final=True)
            done = (
                set(st.get("report_chats", []))
                if st.get("report_for") == day.isoformat()
                else set()
            )
            for chat in sorted(self.admins - done):
                if await self.reply(chat, html, self.report_links()):
                    done.add(chat)
            st.update(report_for=day.isoformat(), report_chats=sorted(done))
            if done >= self.admins:
                st["report_day"] = day.isoformat()
                logger.bind(day=day.isoformat()).info("daily report sent")
            self._save_state(st)

        last = weekly_due(
            datetime.now(UTC), s.TELEGRAM_WEEKLY_DAY, s.TELEGRAM_WEEKLY_TIME, st.get("weekly_sent")
        )
        if last is not None:
            html = weekly_report(last, self.book)
            iso = datetime.now(TASHKENT).isocalendar()
            week = f"{iso.year}-W{iso.week:02d}"
            done = set(st.get("weekly_chats", [])) if st.get("weekly_for") == week else set()
            for chat in sorted(self.admins - done):
                if await self.reply(chat, html, self.report_links()):
                    done.add(chat)
            st.update(weekly_for=week, weekly_chats=sorted(done))
            if done >= self.admins:
                st["weekly_sent"] = week
                logger.bind(week=week).info("weekly report sent")
            self._save_state(st)

        await self.notify_duplicates()

        state = (await self.unit_state()).get("ActiveState")
        now = time.time()
        if state and state != "active":
            self._down_since = self._down_since or now
            if now - self._down_since >= s.TELEGRAM_WATCH_GRACE_SECONDS and not self.book.is_open(
                "worker_down"
            ):
                await self.book.open(
                    "worker_down", f"Worker ishlamayapti ({self.unit})", f"Holat: {state}"
                )
        elif state == "active":
            self._down_since = None
            await self.book.resolve("worker_down", "Worker yana ishlayapti.")
        await self.book.flush()

    async def notify_duplicates(self) -> None:
        """One alert per new duplicate-photo record from enrolment (RPT-6 14.1, 14.5)."""
        dups, _ = photo_problems()
        for rec in dups:
            if rec.get("notified"):
                continue
            markup = self.links(("👤 Shaxs sahifasi", f"person={rec['user_id']}"))
            sent = [await self.reply(chat, dup_alert(rec), markup) for chat in sorted(self.admins)]
            if all(sent):
                ai_db.set_app_state(
                    f"{DUP_PREFIX}{rec['user_id']}",
                    json.dumps(
                        {**{k: v for k, v in rec.items() if k != "user_id"}, "notified": True}
                    ),
                )
                logger.bind(user_id=rec["user_id"]).info("duplicate photo reported")

    async def run(self, shutdown: asyncio.Event) -> None:
        await self.setup_profile()
        poller = asyncio.create_task(self.poll(shutdown), name="tg-poll")
        try:
            while not shutdown.is_set():
                try:
                    await self.tick()
                except Exception:
                    logger.exception("bot tick failed")
                await _sleep(shutdown, TICK_S)
        finally:
            poller.cancel()


async def _sleep(shutdown: asyncio.Event, seconds: float) -> None:
    try:
        await asyncio.wait_for(shutdown.wait(), timeout=seconds)
    except TimeoutError:
        pass


async def _main() -> int:
    s = get_settings()
    logger.remove()
    logger.add(sys.stderr, level=s.LOG_LEVEL)
    token, admins = s.TELEGRAM_BOT_TOKEN.get_secret_value(), admin_ids(s.TELEGRAM_ADMIN_IDS)
    if not token or not admins:
        logger.error("telegram bot disabled: TELEGRAM_BOT_TOKEN or TELEGRAM_ADMIN_IDS missing")
        return 2
    shutdown = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, shutdown.set)
    api = TelegramApi(token)
    try:
        me = await api.call("getMe")
        logger.bind(
            bot=me.get("username"), admins=len(admins), unit=f"attendance@{s.INSTANCE_NAME}"
        ).info("telegram bot started")
        await Bot(api, admins, s.INSTANCE_NAME).run(shutdown)
    finally:
        await api.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(_main()))
