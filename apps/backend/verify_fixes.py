"""Standalone checks for the P0/P1/P2 fixes. Run with the project venv:

    ATTENDANCE_HOME=/tmp/att-verify .venv/bin/python verify_fixes.py

Exits non-zero on the first failure. Intentionally dependency-light so it can
run on the live box without pytest installed.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="att-verify-"))
os.environ["ATTENDANCE_HOME"] = str(_TMP)
os.environ["ATTENDANCE_ENV_FILE"] = str(_TMP / "does-not-exist.env")
os.environ["ENVIRONMENT"] = "development"
os.environ["DB_PATH"] = str(_TMP / "verify.db")
os.environ["STORAGE_LOCAL_PATH"] = str(_TMP / "snapshots")
os.environ["LOG_DIR"] = str(_TMP / "logs")

sys.path.insert(0, str(Path(__file__).resolve().parent))

_FAILURES: list[str] = []
_PASSED = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global _PASSED  # noqa: PLW0603
    if condition:
        _PASSED += 1
        print(f"  PASS  {name}")
    else:
        _FAILURES.append(f"{name} — {detail}")
        print(f"  FAIL  {name} — {detail}")


# ─────────────────────────────────────────────────────────────────────────────
# P0-2 — {"ok": false} on HTTP 200 must not read as success
# ─────────────────────────────────────────────────────────────────────────────
def test_p0_2_ok_false() -> None:
    print("\nP0-2  visit-api response interpretation")
    import httpx

    from infrastructure.yii2.visit_sync import interpret_visit_response

    def resp(status: int, body: str, json_ct: bool = True) -> httpx.Response:
        headers = {"content-type": "application/json"} if json_ct else {}
        return httpx.Response(status_code=status, text=body, headers=headers)

    ok, msg, visit_id = interpret_visit_response(
        resp(200, '{"ok": false, "result": "Error saving data"}')
    )
    check("ok:false + HTTP 200 → failure", ok is False, f"got ok={ok}")
    check("ok:false keeps the reason", "Error saving data" in msg, f"msg={msg!r}")

    ok, _msg, visit_id = interpret_visit_response(resp(200, '{"ok": true, "visit_id": 4242}'))
    check("ok:true → success", ok is True)
    check("visit_id parsed", visit_id == 4242, f"visit_id={visit_id}")

    ok, msg, _ = interpret_visit_response(
        resp(200, "<!DOCTYPE html><html>maintenance</html>", False)
    )
    check("HTML body on 200 → failure", ok is False, f"msg={msg!r}")

    ok, msg, _ = interpret_visit_response(resp(503, "<html>unavailable</html>", False))
    check("HTTP 503 → failure", ok is False)

    # A reply with neither ok nor visit_id is still a 2xx write; stay permissive.
    ok, _msg, visit_id = interpret_visit_response(resp(200, "{}"))
    check("bare {} on 200 → success, no visit_id", ok is True and visit_id is None)


# ─────────────────────────────────────────────────────────────────────────────
# P1-3 — dedupe window must not swallow a whole day
# ─────────────────────────────────────────────────────────────────────────────
def test_p1_3_dedupe_window() -> None:
    print("\nP1-3  exists_recent_event date comparison")
    from infrastructure.ai_db import exists_recent_event

    db = os.environ["DB_PATH"]
    conn = sqlite3.connect(db)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS recognition_events (
               id TEXT PRIMARY KEY, user_id INTEGER, full_name TEXT, role TEXT,
               seen_at TEXT, camera_id INTEGER, confidence REAL,
               snapshot_url TEXT, status TEXT, synced_at TEXT)"""
    )
    conn.execute("DELETE FROM recognition_events")
    # Same calendar day, hours ago — the old text comparison called this "recent".
    conn.execute(
        "INSERT INTO recognition_events (id,user_id,full_name,role,seen_at,camera_id,"
        "confidence,status) VALUES ('e1',777,'x','staff',"
        "strftime('%Y-%m-%dT%H:%M:%SZ','now','-6 hours'),1,0.9,'pending')"
    )
    # A genuinely recent one for the positive case.
    conn.execute(
        "INSERT INTO recognition_events (id,user_id,full_name,role,seen_at,camera_id,"
        "confidence,status) VALUES ('e2',888,'y','staff',"
        "strftime('%Y-%m-%dT%H:%M:%SZ','now','-3 seconds'),1,0.9,'pending')"
    )
    conn.commit()
    conn.close()

    check(
        "6h-old same-day event is NOT 'recent'",
        exists_recent_event(777, 1, 10) is False,
        "old event still blocks new visits (day-long dedupe bug)",
    )
    check("3s-old event IS 'recent'", exists_recent_event(888, 1, 10) is True)
    check("different camera does not match", exists_recent_event(888, 2, 10) is False)


