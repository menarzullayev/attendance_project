"""Value Objects — immutable, validated domain primitives."""

from .confidence import Confidence
from .embedding import Embedding
from .face_match import FaceMatch

__all__ = ["Confidence", "Embedding", "FaceMatch"]
