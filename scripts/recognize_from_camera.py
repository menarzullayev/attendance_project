"""Live identity recognition: RTSP → FacePipeline → pgvector top-K.

For each face detected in a live frame:
  1. Compute 512-D L2-normed embedding via FacePipeline
  2. SQL: SELECT top-K user_embeddings ordered by cosine distance
  3. GROUP BY user_id, keep best per user → ranked candidate list
  4. Annotate frame with the winning identity + similarity

Two modes:
  --once   capture a single frame, print top-10 to stdout (no GUI)
  default  open a live OpenCV window with overlays (hotkeys q / s / l)

Run:
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/recognize_from_camera.py --once
"""

from __future__ import annotations

import argparse
import collections
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import psycopg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "worker-ai"))
sys.path.insert(0, str(ROOT))

from pipeline import FacePipeline, build_grabber  # noqa: E402


WINDOW = "Attendance — Live Recognition (pgvector top-K)"
OUT_DIR = Path("/tmp/cam_test")


def _conninfo() -> str:
    return (
        f"host={os.getenv('DB_HOST', 'localhost')} "
        f"port={os.getenv('DB_PORT', '5434')} "
        f"dbname={os.getenv('DB_NAME', 'attendance')} "
        f"user={os.getenv('DB_USER', 'attendance_dev')} "
        f"password={os.getenv('DB_PASSWORD', 'devpass')}"
    )


def _to_pgvector_literal(arr: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in arr) + "]"


def search_topk(
    conn: psycopg.Connection,
    embedding: np.ndarray,
    *,
    top_k: int = 10,
    threshold: float = 0.0,
) -> list[dict]:
    """Cosine ANN search across user_embeddings, grouped by user.

    Returns a list of {user_id, full_name, role, best_similarity,
    best_photo, n_photos}, sorted by best_similarity DESC.
    """
    vec = _to_pgvector_literal(embedding)
    sql = """
        WITH per_photo AS (
            SELECT
                u.id            AS user_id,
                u.full_name,
                u.role,
                e.source_filename,
                1 - (e.embedding <=> %s::vector) AS similarity
            FROM user_embeddings e
            JOIN users u ON u.id = e.user_id
            WHERE u.is_active = true
        ),
        ranked AS (
            SELECT
                user_id, full_name, role, source_filename, similarity,
                ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY similarity DESC) AS rk,
                COUNT(*)    OVER (PARTITION BY user_id) AS n_photos
            FROM per_photo
        )
        SELECT
            user_id, full_name, role,
            similarity AS best_similarity,
            source_filename AS best_photo,
            n_photos
        FROM ranked
        WHERE rk = 1 AND similarity >= %s
        ORDER BY best_similarity DESC
        LIMIT %s
    """
    with conn.cursor() as cur:
        cur.execute(sql, (vec, threshold, top_k))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]


def _draw_match(frame: np.ndarray, face, match: dict | None) -> None:
    x, y, w, h = face.bbox.x, face.bbox.y, face.bbox.w, face.bbox.h
    if match is None or match["best_similarity"] < 0.30:
        color = (50, 50, 200)
        label = "unknown"
    elif match["best_similarity"] >= 0.55:
        color = (0, 220, 0)
        label = f"{match['full_name']}  {match['best_similarity']:.3f}"
    elif match["best_similarity"] >= 0.40:
        color = (0, 220, 220)
        label = f"{match['full_name']}?  {match['best_similarity']:.3f}"
    else:
        color = (50, 150, 220)
        label = f"{match['full_name']}??  {match['best_similarity']:.3f}"
    cv2.rectangle(frame, (x, y), (x + w, y + h), color, 3)
    cv2.putText(frame, label, (x, max(20, y - 12)),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, color, 2, cv2.LINE_AA)


def _draw_hud(frame, fps, faces_n, det_model, rec_model):
    h, w = frame.shape[:2]
    cv2.rectangle(frame, (0, 0), (w, 36), (20, 20, 20), -1)
    cv2.putText(
        frame,
        f" {det_model}+{rec_model}  |  faces={faces_n}  fps={fps:5.1f}",
        (10, 26),
        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2, cv2.LINE_AA,
    )


