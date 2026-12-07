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

import random
import time
from dataclasses import dataclass
from typing import Any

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

# Quality-gate rejections are summarised at most this often; at 15 fps a
# per-frame line would bury the log.
_REJECT_LOG_INTERVAL_S = 60.0


def frontality(landmarks_5pt: npt.NDArray[np.float32]) -> float:
    """Yaw symmetry in 0..1 from the 5 ArcFace anchor points.

    Projects the nose onto the inter-ocular axis: a nose sitting halfway
    between the eyes scores 1.0 (frontal) and collapses toward 0.0 as the head
    turns and the nose drifts onto one eye. Using the projection rather than
    raw x-distances keeps the measure stable under head roll, which alignment
    corrects for anyway.
    """
    left_eye, right_eye, nose = landmarks_5pt[0], landmarks_5pt[1], landmarks_5pt[2]
    eye_vec = right_eye - left_eye
    span_sq = float(eye_vec[0] ** 2 + eye_vec[1] ** 2)
    if span_sq < 1e-6:
        return 0.0
    t = float((nose[0] - left_eye[0]) * eye_vec[0] + (nose[1] - left_eye[1]) * eye_vec[1]) / span_sq
    return max(0.0, 1.0 - 2.0 * abs(t - 0.5))


@dataclass(frozen=True)
class RejectedFace:
    """A face a quality gate dropped, kept only to measure what gating costs.

    `embedding` is populated when the face was drawn into the recall sample —
    the pipeline pays for one extra embedding so the caller can ask who this
    would have been. Outside the sample it stays None and this is just counters.
    """

    reason: str  # "too_small" | "not_frontal"
    bbox: tuple[int, int, int, int]
    face_px: int
    frontality: float
    detection_score: float
    embedding: npt.NDArray[np.float32] | None = None


@dataclass(frozen=True)
class BBox:
    """Face bounding box (x, y, w, h)."""

    x: int
    y: int
    w: int
    h: int


