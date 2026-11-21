"""FaceMatch value object: result of vector search."""

from __future__ import annotations

from dataclasses import dataclass

from .confidence import Confidence


@dataclass(frozen=True, slots=True)
class FaceMatch:
    """Result of face embedding similarity search."""

    user_id: int
    confidence: Confidence
    embedding_id: str | None = None

    def is_accepted(self) -> bool:
        """Accept if confidence above LOW threshold."""
        return not self.confidence.is_low()
