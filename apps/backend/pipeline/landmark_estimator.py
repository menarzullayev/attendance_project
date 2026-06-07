"""5-point landmark estimator for detectors that don't produce landmarks.

Purpose
-------
ArcFace recognition needs a face aligned to a canonical 112×112 template using
5 keypoints (eyes, nose, mouth corners). SCRFD-family detectors and buffalo_l
emit these natively, but YOLOv11n-face does not. This module fills that gap by
running InsightFace's 2d106det model on the YOLO bbox and reducing the 106
landmarks to the 5 ArcFace anchor points.

The 106→5 index mapping was verified empirically across 15 worker photos by
matching each SCRFD 5-point keypoint to its closest 106-point neighbour:

    L_eye   = 106[38]    (mean diff vs SCRFD 5-pt: 4.9 px)
    R_eye   = 106[88]    (5.4 px)
    nose    = 106[86]    (6.8 px)
    mouth_L = 106[52]    (5.2 px)
    mouth_R = 106[61]    (5.1 px)

The two models are trained independently with slightly different "eye center"
conventions; these are reasonable approximations, not exact replacements.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import numpy as np

from .model_paths import insightface_models_dir
from .onnx_config import insightface_ctx_id, onnx_providers


# ─── 106 → 5 ArcFace index mapping ───
#
# Order: [left_eye, right_eye, nose_tip, mouth_left_corner, mouth_right_corner]
LMK_106_TO_5: tuple[int, int, int, int, int] = (38, 88, 86, 52, 61)


# ─── Interface ───


class ILandmarkEstimator(Protocol):
    """Estimates 5-point ArcFace landmarks from an image + bbox."""

    def estimate(
        self,
        img: np.ndarray,
        bbox: tuple[float, float, float, float],
    ) -> np.ndarray: ...

    def warmup(self) -> None: ...


# ─── Concrete adapter ───


class _Landmark106To5Adapter:
    """Wraps InsightFace 2d106det to emit 5-point ArcFace landmarks.

    Loaded standalone from the buffalo_l bundle (2d106det.onnx ~5MB).
    """

    def __init__(self, models_cache: Path | None = None, bundle: str = "buffalo_l") -> None:
        from insightface.model_zoo import get_model  # type: ignore[import-untyped]

        cache = models_cache or insightface_models_dir()
        onnx_path = cache / bundle / "2d106det.onnx"
        if not onnx_path.exists():
            raise FileNotFoundError(
                f"Landmark ONNX missing: {onnx_path}. "
                f"Download via: python -c \"import insightface; "
                f"insightface.app.FaceAnalysis(name='{bundle}')\""
            )

        impl = get_model(
            str(onnx_path),
            providers=onnx_providers(),
        )
        impl.prepare(ctx_id=insightface_ctx_id())
        self._impl = impl

    def estimate(
        self,
        img: np.ndarray,
        bbox: tuple[float, float, float, float],
    ) -> np.ndarray:
        """Predict 5 ArcFace anchor points inside `bbox`.

        Args:
            img: Source BGR image (full frame).
            bbox: (x1, y1, x2, y2) face bounding box in image coords.

        Returns:
            (5, 2) float32 array of (x, y) in image coordinates,
            ordered [left_eye, right_eye, nose, mouth_L, mouth_R].
        """
        from insightface.app.common import Face  # type: ignore[import-untyped]

        # InsightFace's Landmark.get() needs a Face-like object with .bbox AND
        # supporting item-assignment (it writes the prediction back via face[taskname]).
        face = Face(bbox=np.asarray(bbox, dtype=np.float32))
        lmk_106 = self._impl.get(img, face)  # (106, 2) in image coords
        lmk_5 = np.stack([lmk_106[i] for i in LMK_106_TO_5]).astype(np.float32)
        return lmk_5

    def warmup(self) -> None:
        dummy = np.zeros((480, 640, 3), dtype=np.uint8)
        self.estimate(dummy, (100.0, 100.0, 300.0, 300.0))


# ─── Factory ───


def build_landmark_estimator(
    models_cache: Path | None = None,
    bundle: str = "buffalo_l",
) -> ILandmarkEstimator:
    """Build a 5-point landmark estimator (uses 2d106det internally).

    Args:
        models_cache: Path to InsightFace bundles (defaults to ~/.insightface/models).
        bundle: Which bundle to source 2d106det.onnx from. Any of buffalo_s,
            buffalo_m, buffalo_l, antelopev2 — all ship the same model.

    Returns:
        Estimator instance implementing ILandmarkEstimator.

    Raises:
        FileNotFoundError: 2d106det.onnx missing in the bundle.
    """
    return _Landmark106To5Adapter(models_cache=models_cache, bundle=bundle)
