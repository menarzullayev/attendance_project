#!/usr/bin/env python3
"""Simulate BYTETrack + recognition from test video (no RTSP/camera thread)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "apps" / "backend"
VIDEO = ROOT / "test_data" / "workers" / "Mansurbek" / "Mansurbek_track_test.mp4"

os.environ.setdefault("ATTENDANCE_HOME", str(ROOT))
os.environ.setdefault("DB_PATH", str(ROOT / "data" / "attendance.db"))
os.environ.setdefault("SAVE_SNAPSHOTS", "false")

sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

import cv2  # noqa: E402
from config.settings import get_settings  # noqa: E402
from workers.ai_worker import _get_pipeline, _get_tracker, _process_frame  # noqa: E402


def main() -> None:
    if not VIDEO.is_file():
        raise SystemExit(f"Video missing: {VIDEO}")

    cap = cv2.VideoCapture(str(VIDEO))
    if not cap.isOpened():
        raise SystemExit(f"Cannot open: {VIDEO}")

    settings = get_settings()
    camera_id = settings.CAMERA_1_ID
    total_events = 0
    frame_idx = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame_idx += 1
        events, _ = _process_frame(camera_id, frame)
        if events:
            total_events += len(events)
            for ev in events:
                print(
                    f"EVENT frame={frame_idx} user={ev['data']['full_name']} "
                    f"confidence={ev['data']['confidence']}"
                )

    cap.release()
    print(f"done: frames={frame_idx} events={total_events}")
    if total_events == 0:
        raise SystemExit("FAIL: no visit events (track never expired/recognized)")


if __name__ == "__main__":
    main()
