"""Unit tests — camera asyncio loop with mocked grabber."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


def _fake_frame() -> np.ndarray:
    return np.zeros((480, 640, 3), dtype=np.uint8)


class TestDrainFunction:
    def test_drain_puts_frames_on_queue(self) -> None:
        """_drain runs in a thread while the loop pumps queue.put coroutines."""
        from workers.camera import _drain
        import concurrent.futures

        frame = _fake_frame()
        frames = [frame, frame, frame]

        async def _run() -> int:
            q: asyncio.Queue = asyncio.Queue(maxsize=100)
            loop = asyncio.get_running_loop()
            shutdown = asyncio.Event()
            last_dispatch = [0.0]

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                future = loop.run_in_executor(
                    ex, _drain, iter(frames), 1, q, loop, 0.0, last_dispatch, shutdown
                )
                done_flag = await future
            return q.qsize()

        count = asyncio.run(_run())
        assert count == 3

    def test_drain_stops_on_shutdown(self) -> None:
        from workers.camera import _drain
        import concurrent.futures

        frame = _fake_frame()

        async def _run() -> bool:
            q: asyncio.Queue = asyncio.Queue(maxsize=100)
            loop = asyncio.get_running_loop()
            shutdown = asyncio.Event()
            shutdown.set()
            last_dispatch = [0.0]

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                result = await loop.run_in_executor(
                    ex, _drain, iter([frame, frame]), 1, q, loop, 0.0, last_dispatch, shutdown
                )
            return result

        done = asyncio.run(_run())
        assert done is True

    def test_drain_throttles_fps(self) -> None:
        from workers.camera import _drain
        import concurrent.futures
        import time as _time

        frame = _fake_frame()

        async def _run() -> int:
            q: asyncio.Queue = asyncio.Queue(maxsize=100)
            loop = asyncio.get_running_loop()
            shutdown = asyncio.Event()
            last_dispatch = [_time.monotonic()]  # just dispatched

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                await loop.run_in_executor(
                    ex, _drain, iter([frame, frame]), 1, q, loop, 9999.0, last_dispatch, shutdown
                )
            return q.qsize()

        count = asyncio.run(_run())
        assert count == 0


class TestOpenAndDrain:
    def test_open_and_drain_calls_grabber(self) -> None:
        from workers.camera import _open_and_drain

        frame = _fake_frame()
        mock_grabber = MagicMock()
        mock_grabber.__iter__ = MagicMock(return_value=iter([frame]))
        mock_grabber.release = MagicMock()

        loop = asyncio.new_event_loop()
        try:
            q: asyncio.Queue = asyncio.Queue(maxsize=100)
            with patch("workers.camera.build_grabber", return_value=mock_grabber):
                done = _open_and_drain(1, "rtsp://fake", "rtsp", q, loop, 0.0, [0.0], None)
            # stream ended → not shutdown → should reconnect (returns False)
            assert done is False
        finally:
            loop.close()

    def test_open_and_drain_handles_exception(self) -> None:
        from workers.camera import _open_and_drain

        loop = asyncio.new_event_loop()
        try:
            q: asyncio.Queue = asyncio.Queue(maxsize=100)
            with patch("workers.camera.build_grabber", side_effect=RuntimeError("no cam")):
                done = _open_and_drain(1, "rtsp://fake", "rtsp", q, loop, 0.0, [0.0], None)
            assert done is False  # error → reconnect
        finally:
            loop.close()

    def test_video_file_mode_returns_done(self) -> None:
        from workers.camera import _open_and_drain

        frame = _fake_frame()
        mock_grabber = MagicMock()
        mock_grabber.__iter__ = MagicMock(return_value=iter([frame]))
        mock_grabber.release = MagicMock()

        loop = asyncio.new_event_loop()
        try:
            q: asyncio.Queue = asyncio.Queue(maxsize=100)
            with patch("workers.camera.build_grabber", return_value=mock_grabber):
                done = _open_and_drain(1, "video.mp4", "video_file", q, loop, 0.0, [0.0], None)
            assert done is True  # video_file mode → stop after EOF

        finally:
            loop.close()


class TestRunCamera:
    def test_run_camera_stops_on_shutdown(self) -> None:
        from workers.camera import _run_camera

        loop = asyncio.new_event_loop()
        shutdown = asyncio.Event()
        shutdown.set()

        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        with patch("workers.camera.build_grabber", side_effect=RuntimeError("no cam")):
            # shutdown set immediately → loop exits
            _run_camera(1, "rtsp://x", "rtsp", q, loop, 0.0, shutdown)
        loop.close()


class TestCameraLoop:
    def test_camera_loop_completes(self) -> None:
        frame = _fake_frame()
        mock_grabber = MagicMock()
        mock_grabber.__iter__ = MagicMock(return_value=iter([frame]))
        mock_grabber.release = MagicMock()

        async def _run() -> None:
            from workers.camera import camera_loop

            q: asyncio.Queue = asyncio.Queue(maxsize=100)
            shutdown = asyncio.Event()
            with patch("workers.camera.build_grabber", return_value=mock_grabber):
                task = asyncio.create_task(
                    camera_loop(
                        1, "video.mp4", "video_file", q, target_fps=1000.0, shutdown=shutdown
                    )
                )
                await asyncio.sleep(0.05)
                shutdown.set()
                await asyncio.wait_for(task, timeout=2.0)

        asyncio.run(_run())