def run_once(pipeline: FacePipeline, url: str) -> int:
    """Single-shot mode: capture, recognise, print top-10."""
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        sys.exit(f"Cannot open RTSP: {url}")
    # Discard a couple of buffered frames for a fresh one
    for _ in range(5):
        cap.read()
    ret, frame = cap.read()
    cap.release()
    if not ret:
        sys.exit("No frame received")

    faces = pipeline.analyze(frame)
    if not faces:
        print("No face detected in the captured frame.")
        return 1
    print(f"\nDetected {len(faces)} face(s):\n")
    with psycopg.connect(_conninfo()) as conn:
        for i, face in enumerate(faces):
            print(f"── face #{i + 1}  score={face.detection_score:.3f}  "
                  f"bbox=({face.bbox.x},{face.bbox.y},{face.bbox.w}x{face.bbox.h})")
            assert face.embedding is not None
            matches = search_topk(conn, face.embedding, top_k=10)
            if not matches:
                print("    (no candidates above threshold)")
                continue
            print(f"    {'rank':<5} {'sim':>7} {'user_id':>7} {'name':<14} "
                  f"{'photos':>7} {'best_photo':<40}")
            for r, m in enumerate(matches, 1):
                print(f"    {r:<5} {m['best_similarity']:>7.4f} {m['user_id']:>7} "
                      f"{m['full_name']:<14} {m['n_photos']:>7} {m['best_photo']:<40}")

    OUT_DIR.mkdir(exist_ok=True)
    snap_path = OUT_DIR / f"recognized_{int(time.time())}.jpg"
    annotated = frame.copy()
    with psycopg.connect(_conninfo()) as conn:
        for face in faces:
            assert face.embedding is not None
            ranked = search_topk(conn, face.embedding, top_k=1)
            _draw_match(annotated, face, ranked[0] if ranked else None)
    cv2.imwrite(str(snap_path), annotated)
    print(f"\nAnnotated snapshot → {snap_path}")
    return 0


def run_live(pipeline: FacePipeline, url: str, *, use_gstreamer: bool, scale: float) -> int:
    det = os.getenv("DETECTION_MODEL", "yolov11n-face")
    rec = os.getenv("RECOGNITION_MODEL", "arcface_r50")
    grabber = build_grabber("rtsp", url, use_gstreamer=use_gstreamer)
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, 1280, 720)
    fps_window = collections.deque(maxlen=30)
    conn = psycopg.connect(_conninfo())

    try:
        for frame in grabber:
            t0 = time.monotonic()
            faces = pipeline.analyze(frame)
            fps_window.append(time.monotonic())
            fps = ((len(fps_window) - 1) / (fps_window[-1] - fps_window[0])
                   if len(fps_window) >= 2 else 0.0)
            annotated = frame.copy()
            for face in faces:
                assert face.embedding is not None
                ranked = search_topk(conn, face.embedding, top_k=1)
                _draw_match(annotated, face, ranked[0] if ranked else None)
            _draw_hud(annotated, fps, len(faces), det, rec)
            if scale != 1.0:
                annotated = cv2.resize(
                    annotated,
                    (int(annotated.shape[1] * scale), int(annotated.shape[0] * scale)),
                    interpolation=cv2.INTER_AREA,
                )
            cv2.imshow(WINDOW, annotated)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord("s"):
                OUT_DIR.mkdir(exist_ok=True)
                p = OUT_DIR / f"recognized_{int(time.time())}.jpg"
                cv2.imwrite(str(p), frame)
                print(f"  saved → {p}")
    finally:
        grabber.release()
        conn.close()
        cv2.destroyAllWindows()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=os.environ.get("CAMERA_SOURCE"))
    parser.add_argument("--once", action="store_true", help="Single capture, no GUI")
    parser.add_argument("--gstreamer", action="store_true")
    parser.add_argument("--scale", type=float, default=0.5)
    args = parser.parse_args()
    if not args.url:
        sys.exit("Set CAMERA_SOURCE env or pass --url")

    print(f"FacePipeline: det={os.getenv('DETECTION_MODEL', 'yolov11n-face')}, "
          f"rec={os.getenv('RECOGNITION_MODEL', 'arcface_r50')}")
    pipeline = FacePipeline()
    pipeline.warmup()
    print("Pipeline ready.")

    if args.once:
        return run_once(pipeline, args.url)
    return run_live(pipeline, args.url, use_gstreamer=args.gstreamer, scale=args.scale)


if __name__ == "__main__":
    sys.exit(main())
