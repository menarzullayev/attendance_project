"""Shared async frame buffer — written by ai_worker, read by MJPEG stream."""

from __future__ import annotations

import asyncio

import cv2
import numpy as np

_latest_frames: dict[int, bytes] = {}
_lock = asyncio.Lock()


async def push_frame(camera_id: int, frame: np.ndarray) -> None:
    _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
    async with _lock:
        _latest_frames[camera_id] = buf.tobytes()


async def get_latest_frame(camera_id: int) -> bytes | None:
    async with _lock:
        return _latest_frames.get(camera_id)


def get_active_cameras() -> list[int]:
    return sorted(_latest_frames.keys())
