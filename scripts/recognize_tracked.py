"""Live recognition with FaceByteTracker + best-frame voting + DB event write.

Pipeline:
    RTSP → FacePipeline (detect+align+embed)
         → FaceByteTracker (stable track IDs across frames)
         → TrackResolver (best-frame voting):
              for each NEW embedding added to the track since the last call,
              run a top-1 pgvector search; cache the running maximum across
              the track's lifetime. The expensive O(N) re-scan per frame is
              gone — each new embedding is queried at most once.
         → recognition_events DB write (once per track, idempotent)

Difference vs. averaging:
    Averaging dilutes evidence — a single great frontal frame is mixed with
    blurry profiles and the resulting "mean embedding" is mediocre. The
    best-frame approach preserves the strongest signal; if even ONE frame
    in the track yields a 0.65 match, we trust it.

Threshold logic:
    similarity >= 0.55  →  confident (green, identified, event written)
    0.40 - 0.55         →  possible (yellow, "?", no event yet)
    < 0.40              →  unknown (blue, no event)

Profiling:
    Set `--debug` (or env `RECOGNIZE_DEBUG=1`) to enable per-stage timing.
    A breakdown is printed every PROFILE_INTERVAL_FRAMES.
"""

from __future__ import annotations

import argparse
import collections
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
import psycopg
from loguru import logger

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "worker-ai"))
sys.path.insert(0, str(ROOT))

from pipeline import FacePipeline, build_grabber  # noqa: E402
from pipeline.face_byte_tracker import FaceByteTracker, Track  # noqa: E402


WINDOW = "Attendance — Tracked Recognition (FaceByteTracker + per-frame voting)"
OUT_DIR = Path("/tmp/cam_test")
PROFILE_INTERVAL_FRAMES = 30


# ─── Profiling helpers ───


@dataclass
class StageStats:
    """Rolling window of per-stage timings (ms)."""

    window: collections.deque[float] = field(
        default_factory=lambda: collections.deque(maxlen=PROFILE_INTERVAL_FRAMES * 2)
    )
    count: int = 0

    def add(self, ms: float) -> None:
        self.window.append(ms)
        self.count += 1

    @property
    def avg_ms(self) -> float:
        return sum(self.window) / len(self.window) if self.window else 0.0

    @property
    def p95_ms(self) -> float:
        if not self.window:
            return 0.0
        s = sorted(self.window)
        return s[int(len(s) * 0.95)]


class Profile:
    """Per-stage timing aggregator. `with prof("name"):` to time a section."""

    def __init__(self) -> None:
        self.stages: dict[str, StageStats] = {}
        self._stack: list[tuple[str, float]] = []

    def __call__(self, name: str) -> "Profile":
        self._stack.append((name, time.monotonic()))
        return self

    def __enter__(self) -> "Profile":
        return self

    def __exit__(self, *exc: object) -> None:
        name, t0 = self._stack.pop()
        ms = (time.monotonic() - t0) * 1000
        self.stages.setdefault(name, StageStats()).add(ms)

    def add(self, name: str, ms: float) -> None:
        self.stages.setdefault(name, StageStats()).add(ms)

    def report(self, prefix: str = "") -> str:
        if not self.stages:
            return f"{prefix}(no data)"
        order = ["grabber", "analyze", "track_update", "resolve", "draw", "imshow", "frame_total"]
        lines = []
        for name in order:
            if name not in self.stages:
                continue
            s = self.stages[name]
            lines.append(f"{name:>14s}: avg={s.avg_ms:6.1f}ms  p95={s.p95_ms:6.1f}ms")
        # Anything not in the canonical order, append last
        for name, s in self.stages.items():
            if name not in order:
                lines.append(f"{name:>14s}: avg={s.avg_ms:6.1f}ms  p95={s.p95_ms:6.1f}ms")
        return prefix + "\n".join(lines)


# ─── DB helpers ───


def _conninfo() -> str:
    return (
        f"host={os.getenv('DB_HOST', 'localhost')} "
        f"port={os.getenv('DB_PORT', '5434')} "
        f"dbname={os.getenv('DB_NAME', 'attendance')} "
        f"user={os.getenv('DB_USER', 'attendance_dev')} "
        f"password={os.getenv('DB_PASSWORD', 'devpass')}"
    )


