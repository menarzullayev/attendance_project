"""Accuracy review dashboard for the sammu attendance system.

A human opens a day, looks at each capture *before* being told who the system
thought it was, records a verdict, and the verdicts accumulate into precision
figures broken down by the exact quantities the thresholds act on — face size,
frontality, similarity, margin. That breakdown is the point: it turns threshold
tuning from guesswork into arithmetic.

Runs in its own virtualenv and touches the worker only through the SQLite file
and the snapshot directory, so it cannot disturb recognition. Binds to
127.0.0.1 — reach it over an SSH tunnel, through the server's entry in ~/.ssh/config
(the faceid.sammu.uz name does not reach the SSH port):

    ssh -N -L 8080:127.0.0.1:8080 faceid-attendance
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import struct
import time
import uuid
from collections import deque
from contextlib import contextmanager
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

HOME = Path(os.environ.get("ATTENDANCE_HOME", "/home/attendance/attendance-university-2026-06-12"))
DB_PATH = Path(os.environ.get("ATTENDANCE_DB", HOME / "data" / "attendance-in.db"))
SNAPSHOT_ROOT = Path(os.environ.get("SNAPSHOT_ROOT", HOME / "data" / "snapshots")).resolve()
REFERENCE_ROOT = Path(os.environ.get("REFERENCE_ROOT", HOME / "data" / "reference")).resolve()
STATIC_DIR = Path(__file__).resolve().parent / "static"

VERDICTS = ("correct", "wrong_person", "not_a_face", "unsure")

# ─────────────────────────────────────────────────────────────────────────────
# Authentication
#
# Loopback alone stops being a boundary the moment this is put behind a tunnel,
# and every page here shows staff faces and names. So: if DASH_PASS is set,
# every route requires it. Leaving it unset is only defensible while the socket
# is reachable from nothing but an SSH tunnel.
# ─────────────────────────────────────────────────────────────────────────────

DASH_USER = os.environ.get("DASH_USER", "review")
DASH_PASS = os.environ.get("DASH_PASS", "")

# Browser sign-in is a form and a signed session cookie: no Basic-auth popup.
# Basic credentials are still accepted (scripts, curl), but a 401 never carries
# WWW-Authenticate, so the browser never shows its own dialog.
SESSION_COOKIE = "review_session"
SESSION_TTL_S = int(os.environ.get("DASH_SESSION_HOURS", "12")) * 3600
# A restart without DASH_SESSION_SECRET signs everybody out, which is acceptable.
_SECRET = (os.environ.get("DASH_SESSION_SECRET") or secrets.token_hex(32)).encode()
# Every VPN client reaches us as the same NAT address, so the limit is global.
LOGIN_MAX_FAILS = 10
LOGIN_WINDOW_S = 600
_login_fails: deque[float] = deque()
PUBLIC_PATHS = {"/", "/api/login", "/api/logout"}

_basic = HTTPBasic(auto_error=False)


def _sign(user: str, exp: int) -> str:
    mac = hmac.new(_SECRET, f"{user}|{exp}".encode(), hashlib.sha256).hexdigest()
    return f"{user}|{exp}|{mac}"


def session_user(request: Request) -> str | None:
    raw = request.cookies.get(SESSION_COOKIE, "")
    try:
        user, exp_s, _mac = raw.rsplit("|", 2)
        exp = int(exp_s)
    except ValueError:
        return None
    if exp < time.time() or not hmac.compare_digest(_sign(user, exp), raw):
        return None
    return user


def _credentials_ok(username: str, password: str) -> bool:
    # both compared every time: no early exit that would leak which one was wrong
    user_ok = secrets.compare_digest(username.encode(), DASH_USER.encode())
    pass_ok = secrets.compare_digest(password.encode(), DASH_PASS.encode())
    return user_ok and pass_ok


def authenticated(request: Request, credentials: HTTPBasicCredentials | None) -> bool:
    if not DASH_PASS or session_user(request) is not None:
        return True
    return credentials is not None and _credentials_ok(credentials.username, credentials.password)


def require_auth(
    request: Request,
    credentials: Annotated[HTTPBasicCredentials | None, Depends(_basic)],
) -> None:
    if request.url.path in PUBLIC_PATHS:
        return  # the page itself decides between the app and the sign-in form
    if not authenticated(request, credentials):
        raise HTTPException(status_code=401, detail="login kerak")


app = FastAPI(
    title="Attendance accuracy review",
    docs_url=None,
    redoc_url=None,
    dependencies=[Depends(require_auth)],
)


@contextmanager
def db(write: bool = False):
    uri = f"file:{DB_PATH}" + ("" if write else "?mode=ro")
    conn = sqlite3.connect(uri, uri=True, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        if write:
            conn.commit()
    finally:
        conn.close()


def _resolve_snapshot(url: str | None) -> Path | None:
    """Map a stored /storage/snapshots/... URL onto a file inside SNAPSHOT_ROOT."""
    if not url:
        return None
    prefix = "/storage/snapshots/"
    rel = url[len(prefix) :] if url.startswith(prefix) else url
    candidate = (SNAPSHOT_ROOT / rel).resolve()
    # Never serve outside the snapshot tree, whatever the DB contains.
    if not candidate.is_relative_to(SNAPSHOT_ROOT) or not candidate.is_file():
        return None
    return candidate


# ─────────────────────────────────────────────────────────────────────────────
# Review queue
# ─────────────────────────────────────────────────────────────────────────────

EVENT_SQL = """
    SELECT e.id, e.user_id, e.full_name, e.role, e.seen_at, e.camera_id,
           e.confidence, e.snapshot_url, e.status,
           m.bbox_x, m.bbox_y, m.bbox_w, m.bbox_h, m.face_px, m.frontality,
           m.detection_score, m.similarity, m.margin, m.track_frames,
           m.track_seconds, m.recognized_frames, m.sim_min, m.sim_max, m.sim_avg,
           m.faces_in_frame, m.frame_brightness,
           v.verdict, v.actual_user_id, v.reviewer, v.note, v.reviewed_at
    FROM recognition_events e
    LEFT JOIN event_metrics  m ON m.event_id = e.id
    LEFT JOIN review_verdicts v ON v.event_id = e.id
    WHERE substr(replace(e.seen_at,'T',' '), 1, 10) = ?
