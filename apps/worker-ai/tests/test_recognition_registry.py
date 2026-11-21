"""Tests for recognition registry."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.recognition_registry import (  # noqa: E402
    ALIGNED_FACE_SHAPE,
    ARCFACE_DST_5PT,
    BENCHMARK_STATS,
    EMBEDDING_DIM,
    RecognitionModel,
    align_face,
    build_recognizer,
    recommend_model,
)

import numpy as np  # noqa: E402


class TestRecognitionModelEnum:
    def test_three_production_models(self) -> None:
        models = list(RecognitionModel)
        assert len(models) == 3
        assert RecognitionModel.ARCFACE_MBF in models
        assert RecognitionModel.ARCFACE_R50 in models
        assert RecognitionModel.ARCFACE_R100 in models

    def test_string_round_trip(self) -> None:
        assert RecognitionModel("arcface_mbf") == RecognitionModel.ARCFACE_MBF
        assert RecognitionModel("arcface_r50") == RecognitionModel.ARCFACE_R50
        assert RecognitionModel("arcface_r100") == RecognitionModel.ARCFACE_R100

    def test_bundle_mapping(self) -> None:
        assert RecognitionModel.ARCFACE_MBF.bundle == "buffalo_s"
        assert RecognitionModel.ARCFACE_R50.bundle == "buffalo_l"
        assert RecognitionModel.ARCFACE_R100.bundle == "antelopev2"

    def test_onnx_filename_mapping(self) -> None:
        assert RecognitionModel.ARCFACE_MBF.onnx_filename == "w600k_mbf.onnx"
        assert RecognitionModel.ARCFACE_R50.onnx_filename == "w600k_r50.onnx"
        assert RecognitionModel.ARCFACE_R100.onnx_filename == "glintr100.onnx"

    def test_backbone_mapping(self) -> None:
        assert RecognitionModel.ARCFACE_MBF.backbone == "MobileFaceNet"
        assert RecognitionModel.ARCFACE_R50.backbone == "ResNet-50"
        assert RecognitionModel.ARCFACE_R100.backbone == "ResNet-100"

    def test_descriptions_non_empty(self) -> None:
        for m in RecognitionModel:
            assert m.description
            assert len(m.description) > 10

    def test_expected_latency_ordering(self) -> None:
        # MBF fastest, R100 slowest
        mbf = RecognitionModel.ARCFACE_MBF.expected_latency_ms
        r50 = RecognitionModel.ARCFACE_R50.expected_latency_ms
        r100 = RecognitionModel.ARCFACE_R100.expected_latency_ms
        assert mbf < r50 < r100


class TestRecommendModel:
    def test_speed_returns_mbf(self) -> None:
        assert recommend_model(prefer="speed") == RecognitionModel.ARCFACE_MBF

    def test_edge_returns_mbf(self) -> None:
        assert recommend_model(prefer="edge") == RecognitionModel.ARCFACE_MBF

    def test_accuracy_returns_r100(self) -> None:
        assert recommend_model(prefer="accuracy") == RecognitionModel.ARCFACE_R100

    def test_balanced_default_returns_r50(self) -> None:
        # R50 = 100% accuracy + acceptable latency + reasonable size
        assert recommend_model() == RecognitionModel.ARCFACE_R50
        assert recommend_model(prefer="balanced") == RecognitionModel.ARCFACE_R50


class TestBenchmarkStats:
    def test_all_models_have_stats(self) -> None:
        for m in RecognitionModel:
            assert m in BENCHMARK_STATS

    def test_stats_realistic_ranges(self) -> None:
        for m, stats in BENCHMARK_STATS.items():
            assert 0.9 <= stats.rank1_accuracy <= 1.0
            assert 0.9 <= stats.top10_recall <= 1.0
            assert 0.3 <= stats.true_match_mean <= 0.8
            assert 0.1 <= stats.margin_mean <= 0.6
            assert 5 <= stats.avg_latency_ms <= 100
            assert 1 <= stats.size_mb <= 500

    def test_mbf_fastest(self) -> None:
        mbf = BENCHMARK_STATS[RecognitionModel.ARCFACE_MBF]
        r100 = BENCHMARK_STATS[RecognitionModel.ARCFACE_R100]
        assert mbf.avg_latency_ms < r100.avg_latency_ms
        assert mbf.size_mb < r100.size_mb

    def test_r100_highest_margin(self) -> None:
        r100 = BENCHMARK_STATS[RecognitionModel.ARCFACE_R100]
        r50 = BENCHMARK_STATS[RecognitionModel.ARCFACE_R50]
        mbf = BENCHMARK_STATS[RecognitionModel.ARCFACE_MBF]
        assert r100.margin_mean >= r50.margin_mean > mbf.margin_mean

    def test_r50_and_r100_perfect_rank1(self) -> None:
        assert BENCHMARK_STATS[RecognitionModel.ARCFACE_R50].rank1_accuracy == 1.0
        assert BENCHMARK_STATS[RecognitionModel.ARCFACE_R100].rank1_accuracy == 1.0


class TestBuildRecognizer:
    def test_unknown_model_raises(self) -> None:
        with pytest.raises(ValueError):
            build_recognizer("nonexistent-model")  # type: ignore[arg-type]

    def test_missing_model_file_raises(self) -> None:
        with pytest.raises(FileNotFoundError):
            build_recognizer(
                RecognitionModel.ARCFACE_R50,
                models_cache=Path("/tmp/nonexistent_cache_dir"),
            )


class TestEmbeddingConstants:
    def test_embedding_dim_512(self) -> None:
        assert EMBEDDING_DIM == 512

    def test_aligned_face_shape_is_112(self) -> None:
        assert ALIGNED_FACE_SHAPE == (112, 112)

    def test_arcface_template_shape(self) -> None:
        assert ARCFACE_DST_5PT.shape == (5, 2)
        # Eyes above mouth, mouth corners roughly symmetric around nose tip
        left_eye, right_eye, nose, mouth_L, mouth_R = ARCFACE_DST_5PT
        assert left_eye[1] < nose[1] < mouth_L[1]
        assert right_eye[1] < nose[1] < mouth_R[1]
        assert left_eye[0] < right_eye[0]
        assert mouth_L[0] < mouth_R[0]


class TestAlignFace:
    def _identity_landmarks(self) -> np.ndarray:
        """Return canonical 5-pt landmarks placed in a 112×112 src so that
        align_face is essentially an identity transform.
        """
        return ARCFACE_DST_5PT.copy()

    def test_returns_correct_shape(self) -> None:
        src = np.zeros((112, 112, 3), dtype=np.uint8)
        aligned = align_face(src, self._identity_landmarks())
        assert aligned.shape == (112, 112, 3)
        assert aligned.dtype == np.uint8

    def test_invalid_landmark_shape_raises(self) -> None:
        src = np.zeros((112, 112, 3), dtype=np.uint8)
        with pytest.raises(ValueError, match=r"must be \(5, 2\)"):
            align_face(src, np.zeros((4, 2), dtype=np.float32))
        with pytest.raises(ValueError, match=r"must be \(5, 2\)"):
            align_face(src, np.zeros((5, 3), dtype=np.float32))

    def test_invalid_image_size_raises(self) -> None:
        src = np.zeros((112, 112, 3), dtype=np.uint8)
        with pytest.raises(ValueError, match="multiple of 112 or 128"):
            align_face(src, self._identity_landmarks(), image_size=100)

    def test_custom_image_size_224(self) -> None:
        src = np.zeros((224, 224, 3), dtype=np.uint8)
        # Scale landmarks to 224 too
        aligned = align_face(src, self._identity_landmarks() * 2.0, image_size=224)
        assert aligned.shape == (224, 224, 3)

    def test_identity_alignment_preserves_content(self) -> None:
        """A face placed at canonical positions should be returned roughly unchanged."""
        src = np.full((112, 112, 3), 128, dtype=np.uint8)
        # Mark each canonical landmark position with a bright pixel
        for x, y in ARCFACE_DST_5PT:
            src[int(y), int(x)] = (0, 255, 0)
        aligned = align_face(src, self._identity_landmarks())
        # The bright pixels should still be near their original locations
        for x, y in ARCFACE_DST_5PT:
            region = aligned[max(0, int(y) - 1) : int(y) + 2, max(0, int(x) - 1) : int(x) + 2]
            # At least one green pixel should remain in the small region
            assert (region[..., 1] > 200).any(), f"Lost landmark at ({x}, {y})"
