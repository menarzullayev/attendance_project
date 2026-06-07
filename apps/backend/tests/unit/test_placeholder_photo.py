"""Tests for sammu.uz placeholder avatar detection."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from pipeline.placeholder_photo import is_sammu_placeholder_photo

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
_PLACEHOLDER_DIR = _PROJECT_ROOT / "data/enrollment_review/face_not_detected"


@pytest.mark.skipif(
    not _PLACEHOLDER_DIR.exists(),
    reason="placeholder review images not present",
)
def test_detects_known_sammu_placeholders() -> None:
    files = sorted(_PLACEHOLDER_DIR.glob("user-*.png"))
    assert files, "expected at least one placeholder sample"
    for path in files[:5]:
        raw = path.read_bytes()
        img = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
        assert img is not None
        assert is_sammu_placeholder_photo(img, raw_bytes=raw) is True


def test_rejects_blank_canvas() -> None:
    img = np.full((400, 400, 3), 255, dtype=np.uint8)
    assert is_sammu_placeholder_photo(img) is False


def test_rejects_small_image() -> None:
    img = np.zeros((112, 112, 3), dtype=np.uint8)
    assert is_sammu_placeholder_photo(img) is False
