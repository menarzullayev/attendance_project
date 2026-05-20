"""Smoke tests for frame grabber factory."""

from __future__ import annotations

import pytest

from pipeline.grabber import build_grabber


def test_invalid_mode_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported"):
        build_grabber("invalid", "x")


def test_missing_video_file_raises() -> None:
    with pytest.raises(FileNotFoundError):
        build_grabber("video_file", "/nonexistent/file.mp4")
