"""Domain entities — aggregate roots and core business objects."""

from .camera import Camera, CameraStatus
from .recognition_event import RecognitionEvent, SyncStatus
from .user import Role, User

__all__ = [
    "Camera",
    "CameraStatus",
    "RecognitionEvent",
    "Role",
    "SyncStatus",
    "User",
]