"""


@app.get("/api/days")
def list_days() -> list[dict[str, Any]]:
    """Days that have events, with review progress for each."""
    sql = """
        SELECT substr(replace(e.seen_at,'T',' '), 1, 10) AS day,
               COUNT(*) AS total,
               SUM(CASE WHEN v.verdict IS NOT NULL THEN 1 ELSE 0 END) AS reviewed,
               SUM(CASE WHEN e.snapshot_url IS NOT NULL THEN 1 ELSE 0 END) AS with_image
        FROM recognition_events e
        LEFT JOIN review_verdicts v ON v.event_id = e.id
        GROUP BY day
        ORDER BY day DESC
    """
    with db() as conn:
        return [dict(r) for r in conn.execute(sql)]


@app.get("/api/day/{day}")
def day_events(day: str, only: str = Query("all", pattern="^(all|unreviewed|reviewed)$")):
    sql = EVENT_SQL
    if only == "unreviewed":
        sql += " AND v.verdict IS NULL"
    elif only == "reviewed":
        sql += " AND v.verdict IS NOT NULL"
    sql += " ORDER BY e.seen_at"

    with db() as conn:
        rows = [dict(r) for r in conn.execute(sql, (day,))]
        if rows:
            ids = [r["id"] for r in rows]
            marks = ",".join("?" * len(ids))
            cands: dict[str, list[dict]] = {}
            for c in conn.execute(
                f"SELECT event_id, rank, user_id, full_name, similarity FROM event_candidates"  # nosec B608
                f" WHERE event_id IN ({marks}) ORDER BY event_id, rank",
                ids,
            ):
                cands.setdefault(c["event_id"], []).append(dict(c))
            for r in rows:
                r["candidates"] = cands.get(r["id"], [])
                r["has_image"] = _resolve_snapshot(r["snapshot_url"]) is not None
                r["has_reference"] = (REFERENCE_ROOT / f"{r['user_id']}.jpg").is_file()
    return rows


@app.get("/api/users")
def search_users(q: str = Query(..., min_length=2), limit: int = 20):
    """Look up the person a reviewer says it actually was."""
    with db() as conn:
        rows = conn.execute(
            "SELECT id, full_name, role FROM users"
            " WHERE full_name LIKE ? AND is_active = 1 ORDER BY full_name LIMIT ?",
            (f"%{q}%", limit),
        ).fetchall()
    return [dict(r) for r in rows]


class VerdictIn(BaseModel):
    event_id: str
    verdict: str = Field(pattern="^(correct|wrong_person|not_a_face|unsure)$")
    actual_user_id: int | None = None
    reviewer: str = "reviewer"
    note: str | None = None


@app.post("/api/verdict")
def save_verdict(payload: VerdictIn):
    if payload.verdict == "wrong_person" and payload.actual_user_id is None:
        # Allowed, but the analysis is much weaker without it — surface that.
        pass
    with db(write=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM recognition_events WHERE id = ?", (payload.event_id,)
        ).fetchone()
        if not exists:
            raise HTTPException(404, "unknown event")
        conn.execute(
            "INSERT INTO review_verdicts (id, event_id, verdict, actual_user_id, reviewer, note,"
            " reviewed_at) VALUES (?,?,?,?,?,?,?)"
            " ON CONFLICT(event_id) DO UPDATE SET verdict=excluded.verdict,"
            " actual_user_id=excluded.actual_user_id, reviewer=excluded.reviewer,"
            " note=excluded.note, reviewed_at=excluded.reviewed_at",
            (
                str(uuid.uuid4()),
                payload.event_id,
                payload.verdict,
                payload.actual_user_id,
                payload.reviewer,
                payload.note,
                datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
    return {"ok": True}


@app.delete("/api/verdict/{event_id}")
def clear_verdict(event_id: str):
    with db(write=True) as conn:
        conn.execute("DELETE FROM review_verdicts WHERE event_id = ?", (event_id,))
    return {"ok": True}


# ─────────────────────────────────────────────────────────────────────────────
# Images
# ─────────────────────────────────────────────────────────────────────────────


@app.get("/img/snapshot/{event_id}")
def snapshot(event_id: str):
    with db() as conn:
        row = conn.execute(
            "SELECT snapshot_url FROM recognition_events WHERE id = ?", (event_id,)
        ).fetchone()
    path = _resolve_snapshot(row["snapshot_url"]) if row else None
    if path is None:
        raise HTTPException(404, "no image for this event")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/img/reference/{user_id}")
def reference(user_id: int):
    path = (REFERENCE_ROOT / f"{user_id}.jpg").resolve()
    if not path.is_relative_to(REFERENCE_ROOT) or not path.is_file():
        raise HTTPException(404, "no reference photo cached")
    return FileResponse(path, media_type="image/jpeg")


# ─────────────────────────────────────────────────────────────────────────────
# Accuracy analysis — the reason the verdicts are collected
# ─────────────────────────────────────────────────────────────────────────────

BUCKETS: dict[str, tuple[str, list[float]]] = {
    "similarity": ("m.similarity", [0.40, 0.45, 0.50, 0.55, 0.60, 0.70, 1.01]),
    "face_px": ("m.face_px", [0, 44, 48, 55, 60, 70, 100, 10_000]),
    "frontality": ("m.frontality", [0.0, 0.2, 0.4, 0.6, 0.8, 1.01]),
    "margin": ("m.margin", [0.0, 0.02, 0.05, 0.10, 0.20, 1.01]),
}


@app.get("/api/stats")
def stats(day_from: str | None = None, day_to: str | None = None):
    """Precision per bucket, plus what each candidate threshold would cost."""
    where = ["v.verdict IS NOT NULL"]
    params: list[Any] = []
    if day_from:
        where.append("substr(replace(e.seen_at,'T',' '),1,10) >= ?")
        params.append(day_from)
    if day_to:
        where.append("substr(replace(e.seen_at,'T',' '),1,10) <= ?")
        params.append(day_to)
    clause = " AND ".join(where)

    base = f"""
        SELECT v.verdict, m.similarity, m.face_px, m.frontality, m.margin
        FROM recognition_events e
        JOIN review_verdicts v ON v.event_id = e.id
        LEFT JOIN event_metrics m ON m.event_id = e.id
        WHERE {clause}
    """  # nosec B608 — clause is built from fixed fragments
    with db() as conn:
        rows = [dict(r) for r in conn.execute(base, params)]

    def tally(subset: list[dict]) -> dict[str, Any]:
        n = len(subset)
        correct = sum(1 for r in subset if r["verdict"] == "correct")
        wrong = sum(1 for r in subset if r["verdict"] == "wrong_person")
        not_face = sum(1 for r in subset if r["verdict"] == "not_a_face")
        unsure = sum(1 for r in subset if r["verdict"] == "unsure")
        decided = correct + wrong
        return {
            "n": n,
            "correct": correct,
            "wrong_person": wrong,
            "not_a_face": not_face,
            "unsure": unsure,
            "precision": round(correct / decided, 4) if decided else None,
        }

    breakdown: dict[str, list[dict[str, Any]]] = {}
    for name, (_col, edges) in BUCKETS.items():
        key = name
        out = []
        for lo, hi in pairwise(edges):
            subset = [r for r in rows if r[key] is not None and lo <= r[key] < hi]
            out.append({"from": lo, "to": hi, **tally(subset)})
        missing = [r for r in rows if r[key] is None]
        if missing:
            out.append({"from": None, "to": None, "label": "no metrics", **tally(missing)})
        breakdown[name] = out

    # What a threshold move would actually buy: precision above the cut, and how
    # many correct visits get discarded below it.
    thresholds: dict[str, list[dict[str, Any]]] = {}
    for name, (_col, edges) in BUCKETS.items():
        out = []
        for cut in edges[:-1]:
            kept = [r for r in rows if r[name] is not None and r[name] >= cut]
            dropped = [r for r in rows if r[name] is not None and r[name] < cut]
            out.append(
                {
                    "cut": cut,
                    "kept": len(kept),
                    "kept_precision": tally(kept)["precision"],
                    "dropped_total": len(dropped),
                    "dropped_correct": sum(1 for r in dropped if r["verdict"] == "correct"),
                    "dropped_wrong": sum(1 for r in dropped if r["verdict"] == "wrong_person"),
                }
            )
        thresholds[name] = out

    return {"overall": tally(rows), "breakdown": breakdown, "thresholds": thresholds}


# ─────────────────────────────────────────────────────────────────────────────
# UI
# ─────────────────────────────────────────────────────────────────────────────


MATCH_FLOOR = 0.45  # a gated face must resemble someone before it counts as missed


@app.get("/api/recall")
def recall(day: str | None = None):
    """Who the quality gates turned away, and how many were never recorded.

    Empty until AI_LOG_REJECTIONS is switched on — precision comes from the
    verdicts, but nothing measures the people a gate silently dropped.
    """
    with db() as conn:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='rejected_faces'"
        ).fetchone()
        if not has_table:
            return {"enabled": False, "reason": "rejected_faces jadvali yo'q — migratsiya kerak"}

        if day is None:
            row = conn.execute("SELECT MAX(substr(seen_at,1,10)) d FROM rejected_faces").fetchone()
            day = row["d"] if row else None
        if not day:
            return {
                "enabled": False,
                "reason": "namuna yo'q — in.env da AI_LOG_REJECTIONS=true qiling va "
                "attendance@in ni qayta ishga tushiring",
            }

        like = day + "%"
        total = conn.execute(
            "SELECT COUNT(*) n FROM rejected_faces WHERE seen_at LIKE ?", (like,)
        ).fetchone()["n"]
        rate = (
            conn.execute(
                "SELECT AVG(sample_rate) r FROM rejected_faces WHERE seen_at LIKE ?", (like,)
            ).fetchone()["r"]
            or 1.0
        )

        reasons = [
            dict(r)
            for r in conn.execute(
                "SELECT reason, COUNT(*) n, AVG(face_px) avg_px, AVG(frontality) avg_front,"
                " AVG(similarity) avg_sim FROM rejected_faces WHERE seen_at LIKE ?"
                " GROUP BY reason ORDER BY n DESC",
                (like,),
            )
        ]

        recorded = {
            r["user_id"]
            for r in conn.execute(
                "SELECT DISTINCT user_id FROM recognition_events WHERE seen_at LIKE ?", (like,)
            )
        }
        candidates = [
            dict(r)
            for r in conn.execute(
                "SELECT matched_user_id uid, matched_name name, COUNT(*) hits,"
                " MAX(similarity) best, MIN(face_px) min_px, MAX(frontality) best_front"
                " FROM rejected_faces WHERE seen_at LIKE ? AND matched_user_id IS NOT NULL"
                " AND similarity >= ? GROUP BY uid, name ORDER BY hits DESC",
                (like, MATCH_FLOOR),
            )
        ]
        missed = [r for r in candidates if r["uid"] not in recorded]

        denom = len(recorded) + len(missed)
        thresholds = []
        for px in (40, 42, 44, 46, 48):
            n = conn.execute(
                "SELECT COUNT(DISTINCT matched_user_id) n FROM rejected_faces"
                " WHERE seen_at LIKE ? AND reason='too_small' AND similarity >= ?"
                " AND face_px >= ? AND matched_user_id NOT IN"
                " (SELECT user_id FROM recognition_events WHERE seen_at LIKE ?)",
                (like, MATCH_FLOOR, px, like),
            ).fetchone()["n"]
            thresholds.append({"gate": "AI_MIN_FACE_PX", "cut": px, "recovers": n})
        for fr in (0.05, 0.10, 0.15, 0.20):
            n = conn.execute(
                "SELECT COUNT(DISTINCT matched_user_id) n FROM rejected_faces"
                " WHERE seen_at LIKE ? AND reason='not_frontal' AND similarity >= ?"
                " AND frontality >= ? AND matched_user_id NOT IN"
                " (SELECT user_id FROM recognition_events WHERE seen_at LIKE ?)",
                (like, MATCH_FLOOR, fr, like),
            ).fetchone()["n"]
            thresholds.append({"gate": "AI_MIN_FACE_FRONTALITY", "cut": fr, "recovers": n})

    return {
        "enabled": True,
        "day": day,
        "sampled": total,
        "sample_rate": rate,
        "estimated_total_rejections": int(total / rate) if rate else None,
        "reasons": reasons,
        "recorded_people": len(recorded),
        "identified_in_rejections": len(candidates),
        "missed_people": len(missed),
        "recall": round(len(recorded) / denom, 4) if denom else None,
        "missed": missed[:30],
        "thresholds": thresholds,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Offline analysis (decision 0001.A7): written nightly by `python -m analysis.run`
# into REVIEW_DATA/analysis.db. Read-only here, except reviewer labels for faces
# that have no event (missed / unknown people), which live in that DB, never in
# the production one. Event verdicts keep using /api/verdict.
# ─────────────────────────────────────────────────────────────────────────────

REVIEW_DATA = Path(os.environ.get("REVIEW_DATA", "/home/attendance/review-data")).resolve()
ANALYSIS_DB = REVIEW_DATA / "analysis.db"
CROPS_ROOT = (REVIEW_DATA / "crops").resolve()
CASE_KINDS = (
    "low_margin",
    "likely_wrong_person",
    "duplicate",
    "broken_track",
    "unknown_face",
    "missed",
)
FACE_LABELS = ("missed_user", "stranger", "not_a_face", "unsure")


@contextmanager
def adb(write: bool = False):
    if not ANALYSIS_DB.is_file():
        raise HTTPException(503, "tahlil hali ishga tushmagan (analysis.db yo'q)")
    uri = f"file:{ANALYSIS_DB}" + ("" if write else "?mode=ro")
    conn = sqlite3.connect(uri, uri=True, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        if write:
            conn.commit()
    finally:
        conn.close()


def _names(ids: set[int]) -> dict[int, str]:
    ids = {int(i) for i in ids if i is not None}
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    with db() as conn:
        rows = conn.execute(f"SELECT id, full_name FROM users WHERE id IN ({marks})", list(ids))  # nosec B608
        return {r["id"]: r["full_name"] for r in rows}


@app.get("/api/analysis/report")
def analysis_report():
    with adb() as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'report'").fetchone()
        history = [
            {
                "day": r["day"],
                **{
                    k: json.loads(r["report"]).get(k)
                    for k in ("precision", "far", "frr_estimated", "reviewed")
                },
            }
            for r in conn.execute(
                "SELECT day, report FROM report_history ORDER BY day DESC LIMIT 60"
            )
        ]
    if row is None:
        raise HTTPException(503, "hisobot hali yo'q")
    return {"report": json.loads(row["value"]), "history": history}


@app.get("/api/suspicious")
def suspicious(
    kind: str = Query("all", pattern="^(all|" + "|".join(CASE_KINDS) + ")$"),
    only: str = Query("unreviewed", pattern="^(all|unreviewed|reviewed)$"),
    day: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    limit: int = Query(200, ge=1, le=1000),
):
    """The review queue: worst first. Event cases are judged with /api/verdict,
    face cases (missed, unknown_face) with /api/face-label."""
    where, params = [], []
    if kind != "all":
        where.append("s.kind = ?")
        params.append(kind)
    if day:
        where.append("s.day = ?")
        params.append(day)
    sql = (
        "SELECT s.id, s.kind, s.day, s.event_id, s.face_id, s.score, s.detail, fr.seen_at, fr.camera_id,"
        " fr.user_id, f.crop_rel, l.label face_label, l.actual_user_id label_user_id"
        " FROM suspicious s JOIN frames fr ON fr.event_id = s.event_id"
        " LEFT JOIN faces f ON f.id = s.face_id LEFT JOIN face_labels l ON l.face_id = s.face_id"
    )  # nosec B608 — where is built from fixed fragments
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY s.score DESC"
    with adb() as conn:
        rows = [dict(r) for r in conn.execute(sql, params)]
        counts = {
            r["kind"]: r["n"]
            for r in conn.execute("SELECT kind, COUNT(*) n FROM suspicious GROUP BY kind")
        }
    ids = [r["event_id"] for r in rows]
    verdicts: dict[str, str] = {}
    with db() as conn:
        for i in range(0, len(ids), 500):
            chunk = ids[i : i + 500]
            marks = ",".join("?" * len(chunk))
            sql = f"SELECT event_id, verdict FROM review_verdicts WHERE event_id IN ({marks})"  # nosec B608
            for v in conn.execute(sql, chunk):
                verdicts[v["event_id"]] = v["verdict"]
    out = []
    for r in rows:
        r["detail"] = json.loads(r["detail"])
        face_case = r["kind"] in ("missed", "unknown_face")
        r["review"] = r["face_label"] if face_case else verdicts.get(r["event_id"])
        if only == "unreviewed" and r["review"] is not None:
            continue
        if only == "reviewed" and r["review"] is None:
            continue
        out.append(r)
        if len(out) >= limit:
            break
    uids = {r["user_id"] for r in out} | {r["label_user_id"] for r in out}
    for r in out:
        uids |= {r["detail"].get(k) for k in ("offline_uid", "other_uid", "matched_uid")}
    names = _names({u for u in uids if u is not None})
    for r in out:
        r["names"] = {str(k): v for k, v in names.items()}
    return {"counts": counts, "cases": out}


class FaceLabelIn(BaseModel):
    face_id: int
    label: str = Field(pattern="^(missed_user|stranger|not_a_face|unsure)$")
    actual_user_id: int | None = None
    reviewer: str = "reviewer"
    note: str | None = None


@app.post("/api/face-label")
def save_face_label(payload: FaceLabelIn):
    if payload.label == "missed_user" and payload.actual_user_id is None:
        raise HTTPException(422, "missed_user uchun actual_user_id kerak")
    with adb(write=True) as conn:
        if not conn.execute("SELECT 1 FROM faces WHERE id = ?", (payload.face_id,)).fetchone():
            raise HTTPException(404, "unknown face")
        conn.execute(
            "INSERT INTO face_labels (face_id, label, actual_user_id, reviewer, note, labeled_at) VALUES (?,?,?,?,?,?)"
            " ON CONFLICT(face_id) DO UPDATE SET label=excluded.label, actual_user_id=excluded.actual_user_id,"
            " reviewer=excluded.reviewer, note=excluded.note, labeled_at=excluded.labeled_at",
            (
                payload.face_id,
                payload.label,
                payload.actual_user_id,
                payload.reviewer,
                payload.note,
                datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
    return {"ok": True}


@app.delete("/api/face-label/{face_id}")
def clear_face_label(face_id: int):
    with adb(write=True) as conn:
        conn.execute("DELETE FROM face_labels WHERE face_id = ?", (face_id,))
    return {"ok": True}


@app.get("/api/clusters")
def clusters(
    mixed: bool = True, min_size: int = Query(3, ge=1), limit: int = Query(100, ge=1, le=500)
):
    """Groups of faces the model thinks are one person. A cluster holding events
    recorded for several users is where identities get confused."""
    sql = "SELECT * FROM cluster_summary WHERE size >= ?"
    if mixed:
        sql += " AND n_users > 1"
    sql += " ORDER BY n_users DESC, size DESC LIMIT ?"
    with adb() as conn:
        rows = [dict(r) for r in conn.execute(sql, (min_size, limit))]
        for r in rows:
            r["sample_faces"] = [
                x["face_id"]
                for x in conn.execute(
                    "SELECT c.face_id FROM clusters c JOIN faces f ON f.id = c.face_id"
                    " WHERE c.cluster_id = ? ORDER BY f.is_event_face DESC, c.face_id LIMIT 8",
                    (r["cluster_id"],),
                )
            ]
    names = _names({r["top_uid"] for r in rows if r["top_uid"] is not None})
    for r in rows:
        r["top_name"] = names.get(r["top_uid"])
    return rows


@app.get("/api/cluster/{cluster_id}")
def cluster_detail(cluster_id: int, limit: int = Query(300, ge=1, le=2000)):
    with adb() as conn:
        faces = [
            dict(r)
            for r in conn.execute(
                "SELECT f.id face_id, f.event_id, f.is_event_face, f.top1_uid, f.top1_sim, f.face_px, fr.seen_at,"
                " fr.camera_id, fr.user_id FROM clusters c JOIN faces f ON f.id = c.face_id"
                " JOIN frames fr ON fr.event_id = f.event_id WHERE c.cluster_id = ? ORDER BY fr.seen_at LIMIT ?",
                (cluster_id, limit),
            )
        ]
    names = _names({f["user_id"] for f in faces} | {f["top1_uid"] for f in faces})
    for f in faces:
        f["recorded_name"] = names.get(f["user_id"]) if f["is_event_face"] else None
        f["top1_name"] = names.get(f["top1_uid"])
    return faces


GALLERY_JSON = REVIEW_DATA / "gallery-sim.json"
GALLERY_PNG = REVIEW_DATA / "gallery-sim.png"
GALLERY_F16 = REVIEW_DATA / "gallery-sim.f16"
_PERSON_COLS = ("full_name", "role", "sammu_user_id", "enrollment_status")


def _people(ids: set[int]) -> dict[int, dict[str, Any]]:
    """Name and identifying fields of gallery users, for a human to tell them apart."""
    ids = {int(i) for i in ids}
    if not ids:
        return {}
    with db() as conn:
        have = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
        cols = [c for c in _PERSON_COLS if c in have]
        marks = ",".join("?" * len(ids))
        sql = f"SELECT id, {', '.join(cols)} FROM users WHERE id IN ({marks})"  # nosec B608 — cols from a fixed list
        rows = {r["id"]: dict(r) for r in conn.execute(sql, list(ids))}
    for uid in ids:
        rows.setdefault(uid, {"id": uid})["has_reference"] = (
            REFERENCE_ROOT / f"{uid}.jpg"
        ).is_file()
    return rows


def _gallery() -> dict[str, Any]:
    if not GALLERY_JSON.is_file():
        raise HTTPException(503, "galereya tahlili hali yo'q (gallery-sim.json)")
    return json.loads(GALLERY_JSON.read_text(encoding="utf-8"))


@app.get("/api/gallery")
def gallery_summary():
    """How alike the enrolled people are: groups and pairs above the match threshold."""
    g = _gallery()
    ids = {u for grp in g["groups"] for u in grp["members"]}
    people = _people(ids)
    for grp in g["groups"]:
        grp["people"] = [people[u] for u in grp["members"]]
    g["pairs"] = g["pairs"][:500]
    del g["order"]  # only the cell endpoint needs it
    return g


@app.get("/api/gallery/cell")
def gallery_cell(i: int = Query(ge=0), j: int = Query(ge=0)):
    """One heatmap cell: which two people it is and their exact similarity."""
    g = _gallery()
    n = g["n"]
    if i >= n or j >= n:
        raise HTTPException(404, "cell outside the matrix")
    if not GALLERY_F16.is_file() or GALLERY_F16.stat().st_size != n * n * 2:
        raise HTTPException(503, "gallery-sim.f16 is missing or stale")
    with GALLERY_F16.open("rb") as f:
        f.seek((i * n + j) * 2)
        (sim,) = struct.unpack("<e", f.read(2))
    a, b = g["order"][i], g["order"][j]
    people = _people({a, b})
    return {"i": i, "j": j, "sim": round(float(sim), 4), "a": people[a], "b": people[b]}


@app.get("/img/gallery-heatmap.png")
def gallery_heatmap():
    if not GALLERY_PNG.is_file():
        raise HTTPException(404, "heatmap hali yo'q")
    return FileResponse(GALLERY_PNG, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/img/face/{face_id}")
def face_crop(face_id: int):
    with adb() as conn:
        row = conn.execute("SELECT crop_rel FROM faces WHERE id = ?", (face_id,)).fetchone()
    path = (CROPS_ROOT / row["crop_rel"]).resolve() if row and row["crop_rel"] else None
    if path is None or not path.is_relative_to(CROPS_ROOT) or not path.is_file():
        raise HTTPException(404, "no crop for this face")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/", response_class=HTMLResponse)
def index(request: Request, credentials: Annotated[HTTPBasicCredentials | None, Depends(_basic)]):
    page = STATIC_DIR / ("index.html" if authenticated(request, credentials) else "login.html")
    if not page.is_file():
        return JSONResponse({"error": f"{page.name} missing"}, status_code=500)
    return HTMLResponse(page.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


class LoginIn(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


@app.post("/api/login")
async def login(payload: LoginIn, request: Request):
    now = time.time()
    while _login_fails and now - _login_fails[0] > LOGIN_WINDOW_S:
        _login_fails.popleft()
    if len(_login_fails) >= LOGIN_MAX_FAILS:
        wait = int(LOGIN_WINDOW_S - (now - _login_fails[0])) + 1
        raise HTTPException(
            429, f"Juda ko'p urinish. {wait // 60 + 1} daqiqadan keyin qayta urining."
        )
    if not DASH_PASS or not _credentials_ok(payload.username, payload.password):
        _login_fails.append(now)
        await asyncio.sleep(1.0)  # slows guessing; the event loop keeps serving others
        raise HTTPException(401, "Login yoki parol noto'g'ri")
    exp = int(now) + SESSION_TTL_S
    resp = JSONResponse({"ok": True, "user": payload.username})
    resp.set_cookie(
        SESSION_COOKIE,
        _sign(payload.username, exp),
        max_age=SESSION_TTL_S,
        httponly=True,
        samesite="strict",
        secure=request.headers.get("x-forwarded-proto", request.url.scheme) == "https",
        path="/",
    )
    return resp


@app.post("/api/logout")
def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return resp


@app.get("/api/me")
def me(request: Request):
    return {"user": session_user(request) or DASH_USER}


@app.get("/healthz")
def healthz():
    with db() as conn:
        n = conn.execute("SELECT COUNT(*) FROM recognition_events").fetchone()[0]
    return {"ok": True, "events": n, "db": str(DB_PATH)}
