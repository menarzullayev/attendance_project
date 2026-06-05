"""MJPEG live stream endpoint — browser-viewable camera feed."""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

import cv2
import numpy as np
from fastapi import APIRouter
from fastapi.responses import HTMLResponse, StreamingResponse
from loguru import logger

router = APIRouter()

# Latest frame per camera_id — written by camera_loop, read by stream endpoint
_latest_frames: dict[int, bytes] = {}
_frame_lock = asyncio.Lock()


async def push_frame(camera_id: int, frame: np.ndarray) -> None:
    """Called by camera_loop to update the latest frame."""
    _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
    async with _frame_lock:
        _latest_frames[camera_id] = buf.tobytes()


async def _mjpeg_generator(camera_id: int) -> AsyncIterator[bytes]:
    """Yield MJPEG frames at ~10fps."""
    boundary = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
    no_signal = _make_no_signal_frame()
    while True:
        async with _frame_lock:
            frame = _latest_frames.get(camera_id)
        data = frame if frame else no_signal
        yield boundary + data + b"\r\n"
        await asyncio.sleep(0.1)  # 10 fps


def _make_no_signal_frame() -> bytes:
    img = np.zeros((240, 320, 3), dtype=np.uint8)
    cv2.putText(img, "No Signal", (80, 130), cv2.FONT_HERSHEY_SIMPLEX,
                1.2, (100, 100, 100), 2)
    _, buf = cv2.imencode(".jpg", img)
    return buf.tobytes()


@router.get("/stream/{camera_id}", include_in_schema=False)
async def mjpeg_stream(camera_id: int) -> StreamingResponse:
    """MJPEG stream — open in browser or VLC: http://host:8080/stream/1"""
    return StreamingResponse(
        _mjpeg_generator(camera_id),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@router.get("/stream", include_in_schema=False, response_class=HTMLResponse)
async def stream_page() -> str:
    """Simple HTML page showing all active camera streams."""
    cameras = sorted(_latest_frames.keys()) or [1]
    imgs = "".join(
        f'<div style="margin:10px;display:inline-block">'
        f'<p style="color:#aaa;margin:4px 0">Kamera {c}</p>'
        f'<img src="/stream/{c}" style="width:640px;border:1px solid #333">'
        f'</div>'
        for c in cameras
    )
    return f"""<!DOCTYPE html>
<html>
<head>
  <title>Sammu Attendance — Live</title>
  <style>body{{background:#111;font-family:sans-serif;text-align:center;padding:20px}}
  h2{{color:#fff}}</style>
</head>
<body>
  <h2>Sammu Attendance — Live Stream</h2>
  {imgs}
</body>
</html>"""
