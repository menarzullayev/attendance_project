"""GStreamer RTSP frame grabber — low-latency, optional NVDEC hardware decode.

Why a separate grabber?
-----------------------
The default RTSPGrabber uses cv2.VideoCapture + FFmpeg backend. That works but:
  - FFmpeg accumulates frames in a 30+ frame buffer (default), adding ~1s latency
  - No hardware H.264 decode (CPU heavy on multi-camera setups)
  - Reconnect logic is opaque

GStreamer addresses all three:
  - `latency=100` rtspsrc option keeps the jitter buffer ≤100ms
  - `nvh264dec` (NVDEC) decodes H.264 on the GPU — frees CPU for face inference
  - `rtspsrc` re-establishes the connection automatically on transient failures

Pipeline (auto-selected based on `use_nvdec` flag):
  rtspsrc → rtph264depay → h264parse → [nvh264dec | avdec_h264]
         → videoconvert → video/x-raw,format=BGR → appsink

The appsink emits BGR numpy frames compatible with OpenCV / InsightFace.

Requires (Ubuntu):
  apt install python3-gi gstreamer1.0-tools gstreamer1.0-plugins-{base,good,bad,ugly}
  apt install gstreamer1.0-libav         # avdec_h264 (CPU fallback)
  # nvh264dec ships with gstreamer1.0-plugins-bad on Ubuntu 24.04
"""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Iterator
from typing import Any, Final

import cv2  # type: ignore[import-not-found]
import gi  # type: ignore[import-not-found]
import numpy as np
import numpy.typing as npt
from infrastructure.url_utils import mask_rtsp_url
from loguru import logger

gi.require_version("Gst", "1.0")
from gi.repository import Gst  # type: ignore[import-not-found]  # noqa: E402


_GST_INITIALIZED: Final = False


def _ensure_gst_init() -> None:
    global _GST_INITIALIZED
    if not _GST_INITIALIZED:
        Gst.init(None)
        globals()["_GST_INITIALIZED"] = True


# ─── Pipeline factory ───


def _build_pipeline_str(
    *,
    rtsp_url: str,
    user_id: str | None,
    user_pw: str | None,
    latency_ms: int,
    use_nvdec: bool,
    width: int | None,
    height: int | None,
) -> str:
    """Construct a GStreamer pipeline description string.

    Passing user/pw via rtspsrc properties (not embedded in URL) avoids the
    realm-quoting bug on Hi35xx / Novatek firmware (e.g., the WS-I4N1C1 returns
    `realm="@"` which trips most URL-parser-based clients).
    """
    cred_str = ""
    if user_id:
        cred_str += f' user-id="{user_id}"'
    if user_pw is not None:
        cred_str += f' user-pw="{user_pw}"'

    # We pull I420 (YUV 4:2:0 planar) and convert to BGR in Python via cv2.
    # Why: in GStreamer 1.24.2 on Ubuntu 24.04, asking `videoconvert` for
    # explicit `format=BGR`/`format=RGB` silently produces a buffer filled
    # with 0x80 bytes (no colour-space conversion happens). Pulling I420 is
    # zero-copy on the GStreamer side (it's the decoder's native output) and
    # cv2.cvtColor(..., COLOR_YUV2BGR_I420) handles the BGR conversion
    # efficiently on the consumer side.
    caps = "video/x-raw,format=I420"
    if width and height:
        caps += f",width={width},height={height}"

    # NVDEC writes into CUDA memory; we must explicitly download to system
    # memory before plain `videoconvert` (CPU) can re-arrange to I420.
    if use_nvdec:
        decode_stage = "nvh264dec ! cudadownload ! videoconvert"
    else:
        decode_stage = "avdec_h264 ! videoconvert"

    # `drop=true` + `max-buffers=1` keep us at the LIVE edge — old frames are
    # dropped, never buffered.
    return (
        f'rtspsrc location="{rtsp_url}" protocols=tcp '
        f"latency={latency_ms} drop-on-latency=true{cred_str} "
        "! rtph264depay "
        "! h264parse "
        f"! {decode_stage} "
        f"! {caps} "
        "! appsink name=sink emit-signals=true sync=false "
        "max-buffers=1 drop=true"
    )


# ─── Grabber ───


