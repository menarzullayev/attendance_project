"""Unit tests — pipeline/face_pipeline.py: landmark_estimator branch coverage."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


# ── FacePipeline with YOLO (no landmarks) ────────────────────────────────────


class TestFacePipelineNoLandmarks:
    """Cover lines 92, 118-121, 146: landmark_estimator is built and used."""

    def _make_pipeline(self, mock_detector, mock_lmk, mock_rec):
        """Build FacePipeline with all components mocked."""
        from pipeline.face_pipeline import FacePipeline

        mock_settings = MagicMock()
        mock_settings.DETECTION_MODEL = "yolov11n-face"
        mock_settings.RECOGNITION_MODEL = "arcface_mbf"
        mock_settings.AI_DETECTION_THRESHOLD = 0.25
        with (
            patch("pipeline.face_pipeline.build_detector", return_value=mock_detector),
            patch("pipeline.face_pipeline.build_landmark_estimator", return_value=mock_lmk),
            patch("pipeline.face_pipeline.build_recognizer", return_value=mock_rec),
            patch("pipeline.face_pipeline.get_settings", return_value=mock_settings),
            patch("pipeline.face_pipeline.insightface_models_dir", return_value=MagicMock()),
        ):
            pipeline = FacePipeline()
        return pipeline

    def _mock_detector_no_lmk(self):
        from pipeline.detector_registry import DetectionResult

        mock_detector = MagicMock()
        mock_detector.has_landmarks = False
        mock_detector.model = MagicMock(value="yolov11n-face")
        det = DetectionResult(x1=10.0, y1=20.0, x2=50.0, y2=80.0, score=0.85, landmarks=None)
        mock_detector.detect.return_value = [det]
        return mock_detector

    def test_landmark_estimator_is_built_for_yolo(self) -> None:
        """Line 92: build_landmark_estimator called when has_landmarks=False."""
        mock_detector = self._mock_detector_no_lmk()
        mock_lmk = MagicMock()
        mock_rec = MagicMock()
        pipeline = self._make_pipeline(mock_detector, mock_lmk, mock_rec)
        assert pipeline.landmark_estimator is mock_lmk

    def test_analyze_uses_landmark_estimator(self) -> None:
        """Lines 118-121: else branch — landmark_estimator.estimate called."""
        mock_detector = self._mock_detector_no_lmk()
        mock_lmk = MagicMock()
        fake_lmk5 = np.array(
            [
                [38.0, 51.0],
                [74.0, 51.0],
                [56.0, 71.0],
                [41.0, 92.0],
                [71.0, 92.0],
            ],
            dtype=np.float32,
        )
        mock_lmk.estimate.return_value = fake_lmk5
        mock_rec = MagicMock()
        mock_rec.get_embedding.return_value = np.zeros(512, dtype=np.float32)

        pipeline = self._make_pipeline(mock_detector, mock_lmk, mock_rec)

        frame = np.zeros((200, 200, 3), dtype=np.uint8)
        with patch(
            "pipeline.face_pipeline.align_face",
            return_value=np.zeros((112, 112, 3), dtype=np.uint8),
        ):
            results = pipeline.analyze(frame)

        assert len(results) == 1
        mock_lmk.estimate.assert_called_once()

    def test_warmup_calls_landmark_estimator_warmup(self) -> None:
        """Line 146: landmark_estimator.warmup() called."""
        mock_detector = self._mock_detector_no_lmk()
        mock_lmk = MagicMock()
        mock_rec = MagicMock()
        mock_rec.get_embedding.return_value = np.zeros(512, dtype=np.float32)

        pipeline = self._make_pipeline(mock_detector, mock_lmk, mock_rec)
        pipeline.warmup()

        mock_lmk.warmup.assert_called_once()
        mock_detector.warmup.assert_called_once()
        mock_rec.get_embedding.assert_called_once()
