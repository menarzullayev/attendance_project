"""Alert records shared by the worker (camera/AI/disk checks) and the bot service (watchdog, buttons).

One record per incident, kept in the app_state table so both processes see it:
  tg:alert:<inst>:<id>   the incident (written by the process that raised it)
  tg:ack:<inst>:<id>     who pressed "Qabul qildim" / "1 soat ovozsiz" (written by the bot service)
  tg:last:<inst>:<key>   id of the newest incident for a check key
Each record keeps the message id it got in every admin chat, so a recovery edits those messages
instead of sending a new, unrelated one. Undelivered sends and edits are retried for 24 h.
"""

from __future__ import annotations

import json
import socket
import time
from typing import Any

from loguru import logger

from infrastructure import ai_db
from infrastructure.telegram import TelegramApi, TelegramError, esc, keyboard, rich, tg_time

RETRY_MAX_AGE_S = 24 * 3600
KEEP_DAYS = 31
MUTE_S = 3600


def _k(kind: str, inst: str, ident: str) -> str:
    return f"tg:{kind}:{inst}:{ident}"


def _load(key: str) -> dict[str, Any] | None:
    raw = ai_db.get_app_state(key)
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def _save(key: str, value: dict[str, Any]) -> None:
    ai_db.set_app_state(key, json.dumps(value, ensure_ascii=False))


