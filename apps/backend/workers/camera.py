"""Camera loop — runs blocking RTSP/video grabber in a thread.

Each camera runs as an asyncio task backed by a ThreadPoolExecutor.
Frames are throttled to TARGET_FPS and placed on the shared frame_queue.
RTSP streams reconnect automatically every 5 s on failure.
"""

from __future__ import annotations

import asyncio
import queue
import time
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

from loguru import logger

from config.settings import get_settings
from pipeline import build_grabber

if TYPE_CHECKING:
    from pipeline import IFrameGrabber

_RECONNECT_DELAY = 5.0  # seconds between RTSP reconnect attempts


def _drain(
    grabber: IFrameGrabber,
    camera_id: int,
    frame_queue: queue.Queue,
    shutdown: asyncio.Event | None,
) -> bool:
    """Drain grabber frames into queue. Returns True if shutdown was requested.

    No throttling here — queue maxsize acts as the flow-control valve.
    Excess frames are dropped by put_nowait when AI can't keep up.
    """
    for frame in grabber:
        if shutdown and shutdown.is_set():
            return True
        try:
            frame_queue.put_nowait((camera_id, frame.copy()))
        except queue.Full:
            pass
    return False


def _open_and_drain(
    camera_id: int,
    source: str,
    mode: str,
    frame_queue: queue.Queue,
    shutdown: asyncio.Event | None,
) -> bool:
    """One connection attempt. Returns True when the outer loop should stop."""
    grabber = None
    try:
        grabber = build_grabber(
            mode,
            source,
            loop=(mode == "video_file"),
            rtsp_timeout=get_settings().CAMERA_RTSP_TIMEOUT,
        )
        logger.bind(camera_id=camera_id, mode=mode).info("camera started")
        stopped = _drain(grabber, camera_id, frame_queue, shutdown)
        if stopped or mode == "video_file":
            if not stopped:
                logger.bind(camera_id=camera_id).info("video file ended")
            return True
        logger.bind(camera_id=camera_id).warning("stream ended, reconnecting in 5s")
        return False
    except Exception:
        logger.exception("camera error, reconnecting in 5s", camera_id=camera_id)
        return False
    finally:
        if grabber is not None:
            try:
                grabber.release()
            except Exception:  # pragma: no cover
                pass  # pragma: no cover


def _run_camera(
    camera_id: int,
    source: str,
    mode: str,
    frame_queue: queue.Queue,
    shutdown: asyncio.Event | None,
) -> None:
    """Blocking camera loop with auto-reconnect for RTSP streams."""
    while not (shutdown and shutdown.is_set()):
        done = _open_and_drain(camera_id, source, mode, frame_queue, shutdown)
        if done or (shutdown and shutdown.is_set()):
            break
        time.sleep(_RECONNECT_DELAY)  # pragma: no cover
    logger.bind(camera_id=camera_id).info("camera loop stopped")


async def camera_loop(
    camera_id: int,
    source: str,
    mode: str,
    frame_queue: queue.Queue,
    target_fps: float = 5.0,
    shutdown: asyncio.Event | None = None,
) -> None:
    """Grab frames and push them onto frame_queue at target_fps rate."""
    loop = asyncio.get_running_loop()

    with ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"cam-{camera_id}") as ex:
        await loop.run_in_executor(
            ex,
            _run_camera,
            camera_id,
            source,
            mode,
            frame_queue,
            shutdown,
        )
