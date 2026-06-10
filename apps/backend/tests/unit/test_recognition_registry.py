"""Unit tests — pipeline/recognition_registry.py."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pytest

try:
    import insightface

    HAS_INSIGHTFACE = True
except ImportError:
    HAS_INSIGHTFACE = False


# ── RecognitionModel properties ────────────────────────────────────────────────


class TestRecognitionModelProperties:
    def test_backbone_mbf(self) -> None:
        from pipeline.recognition_registry import RecognitionModel

        assert RecognitionModel.ARCFACE_MBF.backbone == "MobileFaceNet"

    def test_backbone_r50(self) -> None:
        from pipeline.recognition_registry import RecognitionModel

        assert RecognitionModel.ARCFACE_R50.backbone == "ResNet-50"

    def test_backbone_r100(self) -> None:
        from pipeline.recognition_registry import RecognitionModel

        assert RecognitionModel.ARCFACE_R100.backbone == "ResNet-100"

    def test_description_mbf(self) -> None:
        from pipeline.recognition_registry import RecognitionModel

        assert "MobileFaceNet" in RecognitionModel.ARCFACE_MBF.description

    def test_description_r50(self) -> None:
        from pipeline.recognition_registry import RecognitionModel

        assert "R50" in RecognitionModel.ARCFACE_R50.description

    def test_description_r100(self) -> None:
        from pipeline.recognition_registry import RecognitionModel

        assert "R100" in RecognitionModel.ARCFACE_R100.description

    def test_expected_latency_mbf(self) -> None:
        from pipeline.recognition_registry import RecognitionModel

        assert RecognitionModel.ARCFACE_MBF.expected_latency_ms == 14.9

    def test_expected_latency_r50(self) -> None:
        from pipeline.recognition_registry import RecognitionModel

        assert RecognitionModel.ARCFACE_R50.expected_latency_ms == 23.9

    def test_expected_latency_r100(self) -> None:
        from pipeline.recognition_registry import RecognitionModel

        assert RecognitionModel.ARCFACE_R100.expected_latency_ms == 29.2


# ── align_face error paths ─────────────────────────────────────────────────────


class TestAlignFaceErrors:
    def test_wrong_landmarks_shape_raises(self) -> None:
        from pipeline.recognition_registry import align_face

        img = np.zeros((200, 200, 3), dtype=np.uint8)
        bad_lmk = np.zeros((3, 2), dtype=np.float32)
        with pytest.raises(ValueError, match="5, 2"):
            align_face(img, bad_lmk)

    def test_invalid_image_size_raises(self) -> None:
        from pipeline.recognition_registry import align_face

        img = np.zeros((200, 200, 3), dtype=np.uint8)
        lmk = np.zeros((5, 2), dtype=np.float32)
        with pytest.raises(ValueError, match="112 or 128"):
            align_face(img, lmk, image_size=100)

    def test_image_size_128_else_branch(self) -> None:
        """align_face else branch: image_size=128 (multiple of 128 but not 112)."""
        pytest.importorskip("cv2")
        pytest.importorskip("skimage")
        from pipeline.recognition_registry import align_face

        img = np.zeros((200, 200, 3), dtype=np.uint8)
        # Realistic landmarks for a face in the center
        lmk = np.array(
            [
                [70.0, 80.0],
                [130.0, 80.0],
                [100.0, 110.0],
                [75.0, 140.0],
                [125.0, 140.0],
            ],
            dtype=np.float32,
        )
        result = align_face(img, lmk, image_size=128)
        assert result.shape == (128, 128, 3)


# ── _ArcFaceAdapter ────────────────────────────────────────────────────────────


@pytest.mark.skipif(not HAS_INSIGHTFACE, reason="insightface not installed")
class TestArcFaceAdapter:
    def _make_adapter(self, tmp_path, mock_model_impl):
        from pipeline.recognition_registry import RecognitionModel, _ArcFaceAdapter

        model = RecognitionModel.ARCFACE_MBF
        onnx_path = tmp_path / model.bundle / model.onnx_filename
        onnx_path.parent.mkdir(parents=True, exist_ok=True)
        onnx_path.write_bytes(b"fake")
        with (
            patch("insightface.model_zoo.get_model", return_value=mock_model_impl),
            patch(
                "pipeline.recognition_registry.onnx_providers",
                return_value=["CPUExecutionProvider"],
            ),
            patch("pipeline.recognition_registry.insightface_ctx_id", return_value=-1),
        ):
            adapter = _ArcFaceAdapter(model, models_cache=tmp_path)
        return adapter

    def test_missing_onnx_raises(self, tmp_path) -> None:
        from pipeline.recognition_registry import RecognitionModel, _ArcFaceAdapter

        with pytest.raises(FileNotFoundError):
            _ArcFaceAdapter(RecognitionModel.ARCFACE_MBF, models_cache=tmp_path)

    def test_get_embedding_wrong_shape_raises(self, tmp_path) -> None:
        mock_impl = MagicMock()
        adapter = self._make_adapter(tmp_path, mock_impl)
        wrong = np.zeros((64, 64, 3), dtype=np.uint8)
        with pytest.raises(ValueError, match="112"):
            adapter.get_embedding(wrong)

    def test_warmup_runs(self, tmp_path) -> None:
        mock_impl = MagicMock()
        mock_impl.get_feat.return_value = np.zeros((1, 512), dtype=np.float32)
        adapter = self._make_adapter(tmp_path, mock_impl)
        adapter.warmup()
        mock_impl.get_feat.assert_called_once()


# ── build_recognizer ───────────────────────────────────────────────────────────


@pytest.mark.skipif(not HAS_INSIGHTFACE, reason="insightface not installed")
class TestBuildRecognizer:
    def test_build_from_string(self, tmp_path) -> None:
        from pipeline.recognition_registry import RecognitionModel, build_recognizer

        model = RecognitionModel.ARCFACE_MBF
        onnx_path = tmp_path / model.bundle / model.onnx_filename
        onnx_path.parent.mkdir(parents=True, exist_ok=True)
        onnx_path.write_bytes(b"fake")
        mock_impl = MagicMock()
        with (
            patch("insightface.model_zoo.get_model", return_value=mock_impl),
            patch(
                "pipeline.recognition_registry.onnx_providers",
                return_value=["CPUExecutionProvider"],
            ),
            patch("pipeline.recognition_registry.insightface_ctx_id", return_value=-1),
        ):
            rec = build_recognizer("arcface_mbf", models_cache=tmp_path)
        assert rec.model == RecognitionModel.ARCFACE_MBF

    def test_build_missing_raises(self, tmp_path) -> None:
        from pipeline.recognition_registry import build_recognizer

        with pytest.raises(FileNotFoundError):
            build_recognizer("arcface_mbf", models_cache=tmp_path)
