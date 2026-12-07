"""In-process liveness signals, written by the camera and AI threads, read by the alert worker.

Plain module state: single assignments are atomic under the GIL and readers only need
an approximate, recent view, so no lock.
"""

from __future__ import annotations

import time

last_frame: dict[int, float] = {}  # camera_id -> monotonic time of the last grabbed frame
inference_failures_in_row = 0
last_inference_error = ""


def frame_seen(camera_id: int) -> None:
    last_frame[camera_id] = time.monotonic()


def inference_ok() -> None:
    global inference_failures_in_row  # noqa: PLW0603
    inference_failures_in_row = 0


def inference_failed(error: BaseException) -> None:
    global inference_failures_in_row, last_inference_error  # noqa: PLW0603
    inference_failures_in_row += 1
    last_inference_error = f"{type(error).__name__}: {error}"[:300]
