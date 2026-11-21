"""Domain exceptions — business rule violations."""

from __future__ import annotations


class DomainError(Exception):
    """Base exception for all domain-level errors."""


class UserNotFoundError(DomainError):
    """User does not exist."""

    def __init__(self, user_id: int) -> None:
        super().__init__(f"User {user_id} not found")
        self.user_id = user_id


class EmbeddingMissingError(DomainError):
    """User has no face embedding stored."""

    def __init__(self, user_id: int) -> None:
        super().__init__(f"User {user_id} has no embedding")
        self.user_id = user_id


class FaceNotMatchedError(DomainError):
    """No matching face found in database."""


class LowConfidenceError(DomainError):
    """Match confidence below acceptable threshold."""

    def __init__(self, confidence: float) -> None:
        super().__init__(f"Confidence {confidence:.2%} below threshold")
        self.confidence = confidence


class CameraOfflineError(DomainError):
    """Camera RTSP stream not accessible."""

    def __init__(self, camera_id: int) -> None:
        super().__init__(f"Camera {camera_id} is offline")
        self.camera_id = camera_id


class DuplicateEventError(DomainError):
    """Recent recognition exists within dedupe window."""
