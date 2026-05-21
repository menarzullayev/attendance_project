"""Tests for landmark estimator."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.landmark_estimator import (  # noqa: E402
    LMK_106_TO_5,
    build_landmark_estimator,
)


class TestMapping:
    def test_mapping_length(self) -> None:
        assert len(LMK_106_TO_5) == 5

    def test_mapping_indices_valid(self) -> None:
        for idx in LMK_106_TO_5:
            assert 0 <= idx < 106

    def test_mapping_indices_distinct(self) -> None:
        assert len(set(LMK_106_TO_5)) == 5

    def test_mapping_empirically_calibrated_values(self) -> None:
        # Verified across 15 worker photos against SCRFD's native 5-pt
        # (left_eye, right_eye, nose_tip, mouth_left, mouth_right)
        assert LMK_106_TO_5 == (38, 88, 86, 52, 61)


class TestBuildLandmarkEstimator:
    def test_missing_model_file_raises(self) -> None:
        with pytest.raises(FileNotFoundError):
            build_landmark_estimator(
                models_cache=Path("/tmp/nonexistent_landmark_cache"),
                bundle="buffalo_l",
            )

    def test_missing_bundle_raises(self) -> None:
        with pytest.raises(FileNotFoundError):
            build_landmark_estimator(bundle="nonexistent_bundle_xyz")


@pytest.mark.skipif(
    not (Path.home() / ".insightface" / "models" / "buffalo_l" / "2d106det.onnx").exists(),
    reason="2d106det.onnx not downloaded",
)
class TestRealModel:
    def test_estimate_returns_5_points(self) -> None:
        est = build_landmark_estimator()
        img = np.zeros((480, 640, 3), dtype=np.uint8)
        # Carve out a bright square so the model has something to predict on
        img[180:300, 270:370] = 200
        lmk = est.estimate(img, (270.0, 180.0, 370.0, 300.0))
        assert lmk.shape == (5, 2)
        assert lmk.dtype == np.float32

    def test_warmup_does_not_raise(self) -> None:
        est = build_landmark_estimator()
        est.warmup()
