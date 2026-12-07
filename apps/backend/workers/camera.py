"""Camera loop — runs blocking RTSP grabber in a thread.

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
from infrastructure import health
from pipeline import build_grabber

if TYPE_CHECKING:
    from pipeline import IFrameGrabber

_RECONNECT_DELAY = 5.0  # seconds between RTSP reconnect attempts


def _drain(
    grabber: IFrameGrabber,
    camera_id: int,
    frame_queue: queue.Queue,
    shutdown: asyncio.Event | None,
    target_fps: float,
) -> bool:
    """Drain grabber frames into queue. Returns True if shutdown was requested.

    Frames are read from the socket as fast as they arrive (so the RTSP buffer
    never falls behind) but only forwarded at target_fps. Without this the
    queue took whatever the camera produced, which made TARGET_FPS a dead
    setting and left the tracker's frame budgets (max_lost / min_hits, both
    derived from TARGET_FPS) meaning an unknown amount of wall-clock time.
    Queue maxsize remains the second valve for when AI still cannot keep up.
    """
    min_interval = 1.0 / target_fps if target_fps > 0 else 0.0
    last_emit = float("-inf")  # monotonic starts near 0 after boot: always emit the first frame
    for frame in grabber:
        if shutdown and shutdown.is_set():
            return True
        health.frame_seen(camera_id)
        now = time.monotonic()
        if min_interval and (now - last_emit) < min_interval:
            continue
        last_emit = now
        try:
            frame_queue.put_nowait((camera_id, frame.copy()))
        except queue.Full:
            pass
    return False


def _open_and_drain(
    camera_id: int,
    source: str,
    frame_queue: queue.Queue,
    shutdown: asyncio.Event | None,
    target_fps: float,
) -> bool:
    """One connection attempt. Returns True when shutdown was requested."""
    grabber = None
    try:
        grabber = build_grabber(source, rtsp_timeout=get_settings().CAMERA_RTSP_TIMEOUT)
        logger.bind(camera_id=camera_id, target_fps=target_fps).info("camera started")
        stopped = _drain(grabber, camera_id, frame_queue, shutdown, target_fps)
        if stopped:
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
    frame_queue: queue.Queue,
    shutdown: asyncio.Event | None,
    target_fps: float,
) -> None:
    """Blocking camera loop with auto-reconnect."""
    while not (shutdown and shutdown.is_set()):
        done = _open_and_drain(camera_id, source, frame_queue, shutdown, target_fps)
        if done or (shutdown and shutdown.is_set()):
            break
        time.sleep(_RECONNECT_DELAY)  # pragma: no cover
    logger.bind(camera_id=camera_id).info("camera loop stopped")


async def camera_loop(
    camera_id: int,
    source: str,
    frame_queue: queue.Queue,
    target_fps: float = 5.0,
    shutdown: asyncio.Event | None = None,
) -> None:
    """Grab frames and push them onto frame_queue."""
    loop = asyncio.get_running_loop()

    with ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"cam-{camera_id}") as ex:
        await loop.run_in_executor(
            ex,
            _run_camera,
            camera_id,
            source,
            frame_queue,
            shutdown,
            target_fps,
        )