class AlertBook:
    def __init__(self, api: TelegramApi, chats: list[int], inst: str, owner: str) -> None:
        self.api = api
        self.chats = chats
        self.inst = inst
        self.owner = owner  # "worker" or "bot": each process retries only the incidents it raised
        self.origin = f"attendance {inst} @ {socket.gethostname()}"

    # ── records ──
    def record(self, rid: str) -> dict[str, Any] | None:
        return _load(_k("alert", self.inst, rid))

    def ack(self, rid: str) -> dict[str, Any]:
        return _load(_k("ack", self.inst, rid)) or {}

    def _put(self, rec: dict[str, Any]) -> None:
        _save(_k("alert", self.inst, rec["id"]), rec)

    def records(self, since: float = 0.0) -> list[dict[str, Any]]:
        out = []
        for _, raw in ai_db.list_app_state(_k("alert", self.inst, "")):
            try:
                rec = json.loads(raw)
            except ValueError:
                continue
            if rec.get("since", 0) >= since:
                out.append(rec)
        return sorted(out, key=lambda r: r["since"])

    def is_open(self, key: str) -> bool:
        return bool(ai_db.get_app_state(_k("open", self.inst, key)))

    def muted(self, key: str, now: float | None = None) -> bool:
        rid = ai_db.get_app_state(_k("last", self.inst, key))
        if not rid:
            return False
        return float(self.ack(rid).get("muted_until", 0)) > (now or time.time())

    # ── rendering ──
    def render(self, rec: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
        ack = self.ack(rec["id"])
        resolved = rec.get("resolved_at")
        icon = "ℹ️" if rec["kind"] == "info" else ("✅" if resolved else "⚠️")
        parts = [f"<h3>{icon} {esc(rec['title'])}</h3>"]
        if rec.get("body"):
            parts.append(f"<p>{esc(rec['body'])}</p>")
        if rec["kind"] == "alert":
            parts.append(f"<p><b>Boshlandi:</b> {tg_time(rec['since'], 'dt')}</p>")
        if ack.get("by"):
            who = f'<a href="tg://user?id={int(ack["by_id"])}">{esc(ack["by"])}</a>'
            parts.append(f"<p>👤 <b>Qabul qildi:</b> {who}, {tg_time(ack['at'])}</p>")
        if not resolved and ack.get("muted_until", 0) > time.time():
            parts.append(f"<p>🔕 <b>Ovozsiz:</b> {tg_time(ack['muted_until'])} gacha</p>")
        if resolved:
            mins = max(1, round((resolved - rec["since"]) / 60))
            text = esc(rec.get("resolved_text") or "Tiklandi.")
            parts.append(f"<p>✅ <b>{text}</b> {tg_time(resolved)} (davomiyligi {mins} daqiqa)</p>")
        if rec.get("late"):
            parts.append("<p><i>⏱ Tarmoq uzilgani sabab kechikib yetkazildi.</i></p>")
        parts.append(f"<footer>{esc(self.origin)}</footer>")
        markup = None
        if rec["kind"] == "alert" and not resolved:
            markup = keyboard(
                [
                    ("✋ Qabul qildim", f"ack:{rec['id']}", "primary"),
                    ("🔕 1 soat ovozsiz", f"mute:{rec['id']}", None),
                ]
            )
        return rich("".join(parts)), markup

    # ── delivery ──
    async def _send(self, rec: dict[str, Any], chat: int) -> bool:
        msg, markup = self.render(rec)
        try:
            sent = await self.api.call(
                "sendRichMessage",
                chat_id=chat,
                rich_message=msg,
                reply_markup=markup,
                disable_notification=rec["kind"] == "info",
            )
        except TelegramError as e:
            self.api.log_failure(chat, e)
            if e.retry:
                return False
            rec.setdefault("unreachable", []).append(chat)
            return True
        self.api.reached(chat)
        rec.setdefault("messages", {})[str(chat)] = sent["message_id"]
        return True

    async def _edit(self, rec: dict[str, Any], chat: str, message_id: int) -> bool:
        msg, markup = self.render(rec)
        try:
            await self.api.call(
                "editMessageText",
                chat_id=int(chat),
                message_id=message_id,
                rich_message=msg,
                reply_markup=markup,
            )
        except TelegramError as e:
            if e.not_modified:
                return True
            self.api.log_failure(int(chat), e)
            return not e.retry
        return True

    async def _deliver(self, rec: dict[str, Any], chats: list[int]) -> None:
        rec["pending"] = [c for c in chats if not await self._send(rec, c)]

    async def refresh(self, rid: str) -> None:
        """Re-render an incident in every chat that has it (after a button press or a recovery)."""
        rec = self.record(rid)
        if rec is None:
            return
        rec["dirty"] = [
            c for c, m in rec.get("messages", {}).items() if not await self._edit(rec, c, m)
        ]
        self._put(rec)

    async def open(self, key: str, title: str, body: str = "") -> str | None:
        now = time.time()
        if self.muted(key, now):
            logger.bind(key=key).info("alert muted by an admin, not announced")
            return None
        rec: dict[str, Any] = {
            "id": f"{key}-{int(now)}",
            "key": key,
            "kind": "alert",
            "title": title,
            "body": body,
            "since": now,
            "messages": {},
            "owner": self.owner,
        }
        await self._deliver(rec, self.chats)
        self._put(rec)
        ai_db.set_app_state(_k("open", self.inst, key), rec["id"])
        rid: str = rec["id"]
        ai_db.set_app_state(_k("last", self.inst, key), rid)
        return rid

    async def resolve(self, key: str, text: str) -> None:
        rid = ai_db.get_app_state(_k("open", self.inst, key))
        rec = self.record(rid) if rid else None
        if rec is None or rec.get("resolved_at"):
            return
        rec["resolved_at"], rec["resolved_text"] = time.time(), text
        self._put(rec)
        ai_db.delete_app_state(_k("open", self.inst, key))
        await self.refresh(rec["id"])

    async def info(self, title: str, body: str = "") -> None:
        now = time.time()
        rec: dict[str, Any] = {
            "id": f"info-{int(now * 1000)}",
            "key": "info",
            "kind": "info",
            "title": title,
            "body": body,
            "since": now,
            "messages": {},
            "owner": self.owner,
        }
        await self._deliver(rec, self.chats)
        self._put(rec)

    async def flush(self) -> None:
        """Retry undelivered sends and edits; forget incidents older than KEEP_DAYS."""
        now = time.time()
        for rec in self.records():
            if now - rec["since"] > KEEP_DAYS * 86400 and rec.get("owner", "worker") == self.owner:
                for kind in ("alert", "ack"):
                    ai_db.delete_app_state(_k(kind, self.inst, rec["id"]))
                continue
            if rec.get("owner", "worker") != self.owner or not (
                rec.get("pending") or rec.get("dirty")
            ):
                continue
            if now - rec["since"] > RETRY_MAX_AGE_S:
                logger.bind(alert=rec["id"]).warning(
                    "giving up on an undelivered alert older than 24 h"
                )
                rec["pending"], rec["dirty"] = [], []
                self._put(rec)
                continue
            if rec.get("pending"):
                rec["late"] = True
                await self._deliver(rec, rec["pending"])
            if rec.get("dirty"):
                rec["dirty"] = [
                    c for c in rec["dirty"] if not await self._edit(rec, c, rec["messages"][c])
                ]
            self._put(rec)

    def set_ack(self, rid: str, user: dict[str, Any], mute: bool) -> dict[str, Any]:
        ack = self.ack(rid)
        name = " ".join(x for x in (user.get("first_name"), user.get("last_name")) if x) or str(
            user["id"]
        )
        if not ack.get("by"):
            ack.update(by=name, by_id=user["id"], at=time.time())
        if mute:
            ack["muted_until"] = time.time() + MUTE_S
        _save(_k("ack", self.inst, rid), ack)
        return ack