@dataclass(frozen=True)
class FaceDetection:
    """Single face: bbox + 5-pt landmarks + score + embedding + quality."""

    bbox: BBox
    landmarks: npt.NDArray[np.float32] | None
    detection_score: float
    embedding: npt.NDArray[np.float32] | None = None
    # Carried through so the recorded event can be traced back to the image
    # conditions that produced it, rather than recomputed later from a JPEG.
    frontality: float = 0.0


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
        self._rejected_size = 0
        self._rejected_pose = 0
        self._last_reject_log = time.monotonic()
        self.landmark_estimator: ILandmarkEstimator | None = None
        if not self.detector.has_landmarks:
            self.landmark_estimator = build_landmark_estimator(
                models_cache=insightface_models_dir(),
                bundle=landmark_bundle,
            )

        logger.bind(
            detection=det_model.value,
            recognition=rec_model.value,
            det_thresh=settings.AI_DETECTION_THRESHOLD,
            needs_lmk_est=self.landmark_estimator is not None,
            requested_provider=getattr(self.detector, "active_provider", "unknown"),
        ).info("face pipeline ready")

    def _report_rejections(self) -> None:
        """Throttled summary — per-frame rejection logs would flood at 15 fps."""
        now = time.monotonic()
        if now - self._last_reject_log < _REJECT_LOG_INTERVAL_S:
            return
        self._last_reject_log = now
        if not (self._rejected_size or self._rejected_pose):
            return
        logger.bind(
            too_small=self._rejected_size,
            not_frontal=self._rejected_pose,
            window_s=int(_REJECT_LOG_INTERVAL_S),
        ).info("face quality gate rejections")
        self._rejected_size = 0
        self._rejected_pose = 0

    def _sample_rejected(
        self,
        frame: npt.NDArray[np.uint8],
        d: Any,
        reason: str,
        lmk5: npt.NDArray[np.float32] | None,
        face_frontality: float,
        collect: list[RejectedFace],
    ) -> None:
        """Record a gated face, embedding it too so its identity is knowable."""
        bbox = (int(d.x1), int(d.y1), int(d.width), int(d.height))
        embedding = None
        try:
            if lmk5 is None:
                if d.landmarks is not None:
                    lmk5 = np.asarray(d.landmarks, dtype=np.float32)
                elif self.landmark_estimator is not None:
                    lmk5 = self.landmark_estimator.estimate(frame, d.bbox)
            if lmk5 is not None:
                face_frontality = face_frontality or frontality(lmk5)
                embedding = self.recognizer.get_embedding(align_face(frame, lmk5))
        except Exception:  # pragma: no cover
            embedding = None  # diagnostics must never break the live path
        collect.append(
            RejectedFace(
                reason=reason,
                bbox=bbox,
                face_px=int(min(d.width, d.height)),
                frontality=float(face_frontality),
                detection_score=float(d.score),
                embedding=embedding,
            )
        )

    def analyze(
        self,
        frame: npt.NDArray[np.uint8],
        collect_rejected: list[RejectedFace] | None = None,
    ) -> list[FaceDetection]:
        """Run the full pipeline on a BGR frame.

        Args:
            frame: BGR frame.
            collect_rejected: when given, gated faces selected for the recall
                sample are appended here (see RejectedFace). Passing a list is
                what enables the extra work — there is no shared state, so the
                enrolment worker and the camera thread cannot interfere.

        Returns:
            List of FaceDetection — one per detected face that clears the
            quality gates. `embedding` is always populated (512-D
            L2-normalized float32).
        """
        settings = get_settings()
        min_px = settings.AI_MIN_FACE_PX
        min_frontality = settings.AI_MIN_FACE_FRONTALITY
        sample_rate = settings.AI_REJECTION_SAMPLE_RATE if collect_rejected is not None else 0.0

        detections = self.detector.detect(frame)
        results: list[FaceDetection] = []

        for d in detections:
            # Size gate runs before landmarks/alignment so a face too small to
            # identify never costs an embedding.
            if min_px > 0 and min(d.width, d.height) < min_px:
                self._rejected_size += 1
                if collect_rejected is not None and random.random() < sample_rate:  # noqa: S311
                    self._sample_rejected(frame, d, "too_small", None, 0.0, collect_rejected)
                continue

            if d.landmarks is not None:
                lmk5 = np.asarray(d.landmarks, dtype=np.float32)
            else:
                assert self.landmark_estimator is not None, (
                    "detector has no landmarks but no landmark_estimator was built"
                )
                lmk5 = self.landmark_estimator.estimate(frame, d.bbox)

            face_frontality = frontality(lmk5)
            if min_frontality > 0.0 and face_frontality < min_frontality:
                self._rejected_pose += 1
                if collect_rejected is not None and random.random() < sample_rate:  # noqa: S311
                    self._sample_rejected(
                        frame, d, "not_frontal", lmk5, face_frontality, collect_rejected
                    )
                continue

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
                    frontality=face_frontality,
                )
            )

        self._report_rejections()
        return results

    def effective_provider(self) -> str:
        """Provider the loaded ONNX sessions are actually running on.

        The detector's `active_provider` is captured when the session object is
        built, which is before any kernel has run. ONNX Runtime can still fail
        a CUDA kernel on first inference and silently rebuild the session on
        CPU — that is exactly what happened here on 2026-06-12, while the log
        kept claiming GPU. Reading the live sessions after a real forward pass
        is the only answer that reflects reality.
        """
        for component in (self.detector, self.recognizer, self.landmark_estimator):
            if component is None:
                continue
            impl = getattr(component, "_impl", component)
            session = getattr(impl, "session", None)
            get_providers = getattr(session, "get_providers", None)
            if not callable(get_providers):
                continue
            try:
                providers = get_providers()
            except Exception:  # noqa: S112  # pragma: no cover
                continue  # pragma: no cover
            if providers:
                return str(providers[0])
        return str(getattr(self.detector, "active_provider", "unknown"))

    def _log_device(self) -> None:
        """Operator-facing device line — a silent CPU fallback must be visible."""
        provider = self.effective_provider()
        if "CUDA" in provider or "Tensorrt" in provider:
            logger.info(f"AI inference device: {provider} (GPU) ✓")
        else:
            logger.warning(
                f"AI inference device: {provider} (CPU) — GPU ishlatilmayapti! "
                "NVIDIA driver / CUDA / AI_DEVICE ni tekshiring (nvidia-smi)."
            )

    def warmup(self) -> None:
        """Single forward pass through every stage to JIT-compile + populate caches."""
        self.detector.warmup()
        if self.landmark_estimator is not None:
            self.landmark_estimator.warmup()
        dummy_aligned = np.zeros((112, 112, 3), dtype=np.uint8)
        self.recognizer.get_embedding(dummy_aligned)
        # Only now, after every stage has really executed, is the provider known.
        self._log_device()
