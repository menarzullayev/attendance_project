"""Camera loop — runs blocking RTSP/video grabber in a thread.

Each camera runs as an asyncio task backed by a ThreadPoolExecutor.
Frames are throttled to TARGET_FPS and placed on the shared frame_queue.
"""

from __future__ import annotations

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor

from loguru import logger

from pipeline import build_grabber


async def camera_loop(
    camera_id: int,
    source: str,
    mode: str,
    frame_queue: "asyncio.Queue[tuple[int, object]]",
    target_fps: float = 5.0,
    shutdown: asyncio.Event | None = None,
) -> None:
    """Grab frames and push them onto frame_queue at target_fps rate."""
    loop = asyncio.get_running_loop()
    frame_interval = 1.0 / max(target_fps, 0.1)
    last_dispatch = 0.0

    def _run() -> None:
        nonlocal last_dispatch
        grabber = build_grabber(mode, source, loop=(mode == "video_file"))
        logger.bind(camera_id=camera_id, mode=mode, fps=target_fps).info(
            "camera loop started"
        )
        try:
            for frame in grabber:
                if shutdown and shutdown.is_set():
                    break
                now = time.monotonic()
                if now - last_dispatch < frame_interval:
                    continue
                last_dispatch = now
                asyncio.run_coroutine_threadsafe(
                    frame_queue.put((camera_id, frame)), loop
                )
        except Exception:
            logger.exception("camera loop crashed", camera_id=camera_id)
        finally:
            grabber.release()
            logger.bind(camera_id=camera_id).info("camera loop stopped")

    with ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"cam-{camera_id}") as ex:
        await loop.run_in_executor(ex, _run)
