"""InsightFace detector + recognizer (RetinaFace + ArcFace)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt
from loguru import logger


@dataclass(frozen=True)
class BBox:
    """Face bounding box."""

    x: int
    y: int
    w: int
    h: int


@dataclass(frozen=True)
class FaceDetection:
    """Detection result."""

    bbox: BBox
    landmarks: npt.NDArray[np.float32] | None
    detection_score: float
    embedding: npt.NDArray[np.float32] | None = None


class InsightFacePipeline:
    """Wraps insightface.FaceAnalysis (RetinaFace + ArcFace)."""

    def __init__(
        self,
        model_name: str = "buffalo_l",
        providers: list[str] | None = None,
        det_size: tuple[int, int] = (640, 640),
        ctx_id: int = 0,
    ) -> None:
        try:
            from insightface.app import FaceAnalysis  # type: ignore[import-untyped]
        except ImportError as e:
            raise RuntimeError(
                "insightface not installed; run `uv sync` in apps/worker-ai"
            ) from e

        self.providers = providers or ["CPUExecutionProvider"]
        self.app = FaceAnalysis(name=model_name, providers=self.providers)
        self.app.prepare(ctx_id=ctx_id, det_size=det_size)
        logger.bind(model=model_name, providers=self.providers).info(
            "InsightFace pipeline ready"
        )

    def analyze(
        self, frame: npt.NDArray[np.uint8]
    ) -> list[FaceDetection]:
        """Detect + embed in one pass.

        Returns list of FaceDetection with embedding (512-dim L2-normalized).
        """
        faces: list[Any] = self.app.get(frame)
        results: list[FaceDetection] = []
        for f in faces:
            x1, y1, x2, y2 = (int(v) for v in f.bbox)
            results.append(
                FaceDetection(
                    bbox=BBox(x=x1, y=y1, w=x2 - x1, h=y2 - y1),
                    landmarks=f.kps if hasattr(f, "kps") else None,
                    detection_score=float(f.det_score),
                    embedding=f.normed_embedding.astype(np.float32),
                )
            )
        return results

    def crop_face(
        self, frame: npt.NDArray[np.uint8], bbox: BBox, padding: int = 20
    ) -> npt.NDArray[np.uint8]:
        """Crop face region with optional padding."""
        h, w = frame.shape[:2]
        x1 = max(0, bbox.x - padding)
        y1 = max(0, bbox.y - padding)
        x2 = min(w, bbox.x + bbox.w + padding)
        y2 = min(h, bbox.y + bbox.h + padding)
        return frame[y1:y2, x1:x2].copy()
