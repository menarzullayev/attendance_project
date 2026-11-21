"""Tests for detector registry."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.detector_registry import (  # noqa: E402
    BENCHMARK_STATS,
    DetectionModel,
    build_detector,
    recommend_model,
)


class TestDetectionModelEnum:
    def test_three_production_models(self) -> None:
        models = list(DetectionModel)
        assert len(models) == 3
        assert DetectionModel.YOLO_V11N in models
        assert DetectionModel.SCRFD_34G in models
        assert DetectionModel.BUFFALO_L in models

    def test_string_round_trip(self) -> None:
        assert DetectionModel("yolov11n-face") == DetectionModel.YOLO_V11N
        assert DetectionModel("scrfd_34g_gnkps") == DetectionModel.SCRFD_34G
        assert DetectionModel("buffalo_l") == DetectionModel.BUFFALO_L

    def test_landmarks_capability(self) -> None:
        assert not DetectionModel.YOLO_V11N.has_landmarks
        assert DetectionModel.SCRFD_34G.has_landmarks
        assert DetectionModel.BUFFALO_L.has_landmarks

    def test_descriptions_non_empty(self) -> None:
        for m in DetectionModel:
            assert m.description
            assert len(m.description) > 10

    def test_expected_latency(self) -> None:
        # YOLO fastest, SCRFD/buffalo similar
        assert DetectionModel.YOLO_V11N.expected_latency_ms < 10
        assert DetectionModel.SCRFD_34G.expected_latency_ms > 15
        assert DetectionModel.BUFFALO_L.expected_latency_ms > 15


class TestRecommendModel:
    def test_speed_returns_yolo(self) -> None:
        assert recommend_model(prefer="speed") == DetectionModel.YOLO_V11N

    def test_accuracy_returns_scrfd(self) -> None:
        assert recommend_model(prefer="accuracy") == DetectionModel.SCRFD_34G

    def test_landmarks_returns_scrfd(self) -> None:
        assert recommend_model(prefer="landmarks") == DetectionModel.SCRFD_34G

    def test_balanced_default(self) -> None:
        # YOLO has best speed/accuracy tradeoff
        assert recommend_model() == DetectionModel.YOLO_V11N
        assert recommend_model(prefer="balanced") == DetectionModel.YOLO_V11N


class TestBenchmarkStats:
    def test_all_models_have_stats(self) -> None:
        for m in DetectionModel:
            assert m in BENCHMARK_STATS

    def test_stats_realistic_ranges(self) -> None:
        for m, stats in BENCHMARK_STATS.items():
            assert 0.5 <= stats.recall <= 1.0
            assert 0.5 <= stats.precision <= 1.0
            assert 0.5 <= stats.f1 <= 1.0
            assert 1 <= stats.avg_latency_ms <= 100
            assert 1 <= stats.size_mb <= 500

    def test_yolo_fastest(self) -> None:
        yolo = BENCHMARK_STATS[DetectionModel.YOLO_V11N]
        buffalo = BENCHMARK_STATS[DetectionModel.BUFFALO_L]
        assert yolo.avg_latency_ms < buffalo.avg_latency_ms

    def test_scrfd_highest_recall(self) -> None:
        scrfd = BENCHMARK_STATS[DetectionModel.SCRFD_34G]
        buffalo = BENCHMARK_STATS[DetectionModel.BUFFALO_L]
        assert scrfd.recall > buffalo.recall


class TestBuildDetector:
    def test_unknown_model_raises(self) -> None:
        with pytest.raises(ValueError):
            build_detector("nonexistent-model")  # type: ignore[arg-type]

    def test_missing_model_file_raises(self) -> None:
        with pytest.raises(FileNotFoundError):
            build_detector(
                DetectionModel.YOLO_V11N,
                models_cache=Path("/tmp/nonexistent_cache_dir"),
            )
