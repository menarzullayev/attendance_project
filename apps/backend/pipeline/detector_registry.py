"""Detection model registry with dynamic selection.

Production detection models (selected based on benchmark on real datasets):

| Model            | Family    | Recall | F1    | Speed  | Size  | Use case          |
|------------------|-----------|--------|-------|--------|-------|-------------------|
| yolov11n-face    | YOLO      | 83.04% | 0.838 | 6.4ms  | 10MB  | Real-time, edge   |
| scrfd_34g_gnkps  | SCRFD-34G | 84.53% | 0.840 | 21.7ms | 39MB  | Accuracy critical |
| buffalo_l        | SCRFD-10G | 78.12% | 0.804 | 22.2ms | 17MB  | Default fallback  |

Dynamic selection via `.env` setting:
  DETECTION_MODEL=yolov11n-face | scrfd_34g_gnkps | buffalo_l

Configuration is also exposed via API for admin runtime switching.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

import numpy as np


# ─── Detection Model Identifiers ───


class DetectionModel(StrEnum):
    """Available detection models for dynamic selection."""

    YOLO_V11N = "yolov11n-face"
    SCRFD_34G = "scrfd_34g_gnkps"
    BUFFALO_L = "buffalo_l"

    @property
    def description(self) -> str:
        return {
            DetectionModel.YOLO_V11N: "YOLOv11n-face: fastest (6ms), 10MB, no landmarks",
            DetectionModel.SCRFD_34G: "SCRFD-34G: most accurate (F1=0.84), 39MB, with landmarks",
            DetectionModel.BUFFALO_L: "buffalo_l (SCRFD-10G): default, 17MB, with landmarks",
        }[self]

    @property
    def has_landmarks(self) -> bool:
        """YOLO models don't predict landmarks; SCRFD models do."""
        return self != DetectionModel.YOLO_V11N

    @property
    def expected_latency_ms(self) -> float:
        return {
            DetectionModel.YOLO_V11N: 6.4,
            DetectionModel.SCRFD_34G: 21.7,
            DetectionModel.BUFFALO_L: 22.2,
        }[self]


@dataclass(frozen=True)
class DetectionResult:
    """Unified detection output."""

    x1: float
    y1: float
    x2: float
    y2: float
    score: float
    landmarks: np.ndarray | None = None  # (5, 2) for SCRFD, None for YOLO

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        return (self.x1, self.y1, self.x2, self.y2)

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)


class IFaceDetector(Protocol):
    """Unified detector interface."""

    model: DetectionModel
    has_landmarks: bool

    def detect(self, frame: np.ndarray) -> list[DetectionResult]: ...

    def warmup(self) -> None: ...


# ─── Concrete adapters (wrap existing implementations) ───


