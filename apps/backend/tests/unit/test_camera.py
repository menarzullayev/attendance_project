"""Unit tests — camera asyncio loop with mocked grabber."""

from __future__ import annotations

import asyncio
import queue
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


def _fake_frame() -> np.ndarray:
    return np.zeros((480, 640, 3), dtype=np.uint8)


class TestDrainFunction:
    def test_drain_puts_frames_on_queue(self) -> None:
        from workers.camera import _drain

        frame = _fake_frame()
        q: queue.Queue = queue.Queue(maxsize=100)
        shutdown = asyncio.Event()

        _drain(iter([frame, frame, frame]), 1, q, shutdown, 0.0)
        assert q.qsize() == 3

    def test_drain_stops_on_shutdown(self) -> None:
        from workers.camera import _drain

        frame = _fake_frame()
        q: queue.Queue = queue.Queue(maxsize=100)
        shutdown = asyncio.Event()
        shutdown.set()

        result = _drain(iter([frame, frame]), 1, q, shutdown, 0.0)
        assert result is True

    def test_drain_drops_on_full_queue(self) -> None:
        from workers.camera import _drain

        frame = _fake_frame()
        q: queue.Queue = queue.Queue(maxsize=1)
        shutdown = asyncio.Event()

        _drain(iter([frame, frame, frame]), 1, q, shutdown, 0.0)
        assert q.qsize() == 1  # only first fits, rest dropped

    def test_drain_throttles_to_target_fps(self) -> None:
        from workers.camera import _drain

        frame = _fake_frame()
        q: queue.Queue = queue.Queue(maxsize=100)

        # monotonic() near 0 (runner booted seconds ago) must still emit the first frame
        with patch("workers.camera.time.monotonic", return_value=5.0):
            _drain(iter([frame, frame, frame]), 1, q, asyncio.Event(), 0.001)
        assert q.qsize() == 1  # the next two arrive inside the 1000 s interval


class TestOpenAndDrain:
    def test_open_and_drain_reconnects_on_stream_end(self) -> None:
        from workers.camera import _open_and_drain

        frame = _fake_frame()
        mock_grabber = MagicMock()
        mock_grabber.__iter__ = MagicMock(return_value=iter([frame]))
        mock_grabber.release = MagicMock()

        q: queue.Queue = queue.Queue(maxsize=100)
        with patch("workers.camera.build_grabber", return_value=mock_grabber):
            done = _open_and_drain(1, "rtsp://fake", q, None, 0.0)
        # stream ended → not shutdown → should reconnect
        assert done is False

    def test_open_and_drain_handles_exception(self) -> None:
        from workers.camera import _open_and_drain

        q: queue.Queue = queue.Queue(maxsize=100)
        with patch("workers.camera.build_grabber", side_effect=RuntimeError("no cam")):
            done = _open_and_drain(1, "rtsp://fake", q, None, 0.0)
        assert done is False  # error → reconnect


class TestRunCamera:
    def test_run_camera_stops_on_shutdown(self) -> None:
        from workers.camera import _run_camera

        shutdown = asyncio.Event()
        shutdown.set()

        q: queue.Queue = queue.Queue(maxsize=100)
        with patch("workers.camera.build_grabber", side_effect=RuntimeError("no cam")):
            _run_camera(1, "rtsp://x", q, shutdown, 5.0)


class TestCameraLoop:
    def test_camera_loop_completes(self) -> None:
        frame = _fake_frame()

        def _infinite():
            while True:
                yield frame

        mock_grabber = MagicMock()
        mock_grabber.__iter__ = MagicMock(return_value=_infinite())
        mock_grabber.release = MagicMock()

        async def _run() -> None:
            from workers.camera import camera_loop

            q: queue.Queue = queue.Queue(maxsize=100)
            shutdown = asyncio.Event()
            with patch("workers.camera.build_grabber", return_value=mock_grabber):
                task = asyncio.create_task(
                    camera_loop(1, "rtsp://fake", q, target_fps=1000.0, shutdown=shutdown)
                )
                await asyncio.sleep(0.05)
                shutdown.set()
                await asyncio.wait_for(task, timeout=2.0)

        asyncio.run(_run())
