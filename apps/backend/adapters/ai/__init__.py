"""AI adapter interfaces — implemented by worker-ai."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Sequence

import numpy as np
import numpy.typing as npt

from domain.value_objects import Embedding, FaceMatch


@dataclass(frozen=True)
class BoundingBox:
    """Face bounding box in image coordinates."""

    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class DetectedFace:
    """Output of face detection."""

    bbox: BoundingBox
    landmarks: npt.NDArray[np.float32] | None = None
    detection_score: float = 0.0


class IFaceDetector(ABC):
    """Face detection interface (RetinaFace)."""

    @abstractmethod
    async def detect(self, frame: npt.NDArray[np.uint8]) -> Sequence[DetectedFace]: ...


class IFaceRecognizer(ABC):
    """Face embedding interface (ArcFace)."""

    @abstractmethod
    async def embed(
        self, frame: npt.NDArray[np.uint8], face: DetectedFace
    ) -> Embedding: ...


class IVectorStore(ABC):
    """Vector similarity search interface (pgvector / Faiss)."""

    @abstractmethod
    async def search(
        self, embedding: Embedding, *, top_k: int = 1, threshold: float = 0.5
    ) -> Sequence[FaceMatch]: ...

    @abstractmethod
    async def upsert(self, user_id: int, embedding: Embedding) -> None: ...

    @abstractmethod
    async def delete(self, user_id: int) -> None: ...
