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
import csv
import hashlib
import hmac
import io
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
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

HOME = Path(os.environ.get("ATTENDANCE_HOME", "/home/attendance/data"))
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
# Failed sign-ins are limited per client address (review.bugvector.uz, RPT-6 14.6: one attacker must
# not lock everybody out) and, as a backstop against address hopping, in total.
LOGIN_MAX_FAILS = 10
LOGIN_MAX_FAILS_TOTAL = 100
LOGIN_WINDOW_S = 600
_login_fails: dict[str, deque[float]] = {}
_login_fails_all: deque[float] = deque()
LOOPBACK = {"127.0.0.1", "::1"}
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
    openapi_url=None,
    dependencies=[Depends(require_auth)],
)

# Public since RPT-6 14.6 (Cloudflare Tunnel, review.bugvector.uz): the tunnel bypasses nginx, so the
# headers nginx used to add live here. Inline scripts and handlers are part of the two pages.
CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src https://fonts.gstatic.com; script-src 'self' 'unsafe-inline'; connect-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


def _https(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


@app.middleware("http")
async def security_headers(request: Request, call_next):
    origin = request.headers.get("origin")
    # SameSite=strict already keeps the cookie off cross-site requests; refuse them outright too
    if (
        request.method in ("POST", "PUT", "PATCH", "DELETE")
        and origin
        and origin.split("://", 1)[-1] != request.headers.get("host", "")
    ):
        return JSONResponse({"detail": "cross-origin request"}, status_code=403)
    resp = await call_next(request)
    h = resp.headers
    h.setdefault("Content-Security-Policy", CSP)
    h["X-Frame-Options"] = "DENY"
    h["X-Content-Type-Options"] = "nosniff"
    h["Referrer-Policy"] = "no-referrer"
    if _https(request):
        h["Strict-Transport-Security"] = "max-age=31536000"
    # Cloudflare caches .png/.jpg by default: everything here is per-user and behind the login
    if request.url.path.startswith("/img/") and "no-store" not in h.get("cache-control", ""):
        h["Cache-Control"] = "private, max-age=86400"
    else:
        h["Cache-Control"] = "private, no-store"
    return resp


def client_ip(request: Request) -> str:
    """The real client: cloudflared connects from loopback and passes it in CF-Connecting-IP."""
    peer = request.client.host if request.client else "?"
    if peer in LOOPBACK:
        return request.headers.get("cf-connecting-ip", peer)
    return peer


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
    "vote_changed",  # live DB: the frame vote recorded someone other than the first matched frame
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


def _analysis_cases(kind: str, day: str | None) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Cases from the nightly job; with kind=all and no nightly data yet, none (the vote cases still show)."""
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
    try:
        with adb() as conn:
            rows = [dict(r) for r in conn.execute(sql, params)]
            counts = {
                r["kind"]: r["n"]
                for r in conn.execute("SELECT kind, COUNT(*) n FROM suspicious GROUP BY kind")
            }
    except HTTPException:
        if kind != "all":
            raise  # a nightly-job kind was asked for and there is no nightly data
        return [], {}
    return rows, counts


@app.get("/api/suspicious")
def suspicious(
    kind: str = Query("all", pattern="^(all|" + "|".join(CASE_KINDS) + ")$"),
    only: str = Query("unreviewed", pattern="^(all|unreviewed|reviewed)$"),
    day: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    limit: int = Query(200, ge=1, le=1000),
):
    """The review queue: worst first. Event cases are judged with /api/verdict,
    face cases (missed, unknown_face) with /api/face-label."""
    vote_rows = _vote_cases(day) if kind in ("all", "vote_changed") else []
    rows, counts = _analysis_cases(kind, day) if kind != "vote_changed" else ([], {})
    if vote_rows or kind == "vote_changed":
        counts["vote_changed"] = len(_vote_cases(None)) if day else len(vote_rows)
    rows = vote_rows + rows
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
        if isinstance(r["detail"], str):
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


def _cols(conn: sqlite3.Connection, table: str) -> set[str]:
    """Columns of a table (empty if it does not exist); table names come from code, never from a request."""
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}


def _vote_cases(day: str | None) -> list[dict[str, Any]]:
    """Visits whose identity the frame vote changed (event_metrics.first_user_id != user_id)."""
    with db() as conn:
        if "first_user_id" not in _cols(conn, "event_metrics"):
            return []  # production DB older than migration 20261217_0010
        sql = (
            "SELECT e.id event_id, substr(replace(e.seen_at,'T',' '),1,10) day, e.seen_at, e.camera_id,"
            " e.user_id, m.first_user_id, m.votes, m.vote_users FROM event_metrics m"
            " JOIN recognition_events e ON e.id = m.event_id"
            " WHERE m.first_user_id IS NOT NULL AND m.first_user_id != e.user_id"
        )
        params: list[Any] = []
        if day:
            sql += " AND substr(replace(e.seen_at,'T',' '),1,10) = ?"
            params.append(day)
        rows = conn.execute(sql + " ORDER BY e.seen_at DESC LIMIT 1000", params).fetchall()
    return [
        {
            "id": f"vote-{r['event_id']}",
            "kind": "vote_changed",
            "day": r["day"],
            "event_id": r["event_id"],
            "face_id": None,
            "score": float(r["votes"] or 0),
            "detail": {
                "other_uid": r["first_user_id"],
                "votes": r["votes"],
                "vote_users": r["vote_users"],
            },
            "seen_at": r["seen_at"],
            "camera_id": r["camera_id"],
            "user_id": r["user_id"],
            "crop_rel": None,
            "face_label": None,
            "label_user_id": None,
        }
        for r in rows
    ]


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


# ─────────────────────────────────────────────────────────────────────────────
# Quick review (RPT-6 12.3/12.4): a grid of confident cases only, confirmed in bulk.
# Low-confidence visits stay in the one-by-one Tekshirish view.
# ─────────────────────────────────────────────────────────────────────────────

QUICK_MIN_SIM = float(os.environ.get("QUICK_MIN_SIM", "0.55"))
QUICK_MIN_MARGIN = float(os.environ.get("QUICK_MIN_MARGIN", "0.10"))
QUICK_MAX = 50


@app.get("/api/quick")
def quick(
    day: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"),
    limit: int = Query(20, ge=1, le=QUICK_MAX),
    exclude: Annotated[list[str] | None, Query(max_length=200)] = None,
):
    """`exclude`: visits the reviewer already marked as wrong here; they are judged one by one, never in bulk."""
    out: dict[str, Any] = {
        "min_sim": QUICK_MIN_SIM,
        "min_margin": QUICK_MIN_MARGIN,
        "remaining": 0,
        "items": [],
    }
    with db() as conn:
        if "margin" not in _cols(conn, "event_metrics"):
            return out
        where = (
            " FROM recognition_events e JOIN event_metrics m ON m.event_id = e.id"
            " LEFT JOIN review_verdicts v ON v.event_id = e.id"
            " WHERE substr(replace(e.seen_at,'T',' '),1,10) = ? AND v.verdict IS NULL"
            " AND m.similarity >= ? AND m.margin >= ? AND e.snapshot_url IS NOT NULL AND m.bbox_w IS NOT NULL"
        )
        skip = sorted(set(exclude or []))
        if skip:
            where += f" AND e.id NOT IN ({','.join('?' * len(skip))})"
        args = (day, QUICK_MIN_SIM, QUICK_MIN_MARGIN, *skip)
        out["remaining"] = conn.execute("SELECT COUNT(*)" + where, args).fetchone()[0]
        rows = conn.execute(
            "SELECT e.id, e.user_id, e.full_name, e.seen_at, e.camera_id, m.similarity, m.margin, m.face_px,"
            " m.bbox_x, m.bbox_y, m.bbox_w, m.bbox_h" + where + " ORDER BY e.seen_at LIMIT ?",
            (*args, limit),
        ).fetchall()
    # The nightly job keeps a small crop of each event face; a full snapshot is ~1.7 MB, so the grid
    # uses the crop when there is one and crops the snapshot in the browser only for visits it has not seen yet.
    face_ids: dict[str, int] = {}
    if rows and ANALYSIS_DB.is_file():
        marks = ",".join("?" * len(rows))
        with adb() as a:
            face_ids = {
                f["event_id"]: f["id"]
                for f in a.execute(
                    f"SELECT event_id, id FROM faces WHERE is_event_face = 1 AND crop_rel IS NOT NULL"  # nosec B608
                    f" AND event_id IN ({marks})",
                    [r["id"] for r in rows],
                )
            }
    for r in rows:
        item = dict(r)
        item["has_reference"] = (REFERENCE_ROOT / f"{r['user_id']}.jpg").is_file()
        item["face_id"] = face_ids.get(r["id"])
        out["items"].append(item)
    return out


class BulkVerdictIn(BaseModel):
    event_ids: list[str] = Field(min_length=1, max_length=QUICK_MAX)
    verdict: Literal["correct"] = (
        "correct"  # bulk only ever confirms; anything else is judged one by one
    )
    reviewer: str = Field("reviewer", max_length=100)


@app.post("/api/verdicts/bulk")
def bulk_verdicts(payload: BulkVerdictIn):
    """Confirm many visits at once. A visit that already has a verdict is never overwritten."""
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    saved = 0
    with db(write=True) as conn:
        for eid in dict.fromkeys(payload.event_ids):
            cur = conn.execute(
                "INSERT INTO review_verdicts (id, event_id, verdict, actual_user_id, reviewer, note, reviewed_at)"
                " SELECT ?, id, ?, NULL, ?, 'tezkor', ? FROM recognition_events WHERE id = ?"
                " ON CONFLICT(event_id) DO NOTHING",
                (str(uuid.uuid4()), payload.verdict, payload.reviewer, now, eid),
            )
            saved += cur.rowcount
    return {"saved": saved, "skipped": len(set(payload.event_ids)) - saved}


# ─────────────────────────────────────────────────────────────────────────────
# Person page (RPT-6 12.3): one enrolled person — photo, visits, similarity trend, look-alikes.
# ─────────────────────────────────────────────────────────────────────────────


@app.get("/api/person/{user_id}")
def person_page(user_id: int, limit: int = Query(300, ge=1, le=2000)):
    info = _people({user_id})[user_id]
    if "full_name" not in info:
        raise HTTPException(404, "bunday odam yo'q")
    with db() as conn:
        has_m = "similarity" in _cols(conn, "event_metrics")
        metric_cols = (
            "m.similarity, m.margin, m.face_px"
            if has_m
            else "NULL similarity, NULL margin, NULL face_px"
        )
        join = " LEFT JOIN event_metrics m ON m.event_id = e.id" if has_m else ""
        visits = [
            dict(r)
            for r in conn.execute(
                f"SELECT e.id, e.seen_at, e.camera_id, e.confidence, {metric_cols}, v.verdict, v.actual_user_id,"  # nosec B608 - fixed fragments
                f" e.snapshot_url FROM recognition_events e{join} LEFT JOIN review_verdicts v ON v.event_id = e.id"
                " WHERE e.user_id = ? ORDER BY e.seen_at DESC LIMIT ?",
                (user_id, limit),
            )
        ]
        total = conn.execute(
            "SELECT COUNT(*) FROM recognition_events WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        recorded_as_other = conn.execute(
            "SELECT COUNT(*) FROM review_verdicts WHERE verdict = 'wrong_person' AND actual_user_id = ?",
            (user_id,),
        ).fetchone()[0]
    trend: dict[str, dict[str, Any]] = {}
    for v in visits:
        v["has_image"] = _resolve_snapshot(v.pop("snapshot_url")) is not None
        sim = v["similarity"] if v["similarity"] is not None else v["confidence"]
        t = trend.setdefault(v["seen_at"][:10], {"day": v["seen_at"][:10], "n": 0, "sims": []})
        t["n"] += 1
        if sim is not None:
            t["sims"].append(sim)
    days = []
    for t in sorted(trend.values(), key=lambda x: x["day"]):
        sims = t.pop("sims")
        t["avg"] = round(sum(sims) / len(sims), 4) if sims else None
        t["min"] = round(min(sims), 4) if sims else None
        days.append(t)
    lookalikes: list[dict[str, Any]] = []
    if GALLERY_JSON.is_file():
        g = _gallery()
        near = [
            (p["b"] if p["a"] == user_id else p["a"], p["sim"])
            for p in g["pairs"]
            if user_id in (p["a"], p["b"])
        ]
        people = _people({u for u, _ in near})
        lookalikes = [
            {**people[u], "sim": sim} for u, sim in sorted(near, key=lambda x: -x[1])[:12]
        ]
    flag = None
    if ANALYSIS_DB.is_file():
        with adb(write=True) as conn:
            conn.executescript(PHOTO_FLAGS_SQL)
            row = conn.execute("SELECT * FROM photo_flags WHERE user_id = ?", (user_id,)).fetchone()
            flag = dict(row) if row else None
    return {
        "person": info,
        "visits_total": total,
        "recorded_as_other": recorded_as_other,
        "visits": visits,
        "trend": days,
        "lookalikes": lookalikes,
        "photo_flag": flag,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Enrolment photo problems (RPT-6 12.3): flagged by a reviewer, plus every person whose photo
# is byte-identical or near-identical to someone else's (gallery job). Exported as CSV for re-upload.
# ─────────────────────────────────────────────────────────────────────────────

PHOTO_REASONS = ("wrong_person", "poor_quality", "duplicate", "other")
PHOTO_REASON_NAMES = {
    "wrong_person": "boshqa odamning rasmi",
    "poor_quality": "sifatsiz rasm",
    "duplicate": "boshqa odam bilan bir xil rasm",
    "other": "boshqa sabab",
}
PHOTO_FLAGS_SQL = """
CREATE TABLE IF NOT EXISTS photo_flags (
    user_id INTEGER PRIMARY KEY, reason TEXT NOT NULL, note TEXT, reviewer TEXT NOT NULL,
    flagged_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class PhotoFlagIn(BaseModel):
    user_id: int
    reason: str = Field(pattern="^(" + "|".join(PHOTO_REASONS) + ")$")
    note: str | None = Field(None, max_length=500)
    reviewer: str = Field("reviewer", max_length=100)


@app.post("/api/photo-flag")
def save_photo_flag(payload: PhotoFlagIn):
    if "full_name" not in _people({payload.user_id})[payload.user_id]:
        raise HTTPException(404, "bunday odam yo'q")
    with adb(write=True) as conn:
        conn.executescript(PHOTO_FLAGS_SQL)
        conn.execute(
            "INSERT INTO photo_flags (user_id, reason, note, reviewer, flagged_at) VALUES (?,?,?,?,?)"
            " ON CONFLICT(user_id) DO UPDATE SET reason=excluded.reason, note=excluded.note,"
            " reviewer=excluded.reviewer, flagged_at=excluded.flagged_at",
            (
                payload.user_id,
                payload.reason,
                payload.note,
                payload.reviewer,
                datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
    return {"ok": True}


@app.delete("/api/photo-flag/{user_id}")
def clear_photo_flag(user_id: int):
    with adb(write=True) as conn:
        conn.executescript(PHOTO_FLAGS_SQL)
        conn.execute("DELETE FROM photo_flags WHERE user_id = ?", (user_id,))
    return {"ok": True}


def _photo_problems() -> list[dict[str, Any]]:
    """Manual flags first, then gallery groups of identical photos (each member once)."""
    rows: list[dict[str, Any]] = []
    if ANALYSIS_DB.is_file():
        with adb(write=True) as conn:
            conn.executescript(PHOTO_FLAGS_SQL)
            rows = [
                {**dict(r), "source": "manual"}
                for r in conn.execute("SELECT * FROM photo_flags ORDER BY flagged_at DESC")
            ]
    seen = {r["user_id"] for r in rows}
    # flagged by the worker at enrolment (RPT-6 14.1): app_state photo_dup:<id> in the production DB
    with db() as conn:
        if _cols(conn, "app_state"):
            for key, raw, saved in conn.execute(
                "SELECT key, value, saved_at FROM app_state WHERE substr(key, 1, 10) = 'photo_dup:'"
            ):
                uid = int(key[10:])
                if uid in seen:
                    continue
                seen.add(uid)
                others = ", ".join(
                    f"#{o['user_id']} ({o['sim']:.2f})" for o in json.loads(raw).get("others", [])
                )
                when = datetime.fromtimestamp(saved, UTC).strftime("%Y-%m-%d %H:%M:%S")
                rows.append(
                    {
                        "user_id": uid,
                        "reason": "duplicate",
                        "note": f"ro'yxatga olishda: {others}",
                        "reviewer": "ro'yxatga olish",
                        "flagged_at": when,
                        "source": "enrollment",
                    }
                )
    if GALLERY_JSON.is_file():
        for k, grp in enumerate(_gallery()["groups"], 1):
            if not grp.get("identical"):
                continue
            for uid in grp["members"]:
                if uid not in seen:
                    seen.add(uid)
                    rows.append(
                        {
                            "user_id": uid,
                            "reason": "duplicate",
                            "note": f"galereya: {k}-guruh",
                            "reviewer": "galereya",
                            "flagged_at": None,
                            "source": "gallery",
                        }
                    )
    people = _people({r["user_id"] for r in rows})
    for r in rows:
        r["person"] = people[r["user_id"]]
    return rows


@app.get("/api/photo-flags")
def photo_flags():
    return _photo_problems()


@app.get("/api/photo-flags.csv")
def photo_flags_csv():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["sammu_user_id", "id", "full_name", "reason", "source", "note", "flagged_at"])
    for r in _photo_problems():
        p = r["person"]
        w.writerow(
            [
                p.get("sammu_user_id"),
                r["user_id"],
                p.get("full_name"),
                PHOTO_REASON_NAMES.get(r["reason"], r["reason"]),
                r["source"],
                r["note"],
                r["flagged_at"],
            ]
        )
    # BOM so Excel opens Uzbek letters correctly
    return Response(
        "\ufeff" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="rasm-muammolari.csv"'},
    )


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
    ip = client_ip(request)
    mine = _login_fails.setdefault(ip, deque())
    for q in (mine, _login_fails_all):
        while q and now - q[0] > LOGIN_WINDOW_S:
            q.popleft()
    for k in [k for k, q in _login_fails.items() if not q and k != ip]:
        del _login_fails[k]  # keeps the table small
    if len(mine) >= LOGIN_MAX_FAILS or len(_login_fails_all) >= LOGIN_MAX_FAILS_TOTAL:
        first = (mine or _login_fails_all)[0]
        wait = int(LOGIN_WINDOW_S - (now - first)) + 1
        raise HTTPException(
            429, f"Juda ko'p urinish. {wait // 60 + 1} daqiqadan keyin qayta urining."
        )
    if not DASH_PASS or not _credentials_ok(payload.username, payload.password):
        mine.append(now)
        _login_fails_all.append(now)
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
        secure=_https(request),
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
