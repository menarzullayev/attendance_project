"""Unit tests — frame grabbers with mocked cv2.VideoCapture."""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


# ── Helpers ───────────────────────────────────────────────────────────────────


def _fake_frame() -> np.ndarray:
    return np.zeros((480, 640, 3), dtype=np.uint8)


def _make_cap(frames: list[tuple[bool, np.ndarray | None]], *, opened: bool = True) -> MagicMock:
    cap = MagicMock()
    cap.isOpened.return_value = opened
    cap.read.side_effect = [(ret, f.copy() if f is not None else None) for ret, f in frames]
    return cap


# ── VideoFileGrabber ──────────────────────────────────────────────────────────


class TestVideoFileGrabber:
    def test_raises_if_file_not_found(self, tmp_path) -> None:
        from pipeline.grabber import VideoFileGrabber

        with pytest.raises(FileNotFoundError):
            VideoFileGrabber(tmp_path / "nonexistent.mp4")

    def test_raises_if_cap_not_opened(self, tmp_path) -> None:
        fake_video = tmp_path / "fake.mp4"
        fake_video.touch()
        with patch("pipeline.grabber.cv2.VideoCapture") as MockCap:
            MockCap.return_value = _make_cap([], opened=False)
            from pipeline.grabber import VideoFileGrabber

            with pytest.raises(RuntimeError, match="Cannot open video"):
                VideoFileGrabber(fake_video)

    def test_iterates_frames(self, tmp_path) -> None:
        fake_video = tmp_path / "fake.mp4"
        fake_video.touch()
        frame = _fake_frame()
        cap = _make_cap(
            [
                (True, frame),
                (True, frame),
                (False, None),  # EOF — loop=False
            ]
        )
        with (
            patch("pipeline.grabber.cv2.VideoCapture", return_value=cap),
            patch("pipeline.grabber.time.sleep"),
        ):
            from pipeline.grabber import VideoFileGrabber

            grabber = VideoFileGrabber(fake_video, loop=False, target_fps=1000.0)
            frames = list(grabber)
        assert len(frames) == 2

    def test_loops_on_eof(self, tmp_path) -> None:
        fake_video = tmp_path / "fake.mp4"
        fake_video.touch()
        frame = _fake_frame()
        call_count = 0
        original_read = None

        cap = MagicMock()
        cap.isOpened.return_value = True
        reads = [(True, frame), (False, None), (True, frame), (True, frame)]
        cap.read.side_effect = reads
        cap.set = MagicMock()

        with (
            patch("pipeline.grabber.cv2.VideoCapture", return_value=cap),
            patch("pipeline.grabber.time.sleep"),
        ):
            from pipeline.grabber import VideoFileGrabber

            grabber = VideoFileGrabber(fake_video, loop=True, target_fps=1000.0)
            frames = []
            for f in grabber:
                frames.append(f)
                if len(frames) >= 3:
                    break
        assert len(frames) == 3

    def test_release(self, tmp_path) -> None:
        fake_video = tmp_path / "fake.mp4"
        fake_video.touch()
        cap = _make_cap([], opened=True)
        with patch("pipeline.grabber.cv2.VideoCapture", return_value=cap):
            from pipeline.grabber import VideoFileGrabber

            grabber = VideoFileGrabber(fake_video, loop=False)
            grabber.release()
        cap.release.assert_called_once()


# ── RTSPGrabber ───────────────────────────────────────────────────────────────


