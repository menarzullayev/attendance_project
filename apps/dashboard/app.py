"""Accuracy review dashboard for the sammu attendance system.

A human opens a day, looks at each capture *before* being told who the system
thought it was, records a verdict, and the verdicts accumulate into precision
figures broken down by the exact quantities the thresholds act on — face size,
frontality, similarity, margin. That breakdown is the point: it turns threshold
tuning from guesswork into arithmetic.

Runs in its own virtualenv and touches the worker only through the SQLite file
and the snapshot directory, so it cannot disturb recognition. Binds to
127.0.0.1 — reach it over an SSH tunnel:

    ssh -p 22514 -L 8080:127.0.0.1:8080 attendance@faceid.sammu.uz
"""

from __future__ import annotations

import os
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query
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

_basic = HTTPBasic(auto_error=False)


def require_auth(
    credentials: Annotated[HTTPBasicCredentials | None, Depends(_basic)],
) -> None:
    if not DASH_PASS:
        return
    ok = credentials is not None and (
        secrets.compare_digest(credentials.username, DASH_USER)
        and secrets.compare_digest(credentials.password, DASH_PASS)
    )
    if not ok:
        raise HTTPException(
            status_code=401,
            detail="unauthorized",
            headers={"WWW-Authenticate": 'Basic realm="attendance review"'},
        )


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


@app.get("/", response_class=HTMLResponse)
def index():
    page = STATIC_DIR / "index.html"
    if not page.is_file():
        return JSONResponse({"error": "index.html missing"}, status_code=500)
    return HTMLResponse(page.read_text(encoding="utf-8"))


@app.get("/healthz")
def healthz():
    with db() as conn:
        n = conn.execute("SELECT COUNT(*) FROM recognition_events").fetchone()[0]
    return {"ok": True, "events": n, "db": str(DB_PATH)}
