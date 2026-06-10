"""Unit tests — landmark estimator with mocked insightface model."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

pytest.importorskip("insightface")


class TestLandmarkEstimator:
    def _make_bundle(self, tmp_path: Path) -> Path:
        """Create fake buffalo_l/2d106det.onnx structure."""
        bundle_dir = tmp_path / "buffalo_l"
        bundle_dir.mkdir(parents=True)
        (bundle_dir / "2d106det.onnx").write_bytes(b"fake-onnx")
        return tmp_path

    def test_init_raises_when_onnx_missing(self, tmp_path: Path) -> None:
        from pipeline.landmark_estimator import _Landmark106To5Adapter

        with pytest.raises(FileNotFoundError):
            _Landmark106To5Adapter(models_cache=tmp_path)

    def test_init_with_mocked_model(self, tmp_path: Path) -> None:
        from pipeline.landmark_estimator import _Landmark106To5Adapter

        cache = self._make_bundle(tmp_path)
        mock_impl = MagicMock()
        with patch("insightface.model_zoo.get_model", return_value=mock_impl):
            adapter = _Landmark106To5Adapter(models_cache=cache)
            mock_impl.prepare.assert_called_once()

    def test_estimate_returns_5_points(self, tmp_path: Path) -> None:
        from pipeline.landmark_estimator import _Landmark106To5Adapter

        cache = self._make_bundle(tmp_path)
        mock_impl = MagicMock()
        # get() must return (106, 2) array
        mock_impl.get.return_value = np.zeros((106, 2), dtype=np.float32)
        with patch("insightface.model_zoo.get_model", return_value=mock_impl):
            adapter = _Landmark106To5Adapter(models_cache=cache)
            img = np.zeros((480, 640, 3), dtype=np.uint8)
            result = adapter.estimate(img, (100.0, 100.0, 300.0, 300.0))
            assert result.shape == (5, 2)
            assert result.dtype == np.float32

    def test_warmup_runs_estimate(self, tmp_path: Path) -> None:
        from pipeline.landmark_estimator import _Landmark106To5Adapter

        cache = self._make_bundle(tmp_path)
        mock_impl = MagicMock()
        mock_impl.get.return_value = np.zeros((106, 2), dtype=np.float32)
        with patch("insightface.model_zoo.get_model", return_value=mock_impl):
            adapter = _Landmark106To5Adapter(models_cache=cache)
            adapter.warmup()
            assert mock_impl.get.called

    def test_build_landmark_estimator_factory(self, tmp_path: Path) -> None:
        from pipeline.landmark_estimator import build_landmark_estimator

        cache = self._make_bundle(tmp_path)
        mock_impl = MagicMock()
        with patch("insightface.model_zoo.get_model", return_value=mock_impl):
            estimator = build_landmark_estimator(models_cache=cache)
            assert estimator is not None
