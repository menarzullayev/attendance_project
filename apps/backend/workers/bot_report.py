"""Daily report and /holat text for the Telegram bot (rich HTML, RPT-6 §11: names allowed, never faces)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from config.settings import get_settings
from infrastructure import ai_db
from infrastructure.telegram import TASHKENT, esc, tg_time
from workers.alert_book import AlertBook

ROLE_NAMES = {"teacher": "O'qituvchilar", "student": "Talabalar", "staff": "Xodimlar"}
MONTHS = [
    "yanvar",
    "fevral",
    "mart",
    "aprel",
    "may",
    "iyun",
    "iyul",
    "avgust",
    "sentabr",
    "oktabr",
    "noyabr",
    "dekabr",
]
LIST_MAX = 15


def day_window(day: date) -> tuple[str, str, float]:
    """[start, end) of a Tashkent day as recognition_events ISO strings, plus the start epoch."""
    start = datetime.combine(day, time(0), TASHKENT).astimezone(UTC)
    end = start + timedelta(days=1)
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return start.strftime(fmt), end.strftime(fmt), start.timestamp()


def _epoch(iso: str | None) -> float | None:
    if not iso:
        return None
    return (
        datetime.strptime(iso.replace(" ", "T")[:19], "%Y-%m-%dT%H:%M:%S")
        .replace(tzinfo=UTC)
        .timestamp()
    )


def _row(label: str, value: str) -> str:
    return f'<tr><td>{esc(label)}</td><td align="right">{value}</td></tr>'


def _names_list(items: list[str]) -> str:
    shown = "".join(f"<li>{i}</li>" for i in items[:LIST_MAX])
    more = f"<li>… yana {len(items) - LIST_MAX} ta</li>" if len(items) > LIST_MAX else ""
    return f"<ul>{shown}{more}</ul>"


def accuracy_section() -> str:
    """'Likely wrong person' cases from the nightly job and the unreviewed queue, with names."""
    review_dir = get_settings().REVIEW_DATA_DIR
    db = Path(review_dir) / "analysis.db" if review_dir else None
    if db is None or not db.is_file():
        return ""
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10) as c:
        meta = c.execute("SELECT value FROM meta WHERE key = 'report'").fetchone()
        last_day = c.execute("SELECT MAX(day) FROM frames").fetchone()[0]
        wrong = c.execute(
            "SELECT detail FROM suspicious WHERE kind = 'likely_wrong_person' AND day = ?",
            (last_day,),
        ).fetchall()
        queue = c.execute(
            "SELECT DISTINCT event_id FROM suspicious WHERE kind IN ('likely_wrong_person', 'low_margin')"
            " AND event_id IS NOT NULL"
        ).fetchall()
    generated = json.loads(meta[0]).get("generated_at", "") if meta else ""
    details = [json.loads(r[0]) for r in wrong]
    names = ai_db.user_names(
        sorted({int(d[k]) for d in details for k in ("user_id", "offline_uid") if d.get(k)})
    )
    items = [
        f"{esc(names.get(int(d['user_id']), d['user_id']))} → ehtimol {esc(names.get(int(d['offline_uid']), d['offline_uid']))}"
        for d in details
        if d.get("user_id") and d.get("offline_uid")
    ]
    unreviewed = len({str(r[0]) for r in queue} - ai_db.reviewed_event_ids())
    out = [f"<h3>🎯 Aniqlik (kechki tahlil, {esc(last_day or '—')})</h3>"]
    out.append(f"<p>Ehtimol boshqa odam: <b>{len(items)}</b></p>")
    if items:
        out.append(_names_list(items))
    out.append(f"<p>Tekshirilmagan shubhali holatlar: <b>{unreviewed}</b> (review dashboard)</p>")
    if generated:
        out.append(f"<p><i>Tahlil vaqti: {esc(generated)} UTC</i></p>")
    return "".join(out)


def daily_report(day: date, book: AlertBook, final: bool) -> str:
    start, end, start_epoch = day_window(day)
    s = ai_db.events_summary(start, end)
    head = "📊 Kunlik hisobot" if final else "📊 Bugun hozircha"
    out = [f"<h2>{head} — {day.day} {MONTHS[day.month - 1]}</h2>"]
    rows = [
        _row("Yozuvlar (tashriflar)", f"<b>{s['visits']}</b>"),
        _row("Turli odamlar", f"<b>{s['people']}</b>"),
    ]
    rows += [_row(ROLE_NAMES.get(role, role), str(n)) for role, n in s["roles"].items()]
    first, last = _epoch(s["first"]), _epoch(s["last"])
    if first and last:
        rows.append(_row("Birinchi / oxirgi", f"{tg_time(first)} / {tg_time(last)}"))
    pending = ai_db.count_outbox_pending()
    rows.append(_row("sammu.uz ga yuborilmagan", str(pending) if pending >= 0 else "—"))
    out.append(f"<table bordered striped compact>{''.join(rows)}</table>")

    incidents = [
        r
        for r in book.records(since=start_epoch)
        if r["kind"] == "alert" and r["since"] < start_epoch + 86400
    ]
    out.append(f"<h3>⚠️ Uzilishlar va ogohlantirishlar: {len(incidents)}</h3>")
    if incidents:
        items = []
        for r in incidents:
            end_s = r.get("resolved_at")
            span = (
                f"{tg_time(r['since'])}–{tg_time(end_s)}"
                if end_s
                else f"{tg_time(r['since'])}–hozir"
            )
            items.append(f"{esc(r['title'])} ({span})")
        out.append(_names_list(items))

    overrides = ai_db.vote_overrides(start, end)
    out.append(f"<h3>🗳 Ovoz berish eski usuldan farq qildi: {len(overrides)}</h3>")
    if overrides:
        out.append(
            _names_list(
                [
                    f"{tg_time(_epoch(o['seen_at']) or 0)} {esc(o['first'] or '—')} → <b>{esc(o['winner'])}</b>"
                    f" ({o['votes']} ovoz)"
                    for o in overrides
                ]
            )
        )
    out.append(accuracy_section())
    return "".join(out)


def status_text(book: AlertBook, unit: str, unit_state: dict[str, str]) -> str:
    s = get_settings()
    out = ["<h2>🩺 Tizim holati</h2>"]
    active = unit_state.get("ActiveState", "?")
    since = _epoch_from_systemd(unit_state.get("ActiveEnterTimestampMonotonic", ""))
    ok = "🟢" if active == "active" else "🔴"
    rows = [
        _row("Worker", f"{ok} {esc(active)}" + (f", {tg_time(since, 'dt')} dan" if since else ""))
    ]
    rows.append(_row("Qayta ishga tushishlar", esc(unit_state.get("NRestarts", "?"))))
    last = _epoch(ai_db.last_event_at())
    rows.append(_row("Oxirgi yozuv", tg_time(last, "dt") if last else "—"))
    du = shutil.disk_usage(Path(s.DB_PATH).parent)
    rows.append(_row("Disk", f"{100 * du.used / du.total:.1f}% ({du.free // 2**30} GB bo'sh)"))
    pending = ai_db.count_outbox_pending()
    rows.append(_row("sammu.uz ga yuborilmagan", str(pending) if pending >= 0 else "—"))
    out.append(f"<table bordered striped compact>{''.join(rows)}</table>")
    open_now = [r for r in book.records() if r["kind"] == "alert" and not r.get("resolved_at")]
    out.append(f"<h3>Ochiq ogohlantirishlar: {len(open_now)}</h3>")
    if open_now:
        out.append(
            _names_list([f"{esc(r['title'])} ({tg_time(r['since'], 'dt')} dan)" for r in open_now])
        )
    out.append(f"<footer>{esc(unit)}</footer>")
    return "".join(out)


def _epoch_from_systemd(monotonic_us: str) -> float | None:
    """ActiveEnterTimestampMonotonic (µs since boot) as an epoch; systemd 249 has no --timestamp=unix."""
    try:
        us = int(monotonic_us)
        uptime = float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return None
    return datetime.now(UTC).timestamp() - (uptime - us / 1e6) if us > 0 else None


def report_due(now: datetime, report_time: str, last_sent_day: str | None) -> date | None:
    """The Tashkent day whose report should go out now, or None. Catches up the same evening after a restart."""
    local = now.astimezone(TASHKENT)
    hh, mm = (int(x) for x in report_time.split(":"))
    if (local.hour, local.minute) < (hh, mm) or last_sent_day == local.date().isoformat():
        return None
    return local.date()