class TestRTSPGrabber:
    def test_raises_if_stream_not_opened(self) -> None:
        with patch("pipeline.grabber.cv2.VideoCapture") as MockCap:
            MockCap.return_value = _make_cap([], opened=False)
            from pipeline.grabber import RTSPGrabber

            with pytest.raises(RuntimeError, match="Failed to open RTSP"):
                RTSPGrabber("rtsp://fake/stream")

    def test_iterates_valid_frames(self) -> None:
        frame = _fake_frame()
        call_count = {"n": 0}

        def fake_read():
            call_count["n"] += 1
            if call_count["n"] <= 3:
                return True, frame.copy()
            return False, None

        cap = MagicMock()
        cap.isOpened.return_value = True
        cap.read.side_effect = fake_read
        cap.set = MagicMock()
        cap.release = MagicMock()

        with (
            patch("pipeline.grabber.cv2.VideoCapture", return_value=cap),
            patch("pipeline.grabber.time.sleep"),
            patch.object(
                __import__("pipeline.grabber", fromlist=["RTSPGrabber"]).RTSPGrabber,
                "_reconnect_with_backoff",
                return_value=False,
            ),
        ):
            from pipeline.grabber import RTSPGrabber

            grabber = RTSPGrabber("rtsp://fake", max_retries=1, read_fail_threshold=1)
            grabber._last_frame_time = time.monotonic()
            frames = list(grabber)
        assert len(frames) == 3

    def test_is_connected_true_when_fresh(self) -> None:
        cap = MagicMock()
        cap.isOpened.return_value = True
        cap.set = MagicMock()
        with patch("pipeline.grabber.cv2.VideoCapture", return_value=cap):
            from pipeline.grabber import RTSPGrabber

            g = RTSPGrabber("rtsp://fake", stale_timeout_seconds=10.0)
            g._last_frame_time = time.monotonic()
            assert g.is_connected() is True

    def test_is_connected_false_when_stale(self) -> None:
        cap = MagicMock()
        cap.isOpened.return_value = True
        cap.set = MagicMock()
        with patch("pipeline.grabber.cv2.VideoCapture", return_value=cap):
            from pipeline.grabber import RTSPGrabber

            g = RTSPGrabber("rtsp://fake", stale_timeout_seconds=0.0)
            g._last_frame_time = time.monotonic() - 100
            assert g.is_connected() is False

    def test_get_stats_returns_dict(self) -> None:
        cap = MagicMock()
        cap.isOpened.return_value = True
        cap.set = MagicMock()
        with patch("pipeline.grabber.cv2.VideoCapture", return_value=cap):
            from pipeline.grabber import RTSPGrabber

            g = RTSPGrabber("rtsp://fake")
            stats = g.get_stats()
        assert "frame_count" in stats
        assert "reconnect_count" in stats
        assert "is_connected" in stats

    def test_release(self) -> None:
        cap = MagicMock()
        cap.isOpened.return_value = True
        cap.set = MagicMock()
        with patch("pipeline.grabber.cv2.VideoCapture", return_value=cap):
            from pipeline.grabber import RTSPGrabber

            g = RTSPGrabber("rtsp://fake")
            g.release()
            g.release()  # double release → no error
        cap.release.assert_called_once()

    def test_reconnect_with_backoff_exhausted(self) -> None:
        cap = MagicMock()
        cap.isOpened.return_value = True
        cap.set = MagicMock()
        open_calls = {"n": 0}

        def fake_open():
            cap.isOpened.return_value = False
            raise RuntimeError("still down")

        with (
            patch("pipeline.grabber.cv2.VideoCapture", return_value=cap),
            patch("pipeline.grabber.time.sleep"),
        ):
            from pipeline.grabber import RTSPGrabber

            g = RTSPGrabber.__new__(RTSPGrabber)
            g.rtsp_url = "rtsp://fake"
            g.timeout = 5
            g.initial_backoff = 0.0
            g.max_backoff = 0.0
            g.stale_timeout = 10.0
            g.max_retries = 2
            g.read_fail_threshold = 30
            g.cap = cap
            g._last_frame_time = time.monotonic()
            g._frame_count = 0
            g._reconnect_count = 0
            g._consecutive_failures = 0
            g._open = fake_open  # type: ignore[method-assign]
            result = g._reconnect_with_backoff()
        assert result is False


# ── build_grabber factory ─────────────────────────────────────────────────────


class TestBuildGrabber:
    def test_unsupported_mode_raises(self) -> None:
        from pipeline.grabber import build_grabber

        with pytest.raises(ValueError, match="Unsupported grabber mode"):
            build_grabber("unknown", "src")

    def test_rtsp_mode_creates_rtsp_grabber(self) -> None:
        cap = MagicMock()
        cap.isOpened.return_value = True
        cap.set = MagicMock()
        with patch("pipeline.grabber.cv2.VideoCapture", return_value=cap):
            from pipeline.grabber import build_grabber, RTSPGrabber

            g = build_grabber("rtsp", "rtsp://cam", rtsp_timeout=5)
        assert isinstance(g, RTSPGrabber)

    def test_video_file_mode_creates_file_grabber(self, tmp_path) -> None:
        fake_video = tmp_path / "vid.mp4"
        fake_video.touch()
        cap = MagicMock()
        cap.isOpened.return_value = True
        cap.set = MagicMock()
        with patch("pipeline.grabber.cv2.VideoCapture", return_value=cap):
            from pipeline.grabber import build_grabber, VideoFileGrabber

            g = build_grabber("video_file", str(fake_video))
        assert isinstance(g, VideoFileGrabber)
