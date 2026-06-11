"""HLS stream output via GStreamer hlssink2.

Writes annotated BGR frames to gst-launch-1.0 fdsrc pipeline.
hlssink2 produces .ts segments + live.m3u8 playlist in hls_dir.
FastAPI serves those files directly — no mediamtx needed.
A dedicated writer thread drains the queue so AI inference is never blocked.
"""

from __future__ import annotations

import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
from loguru import logger


class RTSPStreamWriter:
    """Push annotated frames → GStreamer hlssink2 → HLS files in hls_dir."""

    def __init__(
        self,
        fps: int,
        bitrate_kbps: int,
        hls_dir: str,
        scale_width: int = 1280,
        scale_height: int = 720,
    ) -> None:
        self._fps = fps
        self._bitrate = bitrate_kbps
        self._hls_dir = Path(hls_dir)
        self._scale_w = scale_width
        self._scale_h = scale_height
        self._min_interval = 1.0 / fps

        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._frame_queue: queue.Queue[np.ndarray | None] = queue.Queue(maxsize=2)
        self._last_push = 0.0
        self._started = False

    # ── public API ────────────────────────────────────────────────────────────

    def start(self, width: int, height: int) -> None:
        if shutil.which("gst-launch-1.0") is None:
            raise RuntimeError("gst-launch-1.0 not found — install gstreamer1.0-tools")
        self._hls_dir.mkdir(parents=True, exist_ok=True)
        seg_pattern = str(self._hls_dir / "seg%05d.ts")
        playlist = str(self._hls_dir / "live.m3u8")
        self._proc = subprocess.Popen(  # noqa: S603, S607
            [
                "gst-launch-1.0", "-q",
                "fdsrc", "fd=0",
                "!", "rawvideoparse",
                f"width={width}", f"height={height}",
                "format=bgr", f"framerate={self._fps}/1",
                "!", "videoconvert",
                "!", "videoscale",
                "!", f"video/x-raw,width={self._scale_w},height={self._scale_h}",
                "!", "x264enc",
                "tune=zerolatency",
                f"bitrate={self._bitrate}",
                "speed-preset=ultrafast",
                f"key-int-max={self._fps * 2}",
                "!", "h264parse",
                "!", "hlssink2",
                f"location={seg_pattern}",
                f"playlist-location={playlist}",
                "target-duration=2",
                "max-files=5",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self._thread = threading.Thread(target=self._writer_loop, name="hls-writer", daemon=True)
        self._thread.start()
        self._started = True
        logger.info("HLS stream started", hls_dir=str(self._hls_dir))

    def push_frame(self, frame: np.ndarray) -> None:
        """Throttle to target FPS; drop frames when writer can't keep up."""
        if not self._started:
            return
        now = time.monotonic()
        if now - self._last_push < self._min_interval:
            return
        self._last_push = now
        try:
            self._frame_queue.put_nowait(frame)
        except queue.Full:
            pass  # drop — writer is behind, stream skips a frame

    def stop(self) -> None:
        if not self._started:
            return
        self._frame_queue.put(None)  # sentinel → writer thread exits
        if self._thread:
            self._thread.join(timeout=3)
        if self._proc:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
            except OSError:
                pass
            self._proc.terminate()
            self._proc.wait(timeout=3)
        self._started = False
        logger.info("HLS stream stopped")

    # ── internal ──────────────────────────────────────────────────────────────

    def _writer_loop(self) -> None:
        """Write frames at target FPS, repeating the last frame when AI is slower.

        AI inference runs at ~12 fps on CPU; GStreamer expects a steady 30 fps.
        Without repetition hlssink2 produces irregular segment durations → freeze.
        """
        frame_interval = 1.0 / self._fps
        last_frame: np.ndarray | None = None
        next_write = time.monotonic()

        while True:
            now = time.monotonic()
            wait = max(0.001, next_write - now)
            try:
                item = self._frame_queue.get(timeout=wait)
                if item is None:  # stop sentinel
                    break
                last_frame = item
            except queue.Empty:
                pass  # no new AI frame — will repeat last_frame below

            if last_frame is None:
                next_write += frame_interval
                continue

            if self._proc is None or self._proc.poll() is not None:
                logger.warning("GStreamer pipeline died — stream stopped")
                break
            try:
                assert self._proc.stdin is not None
                self._proc.stdin.write(last_frame.tobytes())
                self._proc.stdin.flush()
            except OSError:
                logger.warning("GStreamer pipe broken — stream stopped")
                break
            next_write += frame_interval
