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


def _mask_rtsp_url(url: str) -> str:
    """Return RTSP URL with password redacted for logs and error messages."""
    from urllib.parse import urlparse, urlunparse

    parsed = urlparse(url)
    if not parsed.scheme:
        return url
    username = parsed.username
    password = parsed.password
    if not username and not password:
        return url
    host = parsed.hostname or ""
    if parsed.port is not None:
        host = f"{host}:{parsed.port}"
    netloc = f"{username}:***@{host}" if username else host
    return urlunparse(parsed._replace(netloc=netloc))


class IFrameGrabber(Protocol):
    """Frame source interface."""

    def __iter__(self) -> Iterator[npt.NDArray[np.uint8]]: ...

    def release(self) -> None: ...


class RTSPGrabber:
    """Live RTSP stream grabber with self-healing reconnect.

    Resilience features (added after live demo dropped the stream twice while
    a colleague was hot-swapping the PoE cable):

      - **Exponential backoff** on reconnect: 1s → 2s → 4s → 8s → 16s → 30s cap.
        Linear retries (the previous behaviour) hammered the camera the moment
        it started booting back up and lost the race.
      - **Stale-frame timeout**: even if `cap.read()` keeps returning True (it
        can, with the same buffered frame), trigger reconnect after N seconds
        without a new frame.
      - **Max retries**: bounded so the loop eventually surfaces a permanent
        failure (default unbounded with `max_retries=None`).
      - **Health API**: `is_connected()`, `get_stats()` for observability.
    """

    def __init__(
        self,
        rtsp_url: str,
        *,
        timeout: int = 10,
        initial_backoff_seconds: float = 1.0,
        max_backoff_seconds: float = 30.0,
        stale_timeout_seconds: float = 10.0,
        max_retries: int | None = None,
        read_fail_threshold: int = 30,
    ) -> None:
        self.rtsp_url = rtsp_url
        self.timeout = timeout
        self.initial_backoff = initial_backoff_seconds
        self.max_backoff = max_backoff_seconds
        self.stale_timeout = stale_timeout_seconds
        self.max_retries = max_retries
        self.read_fail_threshold = read_fail_threshold

        self.cap: cv2.VideoCapture | None = None
        self._last_frame_time: float = 0.0
        self._frame_count: int = 0
        self._reconnect_count: int = 0
        self._consecutive_failures: int = 0

        self._open()

    def _open(self) -> None:
        logger.bind(rtsp=_mask_rtsp_url(self.rtsp_url)).info("opening RTSP stream")
        self.cap = cv2.VideoCapture(self.rtsp_url, cv2.CAP_FFMPEG)
        if not self.cap.isOpened():
            raise RuntimeError(f"Failed to open RTSP: {_mask_rtsp_url(self.rtsp_url)}")
        self._last_frame_time = time.monotonic()
        self._consecutive_failures = 0

    def _reconnect_with_backoff(self) -> bool:
        """Tear down the capture, sleep (exponential backoff), and reopen.

        Returns True when reconnect succeeded; False if `max_retries` is set
        and exhausted. Caller is responsible for breaking the iterator loop
        when False is returned.
        """
        attempt = 0
        backoff = self.initial_backoff
        while True:
            attempt += 1
            self._reconnect_count += 1
            self.release()
            logger.warning(
                f"RTSP reconnect attempt {attempt}"
                f"{f' / {self.max_retries}' if self.max_retries else ''} — "
                f"sleeping {backoff:.1f}s"
            )
            time.sleep(backoff)
            try:
                self._open()
                logger.info(f"✓ RTSP reconnected (total reconnects: {self._reconnect_count})")
                return True
            except RuntimeError as exc:
                logger.warning(f"reconnect attempt {attempt} failed: {exc}")
                if self.max_retries is not None and attempt >= self.max_retries:
                    logger.error("RTSP reconnect exhausted — giving up")
                    return False
                backoff = min(backoff * 2, self.max_backoff)

    def __iter__(self) -> Iterator[npt.NDArray[np.uint8]]:
        if self.cap is None:
            self._open()
        assert self.cap is not None

        while True:
            ret, frame = self.cap.read()
            now = time.monotonic()
            stale = (now - self._last_frame_time) > self.stale_timeout

            if ret and frame is not None and not stale:
                self._last_frame_time = now
                self._consecutive_failures = 0
                self._frame_count += 1
                yield frame
                continue

            # Either read failed OR no fresh frame for too long.
            self._consecutive_failures += 1
            if stale:
                logger.warning(
                    f"stale RTSP stream — no fresh frame for "
                    f"{now - self._last_frame_time:.1f}s"
                )
            else:
                logger.warning(
                    f"RTSP read fail (consecutive={self._consecutive_failures})"
                )

            if stale or self._consecutive_failures >= self.read_fail_threshold:
                if not self._reconnect_with_backoff():
                    break  # max retries exhausted

    def is_connected(self) -> bool:
        if self.cap is None or not self.cap.isOpened():
            return False
        return (time.monotonic() - self._last_frame_time) < self.stale_timeout

    def get_stats(self) -> dict:
        return {
            "frame_count": self._frame_count,
            "reconnect_count": self._reconnect_count,
            "consecutive_failures": self._consecutive_failures,
            "last_frame_age_s": (
                time.monotonic() - self._last_frame_time
                if self._last_frame_time else None
            ),
            "is_connected": self.is_connected(),
        }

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
