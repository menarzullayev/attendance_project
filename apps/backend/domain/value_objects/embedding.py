"""Face embedding value object: 512-dim ArcFace vector."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np
import numpy.typing as npt


@dataclass(frozen=True, slots=True)
class Embedding:
    """ArcFace 512-dimensional face embedding (L2-normalized)."""

    DIMENSION: ClassVar[int] = 512

    vector: npt.NDArray[np.float32]

    def __post_init__(self) -> None:
        if self.vector.shape != (self.DIMENSION,):
            raise ValueError(
                f"Embedding must be shape ({self.DIMENSION},), got {self.vector.shape}"
            )
        if self.vector.dtype != np.float32:
            object.__setattr__(self, "vector", self.vector.astype(np.float32))

    def cosine_similarity(self, other: Embedding) -> float:
        """Cosine similarity in [-1, 1] (1 = identical)."""
        return float(np.dot(self.vector, other.vector))

    def normalized(self) -> Embedding:
        """Return L2-normalized version (for cosine search)."""
        norm = np.linalg.norm(self.vector)
        if norm == 0:
            return self
        return Embedding(vector=(self.vector / norm).astype(np.float32))

    def to_bytes(self) -> bytes:
        """Serialize to bytes (for BLOB storage)."""
        return self.vector.tobytes()

    @classmethod
    def from_bytes(cls, data: bytes) -> Embedding:
        """Deserialize from bytes."""
        return cls(vector=np.frombuffer(data, dtype=np.float32))

    def to_list(self) -> list[float]:
        """Serialize to list (for pgvector / JSON)."""
        return self.vector.tolist()
