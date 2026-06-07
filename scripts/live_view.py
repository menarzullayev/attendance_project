"""Live RTSP face detection + landmark overlay viewer.

Reads frames from the configured camera, runs the full Attendance FacePipeline
(detection + landmark estimation + ArcFace embedding), and renders an
OpenCV window with overlays in real time.

Hotkeys:
  q   quit
  s   save snapshot to /tmp/cam_test/live_<timestamp>.jpg
  l   toggle landmark drawing
  +/- adjust window scale

Env vars (or CLI flags):
  CAMERA_SOURCE       RTSP URL (with credentials) — required
  DETECTION_MODEL     yolov11n-face | scrfd_34g_gnkps | buffalo_l
  RECOGNITION_MODEL   arcface_mbf | arcface_r50 | arcface_r100

Run:
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/live_view.py [--gstreamer] [--nvdec]
"""

from __future__ import annotations

import argparse
import collections
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "backend"))
# FacePipeline loads via apps/backend on PYTHONPATH (project root)
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from pipeline import FacePipeline, build_grabber  # noqa: E402


WINDOW = "Attendance — Live Face Detection"
OUT_DIR = Path("/tmp/cam_test")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _draw_overlay(
    frame: np.ndarray,
    faces: list,
    fps: float,
    inference_ms: float,
    *,
    show_landmarks: bool,
    detection_model: str,
    recognition_model: str,
) -> np.ndarray:
    """Annotate the frame in-place with bbox, landmarks, score, and HUD."""
    out = frame
    h, w = out.shape[:2]

    # Status bar (top)
    bar_h = 36
    cv2.rectangle(out, (0, 0), (w, bar_h), (20, 20, 20), -1)
    hud = (
        f" {detection_model}+{recognition_model}  |  "
        f"faces={len(faces)}  fps={fps:5.1f}  inf={inference_ms:5.1f}ms"
    )
    cv2.putText(
        out, hud, (10, 26),
        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2, cv2.LINE_AA,
    )

    for f in faces:
        x, y = f.bbox.x, f.bbox.y
        w_b, h_b = f.bbox.w, f.bbox.h

        # Color by score (red→yellow→green)
        score = f.detection_score
        if score >= 0.85:
            color = (0, 255, 0)
        elif score >= 0.65:
            color = (0, 220, 220)
        else:
            color = (50, 150, 255)

        cv2.rectangle(out, (x, y), (x + w_b, y + h_b), color, 3)
        cv2.putText(
            out, f"face {score:.2f}",
            (x, max(20, y - 12)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2, cv2.LINE_AA,
        )

        if show_landmarks and f.landmarks is not None:
            for pt in f.landmarks:
                cv2.circle(out, (int(pt[0]), int(pt[1])), 6, (0, 0, 255), -1)
                cv2.circle(out, (int(pt[0]), int(pt[1])), 8, (255, 255, 255), 2)

    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Live face detection viewer")
    parser.add_argument("--url", default=os.environ.get("CAMERA_SOURCE"))
    parser.add_argument("--gstreamer", action="store_true", help="Use GStreamer backend")
    parser.add_argument("--nvdec", action="store_true", help="GStreamer + NVIDIA NVDEC")
    parser.add_argument("--scale", type=float, default=0.5,
                        help="Display scale (e.g. 0.5 = render 2560x1440 to 1280x720)")
    args = parser.parse_args()

    if not args.url:
        sys.exit("Set CAMERA_SOURCE env var or pass --url")

    det = os.environ.get("DETECTION_MODEL", "yolov11n-face")
    rec = os.environ.get("RECOGNITION_MODEL", "arcface_r50")
    print(f"Loading FacePipeline (detection={det}, recognition={rec})...")
    pipeline = FacePipeline()
    pipeline.warmup()
    print("Pipeline ready.")

    print(
        f"Opening stream via "
        f"{'GStreamer+NVDEC' if args.nvdec else 'GStreamer' if args.gstreamer else 'FFmpeg'}..."
    )
    if args.gstreamer or args.nvdec:
        from gst_grabber import build_gstreamer_from_url

        grabber = build_gstreamer_from_url(args.url, use_nvdec=args.nvdec)
    else:
        grabber = build_grabber("rtsp", args.url)

    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, 1280, 720)

    show_landmarks = True
    scale = args.scale
    fps_window = collections.deque(maxlen=30)
    print("Hotkeys: q=quit, s=snapshot, l=toggle landmarks, +/-=resize")

    try:
        for frame in grabber:
            t0 = time.monotonic()
            faces = pipeline.analyze(frame)
            inference_ms = (time.monotonic() - t0) * 1000
            fps_window.append(time.monotonic())
            if len(fps_window) >= 2:
                fps = (len(fps_window) - 1) / (fps_window[-1] - fps_window[0])
            else:
                fps = 0.0

            annotated = _draw_overlay(
                frame, faces, fps, inference_ms,
                show_landmarks=show_landmarks,
                detection_model=det, recognition_model=rec,
            )

            if scale != 1.0:
                annotated = cv2.resize(
                    annotated,
                    (int(annotated.shape[1] * scale), int(annotated.shape[0] * scale)),
                    interpolation=cv2.INTER_AREA,
                )

            cv2.imshow(WINDOW, annotated)
            key = cv2.waitKey(1) & 0xFF

            if key == ord("q") or key == 27:
                break
            if key == ord("s"):
                ts = int(time.time())
                path = OUT_DIR / f"live_{ts}.jpg"
                cv2.imwrite(str(path), frame)
                print(f"  saved → {path}")
            if key == ord("l"):
                show_landmarks = not show_landmarks
                print(f"  landmarks: {'on' if show_landmarks else 'off'}")
            if key in (ord("+"), ord("=")):
                scale = min(1.0, scale + 0.1)
                print(f"  scale: {scale:.1f}")
            if key == ord("-"):
                scale = max(0.2, scale - 0.1)
                print(f"  scale: {scale:.1f}")
    except KeyboardInterrupt:
        print("\ninterrupted")
    finally:
        grabber.release()
        cv2.destroyAllWindows()

    return 0


if __name__ == "__main__":
    sys.exit(main())
