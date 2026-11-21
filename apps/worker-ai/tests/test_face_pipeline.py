"""Tests for FacePipeline (composite detection+landmark+align+recognition)."""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.detector_registry import DetectionModel  # noqa: E402
from pipeline.face_pipeline import (  # noqa: E402
    BBox,
    FaceDetection,
    FacePipeline,
)
from pipeline.recognition_registry import RecognitionModel  # noqa: E402


WORKERS_DIR = Path(__file__).resolve().parents[3] / "test_data" / "workers"

_SCRFD_MODEL = Path.home() / ".cache" / "sas_models" / "scrfd_34g_gnkps.onnx"
_YOLO_MODEL = Path.home() / ".cache" / "sas_models" / "yolov11n-face.onnx"
_BUFFALO_L = Path.home() / ".insightface" / "models" / "buffalo_l" / "det_10g.onnx"
_ARCFACE_R50 = Path.home() / ".insightface" / "models" / "buffalo_l" / "w600k_r50.onnx"
_2D106DET = Path.home() / ".insightface" / "models" / "buffalo_l" / "2d106det.onnx"


class TestDataclasses:
    def test_bbox_fields(self) -> None:
        bb = BBox(x=10, y=20, w=100, h=120)
        assert bb.x == 10
        assert bb.y == 20
        assert bb.w == 100
        assert bb.h == 120

    def test_face_detection_optional_embedding(self) -> None:
        fd = FaceDetection(
            bbox=BBox(0, 0, 10, 10),
            landmarks=None,
            detection_score=0.9,
        )
        assert fd.embedding is None


@pytest.mark.skipif(
    not (_BUFFALO_L.exists() and _ARCFACE_R50.exists()),
    reason="buffalo_l detector or arcface_r50 not downloaded",
)
class TestPathB_BuffaloDirect:
    """buffalo_l detector → native 5-pt → align → arcface_r50."""

    def test_init_does_not_need_landmark_estimator(self) -> None:
        pipe = FacePipeline(
            detection_model=DetectionModel.BUFFALO_L,
            recognition_model=RecognitionModel.ARCFACE_R50,
        )
        assert pipe.landmark_estimator is None

    @pytest.mark.skipif(not WORKERS_DIR.exists(), reason="test_data missing")
    def test_analyze_returns_embedding(self) -> None:
        pipe = FacePipeline(
            detection_model=DetectionModel.BUFFALO_L,
            recognition_model=RecognitionModel.ARCFACE_R50,
        )
        sample = next(WORKERS_DIR.rglob("*.jpg"), None)
        if sample is None:
            pytest.skip("no worker photos")
        img = cv2.imread(str(sample))
        results = pipe.analyze(img)
        assert len(results) >= 1
        face = results[0]
        assert face.embedding is not None
        assert face.embedding.shape == (512,)
        assert face.embedding.dtype == np.float32
        assert abs(float(np.linalg.norm(face.embedding)) - 1.0) < 1e-4
        assert face.landmarks is not None
        assert face.landmarks.shape == (5, 2)


@pytest.mark.skipif(
    not (_YOLO_MODEL.exists() and _ARCFACE_R50.exists() and _2D106DET.exists()),
    reason="yolov11n-face, arcface_r50, or 2d106det not downloaded",
)
class TestPathA_YoloPlusLandmark:
    """YOLO detector → 2d106det → 5-pt → align → arcface_r50."""

    def test_init_builds_landmark_estimator(self) -> None:
        pipe = FacePipeline(
            detection_model=DetectionModel.YOLO_V11N,
            recognition_model=RecognitionModel.ARCFACE_R50,
        )
        assert pipe.landmark_estimator is not None

    @pytest.mark.skipif(not WORKERS_DIR.exists(), reason="test_data missing")
    def test_analyze_returns_embedding(self) -> None:
        pipe = FacePipeline(
            detection_model=DetectionModel.YOLO_V11N,
            recognition_model=RecognitionModel.ARCFACE_R50,
        )
        sample = next(WORKERS_DIR.rglob("*.jpg"), None)
        if sample is None:
            pytest.skip("no worker photos")
        img = cv2.imread(str(sample))
        results = pipe.analyze(img)
        assert len(results) >= 1
        face = results[0]
        assert face.embedding is not None
        assert face.embedding.shape == (512,)
        assert abs(float(np.linalg.norm(face.embedding)) - 1.0) < 1e-4

    @pytest.mark.skipif(not WORKERS_DIR.exists(), reason="test_data missing")
    def test_paths_a_and_b_agree(self) -> None:
        """Same face through YOLO+lmk vs buffalo_l should give near-identical embeddings."""
        pipe_a = FacePipeline(
            detection_model=DetectionModel.YOLO_V11N,
            recognition_model=RecognitionModel.ARCFACE_R50,
        )
        pipe_b = FacePipeline(
            detection_model=DetectionModel.BUFFALO_L,
            recognition_model=RecognitionModel.ARCFACE_R50,
        )
        sample = next(WORKERS_DIR.rglob("*.jpg"), None)
        if sample is None:
            pytest.skip("no worker photos")
        img = cv2.imread(str(sample))
        emb_a = pipe_a.analyze(img)[0].embedding
        emb_b = pipe_b.analyze(img)[0].embedding
        assert emb_a is not None and emb_b is not None
        cos_sim = float(np.dot(emb_a, emb_b))
        # ~5px landmark mapping error → ~0.95-0.99 similarity
        assert cos_sim > 0.95, f"Paths diverged: cos_sim={cos_sim:.4f}"


class TestEnvDrivenConfig:
    @pytest.mark.skipif(
        not (_BUFFALO_L.exists() and _ARCFACE_R50.exists()),
        reason="buffalo_l or arcface_r50 missing",
    )
    def test_reads_env_vars(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DETECTION_MODEL", "buffalo_l")
        monkeypatch.setenv("RECOGNITION_MODEL", "arcface_r50")
        pipe = FacePipeline()  # no args — reads env
        assert pipe.detector.model == DetectionModel.BUFFALO_L
        assert pipe.recognizer.model == RecognitionModel.ARCFACE_R50

    def test_invalid_model_raises(self) -> None:
        with pytest.raises(ValueError):
            FacePipeline(detection_model="nonexistent-model")
