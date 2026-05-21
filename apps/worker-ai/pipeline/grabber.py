"""Frame grabber — RTSP, video file, or image directory.

Abstraction allows dev (video file) → production (RTSP) with config switch.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np
import numpy.typing as npt
from loguru import logger


class IFrameGrabber(Protocol):
    """Frame source interface."""

    def __iter__(self) -> Iterator[npt.NDArray[np.uint8]]: ...

    def release(self) -> None: ...


class RTSPGrabber:
    """Live RTSP stream grabber (production)."""

    def __init__(
        self,
        rtsp_url: str,
        timeout: int = 10,
        reconnect_seconds: int = 5,
    ) -> None:
        self.rtsp_url = rtsp_url
        self.timeout = timeout
        self.reconnect_seconds = reconnect_seconds
        self.cap: cv2.VideoCapture | None = None
        self._open()

    def _open(self) -> None:
        logger.bind(rtsp=self.rtsp_url).info("opening RTSP stream")
        self.cap = cv2.VideoCapture(self.rtsp_url, cv2.CAP_FFMPEG)
        if not self.cap.isOpened():
            raise RuntimeError(f"Failed to open RTSP: {self.rtsp_url}")

    def __iter__(self) -> Iterator[npt.NDArray[np.uint8]]:
        if self.cap is None:
            self._open()
        assert self.cap is not None

        consecutive_failures = 0
        while True:
            ret, frame = self.cap.read()
            if not ret:
                consecutive_failures += 1
                logger.warning(
                    "RTSP frame read failed",
                    consecutive_failures=consecutive_failures,
                )
                if consecutive_failures >= 30:
                    logger.error("RTSP stream lost — reconnecting")
                    self.release()
                    time.sleep(self.reconnect_seconds)
                    self._open()
                    consecutive_failures = 0
                continue

            consecutive_failures = 0
            yield frame

    def release(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None


class VideoFileGrabber:
    """Read frames from a video file (development / simulation).

    Per SIMULATION.md: dev mode replaces RTSP with mp4/avi.
    """

    def __init__(
        self,
        path: str | Path,
        loop: bool = True,
        target_fps: float = 30.0,
    ) -> None:
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"Video file not found: {self.path}")
        self.loop = loop
        self.target_fps = target_fps
        self.cap = cv2.VideoCapture(str(self.path))
        if not self.cap.isOpened():
            raise RuntimeError(f"Cannot open video: {self.path}")
        logger.bind(path=str(self.path), loop=loop).info("video file grabber ready")

    def __iter__(self) -> Iterator[npt.NDArray[np.uint8]]:
        frame_interval = 1.0 / self.target_fps
        last_yield = time.monotonic()

        while True:
            ret, frame = self.cap.read()
            if not ret:
                if self.loop:
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                logger.info("video file exhausted")
                break

            # throttle to target FPS
            elapsed = time.monotonic() - last_yield
            sleep_for = frame_interval - elapsed
            if sleep_for > 0:
                time.sleep(sleep_for)
            last_yield = time.monotonic()

            yield frame

    def release(self) -> None:
        self.cap.release()


def build_grabber(
    mode: str,
    source: str,
    *,
    loop: bool = True,
    use_gstreamer: bool = False,
    use_nvdec: bool = False,
    gst_latency_ms: int = 100,
) -> IFrameGrabber:
    """Factory: build appropriate grabber from config.

    Args:
        mode: "rtsp" | "video_file" | "image_directory"
        source: RTSP URL or file path. For RTSP, credentials may be embedded
            (handled by GStreamerRTSPGrabber by splitting them out, or by
            cv2.VideoCapture which passes them through to FFmpeg).
        loop: For video_file mode, restart from the beginning on EOF.
        use_gstreamer: For RTSP, use the GStreamer backend (lower latency,
            optional hardware decode) instead of cv2+FFmpeg.
        use_nvdec: GStreamer-only; route H.264 through NVIDIA NVDEC.
    """
    if mode == "rtsp":
        if use_gstreamer:
            # Lazy import — only require gi/PyGObject when actually used.
            from urllib.parse import urlparse, urlunparse

            from .gst_grabber import GStreamerRTSPGrabber

            user_id: str | None = None
            user_pw: str | None = None
            parsed = urlparse(source)
            if parsed.username or parsed.password:
                user_id = parsed.username
                user_pw = parsed.password
                # Strip credentials from URL — GStreamer reads them as properties
                netloc = parsed.hostname or ""
                if parsed.port:
                    netloc = f"{netloc}:{parsed.port}"
                source = urlunparse(parsed._replace(netloc=netloc))

            return GStreamerRTSPGrabber(
                source,
                user_id=user_id,
                user_pw=user_pw,
                use_nvdec=use_nvdec,
                latency_ms=gst_latency_ms,
            )
        return RTSPGrabber(source)
    if mode == "video_file":
        return VideoFileGrabber(source, loop=loop)
    raise ValueError(f"Unsupported grabber mode: {mode}")