# ─────────────────────────────────────────────────────────────────────────────
# P2-10 — delivered events survive as an audit trail; purge ages them out
# ─────────────────────────────────────────────────────────────────────────────
def test_p2_10_audit_trail() -> None:
    print("\nP2-10  mark_synced keeps a local record")
    from uuid import uuid4

    from infrastructure.ai_db import mark_synced, purge_synced_events

    db = os.environ["DB_PATH"]
    conn = sqlite3.connect(db)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS sync_outbox (
               id TEXT PRIMARY KEY, event_id TEXT UNIQUE, payload TEXT, status TEXT,
               retry_count INTEGER DEFAULT 0, last_error TEXT,
               created_at TEXT DEFAULT (CURRENT_TIMESTAMP), sent_at TEXT, next_retry_at TEXT)"""
    )
    ob_id, ev_id = str(uuid4()), str(uuid4())
    conn.execute("DELETE FROM sync_outbox")
    conn.execute(
        "INSERT INTO recognition_events (id,user_id,full_name,role,seen_at,camera_id,"
        "confidence,status) VALUES (?,1,'z','staff',"
        "strftime('%Y-%m-%dT%H:%M:%SZ','now'),1,0.9,'pending')",
        (ev_id,),
    )
    conn.execute(
        "INSERT INTO sync_outbox (id,event_id,payload,status) VALUES (?,?,'{}','pending')",
        (ob_id, ev_id),
    )
    conn.commit()
    conn.close()

    mark_synced([__import__("uuid").UUID(ob_id)])

    conn = sqlite3.connect(db)
    outbox_left = conn.execute("SELECT COUNT(*) FROM sync_outbox WHERE id=?", (ob_id,)).fetchone()[
        0
    ]
    row = conn.execute(
        "SELECT status, synced_at FROM recognition_events WHERE id=?", (ev_id,)
    ).fetchone()
    conn.close()

    check("outbox row removed after delivery", outbox_left == 0)
    check("event row retained", row is not None, "event was deleted — no audit trail")
    check("event marked synced", row is not None and row[0] == "synced", f"row={row}")
    check("synced_at stamped", row is not None and bool(row[1]))

    check("fresh synced event survives purge", purge_synced_events(90) == 0)

    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE recognition_events SET seen_at = strftime('%Y-%m-%dT%H:%M:%SZ','now','-200 days')"
        " WHERE id=?",
        (ev_id,),
    )
    conn.commit()
    conn.close()
    check("200-day-old synced event purged", purge_synced_events(90) == 1)


# ─────────────────────────────────────────────────────────────────────────────
# P0-1 — the sync worker only claims rows ai_worker is done with
# ─────────────────────────────────────────────────────────────────────────────
def test_p0_1_outbox_claim() -> None:
    print("\nP0-1  outbox fetch ownership rules")
    from infrastructure.ai_db import fetch_pending_outbox

    db = os.environ["DB_PATH"]
    conn = sqlite3.connect(db)
    conn.execute("DELETE FROM sync_outbox")
    rows = [
        # (id, next_retry_at, created_at, should_be_claimed)
        ("due", "datetime('now','-1 minutes')", "datetime('now','-1 hours')", True),
        ("not-due", "datetime('now','+10 minutes')", "datetime('now','-1 hours')", False),
        ("fresh-inflight", "NULL", "datetime('now')", False),
        ("orphaned", "NULL", "datetime('now','-30 minutes')", True),
    ]
    for i, (name, nra, created, _) in enumerate(rows):
        conn.execute(
            f"INSERT INTO sync_outbox (id,event_id,payload,status,next_retry_at,created_at)"  # nosec B608
            f" VALUES (?,?,'{{}}','pending',{nra},{created})",
            (name, f"ev{i}"),
        )
    conn.commit()
    conn.close()

    claimed = {r["id"] for r in fetch_pending_outbox(limit=50)}
    for name, _nra, _created, expected in rows:
        check(
            f"{'claims' if expected else 'skips'} {name!r}",
            (name in claimed) is expected,
            f"claimed={sorted(claimed)}",
        )


# ─────────────────────────────────────────────────────────────────────────────
# P2-6 / P2-7 — tracker ageing, promotion and wall-clock expiry
# ─────────────────────────────────────────────────────────────────────────────
def test_tracker() -> None:
    print("\nP2-6/P2-7  BYTETracker ageing + expiry")
    from pipeline.bytetrack import BYTETracker

    box = (100, 100, 50, 50)

    # Tentative tracks must age even on frames with no detections at all.
    trk = BYTETracker(max_lost=3, min_hits=10)
    trk.update([box])
    check("tentative track created", len(trk._tentative) == 1)
    for _ in range(5):
        trk.update([])  # empty frames — previously skipped ageing entirely
    check(
        "idle tentative track aged out",
        len(trk._tentative) == 0,
        f"{len(trk._tentative)} stale tentative track(s) left behind",
    )

    # Promotion must happen even when no detection is left unmatched.
    trk = BYTETracker(max_lost=100, min_hits=3)
    for _ in range(4):
        trk.update([box])
    check("track promoted to confirmed", len(trk._confirmed) == 1, f"conf={len(trk._confirmed)}")

    # Frame budget expiry still works.
    trk = BYTETracker(max_lost=2, min_hits=1)
    trk.update([box])
    expired: list = []
    for _ in range(5):
        _active, exp = trk.update([])
        expired += exp
    check("confirmed track expires on frame budget", len(expired) == 1, f"expired={len(expired)}")

    # Wall-clock expiry fires even when the frame budget is far from spent.
    trk = BYTETracker(max_lost=10_000, min_hits=1, max_lost_seconds=0.3)
    trk.update([box])
    time.sleep(0.4)
    _active, exp = trk.update([])
    check("wall-clock grace period expires the track", len(exp) == 1, f"expired={len(exp)}")

    # flush() hands back open confirmed tracks instead of dropping them.
    trk = BYTETracker(max_lost=10_000, min_hits=1)
    trk.update([box])
    pending = trk.flush()
    check("flush returns open confirmed tracks", len(pending) == 1, f"pending={len(pending)}")
    check("flush clears tracker state", not trk._confirmed and not trk._tentative)


# ─────────────────────────────────────────────────────────────────────────────
# P1-4 — near-tie matches are rejected
# ─────────────────────────────────────────────────────────────────────────────
def test_p1_4_margin() -> None:
    print("\nP1-4  ambiguous match rejection + review metrics capture")
    import numpy as np

    from pipeline.bytetrack import STrack
    from pipeline.face_pipeline import BBox, FaceDetection
    from workers import ai_worker

    frame = np.zeros((64, 64, 3), dtype=np.uint8)
    det = FaceDetection(
        bbox=BBox(10, 20, 90, 120),
        landmarks=None,
        detection_score=0.71,
        embedding=np.ones(512, dtype=np.float32),
        frontality=0.83,
    )
    original = ai_worker.search_face

    def fake(_emb, threshold=0.0, top_k=1):
        return [
            {
                "user_id": 1,
                "sammu_user_id": 1,
                "full_name": "A",
                "role": "staff",
                "has_sammu_mapping": True,
                "similarity": 0.46,
            },
            {
                "user_id": 2,
                "sammu_user_id": 2,
                "full_name": "B",
                "role": "staff",
                "has_sammu_mapping": True,
                "similarity": 0.44,
            },
            {
                "user_id": 3,
                "sammu_user_id": 3,
                "full_name": "C",
                "role": "staff",
                "has_sammu_mapping": True,
                "similarity": 0.41,
            },
        ]

    def new_track() -> STrack:
        return STrack(np.array([0, 0, 10, 10], dtype=np.float32))

    ai_worker.search_face = fake
    try:
        track = new_track()
        ai_worker._update_recognition(track, det, frame, 1, 0.40, margin=0.05)
        check("near-tie rejected (gap 0.02 < margin 0.05)", track.recognized is False)
        check("rejected match records no metrics", track.recognized_frames == 0)

        track = new_track()
        ai_worker._update_recognition(track, det, frame, 1, 0.40, margin=0.01)
        check("clear-enough match accepted (gap 0.02 > margin 0.01)", track.recognized is True)
        check("winning identity assigned", track.user_id == 1, f"user_id={track.user_id}")

        track = new_track()
        ai_worker._update_recognition(
            track, det, frame, 1, 0.40, margin=0.0, faces_in_frame=4, frame_brightness=88.5
        )
        check("margin=0 disables the check", track.recognized is True)

        # ── acceptance threshold is applied by us, not by the search ──
        probe = new_track()
        ai_worker._update_recognition(probe, det, frame, 1, 0.50, margin=0.0)
        check("top-1 below threshold is rejected", probe.recognized is False)

        # A runner-up *under* the threshold must still register as a near-tie.
        # The old threshold-filtered search hid it, so the margin check never
        # fired on exactly the most ambiguous matches.
        def fake_low_runner_up(_emb, threshold=0.0, top_k=1):
            return [
                {
                    "user_id": 1,
                    "sammu_user_id": 1,
                    "full_name": "A",
                    "role": "staff",
                    "has_sammu_mapping": True,
                    "similarity": 0.46,
                },
                {
                    "user_id": 2,
                    "sammu_user_id": 2,
                    "full_name": "B",
                    "role": "staff",
                    "has_sammu_mapping": True,
                    "similarity": 0.44,
                },
            ]

        ai_worker.search_face = fake_low_runner_up
        probe = new_track()
        ai_worker._update_recognition(probe, det, frame, 1, 0.45, margin=0.05)
        check(
            "near-tie caught when runner-up is below threshold",
            probe.recognized is False,
            "0.46 over 0.44 accepted despite a 0.02 gap",
        )
        ai_worker.search_face = fake

        # ── metrics captured alongside the decision ──
        check("top-3 candidates stored", len(track.best_candidates) == 3)
        check(
            "candidates ranked in order",
            [c["rank"] for c in track.best_candidates] == [1, 2, 3]
            and [c["user_id"] for c in track.best_candidates] == [1, 2, 3],
        )
        check("margin computed", abs(track.best_margin - 0.02) < 1e-6, f"{track.best_margin}")
        check("detection bbox kept", track.best_bbox == (10, 20, 90, 120), f"{track.best_bbox}")
        check("frontality kept", abs(track.best_frontality - 0.83) < 1e-6)
        check("detection score kept", abs(track.best_det_score - 0.71) < 1e-6)
        check("frame context kept", track.best_faces_in_frame == 4)
        check("brightness kept", abs(track.best_frame_brightness - 88.5) < 1e-6)

        # A second, weaker frame must extend the stats without stealing "best".
        weaker = FaceDetection(
            bbox=BBox(0, 0, 10, 10),
            landmarks=None,
            detection_score=0.5,
            embedding=np.ones(512, dtype=np.float32),
            frontality=0.1,
        )

        def fake_low(_emb, threshold=0.0, top_k=1):
            return [
                {
                    "user_id": 1,
                    "sammu_user_id": 1,
                    "full_name": "A",
                    "role": "staff",
                    "has_sammu_mapping": True,
                    "similarity": 0.41,
                }
            ]

        ai_worker.search_face = fake_low
        ai_worker._update_recognition(track, weaker, frame, 1, 0.40, margin=0.0)
        check("recognized frames counted", track.recognized_frames == 2)
        check("sim_min tracks the low frame", abs(track.sim_min - 0.41) < 1e-6)
        check("sim_max keeps the high frame", abs(track.sim_max - 0.46) < 1e-6)
        check("best bbox unchanged by weaker frame", track.best_bbox == (10, 20, 90, 120))

        metrics = ai_worker._review_metrics(track, "evt-1")
        check("metrics row: face_px = min(w,h)", metrics["face_px"] == 90, f"{metrics['face_px']}")
        check(
            "metrics row: sim_avg", abs(metrics["sim_avg"] - 0.435) < 1e-3, f"{metrics['sim_avg']}"
        )
        check("metrics row: recognized_frames", metrics["recognized_frames"] == 2)
        check("metrics row: event_id", metrics["event_id"] == "evt-1")
    finally:
        ai_worker.search_face = original


# ─────────────────────────────────────────────────────────────────────────────
# P1-5 — enrollment appends to the index instead of forcing a rebuild
# ─────────────────────────────────────────────────────────────────────────────
def test_p1_5_incremental_index() -> None:
    print("\nP1-5  incremental FAISS add")
    import numpy as np

    from infrastructure import ai_db

    store = ai_db.FAISSStore()
    store._meta = [
        {
            "user_id": 1,
            "sammu_user_id": 1,
            "has_sammu_mapping": True,
            "full_name": "A",
            "role": "staff",
            "group_id": None,
        }
    ]
    store._index = np.eye(1, 512, dtype=np.float32)
    store._dirty = False

    vec = np.zeros(512, dtype=np.float32)
    vec[5] = 1.0
    new_meta = {
        "user_id": 2,
        "sammu_user_id": 2,
        "has_sammu_mapping": True,
        "full_name": "B",
        "role": "staff",
        "group_id": None,
    }

    check("new user appended in place", store.add_user(new_meta, vec.tobytes()) is True)
    check("index grew by one", len(store._meta) == 2)
    check("no rebuild scheduled", store._dirty is False)

    hits = store.search(vec.tobytes(), threshold=0.5, top_k=1)
    check("appended vector is searchable", bool(hits) and hits[0]["user_id"] == 2, f"hits={hits}")

    check(
        "re-enrolling an existing user falls back", store.add_user(new_meta, vec.tobytes()) is False
    )
    store._dirty = True
    check(
        "dirty index defers to the pending rebuild",
        store.add_user({**new_meta, "user_id": 3}, vec.tobytes()) is False,
    )
    check(
        "wrong-dimension vector rejected",
        store.add_user({**new_meta, "user_id": 4}, np.zeros(8, dtype=np.float32).tobytes())
        is False,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Face quality gates — minimum size + frontality
# ─────────────────────────────────────────────────────────────────────────────
def test_quality_gates() -> None:
    print("\nGATES  minimum face size + frontality")
    import numpy as np

    from pipeline import face_pipeline as fp
    from pipeline.detector_registry import DetectionResult

    # ── frontality metric ──
    def lmk(nose_x: float, nose_y: float = 50.0) -> np.ndarray:
        return np.array(
            [[0.0, 0.0], [100.0, 0.0], [nose_x, nose_y], [20.0, 90.0], [80.0, 90.0]],
            dtype=np.float32,
        )

    check("nose centred → frontality 1.0", abs(fp.frontality(lmk(50)) - 1.0) < 1e-6)
    check("nose on an eye → 0.0", abs(fp.frontality(lmk(0))) < 1e-6)
    check("nose at 25% → 0.5", abs(fp.frontality(lmk(25)) - 0.5) < 1e-6)
    check("beyond the eye clamps at 0", fp.frontality(lmk(-40)) == 0.0)

    # Head roll must not look like yaw: rotate a frontal face by 40°.
    a = np.deg2rad(40.0)
    rot = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]], dtype=np.float32)
    rolled = (lmk(50) @ rot.T).astype(np.float32)
    check(
        "40° head roll still reads as frontal",
        abs(fp.frontality(rolled) - 1.0) < 1e-5,
        f"got {fp.frontality(rolled):.4f}",
    )
    degenerate = np.zeros((5, 2), dtype=np.float32)
    check("degenerate landmarks → 0.0", fp.frontality(degenerate) == 0.0)

    # ── gates inside analyze() ──
    class _Stub:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    class _FakeDetector:
        def __init__(self, dets):
            self._dets = dets

        def detect(self, _frame):
            return self._dets

    class _FakeRecognizer:
        calls = 0

        def get_embedding(self, _aligned):
            _FakeRecognizer.calls += 1
            return np.ones(512, dtype=np.float32)

    frontal = lmk(50)
    profile = lmk(8)
    dets = [
        DetectionResult(0, 0, 200, 200, 0.9, frontal),  # big + frontal  → keep
        DetectionResult(0, 0, 30, 30, 0.9, frontal),  # too small      → drop
        DetectionResult(0, 0, 200, 200, 0.9, profile),  # profile        → drop
    ]

    pipe = fp.FacePipeline.__new__(fp.FacePipeline)
    pipe.detector = _FakeDetector(dets)
    pipe.recognizer = _FakeRecognizer()
    pipe.landmark_estimator = None
    pipe._rejected_size = 0
    pipe._rejected_pose = 0
    pipe._last_reject_log = time.monotonic()

    real_settings, real_align = fp.get_settings, fp.align_face
    fp.get_settings = lambda: _Stub(AI_MIN_FACE_PX=80, AI_MIN_FACE_FRONTALITY=0.5)
    fp.align_face = lambda _img, _lmk: np.zeros((112, 112, 3), dtype=np.uint8)
    try:
        _FakeRecognizer.calls = 0
        out = pipe.analyze(np.zeros((480, 640, 3), dtype=np.uint8))
        check("only the good face survives", len(out) == 1, f"got {len(out)}")
        check("small face counted as rejected", pipe._rejected_size == 1)
        check("profile face counted as rejected", pipe._rejected_pose == 1)
        check(
            "no embedding computed for rejected faces",
            _FakeRecognizer.calls == 1,
            f"{_FakeRecognizer.calls} embeddings computed",
        )

        # Both gates at 0 must restore the previous behaviour exactly.
        pipe._rejected_size = pipe._rejected_pose = 0
        fp.get_settings = lambda: _Stub(AI_MIN_FACE_PX=0, AI_MIN_FACE_FRONTALITY=0.0)
        out = pipe.analyze(np.zeros((480, 640, 3), dtype=np.uint8))
        check("gates disabled → nothing filtered", len(out) == 3, f"got {len(out)}")
    finally:
        fp.get_settings, fp.align_face = real_settings, real_align


def test_review_data_write() -> None:
    """insert_event_review_data against the real migrated schema, not a hand-rolled one."""
    print("\nREVIEW  metrics + candidates persist")
    from infrastructure.ai_db import insert_event_review_data

    db = os.environ["DB_PATH"]
    conn = sqlite3.connect(db)
    conn.execute(
        "INSERT OR REPLACE INTO recognition_events (id,user_id,full_name,role,seen_at,camera_id,"
        "confidence,status) VALUES ('rev-1',7,'X','staff',"
        "strftime('%Y-%m-%dT%H:%M:%SZ','now'),1,0.5,'pending')"
    )
    conn.commit()
    conn.close()

    metrics = {
        "event_id": "rev-1",
        "bbox_x": 5,
        "bbox_y": 6,
        "bbox_w": 70,
        "bbox_h": 90,
        "face_px": 70,
        "frontality": 0.77,
        "detection_score": 0.66,
        "similarity": 0.52,
        "margin": 0.08,
        "track_frames": 12,
        "track_seconds": 1.4,
        "recognized_frames": 9,
        "sim_min": 0.47,
        "sim_max": 0.52,
        "sim_avg": 0.5,
        "faces_in_frame": 2,
        "frame_brightness": 91.3,
        "snapshot_path": "/storage/snapshots/x/cam-1/a.jpg",
    }
    candidates = [
        {"rank": 1, "user_id": 7, "full_name": "X", "similarity": 0.52},
        {"rank": 2, "user_id": 8, "full_name": "Y", "similarity": 0.44},
        {"rank": 3, "user_id": 9, "full_name": "Z", "similarity": 0.41},
    ]
    insert_event_review_data([{"metrics": metrics, "candidates": candidates}])

    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM event_metrics WHERE event_id='rev-1'").fetchone()
    cands = conn.execute(
        "SELECT rank, user_id, similarity FROM event_candidates WHERE event_id='rev-1' ORDER BY rank"
    ).fetchall()

    check("metrics row written", row is not None)
    if row is not None:
        mismatched = [k for k, v in metrics.items() if row[k] != v]
        check("every metric column round-trips", not mismatched, f"differs: {mismatched}")
    check("all three candidates written", len(cands) == 3, f"got {len(cands)}")
    check("candidate order preserved", [c["rank"] for c in cands] == [1, 2, 3])

    # Re-writing the same event must not duplicate or fail (crash-restart safety).
    insert_event_review_data([{"metrics": metrics, "candidates": candidates}])
    n_m = conn.execute("SELECT COUNT(*) FROM event_metrics WHERE event_id='rev-1'").fetchone()[0]
    n_c = conn.execute("SELECT COUNT(*) FROM event_candidates WHERE event_id='rev-1'").fetchone()[0]
    check("re-insert is idempotent", n_m == 1 and n_c == 3, f"metrics={n_m} candidates={n_c}")

    # A verdict must attach to the event and survive a re-review.
    conn.execute(
        "INSERT INTO review_verdicts (id,event_id,verdict,reviewer) VALUES ('v1','rev-1','correct','t')"
    )
    conn.commit()
    v = conn.execute("SELECT verdict FROM review_verdicts WHERE event_id='rev-1'").fetchone()
    check("verdict stored", v is not None and v["verdict"] == "correct")
    conn.close()


def test_recall_sampling() -> None:
    """Gated faces must be recordable, without disturbing what gets recognised."""
    print("\nRECALL  rad etilgan yuzlar namunasi")
    import numpy as np

    from infrastructure.ai_db import insert_rejected_faces
    from pipeline import face_pipeline as fp
    from pipeline.detector_registry import DetectionResult

    class _Stub:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    class _FakeDetector:
        def __init__(self, dets):
            self._dets = dets

        def detect(self, _frame):
            return self._dets

    class _FakeRecognizer:
        calls = 0

        def get_embedding(self, _aligned):
            _FakeRecognizer.calls += 1
            return np.ones(512, dtype=np.float32)

    def lmk(nose_x: float) -> np.ndarray:
        return np.array(
            [[0.0, 0.0], [100.0, 0.0], [nose_x, 50.0], [20.0, 90.0], [80.0, 90.0]],
            dtype=np.float32,
        )

    dets = [
        DetectionResult(0, 0, 200, 200, 0.9, lmk(50)),  # keep
        DetectionResult(0, 0, 30, 30, 0.8, lmk(50)),  # too_small
        DetectionResult(0, 0, 200, 200, 0.7, lmk(8)),  # not_frontal
    ]

    def build():
        p = fp.FacePipeline.__new__(fp.FacePipeline)
        p.detector = _FakeDetector(dets)
        p.recognizer = _FakeRecognizer()
        p.landmark_estimator = None
        p._rejected_size = p._rejected_pose = 0
        p._last_reject_log = time.monotonic()
        return p

    real_settings, real_align = fp.get_settings, fp.align_face
    fp.align_face = lambda _img, _lmk: np.zeros((112, 112, 3), dtype=np.uint8)
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    try:
        # Sampling off: no list passed, so no extra work and nothing collected.
        fp.get_settings = lambda: _Stub(
            AI_MIN_FACE_PX=80, AI_MIN_FACE_FRONTALITY=0.5, AI_REJECTION_SAMPLE_RATE=1.0
        )
        _FakeRecognizer.calls = 0
        kept = build().analyze(frame)
        check("sampling off → only the good face embeds", _FakeRecognizer.calls == 1)
        check("sampling off → still 1 detection kept", len(kept) == 1)

        # Sampling at 100%: both gated faces are captured, with embeddings.
        collected: list = []
        _FakeRecognizer.calls = 0
        kept = build().analyze(frame, collect_rejected=collected)
        check("kept detections unchanged by sampling", len(kept) == 1, f"got {len(kept)}")
        check("both gated faces collected", len(collected) == 2, f"got {len(collected)}")
        reasons = sorted(r.reason for r in collected)
        check("reasons recorded", reasons == ["not_frontal", "too_small"], f"{reasons}")
        check("gated faces carry an embedding", all(r.embedding is not None for r in collected))
        check("small face size captured", any(r.face_px == 30 for r in collected))
        check(
            "extra embeddings = 1 kept + 2 sampled",
            _FakeRecognizer.calls == 3,
            f"{_FakeRecognizer.calls}",
        )

        # Rate 0 must behave like off even when a list is supplied.
        fp.get_settings = lambda: _Stub(
            AI_MIN_FACE_PX=80, AI_MIN_FACE_FRONTALITY=0.5, AI_REJECTION_SAMPLE_RATE=0.0
        )
        collected = []
        build().analyze(frame, collect_rejected=collected)
        check("sample rate 0 collects nothing", collected == [])
    finally:
        fp.get_settings, fp.align_face = real_settings, real_align

    # ── DB round-trip against the migrated schema ──
    row = {
        "seen_at": "2026-07-31T06:00:00Z",
        "camera_id": 1,
        "reason": "too_small",
        "face_px": 31,
        "bbox_x": 1,
        "bbox_y": 2,
        "bbox_w": 31,
        "bbox_h": 40,
        "frontality": 0.42,
        "detection_score": 0.61,
        "frame_brightness": 100.0,
        "matched_user_id": 77,
        "matched_name": "Q",
        "similarity": 0.33,
        "margin": 0.04,
        "sample_rate": 0.05,
    }
    insert_rejected_faces([row, {**row, "reason": "not_frontal"}])
    conn = sqlite3.connect(os.environ["DB_PATH"])
    conn.row_factory = sqlite3.Row
    got = conn.execute("SELECT * FROM rejected_faces ORDER BY id").fetchall()
    check("both rows written", len(got) == 2, f"got {len(got)}")
    if got:
        mismatched = [k for k, v in row.items() if got[0][k] != v]
        check("every column round-trips", not mismatched, f"differs: {mismatched}")
    check(
        "no visit created from a rejection",
        conn.execute("SELECT COUNT(*) FROM recognition_events WHERE user_id=77").fetchone()[0] == 0,
    )
    conn.close()


def main() -> int:
    print("=" * 70)
    print("attendance fix verification")
    print("=" * 70)

    # Build the scratch DB from the real migrations so every test below runs
    # against the schema that is actually deployed.
    from infrastructure.migrate import run_migrations

    run_migrations()
    test_p0_2_ok_false()
    test_p1_3_dedupe_window()
    test_p2_10_audit_trail()
    test_p0_1_outbox_claim()
    test_tracker()
    test_p1_4_margin()
    test_p1_5_incremental_index()
    test_quality_gates()
    test_review_data_write()
    test_recall_sampling()

    print("\n" + "=" * 70)
    if _FAILURES:
        print(f"FAILED — {len(_FAILURES)} check(s) of {_PASSED + len(_FAILURES)}")
        for f in _FAILURES:
            print(f"  · {f}")
        return 1
    print(f"ALL {_PASSED} CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
