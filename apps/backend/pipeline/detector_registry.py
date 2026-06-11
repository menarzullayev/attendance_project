"""Detection model registry with dict-based factory.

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

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

import numpy as np

from config.settings import get_settings

from .model_paths import detection_models_dir
from .onnx_config import insightface_ctx_id, onnx_providers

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
    active_provider: str  # ONNX provider actually loaded (e.g. CUDAExecutionProvider)

    def detect(self, frame: np.ndarray) -> list[DetectionResult]: ...

    def warmup(self) -> None: ...


# ─── Concrete adapters (wrap existing implementations) ───


class _YOLOAdapter:
    """Wraps YOLOFaceDetector to unified interface."""

    def __init__(self, model_path: Path, conf_thresh: float = 0.25) -> None:
        from .detectors.yolo_face_detector import YOLOFaceDetector

        self._impl = YOLOFaceDetector(
            model_path,
            conf_thresh=conf_thresh,
            providers=onnx_providers(),
        )
        self.model = DetectionModel.YOLO_V11N
        self.has_landmarks = False
        self.active_provider = self._impl.active_provider

    def detect(self, frame: np.ndarray) -> list[DetectionResult]:
        return [
            DetectionResult(
                x1=float(f.x1),
                y1=float(f.y1),
                x2=float(f.x2),
                y2=float(f.y2),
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
        from .detectors.scrfd_detector import SCRFDDetector

        self._impl = SCRFDDetector(
            model_path,
            conf_thresh=conf_thresh,
            providers=onnx_providers(),
        )
        self.model = DetectionModel.SCRFD_34G
        self.has_landmarks = True
        self.active_provider = self._impl.active_provider

    def detect(self, frame: np.ndarray) -> list[DetectionResult]:
        return [
            DetectionResult(
                x1=float(f.bbox[0]),
                y1=float(f.bbox[1]),
                x2=float(f.bbox[2]),
                y2=float(f.bbox[3]),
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
        from insightface.app import FaceAnalysis

        from .model_paths import insightface_models_dir

        buffalo_dir = insightface_models_dir() / "buffalo_l"
        if not buffalo_dir.exists():
            raise FileNotFoundError(
                f"buffalo_l model files not found at {buffalo_dir}.\n"
                "Place InsightFace buffalo_l bundle in models/insightface/buffalo_l/ "
                "or run: python scripts/download_models.py"
            )

        det_size = get_settings().AI_DETECTION_SIZE
        ctx = insightface_ctx_id()
        # FaceAnalysis expects {root}/models/buffalo_l/ — derive root from our path.
        # insightface_models_dir() already points to the "models" level, so its
        # parent is the correct root (e.g. ~/.insightface or /root/.insightface).
        self._app = FaceAnalysis(
            name="buffalo_l",
            root=str(buffalo_dir.parent.parent),
            providers=onnx_providers(),
        )
        self._app.prepare(ctx_id=ctx, det_size=(det_size, det_size))
        self.model = DetectionModel.BUFFALO_L
        self.has_landmarks = True
        # buffalo_l runs several onnx models; report the first session's provider.
        try:
            first_model = next(iter(self._app.models.values()))
            self.active_provider = first_model.session.get_providers()[0]
        except Exception:
            self.active_provider = (onnx_providers() or ["CPUExecutionProvider"])[0]

    def detect(self, frame: np.ndarray) -> list[DetectionResult]:
        return [
            DetectionResult(
                x1=float(f.bbox[0]),
                y1=float(f.bbox[1]),
                x2=float(f.bbox[2]),
                y2=float(f.bbox[3]),
                score=float(f.det_score),
                landmarks=f.kps if hasattr(f, "kps") else None,
            )
            for f in self._app.get(frame)
        ]

    def warmup(self) -> None:
        dummy = np.zeros((480, 640, 3), dtype=np.uint8)
        self._app.get(dummy)


# ─── Factory ───


def _make_yolo(cache: Path, thresh: float) -> IFaceDetector:
    path = cache / "yolov11n-face.onnx"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Download from "
            "https://huggingface.co/AdamCodd/YOLOv11n-face-detection"
        )
    return _YOLOAdapter(path, conf_thresh=thresh)


def _make_scrfd(cache: Path, thresh: float) -> IFaceDetector:
    path = cache / "scrfd_34g_gnkps.onnx"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Download from https://huggingface.co/immich-app/scrfd_34g_gnkps"
        )
    return _SCRFDAdapter(path, conf_thresh=thresh)


def _make_buffalo(_cache: Path, _thresh: float) -> IFaceDetector:
    return _BuffaloAdapter()  # auto-downloads via InsightFace


_DETECTOR_MAP: dict[DetectionModel, tuple[Callable[[Path, float], IFaceDetector], float]] = {
    DetectionModel.YOLO_V11N: (_make_yolo, 0.25),
    DetectionModel.SCRFD_34G: (_make_scrfd, 0.4),
    DetectionModel.BUFFALO_L: (_make_buffalo, 0.0),
}


def build_detector(
    model: DetectionModel | str,
    *,
    models_cache: Path | None = None,
    conf_thresh: float | None = None,
) -> IFaceDetector:
    """Build detector based on selected model.

    Raises:
        ValueError: Unknown model name.
        FileNotFoundError: Model file missing from cache.
    """
    if isinstance(model, str):
        model = DetectionModel(model)

    entry = _DETECTOR_MAP.get(model)
    if entry is None:
        raise ValueError(f"Unknown detection model: {model}")  # pragma: no cover

    factory, default_thresh = entry
    cache = models_cache or detection_models_dir()
    return factory(cache, conf_thresh if conf_thresh is not None else default_thresh)
