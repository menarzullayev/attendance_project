"""End-to-end face pipeline: detection + alignment + recognition.

Composes the dynamic registries into a single callable:

    detector_registry.build_detector(DETECTION_MODEL)
        ↓
    (if detector has no landmarks)
        landmark_estimator.build_landmark_estimator()
        ↓
    recognition_registry.align_face(landmarks)  →  112×112 BGR
        ↓
    recognition_registry.build_recognizer(RECOGNITION_MODEL).get_embedding()
        ↓
    512-D L2-normalized embedding

Configuration is env-driven (DETECTION_MODEL, RECOGNITION_MODEL) but can be
overridden via constructor arguments — useful for tests and admin runtime
switching.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from loguru import logger

from config.settings import get_settings

from .detector_registry import DetectionModel, IFaceDetector, build_detector
from .landmark_estimator import ILandmarkEstimator, build_landmark_estimator
from .model_paths import insightface_models_dir
from .recognition_registry import (
    IRecognizer,
    RecognitionModel,
    align_face,
    build_recognizer,
)


@dataclass(frozen=True)
class BBox:
    """Face bounding box (x, y, w, h)."""

    x: int
    y: int
    w: int
    h: int


@dataclass(frozen=True)
class FaceDetection:
    """Single face: bbox + 5-pt landmarks + score + embedding."""

    bbox: BBox
    landmarks: npt.NDArray[np.float32] | None
    detection_score: float
    embedding: npt.NDArray[np.float32] | None = None


class FacePipeline:
    """End-to-end face detection + alignment + recognition.

    Env vars (read once at construction):
        DETECTION_MODEL    yolov11n-face | scrfd_34g_gnkps | buffalo_l
        RECOGNITION_MODEL  arcface_mbf  | arcface_r50      | arcface_r100
    """

    def __init__(
        self,
        detection_model: DetectionModel | str | None = None,
        recognition_model: RecognitionModel | str | None = None,
        landmark_bundle: str = "buffalo_l",
    ) -> None:
        settings = get_settings()
        det_name = detection_model or settings.DETECTION_MODEL
        rec_name = recognition_model or settings.RECOGNITION_MODEL
        det_model = det_name if isinstance(det_name, DetectionModel) else DetectionModel(det_name)
        rec_model = (
            rec_name if isinstance(rec_name, RecognitionModel) else RecognitionModel(rec_name)
        )

        self.detector: IFaceDetector = build_detector(
            det_model, conf_thresh=settings.AI_DETECTION_THRESHOLD
        )
        self.recognizer: IRecognizer = build_recognizer(rec_model)
        self.landmark_estimator: ILandmarkEstimator | None = None
        if not self.detector.has_landmarks:
            self.landmark_estimator = build_landmark_estimator(
                models_cache=insightface_models_dir(),
                bundle=landmark_bundle,
            )

        active_provider = getattr(self.detector, "active_provider", "unknown")
        on_gpu = "CUDA" in active_provider or "Tensorrt" in active_provider

        logger.bind(
            detection=det_model.value,
            recognition=rec_model.value,
            det_thresh=settings.AI_DETECTION_THRESHOLD,
            needs_lmk_est=self.landmark_estimator is not None,
            onnx_provider=active_provider,
        ).info("face pipeline ready")

        # Explicit, operator-facing device line (otherwise a silent CPU fallback
        # is indistinguishable from a real GPU run).
        if on_gpu:
            logger.info(f"AI inference device: {active_provider} (GPU) ✓")
        else:
            logger.warning(
                f"AI inference device: {active_provider} (CPU) — GPU ishlatilmayapti! "
                "NVIDIA driver / CUDA / AI_DEVICE ni tekshiring (nvidia-smi)."
            )

    def analyze(self, frame: npt.NDArray[np.uint8]) -> list[FaceDetection]:
        """Run the full pipeline on a BGR frame.

        Returns:
            List of FaceDetection — one per detected face.
            `embedding` is always populated (512-D L2-normalized float32).
        """
        detections = self.detector.detect(frame)
        results: list[FaceDetection] = []

        for d in detections:
            if d.landmarks is not None:
                lmk5 = np.asarray(d.landmarks, dtype=np.float32)
            else:
                assert self.landmark_estimator is not None, (
                    "detector has no landmarks but no landmark_estimator was built"
                )
                lmk5 = self.landmark_estimator.estimate(frame, d.bbox)

            aligned = align_face(frame, lmk5)
            embedding = self.recognizer.get_embedding(aligned)

            results.append(
                FaceDetection(
                    bbox=BBox(
                        x=int(d.x1),
                        y=int(d.y1),
                        w=int(d.width),
                        h=int(d.height),
                    ),
                    landmarks=lmk5,
                    detection_score=float(d.score),
                    embedding=embedding,
                )
            )

        return results

    def warmup(self) -> None:
        """Single forward pass through every stage to JIT-compile + populate caches."""
        self.detector.warmup()
        if self.landmark_estimator is not None:
            self.landmark_estimator.warmup()
        dummy_aligned = np.zeros((112, 112, 3), dtype=np.uint8)
        self.recognizer.get_embedding(dummy_aligned)
