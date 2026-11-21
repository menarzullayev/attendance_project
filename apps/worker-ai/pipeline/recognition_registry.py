"""Recognition model registry with dynamic selection.

Production recognition models (benchmark on 91 Saidakbar query / 20 workers,
39 enrolled photos, per-photo storage; RTX 2080 Ti, CUDAExecutionProvider):

| Model         | Backbone      | Bundle      | Size   | Rank-1  | Margin | Lat (full pipeline) |
|---------------|---------------|-------------|--------|---------|--------|---------------------|
| arcface_mbf   | MobileFaceNet | buffalo_s   | ~13MB  |  97.80% | 0.2833 |  14.9 ms            |
| arcface_r50   | ResNet-50     | buffalo_l   | ~166MB | 100.00% | 0.3812 |  23.9 ms            |
| arcface_r100  | ResNet-100    | antelopev2  | ~250MB | 100.00% | 0.3940 |  29.2 ms            |

Latencies above include detection + landmark + recognition (full bundle).
Pure recognition slice is ~3-10ms; loaded standalone here.

Dynamic selection via `.env` setting:
  RECOGNITION_MODEL=arcface_mbf | arcface_r50 | arcface_r100

Configuration is also exposed via API for admin runtime switching.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

import numpy as np


# ─── Recognition Model Identifiers ───


class RecognitionModel(StrEnum):
    """Available recognition models for dynamic selection."""

    ARCFACE_MBF = "arcface_mbf"
    ARCFACE_R50 = "arcface_r50"
    ARCFACE_R100 = "arcface_r100"

    @property
    def bundle(self) -> str:
        """InsightFace bundle containing this recognition ONNX."""
        return {
            RecognitionModel.ARCFACE_MBF: "buffalo_s",
            RecognitionModel.ARCFACE_R50: "buffalo_l",
            RecognitionModel.ARCFACE_R100: "antelopev2",
        }[self]

    @property
    def onnx_filename(self) -> str:
        """Recognition-only ONNX file inside the bundle."""
        return {
            RecognitionModel.ARCFACE_MBF: "w600k_mbf.onnx",
            RecognitionModel.ARCFACE_R50: "w600k_r50.onnx",
            RecognitionModel.ARCFACE_R100: "glintr100.onnx",
        }[self]

    @property
    def backbone(self) -> str:
        return {
            RecognitionModel.ARCFACE_MBF: "MobileFaceNet",
            RecognitionModel.ARCFACE_R50: "ResNet-50",
            RecognitionModel.ARCFACE_R100: "ResNet-100",
        }[self]

    @property
    def description(self) -> str:
        return {
            RecognitionModel.ARCFACE_MBF: "MobileFaceNet (~13MB) — fastest, edge/CPU",
            RecognitionModel.ARCFACE_R50: "ArcFace R50 (~166MB) — balanced production default",
            RecognitionModel.ARCFACE_R100: "ArcFace R100 (~250MB) — highest margin, accuracy critical",
        }[self]

    @property
    def expected_latency_ms(self) -> float:
        """End-to-end pipeline latency (detection+landmark+recognition) on RTX 2080 Ti."""
        return {
            RecognitionModel.ARCFACE_MBF: 14.9,
            RecognitionModel.ARCFACE_R50: 23.9,
            RecognitionModel.ARCFACE_R100: 29.2,
        }[self]


# ─── Recognizer interface ───


EMBEDDING_DIM = 512
ALIGNED_FACE_SHAPE = (112, 112)


# ─── Alignment ───
#
# ArcFace canonical 5-point template at 112×112 (eyes, nose tip, mouth corners).
# Copied from insightface.utils.face_align.arcface_dst — vendored here so the
# alignment helper has no runtime dependency on insightface internals.
ARCFACE_DST_5PT = np.array([
    [38.2946, 51.6963],   # left eye
    [73.5318, 51.5014],   # right eye
    [56.0252, 71.7366],   # nose tip
    [41.5493, 92.3655],   # mouth left corner
    [70.7299, 92.2041],   # mouth right corner
], dtype=np.float32)


def align_face(
    img: np.ndarray,
    landmarks_5pt: np.ndarray,
    image_size: int = 112,
) -> np.ndarray:
    """Align a face to the ArcFace canonical 112×112 template via warpAffine.

    Args:
        img: Source BGR image of any size (the full frame).
        landmarks_5pt: (5, 2) array of (x, y) keypoints in the source image:
            [left_eye, right_eye, nose_tip, mouth_left, mouth_right].
        image_size: Output square size (default 112 — required by ArcFace).

    Returns:
        Aligned BGR face crop of shape (image_size, image_size, 3), ready
        to feed into IRecognizer.get_embedding().

    Raises:
        ValueError: landmarks shape is not (5, 2), or image_size invalid.
    """
    import cv2  # local import — keeps registry importable without cv2 at module load

    lmk = np.asarray(landmarks_5pt, dtype=np.float32)
    if lmk.shape != (5, 2):
        raise ValueError(f"landmarks_5pt must be (5, 2), got {lmk.shape}")
    if image_size % 112 != 0 and image_size % 128 != 0:
        raise ValueError(f"image_size must be a multiple of 112 or 128, got {image_size}")

    if image_size % 112 == 0:
        ratio = image_size / 112.0
        diff_x = 0.0
    else:
        ratio = image_size / 128.0
        diff_x = 8.0 * ratio
    dst = ARCFACE_DST_5PT * ratio
    dst[:, 0] += diff_x

    # Similarity transform (rotation + uniform scale + translation) from
    # detected landmarks to canonical template.
    from skimage.transform import SimilarityTransform  # type: ignore[import-untyped]
    tform = SimilarityTransform.from_estimate(lmk, dst)
    matrix = tform.params[0:2, :]

    return cv2.warpAffine(img, matrix, (image_size, image_size), borderValue=0.0)


class IRecognizer(Protocol):
    """Unified recognizer interface."""

    model: RecognitionModel
    embedding_dim: int

    def get_embedding(self, aligned_face: np.ndarray) -> np.ndarray: ...

    def warmup(self) -> None: ...


# ─── Concrete adapter ───


class _ArcFaceAdapter:
    """Wraps InsightFace ArcFaceONNX for a single recognition model.

    Loads ONLY the recognition ONNX slice from the bundle — detection and
    landmark estimation are handled separately via detector_registry.
    """

    def __init__(
        self,
        model: RecognitionModel,
        models_cache: Path | None = None,
    ) -> None:
        from insightface.model_zoo import get_model  # type: ignore[import-untyped]

        cache = models_cache or (Path.home() / ".insightface" / "models")
        onnx_path = cache / model.bundle / model.onnx_filename
        if not onnx_path.exists():
            raise FileNotFoundError(
                f"Recognition ONNX missing: {onnx_path}. "
                f"Download via: python -c \"import insightface; "
                f"insightface.app.FaceAnalysis(name='{model.bundle}')\""
            )

        impl = get_model(
            str(onnx_path),
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        impl.prepare(ctx_id=0)
        self._impl = impl
        self.model = model
        self.embedding_dim = EMBEDDING_DIM

    def get_embedding(self, aligned_face: np.ndarray) -> np.ndarray:
        """Compute L2-normalized 512-D embedding from aligned 112×112 BGR face."""
        if aligned_face.shape[:2] != ALIGNED_FACE_SHAPE:
            raise ValueError(
                f"Expected aligned face of shape {ALIGNED_FACE_SHAPE}, "
                f"got {aligned_face.shape[:2]}"
            )
        emb = self._impl.get_feat(aligned_face)
        emb = np.asarray(emb).flatten().astype(np.float32)
        norm = float(np.linalg.norm(emb))
        if norm > 0:
            emb = emb / norm
        return emb

    def warmup(self) -> None:
        dummy = np.zeros((*ALIGNED_FACE_SHAPE, 3), dtype=np.uint8)
        self.get_embedding(dummy)


# ─── Factory ───


def build_recognizer(
    model: RecognitionModel | str,
    *,
    models_cache: Path | None = None,
) -> IRecognizer:
    """Build a recognizer for the selected model.

    Args:
        model: RecognitionModel enum or string ("arcface_mbf" / "arcface_r50" / "arcface_r100").
        models_cache: Path to InsightFace bundles (defaults to ~/.insightface/models).

    Returns:
        Recognizer instance implementing IRecognizer protocol.

    Raises:
        ValueError: Unknown model.
        FileNotFoundError: Recognition ONNX missing in the bundle.
    """
    if isinstance(model, str):
        model = RecognitionModel(model)
    return _ArcFaceAdapter(model, models_cache=models_cache)


# ─── Benchmark stats (frozen from real evaluation) ───


@dataclass(frozen=True)
class RecognitionStats:
    """Frozen benchmark stats from real-dataset evaluation."""

    rank1_accuracy: float
    top10_recall: float
    true_match_mean: float       # mean cosine sim of correct match
    margin_mean: float           # mean (true_top1 - 2nd_worker) sim
    avg_latency_ms: float        # full pipeline (det + landmark + recog)
    size_mb: int
    backbone: str


BENCHMARK_STATS: dict[RecognitionModel, RecognitionStats] = {
    RecognitionModel.ARCFACE_MBF: RecognitionStats(
        rank1_accuracy=0.9780, top10_recall=0.9890,
        true_match_mean=0.4512, margin_mean=0.2833,
        avg_latency_ms=14.9, size_mb=13, backbone="MobileFaceNet",
    ),
    RecognitionModel.ARCFACE_R50: RecognitionStats(
        rank1_accuracy=1.0000, top10_recall=1.0000,
        true_match_mean=0.5528, margin_mean=0.3812,
        avg_latency_ms=23.9, size_mb=166, backbone="ResNet-50",
    ),
    RecognitionModel.ARCFACE_R100: RecognitionStats(
        rank1_accuracy=1.0000, top10_recall=1.0000,
        true_match_mean=0.5839, margin_mean=0.3940,
        avg_latency_ms=29.2, size_mb=250, backbone="ResNet-100",
    ),
}


def recommend_model(*, prefer: str = "balanced") -> RecognitionModel:
    """Recommend a model based on use-case preference.

    Args:
        prefer: "speed" | "accuracy" | "balanced" | "edge"

    Returns:
        Recommended RecognitionModel.
    """
    if prefer == "speed" or prefer == "edge":
        return RecognitionModel.ARCFACE_MBF
    if prefer == "accuracy":
        return RecognitionModel.ARCFACE_R100
    # balanced (default) — 100% rank-1 + acceptable latency + reasonable size
    return RecognitionModel.ARCFACE_R50
