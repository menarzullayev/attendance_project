"""Camera entity — RTSP source metadata."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class CameraStatus(StrEnum):
    """Camera operational status."""

    ACTIVE = "active"
    OFFLINE = "offline"
    MAINTENANCE = "maintenance"
    DISABLED = "disabled"


@dataclass(slots=True)
class Camera:
    """RTSP camera source."""

    id: int
    name: str
    location: str
    rtsp_url: str
    status: CameraStatus = CameraStatus.ACTIVE
    last_seen: datetime | None = None
    created_at: datetime = field(default_factory=datetime.utcnow)

    def is_healthy(self) -> bool:
        """Camera seen in last 5 minutes."""
        if not self.last_seen or self.status != CameraStatus.ACTIVE:
            return False
        age = (datetime.utcnow() - self.last_seen).total_seconds()
        return age < 300
