"""Frame loop — continuously grab frames and dispatch to Celery.

Run: uv run python apps/worker-ai/main.py
"""

from __future__ import annotations

import base64
import os
import signal
import sys
import time
from types import FrameType

import cv2
from loguru import logger

from celery_app import celery_app  # noqa: F401  (registers tasks)
from pipeline import build_grabber


_shutdown = False


def _signal_handler(signum: int, frame: FrameType | None) -> None:
    global _shutdown
    logger.warning(f"received signal {signum}, shutting down")
    _shutdown = True


def main() -> int:
    """Frame loop."""
    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    camera_mode = os.getenv("CAMERA_MODE", "video_file")
    camera_source = os.getenv(
        "CAMERA_SOURCE", "tests/fixtures/sample_streams/main_gate.mp4"
    )
    camera_id = int(os.getenv("CAMERA_ID", "1"))
    target_fps = float(os.getenv("TARGET_FPS", "5.0"))  # send 5 FPS to Celery

    logger.bind(
        mode=camera_mode,
        source=camera_source,
        camera_id=camera_id,
        target_fps=target_fps,
    ).info("frame loop starting")

    grabber = build_grabber(camera_mode, camera_source, loop=True)
    frame_interval = 1.0 / target_fps
    last_dispatch = 0.0
    dispatched = 0

    try:
        for frame in grabber:
            if _shutdown:
                break

            now = time.monotonic()
            if now - last_dispatch < frame_interval:
                continue

            # Encode + dispatch
            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if not ok:
                continue

            frame_b64 = base64.b64encode(buf.tobytes()).decode()
            celery_app.send_task(
                "tasks.recognize.process_frame",
                kwargs={"frame_b64": frame_b64, "camera_id": camera_id},
                queue="ai_gpu",
            )
            dispatched += 1
            last_dispatch = now

            if dispatched % 30 == 0:
                logger.info("dispatched frames", count=dispatched)

    except Exception:
        logger.exception("frame loop crashed")
        return 1
    finally:
        grabber.release()
        logger.info("frame loop stopped", total_dispatched=dispatched)

    return 0


if __name__ == "__main__":
    sys.exit(main())