class _YOLOAdapter:
    """Wraps YOLOFaceDetector to unified interface."""

    def __init__(self, model_path: Path, conf_thresh: float = 0.25) -> None:
        import sys
        # scripts/ lives at project root, two levels above apps/backend/
        _root = Path(__file__).resolve().parent.parent.parent.parent
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from scripts.yolo_face_detector import YOLOFaceDetector  # type: ignore[import]

        self._impl = YOLOFaceDetector(
            model_path,
            conf_thresh=conf_thresh,
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.model = DetectionModel.YOLO_V11N
        self.has_landmarks = False

    def detect(self, frame: np.ndarray) -> list[DetectionResult]:
        return [
            DetectionResult(
                x1=float(f.x1), y1=float(f.y1),
                x2=float(f.x2), y2=float(f.y2),
                score=float(f.score),
                landmarks=None,
            )
            for f in self._impl.detect(frame)
        ]

    def warmup(self) -> None:
        dummy = np.zeros((480, 640, 3), dtype=np.uint8)
        self._impl.detect(dummy)


class _SCRFDAdapter:
    """Wraps SCRFDDetector to unified interface."""

    def __init__(self, model_path: Path, conf_thresh: float = 0.4) -> None:
        from scripts.scrfd_detector import SCRFDDetector  # type: ignore[import]

        self._impl = SCRFDDetector(
            model_path,
            conf_thresh=conf_thresh,
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.model = DetectionModel.SCRFD_34G
        self.has_landmarks = True

    def detect(self, frame: np.ndarray) -> list[DetectionResult]:
        return [
            DetectionResult(
                x1=float(f.bbox[0]), y1=float(f.bbox[1]),
                x2=float(f.bbox[2]), y2=float(f.bbox[3]),
                score=float(f.score),
                landmarks=f.landmarks,
            )
            for f in self._impl.detect(frame)
        ]

    def warmup(self) -> None:
        dummy = np.zeros((480, 640, 3), dtype=np.uint8)
        self._impl.detect(dummy)


class _BuffaloAdapter:
    """Wraps InsightFace FaceAnalysis (buffalo_l) to unified interface."""

    def __init__(self) -> None:
        from insightface.app import FaceAnalysis  # type: ignore[import-untyped]

        self._app = FaceAnalysis(
            name="buffalo_l",
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self._app.prepare(ctx_id=0, det_size=(640, 640))
        self.model = DetectionModel.BUFFALO_L
        self.has_landmarks = True

    def detect(self, frame: np.ndarray) -> list[DetectionResult]:
        return [
            DetectionResult(
                x1=float(f.bbox[0]), y1=float(f.bbox[1]),
                x2=float(f.bbox[2]), y2=float(f.bbox[3]),
                score=float(f.det_score),
                landmarks=f.kps if hasattr(f, "kps") else None,
            )
            for f in self._app.get(frame)
        ]

    def warmup(self) -> None:
        dummy = np.zeros((480, 640, 3), dtype=np.uint8)
        self._app.get(dummy)


# ─── Factory ───


def build_detector(
    model: DetectionModel | str,
    *,
    models_cache: Path | None = None,
    conf_thresh: float | None = None,
) -> IFaceDetector:
    """Build detector based on selected model.

    Args:
        model: DetectionModel enum or string.
        models_cache: Path to model files (defaults to ~/.cache/sas_models).
        conf_thresh: Override confidence threshold (None = use default).

    Returns:
        Detector instance implementing IFaceDetector protocol.

    Raises:
        ValueError: Unknown model.
        FileNotFoundError: Model file missing.
    """
    if isinstance(model, str):
        model = DetectionModel(model)

    cache = models_cache or (Path.home() / ".cache" / "sas_models")

    if model == DetectionModel.YOLO_V11N:
        path = cache / "yolov11n-face.onnx"
        if not path.exists():
            raise FileNotFoundError(
                f"{path} not found. Download from "
                "https://huggingface.co/AdamCodd/YOLOv11n-face-detection"
            )
        return _YOLOAdapter(path, conf_thresh=conf_thresh or 0.25)

    if model == DetectionModel.SCRFD_34G:
        path = cache / "scrfd_34g_gnkps.onnx"
        if not path.exists():
            raise FileNotFoundError(
                f"{path} not found. Download from "
                "https://huggingface.co/immich-app/scrfd_34g_gnkps"
            )
        return _SCRFDAdapter(path, conf_thresh=conf_thresh or 0.4)

    if model == DetectionModel.BUFFALO_L:
        return _BuffaloAdapter()  # auto-downloads via InsightFace

    raise ValueError(f"Unknown detection model: {model}")


# ─── Benchmark stats (frozen from real evaluation) ───


@dataclass(frozen=True)
class ModelStats:
    """Frozen benchmark stats from real-dataset evaluation."""

    recall: float
    precision: float
    f1: float
    avg_latency_ms: float
    size_mb: int
    has_landmarks: bool


BENCHMARK_STATS: dict[DetectionModel, ModelStats] = {
    DetectionModel.YOLO_V11N: ModelStats(
        recall=0.8304, precision=0.8448, f1=0.8376,
        avg_latency_ms=6.4, size_mb=10, has_landmarks=False,
    ),
    DetectionModel.SCRFD_34G: ModelStats(
        recall=0.8453, precision=0.8353, f1=0.8403,
        avg_latency_ms=21.7, size_mb=39, has_landmarks=True,
    ),
    DetectionModel.BUFFALO_L: ModelStats(
        recall=0.7812, precision=0.8291, f1=0.8044,
        avg_latency_ms=22.2, size_mb=17, has_landmarks=True,
    ),
}


def recommend_model(*, prefer: str = "balanced") -> DetectionModel:
    """Recommend a model based on use-case preference.

    Args:
        prefer: "speed" | "accuracy" | "balanced" | "landmarks"

    Returns:
        Recommended DetectionModel.
    """
    if prefer == "speed":
        return DetectionModel.YOLO_V11N
    if prefer == "accuracy":
        return DetectionModel.SCRFD_34G
    if prefer == "landmarks":
        return DetectionModel.SCRFD_34G
    # balanced (default)
    return DetectionModel.YOLO_V11N