def _to_vec(arr: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in arr) + "]"


def search_top1(
    conn: psycopg.Connection,
    embedding: np.ndarray,
    *,
    threshold: float = 0.0,
    profile: Profile | None = None,
) -> dict | None:
    """Single ANN query: best match across user_embeddings (NOT grouped by user).

    Returns None if no row exceeds threshold.
    """
    sql = """
        SELECT
            u.id AS user_id, u.full_name, u.role,
            e.source_filename AS matched_photo,
            1 - (e.embedding <=> %s::vector) AS similarity
        FROM user_embeddings e
        JOIN users u ON u.id = e.user_id
        WHERE u.is_active = true
        ORDER BY e.embedding <=> %s::vector
        LIMIT 1
    """
    vec = _to_vec(embedding)
    t0 = time.monotonic()
    with conn.cursor() as cur:
        cur.execute(sql, (vec, vec))
        row = cur.fetchone()
        if row is None:
            if profile:
                profile.add("db_query", (time.monotonic() - t0) * 1000)
            return None
        if cur.description is None:
            return None
        cols = [d[0] for d in cur.description]
        rec = dict(zip(cols, row, strict=True))
    if profile:
        profile.add("db_query", (time.monotonic() - t0) * 1000)
    if rec["similarity"] < threshold:
        return None
    return rec


