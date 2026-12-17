"""Nightly accuracy analysis job.

    python -m analysis.run --out /home/attendance/review-data [--days 30] [--limit N]

1. online copy of the production DB into <out>/attendance-copy.db (the only read of it)
2. purge analysis rows, crops and labels older than --days (decision 0002.B9)
3. every not-yet-processed snapshot frame in the window goes through the production
   face pipeline with the quality gates off: all faces, embeddings, gallery match, crop
4. clustering, rule-based suspicious cases, accuracy report into <out>/analysis.db

Runs with the worker's settings (ATTENDANCE_ENV_FILE) so detection and recognition
models are exactly the production ones; only the two quality gates are disabled so
that gated faces are seen too (the production gate values are kept for the rules).
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from loguru import logger

from analysis import gallery, rules, store

CROP_MAX = 160


def _log(msg: str) -> None:
    logger.info(msg)


def _ts(seen_at: str) -> float:
    return (
        datetime.fromisoformat(seen_at.replace(" ", "T").replace("Z", "+00:00"))
        .replace(tzinfo=UTC)
        .timestamp()
    )


def production_thresholds() -> rules.Thresholds:
    from config.settings import get_settings

    s = get_settings()
    return rules.Thresholds(
        min_face_px=s.AI_MIN_FACE_PX,
        min_frontality=s.AI_MIN_FACE_FRONTALITY,
        match_sim=s.AI_CONFIDENCE_THRESHOLD,
        match_margin=s.AI_MATCH_MARGIN,
    )


def copy_db(src: Path, dst: Path) -> None:
    tmp = dst.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30)
    d = sqlite3.connect(tmp)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()
    tmp.replace(dst)


def load_events(copy: Path, cutoff_day: str) -> list[dict[str, Any]]:
    with store.connect(copy, write=False) as c:
        rows = c.execute(
            """
            SELECT e.id event_id, substr(replace(e.seen_at,'T',' '),1,10) day, e.seen_at,
                   e.camera_id, e.user_id, e.full_name user_name, e.snapshot_url,
                   m.bbox_x, m.bbox_y, m.bbox_w, m.bbox_h, m.similarity, m.margin
            FROM recognition_events e LEFT JOIN event_metrics m ON m.event_id = e.id
            WHERE substr(replace(e.seen_at,'T',' '),1,10) >= ?
            ORDER BY e.seen_at
            """,
            (cutoff_day,),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["ts"] = _ts(d["seen_at"])
        d["bbox"] = (d["bbox_x"], d["bbox_y"], d["bbox_w"], d["bbox_h"]) if d["bbox_w"] else None
        out.append(d)
    return out


def load_gallery(copy: Path) -> tuple[np.ndarray, list[int]]:
    with store.connect(copy, write=False) as c:
        rows = c.execute(
            "SELECT id, embedding FROM users WHERE embedding IS NOT NULL AND is_active = 1"
        ).fetchall()
    vecs, uids = [], []
    for r in rows:
        v = np.frombuffer(r["embedding"], dtype=np.float32)
        if v.shape[0] == 512:
            vecs.append(v)
            uids.append(int(r["id"]))
    g = rules.normalise(np.stack(vecs)) if vecs else np.zeros((0, 512), np.float32)
    return g, uids


def _crop(frame: np.ndarray, box: tuple[int, int, int, int], dst: Path) -> None:
    import cv2

    x, y, w, h = box
    pad = int(0.3 * max(w, h))
    fh, fw = frame.shape[:2]
    c = frame[max(0, y - pad) : min(fh, y + h + pad), max(0, x - pad) : min(fw, x + w + pad)]
    if c.size == 0:
        return
    s = CROP_MAX / max(c.shape[:2])
    if s < 1:
        c = cv2.resize(c, (int(c.shape[1] * s), int(c.shape[0] * s)), interpolation=cv2.INTER_AREA)
    dst.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(dst), c, [cv2.IMWRITE_JPEG_QUALITY, 85])


def extract(
    events: list[dict[str, Any]],
    db: Path,
    out: Path,
    snapshots: Path,
    gallery: np.ndarray,
    uids: list[int],
    limit: int | None,
) -> int:
    import cv2

    from pipeline.face_pipeline import FacePipeline

    with store.connect(db) as c:
        done = {r[0] for r in c.execute("SELECT event_id FROM frames")}
    # newest first: the oldest days are the next to be purged, and an interrupted or
    # --limit run should cover the most recent data
    todo = [e for e in reversed(events) if e["event_id"] not in done and e["snapshot_url"]]
    if limit is not None:
        todo = todo[:limit]
    total = len(todo)
    _log(f"extract: {total} new frames ({len(done)} already processed)")
    if not total:
        return 0
    pipe = FacePipeline()
    uid_index = {u: i for i, u in enumerate(uids)}
    t0 = last = time.monotonic()
    prefix = "/storage/snapshots/"
    with store.connect(db) as c:
        for n, e in enumerate(todo, 1):
            rel = (
                e["snapshot_url"][len(prefix) :]
                if e["snapshot_url"].startswith(prefix)
                else e["snapshot_url"]
            )
            path = (snapshots / rel).resolve()
            frame = (
                cv2.imread(str(path)) if path.is_relative_to(snapshots) and path.is_file() else None
            )
            if frame is None:
                c.execute(
                    "INSERT INTO frames (event_id, day, seen_at, camera_id, user_id, snapshot_rel, error) VALUES (?,?,?,?,?,?,?)",
                    (
                        e["event_id"],
                        e["day"],
                        e["seen_at"],
                        e["camera_id"],
                        e["user_id"],
                        rel,
                        "snapshot missing",
                    ),
                )
            else:
                dets = pipe.analyze(frame)
                boxes = [(d.bbox.x, d.bbox.y, d.bbox.w, d.bbox.h) for d in dets]
                ev_idx = rules.pick_event_face(boxes, e["bbox"])
                embs = (
                    rules.normalise(np.stack([d.embedding for d in dets]))
                    if dets
                    else np.zeros((0, 512), np.float32)
                )
                matches = rules.match_gallery(embs, gallery, uids)
                c.execute(
                    "INSERT INTO frames (event_id, day, seen_at, camera_id, user_id, snapshot_rel, n_faces) VALUES (?,?,?,?,?,?,?)",
                    (
                        e["event_id"],
                        e["day"],
                        e["seen_at"],
                        e["camera_id"],
                        e["user_id"],
                        rel,
                        len(dets),
                    ),
                )
                for i, (d, emb, m) in enumerate(zip(dets, embs, matches, strict=True)):
                    gi = uid_index.get(e["user_id"])
                    own = float(emb @ gallery[gi]) if gi is not None else None
                    crop_rel = f"{e['day']}/{e['event_id']}_{i}.jpg"
                    _crop(frame, boxes[i], out / "crops" / crop_rel)
                    c.execute(
                        "INSERT INTO faces (event_id, idx, x, y, w, h, face_px, det_score, frontality, emb,"
                        " is_event_face, top1_uid, top1_sim, top2_uid, top2_sim, event_user_sim, crop_rel)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            e["event_id"],
                            i,
                            *boxes[i],
                            min(boxes[i][2], boxes[i][3]),
                            d.detection_score,
                            d.frontality,
                            emb.tobytes(),
                            int(i == ev_idx),
                            m[0],
                            m[1],
                            m[2],
                            m[3],
                            own,
                            crop_rel,
                        ),
                    )
            if n % 25 == 0:
                c.commit()
            now = time.monotonic()
            if now - last >= 10 or n == total:
                last = now
                rate = n / max(now - t0, 1e-6)
                eta = (total - n) / rate if rate > 0 else float("nan")
                _log(
                    f"Progress: {n}/{total} ({100 * n / total:.1f}%) {rate:.1f} frames/s, ETA {eta / 60:.1f} min, day {e['day']}"
                )
    return total


def load_faces(db: Path, cutoff_day: str) -> list[dict[str, Any]]:
    with store.connect(db, write=False) as c:
        rows = c.execute(
            "SELECT f.* FROM faces f JOIN frames fr ON fr.event_id = f.event_id WHERE fr.day >= ? ORDER BY f.id",
            (cutoff_day,),
        ).fetchall()
    faces = []
    for r in rows:
        d = dict(r)
        d["emb"] = np.frombuffer(d.pop("emb"), dtype=np.float32)
        faces.append(d)
    return faces


def analyse(
    events: list[dict[str, Any]], db: Path, copy: Path, cutoff_day: str, t: rules.Thresholds
) -> dict[str, Any]:
    faces = load_faces(db, cutoff_day)
    processed = {f["event_id"] for f in faces}
    with store.connect(db, write=False) as c:
        processed |= {
            r[0] for r in c.execute("SELECT event_id FROM frames WHERE day >= ?", (cutoff_day,))
        }
    evs = [e for e in events if e["event_id"] in processed]
    gated = [f for f in faces if rules.passes_gates(f, t) or f["is_event_face"]]
    _log(f"cluster: {len(gated)} faces")
    labels = (
        rules.cluster(np.stack([f["emb"] for f in gated]), t.same_person_sim)
        if gated
        else np.zeros(0, np.int64)
    )
    face_cluster = {f["id"]: int(cid) for f, cid in zip(gated, labels, strict=True)}
    user_of_event = {e["event_id"]: e["user_id"] for e in events}
    summary = rules.summarise_clusters(gated, labels, user_of_event)
    cases = rules.find_suspicious(evs, faces, face_cluster, t)

    seen = {e["event_id"]: e["seen_at"] for e in events}
    with store.connect(db) as c:
        c.execute("DELETE FROM clusters")
        c.execute("DELETE FROM cluster_summary")
        c.executemany(
            "INSERT INTO clusters (face_id, cluster_id) VALUES (?,?)", face_cluster.items()
        )
        span: dict[int, list[str]] = {}
        for f, cid in zip(gated, labels, strict=True):
            span.setdefault(int(cid), []).append(seen.get(f["event_id"], ""))
        c.executemany(
            "INSERT INTO cluster_summary (cluster_id, size, n_events, n_users, top_uid, top_share, first_seen, last_seen)"
            " VALUES (?,?,?,?,?,?,?,?)",
            [
                (
                    s["cluster_id"],
                    s["size"],
                    s["n_events"],
                    s["n_users"],
                    s["top_uid"],
                    s["top_share"],
                    min(span[s["cluster_id"]]),
                    max(span[s["cluster_id"]]),
                )
                for s in summary
            ],
        )
        c.execute("DELETE FROM suspicious")
        c.executemany(
            "INSERT INTO suspicious (kind, day, event_id, face_id, score, detail) VALUES (?,?,?,?,?,?)",
            [
                (
                    k["kind"],
                    k["day"],
                    k["event_id"],
                    k["face_id"],
                    k["score"],
                    json.dumps(k["detail"]),
                )
                for k in cases
            ],
        )
        flabels = [
            dict(r)
            for r in c.execute(
                "SELECT l.label, (SELECT kind FROM suspicious s WHERE s.face_id = l.face_id LIMIT 1) case_kind FROM face_labels l"
            )
        ]
    with store.connect(copy, write=False) as c:
        verdicts = [
            r[0]
            for r in c.execute(
                "SELECT v.verdict FROM review_verdicts v JOIN recognition_events e ON e.id = v.event_id"
                " WHERE substr(replace(e.seen_at,'T',' '),1,10) >= ?",
                (cutoff_day,),
            )
        ]
        verdicts_all = [r[0] for r in c.execute("SELECT verdict FROM review_verdicts")]
    person_days = len({(e["day"], e["user_id"]) for e in evs})
    # Precision and FAR use every verdict ever given: verdicts are not purged with the
    # snapshots, and the window alone usually holds too few of them to mean anything.
    report = rules.accuracy_report(verdicts_all, cases, flabels, person_days)
    report["window_verdicts"] = dict(Counter(verdicts))
    report["events_in_window"] = len(evs)
    dups = sum(1 for k in cases if k["kind"] == "duplicate")
    report["duplicate_share"] = round(dups / len(evs), 4) if evs else None
    report["window_from"] = cutoff_day
    report["frames"] = len(processed)
    report["faces"] = len(faces)
    report["clusters"] = len(summary)
    report["mixed_clusters"] = sum(1 for s in summary if s["n_users"] > 1)
    report["thresholds"] = t.__dict__
    return report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--days", type=int, default=30)
    p.add_argument(
        "--limit", type=int, default=None, help="process at most N new frames (smoke runs)"
    )
    a = p.parse_args(argv)

    from config.settings import get_settings

    t = production_thresholds()  # production gate values, before switching the gates off below
    os.environ["AI_MIN_FACE_PX"] = "0"
    os.environ["AI_MIN_FACE_FRONTALITY"] = "0"
    get_settings.cache_clear()
    s = get_settings()

    out: Path = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    db, copy = out / "analysis.db", out / "attendance-copy.db"
    cutoff_day = (datetime.now(UTC) - timedelta(days=a.days)).strftime("%Y-%m-%d")
    t0 = time.monotonic()

    _log(f"[1/5] copy {s.DB_PATH} -> {copy}")
    copy_db(Path(s.DB_PATH), copy)
    store.init(db)
    _log(f"[2/5] purge before {cutoff_day}")
    with store.connect(db) as c:
        removed = store.purge_before(c, cutoff_day, out / "crops")
    _log(f"    removed {removed} frames")
    events = load_events(copy, cutoff_day)
    gallery_vecs, uids = load_gallery(copy)
    _log(f"[3/5] extract: {len(events)} events in window, gallery {len(uids)} users")
    n_new = extract(
        events, db, out, Path(s.STORAGE_LOCAL_PATH).resolve(), gallery_vecs, uids, a.limit
    )
    _log("[4/5] cluster + suspicious cases")
    report = analyse(events, db, copy, cutoff_day, t)
    try:  # secondary output: a failure here must not lose the accuracy report
        g = gallery.write(
            gallery_vecs, uids, out, Path(s.STORAGE_LOCAL_PATH).resolve().parent / "reference"
        )
        _log(
            f"    gallery: {g['stats']['pairs_lookalike']} look-alike pairs, {len(g['groups'])} groups"
        )
    except Exception:
        logger.exception("gallery similarity failed")
    report["generated_at"] = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    report["new_frames"] = n_new
    _log(
        f"[5/5] report: {json.dumps({k: report[k] for k in ('precision', 'far', 'frr_estimated', 'cases')})}"
    )
    with store.connect(db) as c:
        c.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('report', ?)", (json.dumps(report),)
        )
        c.execute(
            "INSERT OR REPLACE INTO report_history (day, report) VALUES (?, ?)",
            (report["generated_at"][:10], json.dumps(report)),
        )
    _log(f"done in {time.monotonic() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