class GStreamerRTSPGrabber:
    """Pull BGR numpy frames from an RTSP stream via GStreamer + appsink.

    Conforms to the IFrameGrabber protocol (pipeline/grabber.py):
    iteration yields `np.ndarray` of shape (H, W, 3), dtype uint8.

    Thread model:
      - GStreamer pipeline runs in its own GLib MainLoop thread.
      - `new-sample` callback pushes the latest frame into a 1-slot queue.
      - The iterator pops from that queue (blocking with timeout).

    The 1-slot queue + `drop=true` on appsink mean we always serve the most
    recent frame; older ones are discarded. That is the right behaviour for
    real-time face recognition — we cannot let frames pile up.
    """

    def __init__(
        self,
        rtsp_url: str,
        *,
        user_id: str | None = None,
        user_pw: str | None = None,
        latency_ms: int = 100,
        use_nvdec: bool = False,
        width: int | None = None,
        height: int | None = None,
        read_timeout_s: float = 5.0,
        # Reconnect knobs (same shape as RTSPGrabber for symmetry)
        initial_backoff_seconds: float = 1.0,
        max_backoff_seconds: float = 30.0,
        stale_timeout_seconds: float = 10.0,
        max_retries: int | None = None,
    ) -> None:
        _ensure_gst_init()

        self.rtsp_url = rtsp_url
        self.user_id = user_id
        self.user_pw = user_pw
        self.latency_ms = latency_ms
        self.use_nvdec = use_nvdec
        self.width = width
        self.height = height
        self.read_timeout_s = read_timeout_s
        self.initial_backoff = initial_backoff_seconds
        self.max_backoff = max_backoff_seconds
        self.stale_timeout = stale_timeout_seconds
        self.max_retries = max_retries

        self._pipeline = None
        self._sink = None
        self._bus = None
        self._frame_q: queue.Queue[np.ndarray] = queue.Queue(maxsize=1)
        self._stop_event = threading.Event()
        self._pipeline_error = threading.Event()

        # Placeholder-buffer warmup state (see _on_new_sample for context).
        self._real_data_seen = False
        self._placeholder_count = 0

        # Health / stats
        self._last_frame_time: float = 0.0
        self._frame_count: int = 0
        self._reconnect_count: int = 0

        self._start_pipeline()

    def _start_pipeline(self) -> None:
        """Build, configure, and start a fresh GStreamer pipeline.

        Idempotent: tears down any previous pipeline before starting a new one.
        Resets warmup state (we expect the first ~20 placeholder buffers again
        after every reconnect because the decoder restarts from scratch).
        """
        self._teardown_pipeline()

        pipeline_str = _build_pipeline_str(
            rtsp_url=self.rtsp_url,
            user_id=self.user_id,
            user_pw=self.user_pw,
            latency_ms=self.latency_ms,
            use_nvdec=self.use_nvdec,
            width=self.width,
            height=self.height,
        )
        masked = pipeline_str
        if self.user_pw:
            masked = masked.replace(self.user_pw, "***")
        logger.bind(decoder="nvh264dec" if self.use_nvdec else "avdec_h264").info(
            f"GStreamer pipeline: {masked}"
        )

        self._pipeline = Gst.parse_launch(pipeline_str)
        self._sink = self._pipeline.get_by_name("sink")
        self._sink.connect("new-sample", self._on_new_sample)
        self._bus = self._pipeline.get_bus()

        # Reset per-pipeline state
        self._real_data_seen = False
        self._placeholder_count = 0
        self._pipeline_error.clear()

        ret = self._pipeline.set_state(Gst.State.PLAYING)
        if ret == Gst.StateChangeReturn.FAILURE:
            self._teardown_pipeline()
            raise RuntimeError(
                f"Failed to start GStreamer pipeline for {mask_rtsp_url(self.rtsp_url)}"
            )
        self._last_frame_time = time.monotonic()

    def _teardown_pipeline(self) -> None:
        if self._pipeline is not None:
            self._pipeline.set_state(Gst.State.NULL)
            self._pipeline = None
        self._sink = None
        self._bus = None

    def _reconnect_with_backoff(self) -> bool:
        """Exponential-backoff reconnect. Returns True on success."""
        attempt = 0
        backoff = self.initial_backoff
        while True:
            attempt += 1
            self._reconnect_count += 1
            logger.warning(
                f"GStreamer reconnect attempt {attempt}"
                f"{f' / {self.max_retries}' if self.max_retries else ''} — "
                f"sleeping {backoff:.1f}s"
            )
            time.sleep(backoff)
            try:
                self._start_pipeline()
                logger.info(
                    f"✓ GStreamer reconnected "
                    f"(total reconnects: {self._reconnect_count})"
                )
                # Drain any stale frame still in the queue
                try:
                    while True:
                        self._frame_q.get_nowait()
                except queue.Empty:
                    pass
                return True
            except RuntimeError as exc:
                logger.warning(f"reconnect attempt {attempt} failed: {exc}")
                if self.max_retries is not None and attempt >= self.max_retries:
                    logger.error("GStreamer reconnect exhausted — giving up")
                    return False
                backoff = min(backoff * 2, self.max_backoff)

    def _on_new_sample(self, sink: Any) -> int:
        sample = sink.emit("pull-sample")
        if sample is None:
            return Gst.FlowReturn.OK
        buf = sample.get_buffer()
        struct = sample.get_caps().get_structure(0)
        width = struct.get_value("width")
        height = struct.get_value("height")

        # `extract_dup` returns a *bytes* copy that we own — the canonical
        # pythonic way to read a GstBuffer regardless of underlying memory
        # type (CPU, CUDA-downloaded, etc.).
        data = buf.extract_dup(0, buf.get_size())
        expected_i420 = width * height * 3 // 2
        if len(data) != expected_i420:
            logger.warning(
                f"Buffer size mismatch: got {len(data)} bytes, expected "
                f"{expected_i420} ({width}x{height} I420). "
                "Format negotiation may have selected something else."
            )
            return Gst.FlowReturn.OK

        # GStreamer often allocates and emits ~20 placeholder buffers filled
        # with 0x80 (neutral chroma) before the decoder's first real I-frame
        # actually flows through. Without this guard, downstream face
        # detection runs on uniform-gray frames and finds nothing.
        # We detect placeholders by sampling: real video content always has
        # >1 unique byte value across a 256-byte window.
        if not self._real_data_seen:
            head = data[:128]
            mid = data[len(data) // 2 : len(data) // 2 + 128]
            if len(set(head)) <= 2 and len(set(mid)) <= 2:
                self._placeholder_count += 1
                return Gst.FlowReturn.OK
            self._real_data_seen = True
            logger.info(
                f"GStreamer first real frame after {self._placeholder_count} "
                "placeholder buffer(s)"
            )

        # I420 is laid out as (H*3/2, W) with Y plane at top and interleaved
        # U/V planes below. cv2.cvtColor knows this layout.
        yuv = np.frombuffer(data, dtype=np.uint8).reshape(height * 3 // 2, width)
        frame = cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR_I420)

        # Health markers — feed into stale-timeout reconnect logic
        self._last_frame_time = time.monotonic()
        self._frame_count += 1

        # Single-slot queue — drop the previous unread frame.
        try:
            self._frame_q.put_nowait(frame)
        except queue.Full:
            try:
                self._frame_q.get_nowait()
            except queue.Empty:
                pass
            self._frame_q.put_nowait(frame)
        return Gst.FlowReturn.OK

    def _poll_bus(self) -> None:
        """Non-blocking bus check for ERROR / EOS. Sets _pipeline_error
        (not _stop_event) so the iterator can attempt a reconnect rather
        than terminate.
        """
        if self._bus is None:
            return
        msg = self._bus.pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
        if msg is None:
            return
        if msg.type == Gst.MessageType.ERROR:
            err, dbg = msg.parse_error()
            logger.error(f"GStreamer error: {err} | {dbg}")
            self._pipeline_error.set()
        elif msg.type == Gst.MessageType.EOS:
            logger.warning("GStreamer pipeline reached EOS")
            self._pipeline_error.set()

    # ─── IFrameGrabber protocol ───

    def __iter__(self) -> Iterator[npt.NDArray[np.uint8]]:
        while not self._stop_event.is_set():
            self._poll_bus()

            # Pipeline-level fault → reconnect
            if self._pipeline_error.is_set():
                logger.warning("GStreamer pipeline faulted — attempting reconnect")
                if not self._reconnect_with_backoff():
                    break
                continue

            # Stale-frame timeout (no frames for stale_timeout_seconds)
            stale = (
                self._last_frame_time > 0
                and (time.monotonic() - self._last_frame_time) > self.stale_timeout
            )
            if stale:
                logger.warning(
                    f"GStreamer stream stale "
                    f"({time.monotonic() - self._last_frame_time:.1f}s without a "
                    "frame) — attempting reconnect"
                )
                if not self._reconnect_with_backoff():
                    break
                continue

            try:
                frame = self._frame_q.get(timeout=self.read_timeout_s)
            except queue.Empty:
                # Will be caught by the stale-timeout check on the next iteration
                continue
            yield frame.copy()

    def is_connected(self) -> bool:
        if self._pipeline is None or self._pipeline_error.is_set():
            return False
        if self._last_frame_time == 0:
            return False
        return (time.monotonic() - self._last_frame_time) < self.stale_timeout

    def get_stats(self) -> dict:
        return {
            "frame_count": self._frame_count,
            "reconnect_count": self._reconnect_count,
            "placeholder_count": self._placeholder_count,
            "last_frame_age_s": (
                time.monotonic() - self._last_frame_time
                if self._last_frame_time else None
            ),
            "is_connected": self.is_connected(),
        }

    def release(self) -> None:
        if not self._stop_event.is_set():
            self._stop_event.set()
        self._teardown_pipeline()


# ─── Helper ───


def build_gst_grabber(
    rtsp_url: str,
    *,
    user_id: str | None = None,
    user_pw: str | None = None,
    use_nvdec: bool = False,
    latency_ms: int = 100,
) -> GStreamerRTSPGrabber:
    """Convenience constructor with sensible defaults."""
    return GStreamerRTSPGrabber(
        rtsp_url,
        user_id=user_id,
        user_pw=user_pw,
        use_nvdec=use_nvdec,
        latency_ms=latency_ms,
    )


def build_gstreamer_from_url(
    source: str,
    *,
    use_nvdec: bool = False,
    latency_ms: int = 100,
) -> GStreamerRTSPGrabber:
    """Build GStreamer grabber from RTSP URL (credentials embedded in URL)."""
    from urllib.parse import urlparse, urlunparse

    user_id: str | None = None
    user_pw: str | None = None
    parsed = urlparse(source)
    if parsed.username or parsed.password:
        user_id = parsed.username
        user_pw = parsed.password
        netloc = parsed.hostname or ""
        if parsed.port:
            netloc = f"{netloc}:{parsed.port}"
        source = urlunparse(parsed._replace(netloc=netloc))

    return build_gst_grabber(
        source,
        user_id=user_id,
        user_pw=user_pw,
        use_nvdec=use_nvdec,
        latency_ms=latency_ms,
    )


# ─── CLI smoke test ───


if __name__ == "__main__":
    import argparse
    import os
    import sys

    import cv2  # type: ignore[import-not-found]

    parser = argparse.ArgumentParser(description="GStreamer RTSP grabber smoke test")
    parser.add_argument("--url", required=True, help="RTSP URL (no credentials)")
    parser.add_argument("--user", default="admin")
    parser.add_argument("--password", default=os.environ.get("CAMERA_PASSWORD"))
    parser.add_argument("--frames", type=int, default=50)
    parser.add_argument("--nvdec", action="store_true", help="Use NVIDIA NVDEC")
    parser.add_argument("--latency", type=int, default=100)
    parser.add_argument("--out", default="/tmp/cam_test/gst_smoke.jpg")
    args = parser.parse_args()

    if not args.password:
        sys.exit("Error: --password required (or set CAMERA_PASSWORD)")

    grabber = build_gst_grabber(
        args.url,
        user_id=args.user,
        user_pw=args.password,
        use_nvdec=args.nvdec,
        latency_ms=args.latency,
    )

    last = None
    t0 = time.monotonic()
    for i, frame in enumerate(grabber):
        if i >= args.frames:
            break
        last = frame
    dt = time.monotonic() - t0
    if last is not None:
        cv2.imwrite(args.out, last)
        logger.info(
            f"Captured {args.frames} frames in {dt:.2f}s "
            f"({args.frames / dt:.1f} fps), last shape={last.shape}, saved → {args.out}"
        )
    grabber.release()
