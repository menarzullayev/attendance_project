"""Multi-camera recognition: one FacePipeline shared across N RTSP feeds.

Why one process, multiple threads, shared FacePipeline:
    Loading FacePipeline costs ~1.5 GB of GPU memory (YOLO + 2d106det +
    arcface_r50, ONNX). Running N separate processes would multiply that.
    ONNX Runtime serialises GPU calls internally, so one shared pipeline
    keeps GPU contention bounded while letting each camera's CPU-bound
    work (grabber, tracker, drawing) run concurrently.

Topology per camera:
    RTSPGrabber (own thread)
       ↓ frame queue (size=1, drop=oldest)
    consumer thread
       ↓ FacePipeline.analyze(frame)   ← SHARED across cameras
       ↓ FaceByteTracker(camera-local)
       ↓ TrackResolver(camera-local, writes events with camera_id=N)

Headless by default (no cv2 GUI) — events are observed in the DB.
Set --display N to show camera N in an OpenCV window for spot-checking.

Run:
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/multi_recognize.py
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/multi_recognize.py --display 1
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue

import cv2
import psycopg
from loguru import logger

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "worker-ai"))
sys.path.insert(0, str(ROOT))

from pipeline import FacePipeline, build_grabber  # noqa: E402
from pipeline.face_byte_tracker import FaceByteTracker  # noqa: E402
from scripts.recognize_tracked import (  # noqa: E402
    TrackResolver,
    _conninfo,
    _draw_hud,
    _draw_track,
)


# ─── Camera registry ───


@dataclass(frozen=True)
class Camera:
    id: int
    name: str
    location: str | None
    rtsp_url: str
    status: str


def load_cameras(active_only: bool = True) -> list[Camera]:
    sql = "SELECT id, name, location, rtsp_url, status FROM cameras"
    if active_only:
        sql += " WHERE status = 'active'"
    sql += " ORDER BY id"
    with psycopg.connect(_conninfo()) as conn, conn.cursor() as cur:
        cur.execute(sql)
        return [
            Camera(
                id=int(r[0]), name=r[1], location=r[2], rtsp_url=r[3], status=r[4],
            )
            for r in cur.fetchall()
        ]


# ─── Per-camera worker ───


def camera_worker(
    camera: Camera,
    pipeline: FacePipeline,
    stop_event: threading.Event,
    display_queue: Queue | None,
    use_gstreamer: bool,
) -> None:
    """One thread per camera. Runs grabber + tracker + resolver."""
    log = logger.bind(camera=camera.id, name=camera.name)
    log.info(f"starting camera #{camera.id}")

    grabber = build_grabber("rtsp", camera.rtsp_url, use_gstreamer=use_gstreamer)
    tracker = FaceByteTracker(frame_rate=25)
    conn = psycopg.connect(_conninfo())
    resolver = TrackResolver(conn, camera_id=camera.id)

    events_written = 0
    frame_count = 0

    try:
        for frame in grabber:
            if stop_event.is_set():
                break
            frame_count += 1

            faces = pipeline.analyze(frame)
            tracked = tracker.update(faces)

            for track, _det in tracked:
                resolution = resolver.resolve(track)
                if resolution.event_id and resolution.is_confident:
                    if not getattr(track, "_event_logged", False):
                        events_written += 1
                        log.info(
                            f"📌 event #{events_written}  track={track.track_id}  "
                            f"{resolution.full_name}  sim={resolution.best_similarity:.4f}  "
                            f"(after {resolution.frames_evaluated} frames)"
                        )
                        # Cheap dedupe flag on the track instance
                        track._event_logged = True  # type: ignore[attr-defined]

            if display_queue is not None:
                # Annotate + push to display queue (single-slot)
                annotated = frame.copy()
                for track, _det in tracked:
                    res = resolver.get(track.track_id)
                    if res is None:
                        continue
                    _draw_track(annotated, track, res)
                try:
                    if not display_queue.full():
                        display_queue.put_nowait(annotated)
                except Exception:
                    pass
    except Exception:
        log.exception("camera worker crashed")
    finally:
        grabber.release()
        conn.close()
        log.info(f"camera #{camera.id} stopped  frames={frame_count}  events={events_written}")


# ─── Main ───


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gstreamer", action="store_true")
    parser.add_argument(
        "--display", type=int, default=None,
        help="Camera id to show in a window (rest run headless)",
    )
    parser.add_argument("--scale", type=float, default=0.5)
    args = parser.parse_args()

    det = os.getenv("DETECTION_MODEL", "yolov11n-face")
    rec = os.getenv("RECOGNITION_MODEL", "arcface_r50")
    print(f"FacePipeline: det={det}, rec={rec}")
    pipeline = FacePipeline()
    pipeline.warmup()
    print("Pipeline ready (shared across all cameras).")

    cameras = load_cameras(active_only=True)
    if not cameras:
        sys.exit("No active cameras in DB. Run scripts/seed_cameras.py first.")
    print(f"\nLaunching {len(cameras)} camera worker(s):")
    for c in cameras:
        print(f"  #{c.id}  {c.name}  ({c.location or '?'})")
    print()

    stop_event = threading.Event()
    display_queue: Queue | None = None
    if args.display is not None:
        display_queue = Queue(maxsize=1)

    threads = []
    for cam in cameras:
        t = threading.Thread(
            target=camera_worker,
            args=(
                cam, pipeline, stop_event,
                display_queue if (args.display == cam.id) else None,
                args.gstreamer,
            ),
            name=f"cam-{cam.id}",
            daemon=True,
        )
        t.start()
        threads.append(t)

    print("Press Ctrl+C to stop.")
    if display_queue is not None:
        window = f"Attendance multi-camera — display={args.display}"
        cv2.namedWindow(window, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(window, 1280, 720)
        try:
            while not stop_event.is_set():
                try:
                    frame = display_queue.get(timeout=0.5)
                except Empty:
                    if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                        break
                    continue
                if args.scale != 1.0:
                    frame = cv2.resize(
                        frame,
                        (int(frame.shape[1] * args.scale), int(frame.shape[0] * args.scale)),
                        interpolation=cv2.INTER_AREA,
                    )
                cv2.imshow(window, frame)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break
        finally:
            cv2.destroyAllWindows()
    else:
        # Headless — wait for Ctrl+C
        try:
            while not stop_event.is_set():
                time.sleep(1)
        except KeyboardInterrupt:
            pass

    print("\nstopping cameras…")
    stop_event.set()
    for t in threads:
        t.join(timeout=5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
