"""Unit tests — pipeline/detector_registry.py and detectors/scrfd_detector.py."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

try:
    import onnxruntime

    HAS_ONNX = True
except ImportError:
    HAS_ONNX = False

try:
    import insightface

    HAS_INSIGHTFACE = True
except ImportError:
    HAS_INSIGHTFACE = False


# ── DetectionModel enum properties ────────────────────────────────────────────


class TestDetectionModelProperties:
    def test_description_yolo(self) -> None:
        from pipeline.detector_registry import DetectionModel

        assert "YOLO" in DetectionModel.YOLO_V11N.description

    def test_description_scrfd(self) -> None:
        from pipeline.detector_registry import DetectionModel

        assert "SCRFD" in DetectionModel.SCRFD_34G.description

    def test_description_buffalo(self) -> None:
        from pipeline.detector_registry import DetectionModel

        assert "buffalo" in DetectionModel.BUFFALO_L.description

    def test_has_landmarks_yolo_false(self) -> None:
        from pipeline.detector_registry import DetectionModel

        assert DetectionModel.YOLO_V11N.has_landmarks is False

    def test_has_landmarks_scrfd_true(self) -> None:
        from pipeline.detector_registry import DetectionModel

        assert DetectionModel.SCRFD_34G.has_landmarks is True

    def test_has_landmarks_buffalo_true(self) -> None:
        from pipeline.detector_registry import DetectionModel

        assert DetectionModel.BUFFALO_L.has_landmarks is True

    def test_expected_latency_yolo(self) -> None:
        from pipeline.detector_registry import DetectionModel

        assert DetectionModel.YOLO_V11N.expected_latency_ms == 6.4

    def test_expected_latency_scrfd(self) -> None:
        from pipeline.detector_registry import DetectionModel

        assert DetectionModel.SCRFD_34G.expected_latency_ms == 21.7

    def test_expected_latency_buffalo(self) -> None:
        from pipeline.detector_registry import DetectionModel

        assert DetectionModel.BUFFALO_L.expected_latency_ms == 22.2


# ── DetectionResult properties ─────────────────────────────────────────────────


class TestDetectionResultProperties:
    def _r(self):
        from pipeline.detector_registry import DetectionResult

        return DetectionResult(x1=10.0, y1=20.0, x2=50.0, y2=80.0, score=0.9)

    def test_bbox(self) -> None:
        assert self._r().bbox == (10.0, 20.0, 50.0, 80.0)

    def test_width(self) -> None:
        assert self._r().width == 40.0

    def test_height(self) -> None:
        assert self._r().height == 60.0

    def test_center(self) -> None:
        assert self._r().center == (30.0, 50.0)


# ── _YOLOAdapter ───────────────────────────────────────────────────────────────


@pytest.mark.skipif(not HAS_ONNX, reason="onnxruntime not installed")
class TestYOLOAdapter:
    def _make_adapter(self, tmp_path, mock_impl):
        from pipeline.detector_registry import _YOLOAdapter

        onnx_path = tmp_path / "yolov11n-face.onnx"
        onnx_path.write_bytes(b"fake")
        mock_cls = MagicMock(return_value=mock_impl)
        with (
            patch("pipeline.detectors.yolo_face_detector.YOLOFaceDetector", mock_cls),
            patch(
                "pipeline.detector_registry.onnx_providers", return_value=["CPUExecutionProvider"]
            ),
        ):
            adapter = _YOLOAdapter(onnx_path, conf_thresh=0.3)
        return adapter

    def test_model_and_has_landmarks(self, tmp_path) -> None:
        from pipeline.detector_registry import DetectionModel

        mock_impl = MagicMock()
        adapter = self._make_adapter(tmp_path, mock_impl)
        assert adapter.model == DetectionModel.YOLO_V11N
        assert adapter.has_landmarks is False

    def test_detect_returns_results(self, tmp_path) -> None:
        mock_det = MagicMock()
        mock_det.x1 = 10.0
        mock_det.y1 = 20.0
        mock_det.x2 = 50.0
        mock_det.y2 = 80.0
        mock_det.score = 0.85
        mock_impl = MagicMock()
        mock_impl.detect.return_value = [mock_det]

        adapter = self._make_adapter(tmp_path, mock_impl)
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        results = adapter.detect(frame)

        assert len(results) == 1
        assert results[0].x1 == 10.0
        assert results[0].landmarks is None

    def test_warmup_calls_detect(self, tmp_path) -> None:
        mock_impl = MagicMock()
        mock_impl.detect.return_value = []
        adapter = self._make_adapter(tmp_path, mock_impl)
        adapter.warmup()
        mock_impl.detect.assert_called_once()


# ── _SCRFDAdapter ──────────────────────────────────────────────────────────────


@pytest.mark.skipif(not HAS_ONNX, reason="onnxruntime not installed")
class TestSCRFDAdapter:
    def _make_adapter(self, tmp_path, mock_impl):
        from pipeline.detector_registry import _SCRFDAdapter

        onnx_path = tmp_path / "scrfd_34g_gnkps.onnx"
        onnx_path.write_bytes(b"fake")
        mock_cls = MagicMock(return_value=mock_impl)
        with (
            patch("pipeline.detectors.scrfd_detector.SCRFDDetector", mock_cls),
            patch(
                "pipeline.detector_registry.onnx_providers", return_value=["CPUExecutionProvider"]
            ),
        ):
            adapter = _SCRFDAdapter(onnx_path, conf_thresh=0.4)
        return adapter

    def test_model_and_has_landmarks(self, tmp_path) -> None:
        from pipeline.detector_registry import DetectionModel

        mock_impl = MagicMock()
        adapter = self._make_adapter(tmp_path, mock_impl)
        assert adapter.model == DetectionModel.SCRFD_34G
        assert adapter.has_landmarks is True

    def test_detect_with_landmarks(self, tmp_path) -> None:
        lmk = np.zeros((5, 2), dtype=np.float32)
        mock_det = MagicMock()
        mock_det.bbox = [5.0, 10.0, 45.0, 70.0]
        mock_det.score = 0.92
        mock_det.landmarks = lmk
        mock_impl = MagicMock()
        mock_impl.detect.return_value = [mock_det]

        adapter = self._make_adapter(tmp_path, mock_impl)
        results = adapter.detect(np.zeros((100, 100, 3), dtype=np.uint8))

        assert len(results) == 1
        assert results[0].x1 == 5.0
        assert results[0].landmarks is not None

    def test_warmup_calls_detect(self, tmp_path) -> None:
        mock_impl = MagicMock()
        mock_impl.detect.return_value = []
        adapter = self._make_adapter(tmp_path, mock_impl)
        adapter.warmup()
        mock_impl.detect.assert_called_once()


# ── _BuffaloAdapter ────────────────────────────────────────────────────────────


@pytest.mark.skipif(not HAS_INSIGHTFACE, reason="insightface not installed")
class TestBuffaloAdapter:
    def _make_adapter(self, mock_app):
        from pipeline.detector_registry import _BuffaloAdapter

        mock_settings = MagicMock()
        mock_settings.AI_DETECTION_SIZE = 640
        with (
            patch("insightface.app.FaceAnalysis", MagicMock(return_value=mock_app)),
            patch("pipeline.detector_registry.get_settings", return_value=mock_settings),
            patch("pipeline.detector_registry.insightface_ctx_id", return_value=-1),
            patch(
                "pipeline.detector_registry.onnx_providers", return_value=["CPUExecutionProvider"]
            ),
        ):
            adapter = _BuffaloAdapter()
        return adapter

    def test_model_and_has_landmarks(self) -> None:
        from pipeline.detector_registry import DetectionModel

        mock_app = MagicMock()
        adapter = self._make_adapter(mock_app)
        assert adapter.model == DetectionModel.BUFFALO_L
        assert adapter.has_landmarks is True

    def test_detect_without_kps(self) -> None:
        # MagicMock without 'kps' spec → hasattr returns True (MagicMock auto-attr)
        # Use spec to exclude kps so landmarks=None
        mock_face = MagicMock(spec=["bbox", "det_score"])
        mock_face.bbox = [10.0, 20.0, 50.0, 80.0]
        mock_face.det_score = 0.95
        mock_app = MagicMock()
        mock_app.get.return_value = [mock_face]

        adapter = self._make_adapter(mock_app)
        results = adapter.detect(np.zeros((100, 100, 3), dtype=np.uint8))

        assert len(results) == 1
        assert results[0].x1 == 10.0
        assert results[0].landmarks is None

    def test_detect_with_kps(self) -> None:
        kps = np.zeros((5, 2), dtype=np.float32)
        mock_face = MagicMock(spec=["bbox", "det_score", "kps"])
        mock_face.bbox = [0.0, 0.0, 10.0, 10.0]
        mock_face.det_score = 0.8
        mock_face.kps = kps
        mock_app = MagicMock()
        mock_app.get.return_value = [mock_face]

        adapter = self._make_adapter(mock_app)
        results = adapter.detect(np.zeros((100, 100, 3), dtype=np.uint8))
        assert results[0].landmarks is not None

    def test_warmup_calls_get(self) -> None:
        mock_app = MagicMock()
        mock_app.get.return_value = []
        adapter = self._make_adapter(mock_app)
        adapter.warmup()
        mock_app.get.assert_called_once()


# ── build_detector ─────────────────────────────────────────────────────────────


class TestBuildDetector:
    def _yolo_patches(self, tmp_path):
        """Context manager stack for YOLO-based build_detector calls."""
        from contextlib import ExitStack

        stack = ExitStack()
        mock_impl = MagicMock()
        mock_impl.detect.return_value = []
        stack.enter_context(
            patch(
                "pipeline.detectors.yolo_face_detector.YOLOFaceDetector",
                MagicMock(return_value=mock_impl),
            )
        )
        stack.enter_context(
            patch(
                "pipeline.detector_registry.onnx_providers", return_value=["CPUExecutionProvider"]
            )
        )
        return stack

    @pytest.mark.skipif(not HAS_ONNX, reason="onnxruntime not installed")
    def test_build_yolo_enum(self, tmp_path) -> None:
        from pipeline.detector_registry import DetectionModel, build_detector

        (tmp_path / "yolov11n-face.onnx").write_bytes(b"fake")
        with self._yolo_patches(tmp_path):
            detector = build_detector(DetectionModel.YOLO_V11N, models_cache=tmp_path)
        assert detector.model == DetectionModel.YOLO_V11N

    @pytest.mark.skipif(not HAS_ONNX, reason="onnxruntime not installed")
    def test_build_yolo_from_string(self, tmp_path) -> None:
        from pipeline.detector_registry import DetectionModel, build_detector

        (tmp_path / "yolov11n-face.onnx").write_bytes(b"fake")
        with self._yolo_patches(tmp_path):
            detector = build_detector("yolov11n-face", models_cache=tmp_path)
        assert detector.model == DetectionModel.YOLO_V11N

    def test_build_yolo_missing_file_raises(self, tmp_path) -> None:
        from pipeline.detector_registry import DetectionModel, build_detector

        with pytest.raises(FileNotFoundError):
            build_detector(DetectionModel.YOLO_V11N, models_cache=tmp_path)

    def test_build_scrfd_missing_file_raises(self, tmp_path) -> None:
        from pipeline.detector_registry import DetectionModel, build_detector

        with pytest.raises(FileNotFoundError):
            build_detector(DetectionModel.SCRFD_34G, models_cache=tmp_path)

    @pytest.mark.skipif(not HAS_INSIGHTFACE, reason="insightface not installed")
    def test_build_buffalo_enum(self) -> None:
        from pipeline.detector_registry import DetectionModel, build_detector

        mock_app = MagicMock()
        mock_settings = MagicMock()
        mock_settings.AI_DETECTION_SIZE = 640
        with (
            patch("insightface.app.FaceAnalysis", MagicMock(return_value=mock_app)),
            patch("pipeline.detector_registry.get_settings", return_value=mock_settings),
            patch("pipeline.detector_registry.insightface_ctx_id", return_value=-1),
            patch(
                "pipeline.detector_registry.onnx_providers", return_value=["CPUExecutionProvider"]
            ),
        ):
            detector = build_detector(DetectionModel.BUFFALO_L)
        assert detector.model == DetectionModel.BUFFALO_L

    def test_build_unknown_string_raises(self) -> None:
        from pipeline.detector_registry import build_detector

        with pytest.raises(ValueError):
            build_detector("not-a-real-model")


# ── SCRFDFace properties (lines 34, 38 in scrfd_detector.py) ─────────────────


@pytest.mark.skipif(not HAS_ONNX, reason="onnxruntime not installed")
class TestSCRFDFaceProperties:
    def test_det_score_property(self) -> None:
        """Line 34: return self.score via det_score property."""
        from pipeline.detectors.scrfd_detector import SCRFDFace

        face = SCRFDFace(
            bbox_arr=np.array([0.0, 0.0, 10.0, 10.0]),
            score=0.87,
            landmarks=np.zeros((5, 2), dtype=np.float32),
        )
        assert face.det_score == 0.87

    def test_kps_property(self) -> None:
        """Line 38: return self.landmarks via kps property."""
        from pipeline.detectors.scrfd_detector import SCRFDFace

        lmk = np.ones((5, 2), dtype=np.float32)
        face = SCRFDFace(
            bbox_arr=np.array([0.0, 0.0, 10.0, 10.0]),
            score=0.9,
            landmarks=lmk,
        )
        assert face.kps is lmk