def insert_recognition_event(
    conn: psycopg.Connection,
    *,
    user_id: int,
    full_name: str,
    role: str,
    confidence: float,
    camera_id: int = 1,
    snapshot_url: str | None = None,
    visit_type: int = 1,
) -> str:
    """Append one immutable recognition_events row AND enqueue an outbox row
    for `worker-sync` to ship to the sammu.uz Yii2 master.

    The outbox payload carries the FOUR fields the visit-api needs:
        sammu_user_id  (looked up from users.sammu_user_id)
        camera_id
        visit_type     (1 = Keldi / In, 2 = Ketdi / Out — for now, hardcoded
                        per-cam in env or arg)
        confidence     (renamed to `threshold` on the wire by worker-sync)
    plus context fields (full_name, role, seen_at, snapshot_url) so the
    edge UI and offline replays still have rich data.

    `sammu_user_id` is fetched in the SAME transaction as the event insert,
    so an event always carries the freshest mapping known to our DB at the
    moment it was written. If it is missing, worker-sync logs a permanent
    failure (no Yii2 push possible without it).
    """
    from datetime import datetime, timezone
    import json

    event_id = uuid4()
    seen_at = datetime.now(timezone.utc)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT sammu_user_id, pinfl FROM users WHERE id = %s",
            (user_id,),
        )
        row = cur.fetchone()
        sammu_user_id = row[0] if row else None
        pinfl = row[1] if row else None

    outbox_payload = json.dumps({
        "event_id": str(event_id),
        "user_id": user_id,
        "sammu_user_id": sammu_user_id,
        "pinfl": pinfl,
        "full_name": full_name,
        "role": role,
        "seen_at": seen_at.isoformat(),
        "camera_id": camera_id,
        "confidence": round(confidence, 4),
        "visit_type": visit_type,
        "snapshot_url": snapshot_url,
    })

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO recognition_events
                (id, user_id, full_name, role, seen_at, camera_id,
                 confidence, snapshot_url, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')
            """,
            (str(event_id), user_id, full_name, role, seen_at, camera_id,
             confidence, snapshot_url),
        )
        cur.execute(
            """
            INSERT INTO sync_outbox (id, event_id, payload, status, retry_count)
            VALUES (%s, %s, %s, 'pending', 0)
            ON CONFLICT (event_id) DO NOTHING
            """,
            (str(uuid4()), str(event_id), outbox_payload),
        )
        conn.commit()
    return str(event_id)


# ─── Per-track resolver (incremental) ───


@dataclass
class TrackResolution:
    track_id: int
    user_id: int | None = None
    full_name: str | None = None
    role: str | None = None
    best_similarity: float = 0.0
    best_frame_idx: int = -1
    matched_photo: str | None = None
    frames_evaluated: int = 0  # how many embeddings we have searched
    event_id: str | None = None  # set when written to DB
    is_confident: bool = False


class TrackResolver:
    """Incremental best-frame voting + idempotent event writer.

    Key optimisation: each track keeps `frames_evaluated`, the number of
    embeddings we have already queried against pgvector. On every `resolve()`
    call we only query embeddings beyond that index — never re-querying old
    ones. This is what keeps the loop O(1) amortised even when a person
    stands in front of the camera for hundreds of frames.
    """

    def __init__(
        self,
        conn: psycopg.Connection,
        *,
        min_frames_to_resolve: int = 5,
        confident_threshold: float = 0.30,
        candidate_threshold: float = 0.20,
        camera_id: int = 1,
        profile: Profile | None = None,
    ) -> None:
        self._conn = conn
        self.min_frames_to_resolve = min_frames_to_resolve
        self.confident_threshold = confident_threshold
        self.candidate_threshold = candidate_threshold
        self.camera_id = camera_id
        self._profile = profile
        self._resolutions: dict[int, TrackResolution] = {}

    def get(self, track_id: int) -> TrackResolution | None:
        return self._resolutions.get(track_id)

    def resolve(self, track: Track) -> TrackResolution:
        """Incrementally query newly-added embeddings; update running maximum.

        Cost per frame: at most ONE DB query (because a track typically gains
        at most one new embedding per frame). When the camera produces faces
        faster than we resolve, the catch-up is still strictly bounded by the
        number of new embeddings, never by the total track length.
        """
        existing = self._resolutions.get(
            track.track_id, TrackResolution(track_id=track.track_id)
        )

        total_embeddings = len(track.embeddings)

        # No new embeddings since last resolve → nothing to do
        if total_embeddings <= existing.frames_evaluated:
            self._resolutions[track.track_id] = existing
            return existing

        # Query only the NEW embeddings
        new_start = existing.frames_evaluated
        improved = False
        for idx in range(new_start, total_embeddings):
            emb = track.embeddings[idx]
            match = search_top1(
                self._conn, emb,
                threshold=self.candidate_threshold,
                profile=self._profile,
            )
            if match is None:
                continue
            sim = float(match["similarity"])
            if sim > existing.best_similarity:
                existing.user_id = int(match["user_id"])
                existing.full_name = match["full_name"]
                existing.role = match["role"]
                existing.best_similarity = sim
                existing.best_frame_idx = idx
                existing.matched_photo = match["matched_photo"]
                improved = True

        existing.frames_evaluated = total_embeddings
        existing.is_confident = existing.best_similarity >= self.confident_threshold

        # Only resolve "confidently" after we have enough evidence
        if total_embeddings < self.min_frames_to_resolve:
            existing.is_confident = False

        # Write event ONCE if confident and not yet recorded, or UPDATE if we found a better similarity
        if existing.is_confident and improved:
            assert existing.user_id is not None
            assert existing.full_name is not None
            assert existing.role is not None
            if existing.event_id is None:
                # First time: insert
                existing.event_id = insert_recognition_event(
                    self._conn,
                    user_id=existing.user_id,
                    full_name=existing.full_name,
                    role=existing.role,
                    confidence=existing.best_similarity,
                    camera_id=self.camera_id,
                )
            else:
                # Sub-sequent frames with improved confidence: update recognition_events and sync_outbox
                try:
                    import json
                    with self._conn.cursor() as cur:
                        # 1. Update recognition_events confidence
                        cur.execute(
                            "UPDATE recognition_events SET confidence = %s WHERE id = %s",
                            (existing.best_similarity, existing.event_id)
                        )
                        # 2. Update outbox payload with new confidence
                        cur.execute(
                            "SELECT payload FROM sync_outbox WHERE event_id = %s",
                            (existing.event_id,)
                        )
                        outbox_row = cur.fetchone()
                        if outbox_row:
                            payload_data = json.loads(outbox_row[0])
                            payload_data["confidence"] = round(existing.best_similarity, 4)
                            cur.execute(
                                "UPDATE sync_outbox SET payload = %s WHERE event_id = %s",
                                (json.dumps(payload_data), existing.event_id)
                            )
                        self._conn.commit()
                except Exception as e:
                    logger.error(f"Failed to update confidence in DB for event {existing.event_id}: {e}")
                    self._conn.rollback()

        self._resolutions[track.track_id] = existing
        return existing

    def forget(self, track_id: int) -> None:
        self._resolutions.pop(track_id, None)


# ─── Drawing ───


def _draw_track(frame: np.ndarray, track: Track, resolution: TrackResolution) -> None:
    x, y, w, h = track.bbox.x, track.bbox.y, track.bbox.w, track.bbox.h
    if resolution.is_confident:
        color = (0, 220, 0)
        line = f"#{track.track_id}  {resolution.full_name}  {resolution.best_similarity:.3f}"
    elif resolution.full_name is not None:
        color = (0, 220, 220)
        line = f"#{track.track_id}  {resolution.full_name}?  {resolution.best_similarity:.3f}"
    elif resolution.frames_evaluated < 5:
        color = (200, 200, 200)
        line = f"#{track.track_id}  tracking  ({resolution.frames_evaluated}/5)"
    else:
        color = (50, 50, 200)
        line = f"#{track.track_id}  unknown"
    cv2.rectangle(frame, (x, y), (x + w, y + h), color, 3)
    cv2.putText(frame, line, (x, max(20, y - 12)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2, cv2.LINE_AA)


def _draw_hud(frame, fps, faces, tracks_active, events_written, det_model, rec_model):
    h, w = frame.shape[:2]
    cv2.rectangle(frame, (0, 0), (w, 36), (20, 20, 20), -1)
    cv2.putText(
        frame,
        f" {det_model}+{rec_model}  faces={faces}  tracks={tracks_active}  "
        f"events={events_written}  fps={fps:5.1f}",
        (10, 26),
        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2, cv2.LINE_AA,
    )


# ─── Main loop ───


def run_live(
    pipeline: FacePipeline,
    url: str,
    *,
    use_gstreamer: bool,
    gst_latency_ms: int,
    scale: float,
    debug: bool,
    headless: bool = False,
) -> int:
    det = os.getenv("DETECTION_MODEL", "yolov11n-face")
    rec = os.getenv("RECOGNITION_MODEL", "arcface_r50")

    if headless:
        print("Headless mode — no GUI window (server/SSH mode)")

    profile = Profile() if debug else None

    grabber = build_grabber(
        "rtsp", url,
        use_gstreamer=use_gstreamer,
        gst_latency_ms=gst_latency_ms,
    )
    tracker = FaceByteTracker(frame_rate=25)
    if not headless:
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(WINDOW, 1280, 720)
    fps_window: collections.deque[float] = collections.deque(maxlen=30)

    conn = psycopg.connect(_conninfo())
    resolver = TrackResolver(conn, profile=profile)

    events_written = 0
    print("Hotkeys: q=quit, s=save snapshot")
    if debug:
        print(f"DEBUG mode — per-stage timing every {PROFILE_INTERVAL_FRAMES} frames")

    frame_iter = iter(grabber)
    frame_index = 0
    try:
        while True:
            frame_total_t0 = time.monotonic()

            # 1) Grab frame
            t0 = time.monotonic()
            try:
                frame = next(frame_iter)
            except StopIteration:
                break
            if profile:
                profile.add("grabber", (time.monotonic() - t0) * 1000)

            # 2) Detect + align + embed
            t0 = time.monotonic()
            faces = pipeline.analyze(frame)
            if profile:
                profile.add("analyze", (time.monotonic() - t0) * 1000)

            # 3) Track
            t0 = time.monotonic()
            tracked = tracker.update(faces)
            if profile:
                profile.add("track_update", (time.monotonic() - t0) * 1000)

            # 4) Resolve each track (incremental, O(new_embeddings) per call)
            t0 = time.monotonic()
            for track, _det in tracked:
                resolution = resolver.resolve(track)
                if resolution.event_id and resolution.is_confident:
                    if (track.track_id, resolution.event_id) not in _printed_events:
                        _printed_events.add((track.track_id, resolution.event_id))
                        events_written += 1
                        print(
                            f"  📌 event #{events_written:3d}  track={track.track_id}  "
                            f"{resolution.full_name:14s}  "
                            f"sim={resolution.best_similarity:.4f}  "
                            f"via={resolution.matched_photo}  "
                            f"(after {resolution.frames_evaluated} frames)"
                        )
            if profile:
                profile.add("resolve", (time.monotonic() - t0) * 1000)

            # 5) Draw overlays
            t0 = time.monotonic()
            annotated = frame.copy()
            for track, _det in tracked:
                resolution = resolver.get(track.track_id)
                if resolution is None:
                    resolution = TrackResolution(track_id=track.track_id)
                _draw_track(annotated, track, resolution)

            fps_window.append(time.monotonic())
            fps = (
                (len(fps_window) - 1) / (fps_window[-1] - fps_window[0])
                if len(fps_window) >= 2 else 0.0
            )
            _draw_hud(
                annotated, fps, len(faces),
                tracks_active=len(tracker.active_tracks()),
                events_written=events_written,
                det_model=det, rec_model=rec,
            )

            if scale != 1.0:
                annotated = cv2.resize(
                    annotated,
                    (int(annotated.shape[1] * scale), int(annotated.shape[0] * scale)),
                    interpolation=cv2.INTER_AREA,
                )
            if profile:
                profile.add("draw", (time.monotonic() - t0) * 1000)

            # 6) Display + hotkey poll (GUI only)
            t0 = time.monotonic()
            if not headless:
                cv2.imshow(WINDOW, annotated)
                key = cv2.waitKey(1) & 0xFF
            else:
                key = 0xFF  # no key in headless mode
            if profile:
                profile.add("imshow", (time.monotonic() - t0) * 1000)

            if profile:
                profile.add("frame_total", (time.monotonic() - frame_total_t0) * 1000)

            # Periodic debug report
            if profile and frame_index > 0 and frame_index % PROFILE_INTERVAL_FRAMES == 0:
                logger.info(
                    f"\n── frame #{frame_index}  fps={fps:.1f}  "
                    f"tracks={len(tracker.active_tracks())}  "
                    f"events={events_written} ──\n"
                    + profile.report(prefix="  ")
                )

            frame_index += 1

            if key in (ord("q"), 27):
                break
            if key == ord("s"):
                OUT_DIR.mkdir(exist_ok=True)
                p = OUT_DIR / f"tracked_{int(time.time())}.jpg"
                cv2.imwrite(str(p), frame)
                print(f"  saved → {p}")
    finally:
        grabber.release()
        conn.close()
        if not headless:
            cv2.destroyAllWindows()
    print(f"\nSession ended. Total events written: {events_written}")
    if profile:
        logger.info("Final timing breakdown:\n" + profile.report(prefix="  "))
    return 0


_printed_events: set[tuple[int, str]] = set()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=os.environ.get("CAMERA_SOURCE"))
    parser.add_argument("--gstreamer", action="store_true")
    parser.add_argument("--gst-latency", type=int, default=100,
                        help="GStreamer rtspsrc jitter buffer in ms (0 = live edge, no buffer)")
    parser.add_argument("--scale", type=float, default=0.5)
    parser.add_argument(
        "--debug", action="store_true",
        default=bool(os.environ.get("RECOGNIZE_DEBUG")),
        help="Per-stage timing breakdown printed every 30 frames",
    )
    parser.add_argument(
        "--headless", action="store_true",
        default=bool(os.environ.get("HEADLESS", "")),
        help="No GUI window — log events to console only (SSH/server mode)",
    )
    args = parser.parse_args()
    if not args.url:
        sys.exit("Set CAMERA_SOURCE env or pass --url")

    print(f"FacePipeline: det={os.getenv('DETECTION_MODEL', 'yolov11n-face')}, "
          f"rec={os.getenv('RECOGNITION_MODEL', 'arcface_r50')}")
    pipeline = FacePipeline()
    pipeline.warmup()
    print("Pipeline ready. Connecting to RTSP + DB...")

    return run_live(
        pipeline, args.url,
        use_gstreamer=args.gstreamer,
        gst_latency_ms=args.gst_latency,
        scale=args.scale,
        debug=args.debug,
        headless=args.headless,
    )


if __name__ == "__main__":
    sys.exit(main())
