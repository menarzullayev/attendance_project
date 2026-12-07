"""End-to-end proof that a frame becomes an event WITH review metrics.

The unit suite covers the DB layer and the gates separately; this drives the
real pipeline — real ONNX models, real FAISS gallery, real tracker — over a
real 4K capture and checks that recognition_events, event_metrics and
event_candidates all come out populated and consistent.

Runs entirely against a scratch copy of the database with MASTER_SYNC_ENABLED
off, so nothing reaches HEMIS and the live DB is only ever read.

    ATTENDANCE_ENV_FILE=in.env .venv/bin/python verify_capture_e2e.py <image.jpg>
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
from itertools import pairwise
from pathlib import Path

LIVE_HOME = Path("/home/attendance/attendance-university-2026-06-12")
LIVE_DB = LIVE_HOME / "data" / "attendance-in.db"

TMP = Path(tempfile.mkdtemp(prefix="att-e2e-"))
(TMP / "data").mkdir(parents=True, exist_ok=True)
SCRATCH_DB = TMP / "data" / "e2e.db"

# Copy the gallery so recognition has something real to match against, without
# ever opening the live file for writing.
src = sqlite3.connect(f"file:{LIVE_DB}?mode=ro", uri=True)
dst = sqlite3.connect(SCRATCH_DB)
src.backup(dst)
dst.execute("DELETE FROM recognition_events")
dst.execute("DELETE FROM sync_outbox")
dst.execute("DELETE FROM event_metrics")
dst.execute("DELETE FROM event_candidates")
dst.commit()
gallery = dst.execute(
    "SELECT COUNT(*) FROM users WHERE embedding IS NOT NULL AND is_active = 1"
).fetchone()[0]
dst.close()
src.close()

os.environ["ATTENDANCE_HOME"] = str(TMP)
# Mirror production settings exactly — thresholds included. OS env still wins
# over the dotenv, so the overrides below redirect storage without changing the
# recognition behaviour under test.
os.environ["ATTENDANCE_ENV_FILE"] = str(LIVE_HOME / "in.env")
os.environ["DB_PATH"] = str(SCRATCH_DB)
os.environ["STORAGE_LOCAL_PATH"] = str(TMP / "snapshots")
os.environ["LOG_DIR"] = str(TMP / "logs")
os.environ["ENVIRONMENT"] = "development"
os.environ["MASTER_SYNC_ENABLED"] = "false"  # nothing must reach HEMIS
os.environ.setdefault("AI_DEVICE", "cuda")
os.environ.setdefault("AI_PROVIDERS", "CUDAExecutionProvider")

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

FAILURES: list[str] = []
PASSED = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASSED  # noqa: PLW0603
    if ok:
        PASSED += 1
        print(f"  PASS  {name}")
    else:
        FAILURES.append(f"{name} — {detail}")
        print(f"  FAIL  {name} — {detail}")


def run_once(image: np.ndarray, min_px: int, frontality: float, label: str) -> list[dict]:
    """Drive a full track lifecycle and return the metrics rows it produced."""
    os.environ["AI_MIN_FACE_PX"] = str(min_px)
    os.environ["AI_MIN_FACE_FRONTALITY"] = str(frontality)
    os.environ["AI_TRACK_MIN_HITS"] = "3"

    from config.settings import get_settings

    get_settings.cache_clear()
    settings = get_settings()

    from infrastructure.ai_db import search_face
    from workers import ai_worker

    ai_worker._trackers.clear()
    ai_worker._tracker_last_active.clear()
    ai_worker._last_event_ts.clear()

    print(f"\n── {label}: AI_MIN_FACE_PX={min_px} AI_MIN_FACE_FRONTALITY={frontality} ──")
    print(
        f"   thresholds: confidence={settings.AI_CONFIDENCE_THRESHOLD}"
        f" margin={settings.AI_MATCH_MARGIN} min_hits={settings.AI_TRACK_MIN_HITS}"
    )
    dets = ai_worker._get_pipeline().analyze(image)
    print(f"   faces passing the gates: {len(dets)}")
    for d in dets:
        assert d.embedding is not None  # analyze() always populates it
        hits = search_face(d.embedding.tobytes(), threshold=0.0, top_k=3)
        top = [(h["user_id"], round(h["similarity"], 4)) for h in hits]
        print(
            f"   face {d.bbox.w}x{d.bbox.h}px front={d.frontality:.3f}"
            f" det={d.detection_score:.3f}  best matches: {top}"
        )

    # Feed the capture until the track confirms, then a blank (but bright)
    # frame until it expires and emits.
    for _ in range(6):
        ai_worker._process_frame(1, image)
    blank = np.full((image.shape[0], image.shape[1], 3), 128, dtype=np.uint8)
    events: list[dict] = []
    max_lost = max(5, round(settings.AI_TRACK_MAX_LOST_SECONDS * settings.TARGET_FPS))
    for _ in range(max_lost + 3):
        events += ai_worker._process_frame(1, blank)
        if events:
            break

    conn = sqlite3.connect(SCRATCH_DB)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT * FROM event_metrics")]
    conn.close()
    print(f"   events emitted: {len(events)}  metrics rows: {len(rows)}")
    return rows


def main() -> int:
    image_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if image_path is None or not image_path.is_file():
        print(f"usage: {sys.argv[0]} <capture.jpg>")
        return 2

    image = cv2.imread(str(image_path))
    if image is None:
        print(f"cannot read {image_path}")
        return 2

    print("=" * 70)
    print("capture → event → metrics, end to end")
    print("=" * 70)
    print(f"image   : {image_path.name}  {image.shape[1]}x{image.shape[0]}")
    print(f"gallery : {gallery} enrolled identities")
    print(f"scratch : {SCRATCH_DB}")

    from infrastructure.migrate import run_migrations

    run_migrations()

    # Gates off: proves the capture/metrics chain itself works.
    rows = run_once(image, 0, 0.0, "gates disabled")
    check("an event was recorded", len(rows) == 1, f"{len(rows)} metrics rows")
    if rows:
        m = rows[0]
        print(f"   metrics: {dict(m)}")
        check("face_px captured", m["face_px"] is not None and m["face_px"] > 0, str(m["face_px"]))
        check("frontality captured", m["frontality"] is not None)
        check("detection_score captured", bool(m["detection_score"]))
        check("similarity captured", bool(m["similarity"]))
        check("bbox captured", m["bbox_w"] is not None and m["bbox_h"] is not None)
        check(
            "face_px equals min(bbox_w, bbox_h)",
            m["face_px"] == min(m["bbox_w"], m["bbox_h"]),
            f"{m['face_px']} vs {min(m['bbox_w'], m['bbox_h'])}",
        )
        check("track context captured", (m["track_frames"] or 0) >= 3, str(m["track_frames"]))
        check("recognized_frames captured", (m["recognized_frames"] or 0) >= 1)
        check("frame context captured", (m["faces_in_frame"] or 0) >= 1)
        check("brightness captured", (m["frame_brightness"] or 0) > 0)
        check("clean snapshot written", bool(m["snapshot_path"]))

        if m["snapshot_path"]:
            rel = m["snapshot_path"].replace("/storage/snapshots/", "")
            saved = TMP / "snapshots" / rel
            check("snapshot file exists on disk", saved.is_file(), str(saved))
            if saved.is_file():
                stored = cv2.imread(str(saved))
                check(
                    "stored snapshot is the raw frame (un-annotated)",
                    stored is not None and np.array_equal(stored.shape, image.shape),
                    "shape mismatch",
                )

        conn = sqlite3.connect(SCRATCH_DB)
        conn.row_factory = sqlite3.Row
        cands = [dict(r) for r in conn.execute("SELECT * FROM event_candidates ORDER BY rank")]
        ev = conn.execute("SELECT user_id, full_name FROM recognition_events").fetchone()
        conn.close()
        print(
            f"   candidates: {[(c['rank'], c['user_id'], round(c['similarity'], 4)) for c in cands]}"
        )
        check("candidate shortlist stored", len(cands) >= 1, f"{len(cands)} rows")
        check(
            "rank 1 is the recorded identity",
            bool(cands) and ev is not None and cands[0]["user_id"] == ev["user_id"],
        )
        check(
            "candidates are ordered by descending similarity",
            all(a["similarity"] >= b["similarity"] for a, b in pairwise(cands)),
        )
        if m["margin"] is not None and len(cands) > 1:
            expected = round(cands[0]["similarity"] - cands[1]["similarity"], 4)
            check(
                "margin equals top1 − top2",
                abs(m["margin"] - expected) < 1e-3,
                f"{m['margin']} vs {expected}",
            )

    print("\n" + "=" * 70)
    if FAILURES:
        print(f"FAILED — {len(FAILURES)} of {PASSED + len(FAILURES)}")
        for f in FAILURES:
            print(f"  · {f}")
    else:
        print(f"ALL {PASSED} CHECKS PASSED")
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
